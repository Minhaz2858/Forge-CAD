"""AGSIE — Spatial Intelligence Service.

Deterministic, pure-Python geometric reasoning over measured data. This module
must stay Fusion-free: bridge ops measure, this module reasons. Every result
carries an evidence label; broad-phase pairs are POTENTIAL_INTERACTION until a
narrow-phase measurement runs.

Broad-phase ADR: sweep-and-prune on the X axis was chosen over BVH/spatial hash
because assembly candidate sets here are hundreds (not millions) of bodies and
the sorted-sweep is O(n log n + k) with no infrastructure. Revisit only with
benchmark evidence.
"""

from __future__ import annotations

from typing import Any

POTENTIAL_INTERACTION = "POTENTIAL_INTERACTION"


# ------------------------------------------------- protected interfaces (§24)

def register_interface(project_id: str, payload: dict[str, Any], *,
                       engineering_context_id: str | None = None) -> dict[str, Any]:
    """Register an engineer-confirmed protected interface / clearance pair."""
    from .. import db
    from ..config import utc_now
    from ..ids import new_id
    interface_id = new_id("iface")
    db.execute(
        "INSERT INTO protected_interfaces (id, project_id, engineering_context_id,"
        " interface_type, entity_pair_json, min_clearance_mm, tolerance_mm,"
        " source_requirement, confirmed_by, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)",
        (interface_id, project_id, engineering_context_id,
         payload.get("interfaceType"),
         db.dumps(payload.get("entityPair") or {}),
         payload.get("minClearanceMm"), payload.get("toleranceMm"),
         payload.get("sourceRequirement"), payload.get("confirmedBy"), utc_now()))
    return {"id": interface_id, "status": "CONFIRMED"}


def list_interfaces(project_id: str) -> list[dict[str, Any]]:
    from .. import db
    try:
        rows = db.fetch_all("SELECT * FROM protected_interfaces WHERE project_id = ?"
                            " AND status = 'CONFIRMED' ORDER BY created_at DESC", (project_id,))
    except Exception:  # noqa: BLE001
        return []
    return [{"id": r["id"], "interfaceType": r["interface_type"],
             "entityPair": db.loads(r["entity_pair_json"]),
             "minClearanceMm": r["min_clearance_mm"], "toleranceMm": r["tolerance_mm"],
             "sourceRequirement": r["source_requirement"], "confirmedBy": r["confirmed_by"],
             "status": r["status"], "createdAt": r["created_at"]} for r in rows]


def delete_interface(project_id: str, interface_id: str) -> bool:
    from .. import db
    row = db.fetch_one("SELECT id FROM protected_interfaces WHERE id = ? AND project_id = ?",
                       (interface_id, project_id))
    if row is None:
        return False
    db.execute("UPDATE protected_interfaces SET status = 'RETIRED' WHERE id = ?", (interface_id,))
    return True


# ---------------------------------------------------------------- broad phase

def _gap_mm(a: dict[str, Any], b: dict[str, Any]) -> float:
    """Conservative separation between two AABBs in mm (0 when overlapping)."""
    gap = 0.0
    for axis in range(3):
        a_min, a_max = a["bbox_min"][axis], a["bbox_max"][axis]
        b_min, b_max = b["bbox_min"][axis], b["bbox_max"][axis]
        separation = max(b_min - a_max, a_min - b_max)  # cm
        gap = max(gap, separation)
    return round(gap * 10.0, 3)


def aabb_overlap(a: dict[str, Any], b: dict[str, Any], margin: float = 0.0) -> bool:
    """Axis-aligned overlap test (cm); margin in cm expands both boxes."""
    for axis in range(3):
        if a["bbox_max"][axis] + margin < b["bbox_min"][axis] \
                or b["bbox_max"][axis] + margin < a["bbox_min"][axis]:
            return False
    return True


def sweep_and_prune(bodies: list[dict[str, Any]], margin: float = 0.0) -> list[dict[str, Any]]:
    """Sweep-and-prune broad phase on the X axis (cm).

    Returns POTENTIAL_INTERACTION candidate pairs — bounding-box overlap does
    NOT prove geometric interference; narrow-phase measurement must confirm.
    """
    ordered = sorted(bodies, key=lambda b: b["bbox_min"][0])
    active: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for body in ordered:
        still_active = []
        for other in active:
            if other["bbox_max"][0] + margin >= body["bbox_min"][0] - margin:
                still_active.append(other)
                if aabb_overlap(other, body, margin):
                    key = tuple(sorted((other["id"], body["id"])))
                    if key not in seen:
                        seen.add(key)
                        pairs.append({"idA": key[0], "idB": key[1],
                                      "status": POTENTIAL_INTERACTION,
                                      "bbox_gap_mm": _gap_mm(other, body)})
        active = still_active
        active.append(body)
    return pairs


# ----------------------------------------------------- source→copy mapping

def map_source_to_copy(source_bodies: list[dict[str, Any]],
                       copy_bodies: list[dict[str, Any]]) -> dict[str, Any]:
    """Map source entities to isolated-copy entities (spec §11).

    Confidence ladder: EXACT_NATIVE (nativeId equality) > VERIFIED_STRUCTURAL
    (occurrencePath + bodyName) > GEOMETRIC_MATCH (occurrencePath + signature).
    Ambiguous candidates are excluded, never force-matched.
    """
    matches: list[dict[str, Any]] = []
    unmatched_source: list[str] = []
    ambiguous: list[str] = []
    used_copies: set[str] = set()
    for src in source_bodies:
        sid = src["id"]
        exact = [c for c in copy_bodies
                 if c["id"] not in used_copies
                 and c.get("nativeId") and c.get("nativeId") == src.get("nativeId")
                 and src.get("nativeId")]
        structural = [c for c in copy_bodies
                      if c["id"] not in used_copies
                      and c.get("occurrencePath") == src.get("occurrencePath")
                      and c.get("bodyName") == src.get("bodyName")]
        geometric = [c for c in copy_bodies
                     if c["id"] not in used_copies
                     and c.get("occurrencePath") == src.get("occurrencePath")
                     and c.get("geometrySignature") == src.get("geometrySignature")]
        if len(exact) == 1:
            matches.append({"sourceId": sid, "copyId": exact[0]["id"],
                            "confidence": "EXACT_NATIVE"})
            used_copies.add(exact[0]["id"])
            continue
        if len(structural) == 1:
            matches.append({"sourceId": sid, "copyId": structural[0]["id"],
                            "confidence": "VERIFIED_STRUCTURAL"})
            used_copies.add(structural[0]["id"])
            continue
        if len(geometric) == 1:
            matches.append({"sourceId": sid, "copyId": geometric[0]["id"],
                            "confidence": "GEOMETRIC_MATCH"})
            used_copies.add(geometric[0]["id"])
            continue
        if len(structural) > 1 or len(exact) > 1 or len(geometric) > 1:
            ambiguous.append(sid)
            continue
        unmatched_source.append(sid)
    matched_copy_ids = {m["copyId"] for m in matches}
    unmatched_copy = [c["id"] for c in copy_bodies if c["id"] not in matched_copy_ids]
    return {"matches": matches, "unmatched_source": unmatched_source,
            "unmatched_copy": unmatched_copy, "ambiguous": ambiguous,
            "note": "Entity tokens are evidence, not identity anchors — tokens are "
                    "not assumed stable across recomputation or archive round-trips."}


# -------------------------------------------------- interference classification

def _pair_key(pair: tuple[str, str]) -> tuple[str, str]:
    return tuple(sorted(pair))  # type: ignore[return-value]


def classify_interference_pairs(baseline_pairs: list[dict[str, Any]],
                                simulated_pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Classify each pair across states (spec §19). Increased/reduced only when
    comparable volumes exist; every row labels its evidence source."""
    base = {_pair_key(p["pair"]): p for p in baseline_pairs}
    sim = {_pair_key(p["pair"]): p for p in simulated_pairs}
    rows: list[dict[str, Any]] = []
    for key in sorted(set(base) | set(sim)):
        b = base.get(key)
        s = sim.get(key)
        b_vol = b.get("volume_cm3") if b else None
        s_vol = s.get("volume_cm3") if s else None
        if b and s:
            if b_vol is not None and s_vol is not None:
                delta = round(s_vol - b_vol, 6)
                if delta > 1e-9:
                    classification = "INCREASED_INTERFERENCE"
                elif delta < -1e-9:
                    classification = "REDUCED_INTERFERENCE"
                else:
                    classification = "EXISTING_INTERFERENCE"
            else:
                classification = "EXISTING_INTERFERENCE"
        elif b:
            classification = "REMOVED_INTERFERENCE"
        else:
            classification = "NEW_INTERFERENCE"
        rows.append({"pair": list(key), "classification": classification,
                     "baseline_volume_cm3": b_vol, "simulated_volume_cm3": s_vol,
                     "volumeDelta_cm3": (round(s_vol - b_vol, 6)
                                         if b_vol is not None and s_vol is not None else None),
                     "evidence": "Fusion analyzeInterference on both states",
                     "contactType": "UNKNOWN_INTENT"})
    return rows


# -------------------------------------------------------- clearance classes

def classify_clearance(before: float | None, after: float | None,
                       required_min: float, tolerance: float) -> str:
    """Classification per spec §23. Zero distance alone does not distinguish
    contact from overlapping solids — pair with interference analysis."""
    if before is None or after is None:
        return "NOT_COMPUTED"
    if after < required_min:
        return "FAILED"
    delta = after - before
    if abs(delta) <= tolerance:
        return "UNCHANGED_WITHIN_TOLERANCE"
    return "REDUCED_CLEARANCE" if delta < 0 else "IMPROVED_CLEARANCE"


# ------------------------------------------------- write outcome (spec §14)

def classify_write_outcome(*, reread_verified: bool, geometry_changed: bool) -> str:
    """Fix the previous mislabel: an unverified write is NOT a no-change.
    Actual copy geometry must be re-inspected before any conclusion."""
    if reread_verified and geometry_changed:
        return "VERIFIED_CHANGE"
    if reread_verified and not geometry_changed:
        return "VERIFIED_NO_CHANGE"
    if geometry_changed:
        return "RECONCILIATION_REQUIRED"  # geometry moved but the write is unconfirmed
    return "APPLIED_UNVERIFIED"
