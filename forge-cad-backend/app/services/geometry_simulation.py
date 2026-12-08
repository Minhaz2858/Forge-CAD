"""Geometric Change Impact Simulation Engine (GCISE) — session management,
baseline capture, isolation gate, and evidence-labeled impact reports.

Safety (spec §1/§4): the original Fusion document is NEVER modified during
simulation. Without a verified document-copy capability the session enters
ISOLATION_UNAVAILABLE and only the measured baseline + ESTIMATED consequences
are reported. Every finding is labeled MEASURED / ESTIMATED / NOT_RUN.
"""

from __future__ import annotations

import json
from typing import Any

from .. import db
from ..db import execute, fetch_all, fetch_one
from ..config import utc_now
from ..ids import new_id
from . import engineering, fusion, graph, parameters

STATES = (
    "CREATED", "BASELINE_CAPTURED", "APPLYING_CHANGES", "RECOMPUTING", "ANALYZING",
    "COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED", "EXPIRED",
    "DISCARDED", "ISOLATION_UNAVAILABLE", "ISOLATION_VERIFIED", "ISOLATION_PARTIAL",
    "SOURCE_REVISION_STALE", "AVAILABLE_FOR_SIMULATION",
)


def _transition(sim_id: str, state: str, note: str = "") -> None:
    row = fetch_one("SELECT state_history_json FROM geometry_simulations WHERE id = ?", (sim_id,))
    if row is None:
        return
    history = json.loads(row["state_history_json"])
    history.append({"state": state, "note": note, "at": utc_now()})
    execute("UPDATE geometry_simulations SET state = ?, state_history_json = ?, updated_at = ? WHERE id = ?",
            (state, json.dumps(history), utc_now(), sim_id))


def create_simulation(project_id: str, changes: list[dict[str, Any]], *,
                      chat_session_id: str | None = None, actor: str = "engineer") -> dict[str, Any]:
    sim_id = new_id("sim")
    context_id = None
    try:
        context_id = engineering.ensure_context(project_id)["id"]
    except Exception:  # noqa: BLE001
        pass
    now = utc_now()
    execute(
        "INSERT INTO geometry_simulations (id, project_id, engineering_context_id, chat_session_id,"
        " source_revision, changes_json, isolation, state, state_history_json, actor, at, updated_at)"
        " VALUES (?, ?, ?, ?, NULL, ?, 'UNKNOWN', 'CREATED', ?, ?, ?, ?)",
        (sim_id, project_id, context_id, chat_session_id, json.dumps(changes),
         json.dumps([{"state": "CREATED", "at": now}]), actor, now, now),
    )
    return {"simulationId": sim_id, "state": "CREATED", "projectId": project_id}


def capture_baseline(sim_id: str, project_id: str) -> dict[str, Any]:
    """Revision-specific snapshot reusing existing services ONLY (spec §5).

    v2: also records the parameter snapshot (spec §5.1), live feature health
    (§5.4) and per-body geometry detail (§5.2) when a live Fusion session is
    available; sections degrade honestly to NOT_COMPUTED without one.
    """
    _transition(sim_id, "BASELINE_CAPTURED", "capturing from assembly graph, parameters and scoped mass")
    graph_sync = graph.build_and_sync(project_id)
    structure = graph.traverse  # noqa: F841 (graph stored in sync snapshot)
    param_listing = parameters.list_parameters(project_id, page_size=500)

    # Parameter snapshot (§5.1): resolved against the live listing from the DB.
    sim_row = fetch_one("SELECT changes_json FROM geometry_simulations WHERE id = ?", (sim_id,))
    requested = json.loads(sim_row["changes_json"]) if sim_row and sim_row["changes_json"] else []
    try:
        parameter_snapshot = resolve_change_target(project_id, requested)
    except Exception as exc:  # noqa: BLE001
        parameter_snapshot = {"resolved": [], "blocked": True, "reasons": [str(exc)]}

    live = False
    adapter = None
    try:
        adapter = fusion.get_adapter()
        live = bool(adapter.status().get("liveFusion"))
    except Exception:  # noqa: BLE001
        live = False

    if live:
        from . import fusion_document_isolation as fdi
        try:
            feature_health = fdi._execute_op(adapter, "document_inspect_features", {})
        except Exception as exc:  # noqa: BLE001
            feature_health = {"status": "NOT_COMPUTED", "reason": str(exc)}
        try:
            body_geometry = fdi._execute_op(adapter, "document_inspect_bodies", {}).get("bodies", [])
        except Exception as exc:  # noqa: BLE001
            body_geometry = {"status": "NOT_COMPUTED", "reason": str(exc)}
        try:
            assembly_geometry = fdi._execute_op(adapter, "document_inspect_assembly_bodies", {})
        except Exception as exc:  # noqa: BLE001
            assembly_geometry = {"status": "NOT_COMPUTED", "reason": str(exc), "bodies": []}
        try:
            interference_snapshot = fdi._execute_op(adapter, "document_analyze_interference", {})
        except Exception as exc:  # noqa: BLE001
            interference_snapshot = {"status": "NOT_COMPUTED", "reason": str(exc), "pairs": []}
        clearance_snapshot = _measure_protected_clearances(project_id, adapter, fdi, document=None)
    else:
        feature_health = {"status": "NOT_COMPUTED",
                          "reason": "No live Fusion session; feature health not captured."}
        body_geometry = {"status": "NOT_COMPUTED",
                         "reason": "No live Fusion session; body geometry detail not captured."}
        assembly_geometry = {"status": "NOT_COMPUTED", "bodies": [],
                             "reason": "No live Fusion session; assembly extraction not captured."}
        interference_snapshot = {"status": "NOT_COMPUTED", "pairs": [],
                                 "reason": "No live Fusion session; interference not analyzed."}
        clearance_snapshot = []

    # Scoped mass (measured, live)
    scoped = {"measured": False}
    if live:
        try:
            receipt = adapter.execute({
                "command_id": new_id("cmd"), "operation": "mass_properties_scoped",
                "expected_revision": "rev_000", "parameters": {},
            })
            if receipt.get("status") == "COMPLETED":
                scoped = {"measured": True, "revision": receipt.get("document_revision_after"),
                          "result": receipt.get("result")}
        except Exception as exc:  # noqa: BLE001
            scoped = {"measured": False, "reason": str(exc)}
    bodies = (scoped.get("result") or {}).get("bodies", [])
    total_mass = round(sum(b.get("mass_kg") or 0.0 for b in bodies), 9)
    # Integrity evidence: revision + body count + assembly mass (spec §4.2)
    checksum = f"rev:{scoped.get('revision')};bodies:{len(bodies)};mass:{total_mass}"
    baseline = {
        "revision": scoped.get("revision") or graph_sync.get("revision"),
        "graphSync": {"nodes": graph_sync.get("nodes"), "edges": graph_sync.get("edges"),
                      "revision": graph_sync.get("revision"), "syncedAt": graph_sync.get("syncedAt")},
        "parameters": [{"name": p["name"], "value": p["evaluatedValue"], "unit": p["unit"],
                        "expression": p["expression"], "capability": p["capability"],
                        "origin": p["origin"]} for p in param_listing["items"]],
        "parameterSnapshot": parameter_snapshot,
        "featureHealth": feature_health,
        "bodyGeometry": body_geometry,
        "assemblyGeometry": assembly_geometry,
        "interferenceSnapshot": interference_snapshot,
        "clearanceSnapshot": clearance_snapshot,
        "scopedMass": scoped,
        "integrity": {"checksum": checksum, "bodyCount": len(bodies), "assemblyMassKg": total_mass},
        "capturedAt": utc_now(),
    }
    execute("UPDATE geometry_simulations SET baseline_json = ?, source_revision = ?, updated_at = ? WHERE id = ?",
            (json.dumps(baseline, default=str), baseline["revision"], utc_now(), sim_id))
    return baseline


def run_simulation(project_id: str, changes: list[dict[str, Any]], *,
                   chat_session_id: str | None = None, actor: str = "engineer") -> dict[str, Any]:
    """Full workflow (spec §3.1): baseline -> isolation attempt -> honest report.

    With a verified isolated copy the changes are applied AGAINST THE COPY
    (explicit document identity, never the active document), the copy is
    re-measured, and geometry/mass comparisons are MEASURED. Without one the
    report falls back to the ISOLATION_UNAVAILABLE evidence labels.
    """
    from . import fusion_document_isolation as fdi
    created = create_simulation(project_id, changes, chat_session_id=chat_session_id, actor=actor)
    sim_id = created["simulationId"]
    report: dict[str, Any] = {"simulationId": sim_id, "requestedChange": changes}

    # Baseline is always captured (read-only, measured) — it feeds every report.
    baseline = capture_baseline(sim_id, project_id)
    report["baseline"] = {
        "revision": baseline["revision"], "integrity": baseline["integrity"],
        "parameters": baseline["parameters"], "scopedMassMeasured": scoped_summary(baseline),
    }

    # Requirement evaluation + graph impact run in every path.
    report["requirementEvaluation"] = parameters.check_constraints(project_id, changes)
    for finding in report["requirementEvaluation"]["findings"]:
        finding["evaluationStatus"] = ("FAIL" if finding["violations"]
                                       else "UNKNOWN" if finding["status"] == "NO_LINKED_REQUIREMENT"
                                       else "NEEDS_REVIEW")
    try:
        from . import impact
        graph_report = impact.analyze_impact(project_id, changes, chat_session_id=chat_session_id,
                                             actor=actor)
        report["dependencyImpact"] = {"summary": graph_report.get("summary"),
                                      "analysisId": graph_report.get("analysisId")}
    except Exception as exc:  # noqa: BLE001
        report["dependencyImpact"] = {"error": str(exc)}

    # ----- isolation attempt (spec §11: gate -> copy -> verify -> write on copy)
    isolation, measured_after, blocked, final_state = _attempt_isolation(
        sim_id, project_id, changes, baseline, fdi)
    report["isolation"] = isolation
    if isolation.get("spatialIntelligence"):
        report["spatialIntelligence"] = isolation["spatialIntelligence"]

    if isolation["status"] == "ISOLATION_VERIFIED":
        report["simulatedFeatureHealth"] = isolation.get("simulatedFeatureHealth")
        if isolation.get("appliedChanges"):
            report["geometryComparison"] = _measured_geometry_comparison(baseline, measured_after)
            report["massComparison"] = _measured_mass_comparison(baseline, measured_after)
        else:
            # No parameter change survived verification: the copy measures the
            # SAME state as the baseline — report unchanged, never a fake delta.
            report["geometryComparison"] = {
                "status": "UNCHANGED",
                "reason": "No parameter change was verified on the simulation copy "
                          "(see blockedChanges); the measured geometry equals the baseline.",
            }
            report["massComparison"] = {
                "status": "MEASURED_UNCHANGED",
                "measuredBefore": scoped_summary(baseline),
                "measuredAfter": _measured_mass_comparison(baseline, measured_after).get("measuredAfter"),
                "note": "Copy re-measured after an unverified write; no verified change was applied.",
            }
        report["interference"] = {"status": "NOT_COMPUTED",
                                  "reason": "Interference checking requires a geometry "
                                            "kernel pass on the copy; deferred (NOT_RUN)."}
        report["clearance"] = {"status": "NOT_COMPUTED",
                               "reason": "Clearance analysis deferred (NOT_RUN)."}
    elif isolation["status"] == "ISOLATION_PARTIAL":
        report["geometryComparison"] = {"status": "BLOCKED",
                                        "reason": "Structural verification failed; writes "
                                                  "against the copy are blocked."}
        report["massComparison"] = {"status": "ESTIMATED_UNAVAILABLE",
                                    "measuredBefore": scoped_summary(baseline),
                                    "measuredAfter": None}
        report["interference"] = {"status": "NOT_COMPUTED",
                                  "reason": "Blocked by partial isolation."}
        report["clearance"] = {"status": "NOT_COMPUTED",
                               "reason": "Blocked by partial isolation."}
    else:
        report["geometryComparison"] = {
            "status": "NOT_RUN",
            "reason": "Requires an isolated simulation document; without isolation no simulated "
                      "geometry exists to compare. Nothing was estimated as measured.",
        }
        report["interference"] = {"status": "NOT_COMPUTED",
                                  "reason": "Interference analysis requires the simulated model (NOT_RUN)."}
        report["clearance"] = {"status": "NOT_COMPUTED",
                               "reason": "Clearance analysis requires the simulated model (NOT_RUN)."}
        report["massComparison"] = {
            "status": "ESTIMATED_UNAVAILABLE",
            "measuredBefore": scoped_summary(baseline),
            "measuredAfter": None,
            "note": "Simulated mass requires the isolated copy. After an APPROVED execution on the "
                    "original document, recomputed metrics provide the real after-values.",
        }

    report["recommendedActions"] = _recommended_actions(isolation, blocked, report)
    report["impactSubgraph"] = _build_impact_subgraph(report, changes)
    report["engineeringImpactReport"] = _build_engineering_impact_report(report)

    # Phase 12 (spec §14): final source integrity gate. The report is persisted
    # BEFORE this check and the copy is kept open on failure so evidence survives.
    try:
        integrity_final = fdi.check_source_integrity(sim_id)
    except Exception as exc:  # noqa: BLE001
        integrity_final = {"status": "UNKNOWN", "reason": str(exc)}
    report["sourceIntegrityVerification"] = integrity_final
    if (final_state in ("COMPLETED", "COMPLETED_WITH_WARNINGS")
            and integrity_final.get("status") == "SOURCE_REVISION_STALE"):
        final_state = "FAILED"
        report["recommendedActions"] = [
            "SAFETY GATE: the source document changed during the simulation — the "
            "simulation is marked FAILED and approval is blocked. Evidence preserved."
        ] + report["recommendedActions"]

    _transition(sim_id, final_state, isolation.get("reason") or isolation["status"])
    execute("UPDATE geometry_simulations SET report_json = ?, isolation = ?, updated_at = ? WHERE id = ?",
            (json.dumps(report, default=str), isolation["status"], utc_now(), sim_id))

    # Copy is closed only after the evidence is persisted AND the gate passed.
    if isolation["status"] == "ISOLATION_VERIFIED" and final_state != "FAILED":
        try:
            fdi.close_copy(sim_id)
        except Exception as exc:  # noqa: BLE001
            report.setdefault("warnings", []).append(f"copy close deferred: {exc}")
    return report


def resolve_change_target(project_id: str, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve requested changes to real live parameters (spec §4).

    Preconditions verified per change: parameter exists (native identity),
    unit matches, current value matches the expected fromValue, capability is
    READ_WRITE, and the execution gate (revision currency) passes. Duplicate
    names block unless a component disambiguates. Nothing is simulated unless
    every precondition holds.
    """
    listing = parameters.list_parameters(project_id, page_size=500)
    items = listing.get("items", [])
    exec_info: dict[str, Any] = {}
    try:
        exec_info = parameters.resolve_executability(
            project_id, [c.get("name") for c in changes if c.get("name")])
    except Exception:  # noqa: BLE001 - gate info is advisory; capability still enforced
        exec_info = {}
    resolved: list[dict[str, Any]] = []
    reasons: list[str] = []
    for change in changes:
        name = change.get("name")
        if not name:
            reasons.append("A change without a parameter name cannot be resolved.")
            continue
        matches = [i for i in items if i.get("name") == name]
        if not matches:
            reasons.append(f"Parameter '{name}' not found in the live model parameters.")
            continue
        if len(matches) > 1:
            component = change.get("component") or ""
            narrowed = [m for m in matches
                        if component and component in (m.get("componentPath") or "")]
            if len(narrowed) != 1:
                reasons.append(
                    f"Duplicate parameter name '{name}' ({len(matches)} occurrences); "
                    "disambiguate by component — refusing to guess.")
                continue
            matches = narrowed
        row = matches[0]
        requested_unit = change.get("unit", "mm")
        if row.get("unit") and row["unit"] != requested_unit:
            reasons.append(f"Unit mismatch for '{name}': parameter unit is {row['unit']}, "
                           f"requested {requested_unit}.")
            continue
        from_value = change.get("fromValue")
        if from_value is not None:
            current = row.get("evaluatedValue")
            if current is None or abs(float(current) - float(from_value)) > 1e-9:
                reasons.append(f"Current value of '{name}' is {current} {row.get('unit')}, "
                               f"expected {from_value} — refusing to simulate a stale state.")
                continue
        capability = row.get("capability")
        simulation_only = False
        if capability and capability != "READ_WRITE":
            if capability == "READ_ONLY" and row.get("origin") == "LIVE_FUSION":
                # Live model parameter (e.g. sketch dimension): READ_ONLY applies to
                # production execution on the ORIGINAL document. Fusion reports it
                # parametric, so SIMULATION in the isolated copy is allowed (spec §4);
                # production execution stays gated by resolve_executability.
                simulation_only = True
            else:
                reasons.append(f"Parameter '{name}' is {capability} — not editable in the "
                               "simulation copy.")
                continue
        ex = exec_info.get(name)
        if ex and not ex.get("executable", True) and not simulation_only:
            reasons.append(f"Parameter '{name}' is not executable: {ex.get('reason')}.")
            continue
        resolved.append({
            "parameterId": row.get("id"), "name": name,
            "expression": row.get("expression"),
            "currentValue": row.get("evaluatedValue"), "currentUnit": row.get("unit"),
            "requestedValue": change.get("value"), "requestedUnit": requested_unit,
            "componentPath": row.get("componentPath"), "capability": capability,
            "nativeIdentity": row.get("nativeId") or row.get("id"),
            "simulationOnly": simulation_only,
            "productionCapability": capability,
        })
    return {"resolved": resolved, "blocked": bool(reasons), "reasons": reasons}


def _attempt_isolation(sim_id: str, project_id: str, changes: list[dict[str, Any]],
                       baseline: dict[str, Any], fdi) -> tuple[dict[str, Any], dict | None,
                                                               list[dict], str]:
    """Capabilities -> copy -> verification -> measured writes on the copy.

    Returns (isolation, measured_after, blocked_changes, final_state). The
    fallback is always the honest ISOLATION_UNAVAILABLE path (original
    untouched); a verified pipeline never writes to the source document.
    """
    fallback = {"status": "ISOLATION_UNAVAILABLE",
                "reason": "The live Fusion session does not currently support verified "
                          "document isolation. Per spec §4.2 the simulation stops rather "
                          "than risk the original document. The original document was NOT modified.",
                "sourceDocumentUnchanged": True}
    try:
        capabilities = fdi.inspect_copy_capabilities(project_id)
    except Exception as exc:  # noqa: BLE001
        fallback["reason"] = f"capability probe failed: {exc}"
        return fallback, None, [], "ISOLATION_UNAVAILABLE"
    if capabilities.get("verdict") != "COPY_CAPABLE" or not capabilities.get("sourceSafe"):
        fallback["reason"] = capabilities.get("reason") or fallback["reason"]
        return fallback, None, [], "ISOLATION_UNAVAILABLE"
    try:
        pipeline = fdi.create_isolated_copy(sim_id, project_id)
        if pipeline.get("status") != "COPY_CREATED":
            fallback["reason"] = pipeline.get("reason") or "copy creation failed"
            return fallback, None, [], "ISOLATION_UNAVAILABLE"
        fdi.register_copy(sim_id, project_id, pipeline)
        verification = fdi.verify_isolation(sim_id, project_id, pipeline)
        _v = verification.get("verification") or {}
        try:
            fdi.set_copy_isolation(sim_id, verification.get("status") or "UNKNOWN",
                                   verification.get("report"),
                                   structural_status=_v.get("structural"),
                                   mutation_status=_v.get("mutationTest"))
        except Exception:  # noqa: BLE001 - persistence best-effort
            pass
        if verification.get("status") == "SOURCE_REVISION_STALE":
            return ({"status": "SOURCE_REVISION_STALE",
                     "reason": verification.get("reason"),
                     "sourceDocumentUnchanged": True,
                     "sourceIntegrity": verification.get("sourceIntegrity")},
                    None, [], "SOURCE_REVISION_STALE")
        if verification.get("status") == "ISOLATION_PARTIAL":
            return ({"status": "ISOLATION_PARTIAL",
                     "reason": "Structural verification failed; the copy does not fully "
                               "preserve the source structure. Writes are blocked.",
                     "verification": verification.get("verification"),
                     "copyDocument": pipeline.get("copyDocument"),
                     "sourceDocumentUnchanged": True},
                    None, [], "ISOLATION_PARTIAL")
        if verification.get("status") != "ISOLATION_VERIFIED":
            fallback["reason"] = "Isolation verification failed; the copy cannot be trusted."
            fallback["verification"] = verification.get("verification")
            return fallback, None, [], "ISOLATION_UNAVAILABLE"

        # Verified: apply the proposed changes AGAINST THE COPY identity (spec §11).
        adapter = fusion.get_adapter()
        copy_doc = pipeline["copyDocument"]["name"]
        dependencies = pipeline.get("dependencies") or {}
        applied: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        changes_by_name = {c.get("name"): c for c in changes if c.get("name")}
        for change in changes:
            component = change.get("component") or "root"
            try:
                fdi.assert_write_allowed(component, dependencies)
            except fdi.IsolationPolicyError as exc:
                blocked.append({"name": change.get("name"), "reason": str(exc)})
                continue
            receipt = adapter.execute({
                "command_id": new_id("cmd"), "operation": "document_set_parameter",
                "expected_revision": "rev_000",
                "parameters": {"document": copy_doc, "name": change["name"],
                               "value": {"value": change["value"],
                                          "unit": change.get("unit", "mm"),
                                          "dimension": change.get("dimension", "length")}},
            })
            if receipt.get("status") == "COMPLETED":
                applied.append({"name": change["name"], "document": copy_doc,
                                "after": (receipt.get("result") or {}).get("after")})
            else:
                blocked.append({"name": change.get("name"),
                                "reason": "; ".join(receipt.get("errors") or ["write failed"])})
        # Post-write verification (spec §7): never trust the receipt — re-read
        # the ACTUAL parameter from the copy document.
        reread: dict[str, Any] = {}
        reread_error: str | None = None
        try:
            reread_payload = fdi._execute_op(adapter, "document_list_parameters",
                                             {"document": copy_doc})
            reread = {p.get("name"): p for p in reread_payload.get("parameters", [])}
        except Exception as exc:  # noqa: BLE001
            reread_error = str(exc)
        verified_applied: list[dict[str, Any]] = []
        for entry in applied:
            requested = f"{changes_by_name[entry['name']]['value']} " \
                        f"{changes_by_name[entry['name']].get('unit', 'mm')}"
            actual = (reread.get(entry["name"]) or {}).get("expression")
            verified = _expression_matches(actual, requested)
            entry["verification"] = {"requested": requested, "actual": actual,
                                     "verified": verified,
                                     "method": "document_list_parameters re-read on the simulation copy"}
            if verified:
                verified_applied.append(entry)
            else:
                reason = ("PARAMETER_WRITE_UNVERIFIED: the write receipt reported success "
                          f"but the re-read value is {actual!r}, expected {requested!r}.")
                if reread_error:
                    reason += f" Re-read error: {reread_error}."
                blocked.append({"name": entry["name"], "reason": reason})
        applied = verified_applied
        # Recompute verification (spec §8): feature health of the copy after writes.
        try:
            simulated_feature_health = fdi._execute_op(adapter, "document_inspect_features",
                                                       {"document": copy_doc})
        except Exception as exc:  # noqa: BLE001
            simulated_feature_health = {"status": "NOT_COMPUTED", "reason": str(exc)}
        measured_after = _measure_on_copy(adapter, copy_doc, fdi)
        spatial = _spatial_intelligence_phase(baseline, copy_doc, measured_after,
                                              applied, project_id, adapter, fdi)
        isolation = {
            "status": "ISOLATION_VERIFIED",
            "copyDocument": pipeline.get("copyDocument"),
            "strategy": pipeline.get("strategy"),
            "verification": verification.get("verification"),
            "appliedChanges": applied,
            "blockedChanges": blocked,
            "simulatedFeatureHealth": simulated_feature_health,
            "spatialIntelligence": spatial,
            "report": verification.get("report"),
            "sourceDocumentUnchanged": True,
        }
        return isolation, measured_after, blocked, \
            "COMPLETED_WITH_WARNINGS" if blocked else "COMPLETED"
    except Exception as exc:  # noqa: BLE001 - honest fallback, never a partial claim
        fallback["reason"] = f"isolation pipeline error: {exc}"
        return fallback, None, [], "ISOLATION_UNAVAILABLE"


def _expression_matches(actual: Any, requested: Any) -> bool:
    """Compare "3 mm" style expressions by numeric value + unit token."""
    if actual is None or requested is None:
        return False
    a_parts = str(actual).strip().split()
    r_parts = str(requested).strip().split()
    if len(a_parts) < 2 or len(r_parts) < 2:
        return False
    try:
        return (abs(float(a_parts[0]) - float(r_parts[0])) < 1e-9
                and a_parts[1] == r_parts[1])
    except ValueError:
        return str(actual).strip() == str(requested).strip()


def _measure_on_copy(adapter, copy_doc: str, fdi) -> dict[str, Any]:
    """Recompute scoped mass on the copy, restoring the source foreground."""
    try:
        source_name = fdi._execute_op(adapter, "document_inspect", {}).get("document")
        fdi._execute_op(adapter, "document_activate", {"document": copy_doc})
        receipt = adapter.execute({
            "command_id": new_id("cmd"), "operation": "mass_properties_scoped",
            "expected_revision": "rev_000", "parameters": {},
        })
        if source_name:
            fdi._execute_op(adapter, "document_activate", {"document": source_name})
        if receipt.get("status") == "COMPLETED":
            result = {"measured": True, "revision": receipt.get("document_revision_after"),
                      "result": receipt.get("result")}
            try:
                result["bodiesDetail"] = fdi._execute_op(
                    adapter, "document_inspect_bodies", {"document": copy_doc}).get("bodies", [])
            except Exception as exc:  # noqa: BLE001 - body detail is additive evidence
                result["bodiesDetailError"] = str(exc)
            return result
        return {"measured": False, "reason": receipt.get("errors")}
    except Exception as exc:  # noqa: BLE001
        return {"measured": False, "reason": str(exc)}


def _body_detail_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [b for b in value if isinstance(b, dict)]
    if isinstance(value, dict) and isinstance(value.get("bodies"), list):
        return [b for b in value["bodies"] if isinstance(b, dict)]
    return []


def _measured_geometry_comparison(baseline: dict[str, Any],
                                  measured_after: dict[str, Any] | None) -> dict[str, Any]:
    before_bodies = (baseline.get("scopedMass") or {}).get("result", {}).get("bodies", [])
    after_bodies = ((measured_after or {}).get("result") or {}).get("bodies", [])
    deltas = []
    after_by_label = {b.get("label"): b for b in after_bodies}
    for body in before_bodies:
        counterpart = after_by_label.get(body.get("label"))
        if counterpart is None:
            deltas.append({"label": body.get("label"), "status": "MISSING_IN_COPY"})
            continue
        deltas.append({
            "label": body.get("label"),
            "massBefore_kg": body.get("mass_kg"),
            "massAfter_kg": counterpart.get("mass_kg"),
            "massDelta_kg": round((counterpart.get("mass_kg") or 0.0)
                                  - (body.get("mass_kg") or 0.0), 9),
            "bboxBefore_mm": body.get("bbox_mm"), "bboxAfter_mm": counterpart.get("bbox_mm"),
        })
    # Body-detail comparison (spec §10.2): native geometry re-measured on the copy.
    before_detail = {b.get("name"): b for b in _body_detail_list(baseline.get("bodyGeometry"))}
    after_detail = {b.get("name"): b for b in _body_detail_list((measured_after or {}).get("bodiesDetail"))}
    rows: list[dict[str, Any]] = []
    any_change = False
    for name, before in before_detail.items():
        after = after_detail.get(name)
        if after is None:
            rows.append({"body": name, "status": "MISSING_IN_COPY"})
            any_change = True
            continue
        volume_delta = round((after.get("volume_cm3") or 0.0) - (before.get("volume_cm3") or 0.0), 6)
        area_delta = round((after.get("area_cm2") or 0.0) - (before.get("area_cm2") or 0.0), 6)
        bbox_delta = [round((a - b), 3) for a, b in
                      zip(after.get("bbox_mm") or [0, 0, 0], before.get("bbox_mm") or [0, 0, 0])]
        face_delta = (after.get("faceCount") or 0) - (before.get("faceCount") or 0)
        edge_delta = (after.get("edgeCount") or 0) - (before.get("edgeCount") or 0)
        changed = (abs(volume_delta) > 1e-9 or abs(area_delta) > 1e-9
                   or any(abs(d) > 1e-9 for d in bbox_delta)
                   or face_delta != 0 or edge_delta != 0)
        any_change = any_change or changed
        rows.append({"body": name, "status": "CHANGED" if changed else "UNCHANGED",
                     "volumeBefore_cm3": before.get("volume_cm3"),
                     "volumeAfter_cm3": after.get("volume_cm3"),
                     "volumeDelta_cm3": volume_delta,
                     "areaBefore_cm2": before.get("area_cm2"),
                     "areaAfter_cm2": after.get("area_cm2"),
                     "areaDelta_cm2": area_delta,
                     "bboxBefore_mm": before.get("bbox_mm"),
                     "bboxAfter_mm": after.get("bbox_mm"),
                     "bboxDelta_mm": bbox_delta,
                     "faceCountDelta": face_delta, "edgeCountDelta": edge_delta,
                     "materialBefore": before.get("material"),
                     "materialAfter": after.get("material")})
    for name in after_detail:
        if name not in before_detail:
            rows.append({"body": name, "status": "UNEXPECTED_BODY_IN_COPY"})
            any_change = True
    if not before_detail and not after_detail:
        body_comparison = {
            "status": "NOT_COMPUTED",
            "bodies": rows,
            "reason": "No root-level bodies exist in this design (bodies live in "
                      "occurrence components); body-detail extraction is root-scoped "
                      "in this milestone. Mass/CoG comparison below is still MEASURED "
                      "via occurrence-scoped mass properties.",
        }
    else:
        body_comparison = {
            "status": "MEASURED" if any_change else "UNCHANGED",
            "bodies": rows,
            "method": ("Fusion API re-measurement on the simulation copy "
                       "(document_inspect_bodies), joined to the baseline by body name"),
        }
    return {
        "status": "MEASURED",
        "bodies": deltas,
        "bodyComparison": body_comparison,
        "note": "Measured on the verified isolated copy; the original document was not modified.",
    }


def _assembly_cog(bodies: list[dict[str, Any]]) -> list[float] | None:
    """Mass-weighted assembly CoG; occurrence multiplicity is respected because
    scoped mass reports per occurrence instance."""
    total = sum(b.get("mass_kg") or 0.0 for b in bodies)
    if total <= 0:
        return None
    cog = [0.0, 0.0, 0.0]
    for b in bodies:
        c = b.get("cog_cm") or [0.0, 0.0, 0.0]
        m = b.get("mass_kg") or 0.0
        cog = [cog[i] + c[i] * m for i in range(3)]
    return [round(c / total, 6) for c in cog]


def _measured_mass_comparison(baseline: dict[str, Any],
                              measured_after: dict[str, Any] | None) -> dict[str, Any]:
    before = scoped_summary(baseline)
    after_bodies = ((measured_after or {}).get("result") or {}).get("bodies", [])
    after_mass = round(sum(b.get("mass_kg") or 0.0 for b in after_bodies), 9)
    before_mass = before.get("assemblyMassKg") or 0.0
    before_bodies_all = (baseline.get("scopedMass") or {}).get("result", {}).get("bodies", [])
    cog_before = _assembly_cog(before_bodies_all)
    cog_after = _assembly_cog(after_bodies)
    displacement = None
    if cog_before and cog_after:
        displacement = round(sum((a - b) ** 2 for a, b in zip(cog_after, cog_before)) ** 0.5, 6)
    return {"status": "MEASURED", "measuredBefore": before,
            "measuredAfter": {"measured": bool((measured_after or {}).get("measured")),
                              "assemblyMassKg": after_mass,
                              "cog_cm": cog_after,
                              "bodies": [{"label": b.get("label"), "mass_kg": b.get("mass_kg")}
                                         for b in after_bodies[:20]]},
            "assemblyComparison": {
                "assemblyMassBeforeKg": before_mass,
                "assemblyMassAfterKg": after_mass,
                "massDeltaKg": round(after_mass - before_mass, 9),
                "massDeltaPercent": round(((after_mass - before_mass) / before_mass * 100.0), 4)
                if before_mass else None,
                "bodyCountBefore": len(before_bodies_all),
                "bodyCountAfter": len(after_bodies),
                "cogBefore_cm": cog_before,
                "cogAfter_cm": cog_after,
                "cogDisplacementCm": displacement,
                "occurrenceMultiplicity": "respected — scoped mass reports per occurrence "
                                          "instance; shared definitions are not double-counted",
            },
            "massDeltaKg": round(after_mass - before_mass, 9)}


def _recommended_actions(isolation: dict[str, Any], blocked: list[dict[str, Any]],
                         report: dict[str, Any]) -> list[str]:
    if isolation["status"] == "ISOLATION_VERIFIED":
        actions = [
            "Impact metrics above are MEASURED on the verified isolated copy; "
            "the original document was not modified.",
            "To apply these changes to the production model, approve the change through "
            "the execution pipeline.",
        ]
        actions += [f"Change '{b.get('name')}' was NOT applied: {b.get('reason')}"
                    for b in blocked]
        if report.get("requirementEvaluation", {}).get("blocked"):
            actions.append("Constraint violations must be resolved first — production "
                           "execution is blocked.")
        return actions
    if isolation["status"] == "ISOLATION_PARTIAL":
        return ["The isolated copy failed structural verification. No writes were applied. "
                "Inspect the copy quality report and retry the isolation."]
    if isolation["status"] == "SOURCE_REVISION_STALE":
        return ["The source document changed after the copy was captured. Re-run the "
                "simulation to capture a fresh baseline and copy."]
    return [
        "Isolated preview unavailable: to see real geometry consequences, approve the change "
        "through the execution pipeline — the reconciliation and verified-rollback safety "
        "net will detect and recover any unexpected outcome.",
        "After execution, recomputed scoped metrics provide the measured after-state.",
    ] + (["Constraint violations must be resolved first — execution is blocked."]
         if report.get("requirementEvaluation", {}).get("blocked") else [])


def scoped_summary(baseline: dict[str, Any]) -> dict[str, Any]:
    scoped = baseline.get("scopedMass") or {}
    bodies = (scoped.get("result") or {}).get("bodies", [])
    return {
        "measured": scoped.get("measured", False),
        "revision": scoped.get("revision"),
        "assemblyMassKg": baseline.get("integrity", {}).get("assemblyMassKg"),
        "bodies": [{"label": b.get("label"), "mass_kg": b.get("mass_kg"),
                    "volume_cm3": b.get("volume_cm3"), "bbox_mm": b.get("bbox_mm"),
                    "material": b.get("material")} for b in bodies[:20]],
    }


def list_simulations(project_id: str, limit: int = 20) -> list[dict[str, Any]]:
    return [{
        "id": r["id"], "state": r["state"], "isolation": r["isolation"],
        "sourceRevision": r["source_revision"], "changes": json.loads(r["changes_json"]),
        "actor": r["actor"], "at": r["at"],
    } for r in fetch_all(
        "SELECT id, state, isolation, source_revision, changes_json, actor, at"
        " FROM geometry_simulations WHERE project_id = ? ORDER BY at DESC LIMIT ?",
        (project_id, limit))]


def get_simulation(sim_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM geometry_simulations WHERE id = ?", (sim_id,))
    if row is None:
        return None
    return {
        "id": row["id"], "projectId": row["project_id"],
        "engineeringContextId": row["engineering_context_id"],
        "chatSessionId": row["chat_session_id"], "sourceRevision": row["source_revision"],
        "changes": json.loads(row["changes_json"]),
        "baseline": json.loads(row["baseline_json"]) if row["baseline_json"] else None,
        "report": json.loads(row["report_json"]) if row["report_json"] else None,
        "isolation": row["isolation"], "state": row["state"],
        "stateHistory": json.loads(row["state_history_json"]),
        "actor": row["actor"], "at": row["at"],
    }


def discard_simulation(sim_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT state FROM geometry_simulations WHERE id = ?", (sim_id,))
    if row is None:
        return {"discarded": False, "reason": "not found"}
    _transition(sim_id, "DISCARDED", "discarded by engineer; no document was modified")
    return {"discarded": True, "state": "DISCARDED",
            "note": "No source engineering documents were touched."}


def _build_impact_subgraph(report: dict[str, Any], changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Impact subgraph (spec §12): graph evidence only — the LLM explains
    results, it never invents engineering relationships."""
    edges: list[dict[str, Any]] = []
    dep = report.get("dependencyImpact") or {}
    for path in (dep.get("summary") or {}).get("paths", [])[:20]:
        edges.append({"from": path.get("from"), "to": path.get("to"),
                      "relation": path.get("relation"),
                      "verification": ("VERIFIED_NATIVE" if path.get("verification") == "VERIFIED"
                                       else "HEURISTIC"),
                      "source": path.get("source") or "graph"})
    feature_health = report.get("simulatedFeatureHealth") or {}
    affected_features = [{"feature": f.get("name"), "healthAfter": f.get("health"),
                          "causalLink": "NOT_RUN",
                          "note": "feature-level causal linkage to the parameter is not "
                                  "established by the current graph; parameter-level "
                                  "dependency evidence is in edges"}
                         for f in (feature_health.get("features") or [])[:10]]
    return {
        "seedParameters": [c.get("name") for c in changes if c.get("name")],
        "edges": edges,
        "affectedFeatures": affected_features,
        "requirements": [{"parameter": f.get("parameter"),
                          "status": f.get("evaluationStatus") or f.get("status"),
                          "violations": f.get("violations", [])}
                         for f in (report.get("requirementEvaluation") or {}).get("findings", [])],
        "labels": {"VERIFIED_NATIVE": "graph edge verified against native Fusion references",
                   "HEURISTIC": "heuristic graph edge (name/type matching)",
                   "VERIFIED_COMPUTED": "measured during this simulation",
                   "UNKNOWN": "relationship unknown",
                   "NOT_RUN": "linkage not computed in this milestone"},
        "summary": dep.get("summary") or {},
    }


def _build_engineering_impact_report(report: dict[str, Any]) -> dict[str, Any]:
    """Sections A-G (spec §13); every value carries provenance from the report."""
    iso = report.get("isolation") or {}
    applied = iso.get("appliedChanges") or []
    first_change = (report.get("requestedChange") or [{}])[0]
    snapshot_resolved = ((report.get("baseline") or {}).get("parameterSnapshot") or {}).get("resolved") or [{}]
    integrity = report.get("sourceIntegrityVerification") or {}
    mc = report.get("massComparison") or {}
    return {
        "changeRequest": {
            "requestedChange": report.get("requestedChange"),
            "targetParameter": first_change.get("name"),
            "originalValue": snapshot_resolved[0].get("currentValue") if snapshot_resolved else None,
            "proposedValue": f"{first_change.get('value')} {first_change.get('unit', 'mm')}",
            "actualSimulatedValue": (applied[0].get("verification") or {}).get("actual") if applied else None,
            "verification": (applied[0].get("verification") or {}) if applied else None,
        },
        "isolation": {
            "sourceDocument": snapshot_resolved[0].get("nativeIdentity") if snapshot_resolved else None,
            "simulationDocument": (iso.get("copyDocument") or {}).get("name"),
            "isolationStatus": iso.get("status"),
            "sourceDocumentUnchanged": bool(iso.get("sourceDocumentUnchanged")),
            "structuralPreservation": (iso.get("verification") or {}).get("structural"),
            "mutationTest": (iso.get("verification") or {}).get("mutationTest"),
            "sourceIntegrityBefore": (iso.get("verification") or {}).get("sourceIntegrity", {}).get("before"),
            "sourceIntegrityAfter": integrity,
        },
        "geometry": {
            "bodyComparison": (report.get("geometryComparison") or {}).get("bodyComparison"),
            "status": (report.get("geometryComparison") or {}).get("status"),
            "featureHealthAfter": report.get("simulatedFeatureHealth"),
            "provenance": "Fusion API re-measurement on the simulation copy",
        },
        "massProperties": {
            "measuredBefore": mc.get("measuredBefore"),
            "measuredAfter": mc.get("measuredAfter"),
            "assemblyComparison": mc.get("assemblyComparison"),
            "massDeltaKg": mc.get("massDeltaKg"),
            "provenance": "mass_properties_scoped re-measured on the copy after recompute",
        },
        "engineeringImpact": {
            "dependencyImpact": report.get("dependencyImpact"),
            "impactSubgraph": report.get("impactSubgraph"),
            "requirements": (report.get("requirementEvaluation") or {}).get("findings"),
        },
        "verification": {
            "parameterVerified": bool(applied) and all(
                (a.get("verification") or {}).get("verified") for a in applied),
            "blockedChanges": iso.get("blockedChanges") or [],
            "recomputeFeatureHealth": (report.get("simulatedFeatureHealth") or {}).get("healthCounts"),
            "geometryVerification": (report.get("geometryComparison") or {}).get("status"),
            "massVerification": mc.get("status"),
            "sourceIntegrityVerification": integrity,
            "notComputed": [k for k, v in
                            (("interference", (report.get("interference") or {}).get("status")),
                             ("clearance", (report.get("clearance") or {}).get("status")))
                            if v not in ("MEASURED",)],
        },
        "recommendations": report.get("recommendedActions") or [],
    }


# ------------------------------ AGSIE spatial intelligence phase (spec §15-28)

def _spatial_body(b: dict[str, Any]) -> dict[str, Any]:
    """Normalize a bridge body record to the pure-core spatial schema."""
    bbox = b.get("bbox_cm") or [0, 0, 0, 0, 0, 0]
    path = b.get("occurrencePath") or "root"
    name = b.get("bodyName") or "body"
    return {"id": f"{path}/{name}", "bbox_min": bbox[0:3], "bbox_max": bbox[3:6],
            "occurrencePath": path, "bodyName": name,
            "geometrySignature": b.get("geometrySignature"),
            "nativeId": b.get("nativeId"), "volume_cm3": b.get("volume_cm3"),
            "area_cm2": b.get("area_cm2"), "mass_kg": b.get("mass_kg"),
            "faceCount": b.get("faceCount"), "edgeCount": b.get("edgeCount"),
            "bbox_mm": b.get("bbox_mm"), "material": b.get("material")}


def protected_interfaces_for_project(project_id: str) -> list[dict[str, Any]]:
    try:
        rows = fetch_all("SELECT * FROM protected_interfaces"
                         " WHERE project_id = ? AND status = 'CONFIRMED'", (project_id,))
    except Exception:  # noqa: BLE001 - table may not exist yet in old DBs
        return []
    interfaces = []
    for row in rows:
        interfaces.append({"id": row["id"],
                           "entityPair": db.loads(row["entity_pair_json"]),
                           "minClearanceMm": row["min_clearance_mm"],
                           "toleranceMm": row["tolerance_mm"],
                           "interfaceType": row["interface_type"],
                           "sourceRequirement": row["source_requirement"],
                           "confirmedBy": row["confirmed_by"]})
    return interfaces


def _measure_protected_clearances(project_id: str, adapter, fdi, *,
                                  document: str | None) -> list[dict[str, Any]]:
    """Real measureManager distances for every protected pair (spec §21-23)."""
    results: list[dict[str, Any]] = []
    for iface in protected_interfaces_for_project(project_id):
        pair = iface["entityPair"] or {}
        try:
            params = {"document": document or "", "entity_one": pair.get("one") or {},
                      "entity_two": pair.get("two") or {}}
            payload = fdi._execute_op(adapter, "document_measure_clearance", params)
            results.append({"interfaceId": iface["id"], "status": "MEASURED",
                            "distance_mm": payload.get("distance_mm"),
                            "requiredMin_mm": iface["minClearanceMm"],
                            "tolerance_mm": iface["toleranceMm"],
                            "interfaceType": iface["interfaceType"],
                            "evidence": "measureManager.measureMinimumDistance"})
        except Exception as exc:  # noqa: BLE001 - honest per-pair failure
            results.append({"interfaceId": iface["id"], "status": "NOT_COMPUTED",
                            "reason": str(exc),
                            "requiredMin_mm": iface["minClearanceMm"]})
    return results


def _spatial_intelligence_phase(baseline: dict[str, Any], copy_doc: str,
                                measured_after: dict[str, Any] | None,
                                applied: list[dict[str, Any]], project_id: str,
                                adapter, fdi) -> dict[str, Any]:
    """Occurrence-aware extraction, mapping, comparison, broad phase,
    interference, clearance (spec §7-17, §26-28)."""
    from . import spatial_intelligence as spatial
    result: dict[str, Any] = {"status": "PARTIAL"}

    try:
        sim_assembly = fdi._execute_op(adapter, "document_inspect_assembly_bodies",
                                       {"document": copy_doc})
    except Exception as exc:  # noqa: BLE001
        sim_assembly = {"bodies": [], "coverage": {"complete": False}, "warnings": [str(exc)]}
    base_assembly = baseline.get("assemblyGeometry") or {"bodies": []}
    source_bodies = [_spatial_body(b) for b in _body_detail_list(base_assembly.get("bodies"))]
    copy_bodies = [_spatial_body(b) for b in _body_detail_list(sim_assembly.get("bodies"))]
    result["coverage"] = sim_assembly.get("coverage") or {"complete": False}

    mapping = spatial.map_source_to_copy(source_bodies, copy_bodies)
    result["sourceToCopyMapping"] = mapping

    # Body comparison on matched pairs (spec §12): identical aggregates do NOT
    # prove identical geometry — NO_DETECTED_METRIC_CHANGE semantics.
    copy_by_id = {b["id"]: b for b in copy_bodies}
    src_by_id = {b["id"]: b for b in source_bodies}
    rows: list[dict[str, Any]] = []
    matched_pairs = []
    for m in mapping["matches"]:
        sb = src_by_id[m["sourceId"]]
        cb = copy_by_id[m["copyId"]]
        matched_pairs.append((sb, cb))
        deltas = {
            "volumeDelta_cm3": round((cb.get("volume_cm3") or 0.0) - (sb.get("volume_cm3") or 0.0), 6),
            "areaDelta_cm2": round((cb.get("area_cm2") or 0.0) - (sb.get("area_cm2") or 0.0), 6),
            "massDelta_kg": round((cb.get("mass_kg") or 0.0) - (sb.get("mass_kg") or 0.0), 9),
            "faceCountDelta": (cb.get("faceCount") or 0) - (sb.get("faceCount") or 0),
            "edgeCountDelta": (cb.get("edgeCount") or 0) - (sb.get("edgeCount") or 0),
        }
        changed = any(abs(v) > 1e-9 for v in deltas.values())
        rows.append({"body": sb["id"], "confidence": m["confidence"],
                     "status": "CHANGED" if changed else "NO_DETECTED_METRIC_CHANGE",
                     **deltas})
    for sid in mapping["unmatched_source"]:
        rows.append({"body": sid, "status": "REMOVED"})
    for cid in mapping["unmatched_copy"]:
        rows.append({"body": cid, "status": "ADDED"})
    result["bodyComparison"] = {"status": "MEASURED" if rows else "NOT_COMPUTED",
                                "bodies": rows}

    # Broad-phase candidates on BOTH states (spec §16-17) — never interference proof.
    result["candidates"] = {
        "baseline": spatial.sweep_and_prune(source_bodies),
        "simulated": spatial.sweep_and_prune(copy_bodies),
        "note": "POTENTIAL_INTERACTION pairs from conservative AABB sweep-and-prune; "
                "narrow-phase analysis below is the actual measurement.",
    }

    # Native interference both states (spec §18-19).
    try:
        sim_interference = fdi._execute_op(adapter, "document_analyze_interference",
                                           {"document": copy_doc})
    except Exception as exc:  # noqa: BLE001
        sim_interference = {"status": "NOT_COMPUTED", "reason": str(exc), "pairs": []}
    base_interference = baseline.get("interferenceSnapshot") or {"pairs": []}

    def _pair_rows(snapshot) -> list[dict[str, Any]]:
        out = []
        for p in (snapshot.get("pairs") or []):
            key = tuple(sorted([p.get("occurrenceOne") or p.get("bodyOne"),
                                p.get("occurrenceTwo") or p.get("bodyTwo")]))
            out.append({"pair": list(key), "volume_cm3": p.get("volume_cm3"),
                        "bodies": [p.get("bodyOne"), p.get("bodyTwo")]})
        return out

    result["interferencePairs"] = spatial.classify_interference_pairs(
        _pair_rows(base_interference), _pair_rows(sim_interference))
    # Intended contact: engineer-confirmed interfaces ONLY — never name heuristics.
    confirmed_bodies: set[tuple[str, str]] = set()
    for iface in protected_interfaces_for_project(project_id):
        pair = iface.get("entityPair") or {}
        one = (pair.get("one") or {}).get("body")
        two = (pair.get("two") or {}).get("body")
        if one and two:
            confirmed_bodies.add(tuple(sorted([one, two])))
    for row in result["interferencePairs"]:
        bodies = row.get("bodies") or row["pair"]
        if tuple(sorted(bodies)) in confirmed_bodies:
            row["contactType"] = "ENGINEER_CONFIRMED_INTENT"

    # Clearance for protected pairs both states (spec §21-23).
    baseline_clearance = _measure_protected_clearances(project_id, adapter, fdi, document=None)
    simulated_clearance = _measure_protected_clearances(project_id, adapter, fdi,
                                                        document=copy_doc)
    base_by_iface = {c["interfaceId"]: c for c in baseline_clearance}
    clearance_rows = []
    for sc in simulated_clearance:
        bc = base_by_iface.get(sc["interfaceId"], {})
        classification = spatial.classify_clearance(
            bc.get("distance_mm"), sc.get("distance_mm"),
            sc.get("requiredMin_mm") or 0.0, sc.get("tolerance_mm") or 0.0)
        clearance_rows.append({"interfaceId": sc["interfaceId"],
                               "baseline_mm": bc.get("distance_mm"),
                               "simulated_mm": sc.get("distance_mm"),
                               "requiredMin_mm": sc.get("requiredMin_mm"),
                               "classification": classification,
                               "status": sc["status"]})
    result["clearanceResults"] = clearance_rows

    # Write outcome classification (spec §14 fix).
    before_mass = (baseline.get("integrity") or {}).get("assemblyMassKg") or 0.0
    after_bodies = ((measured_after or {}).get("result") or {}).get("bodies", [])
    after_mass = sum(b.get("mass_kg") or 0.0 for b in after_bodies)
    geometry_changed = abs(after_mass - before_mass) > 1e-9  # measured evidence only
    reread_verified = bool(applied) and all(
        (a.get("verification") or {}).get("verified") for a in applied)
    result["writeOutcome"] = spatial.classify_write_outcome(
        reread_verified=reread_verified, geometry_changed=geometry_changed)
    result["status"] = "COMPLETE" if (sim_assembly.get("coverage") or {}).get("complete") else "PARTIAL"
    return result
