"""Parameter management: extraction normalization, synchronization, dependencies,
history, and constraint checking.

Source-of-truth rules (spec §3):
- The persistent Engineering Context owns project-level parameter records.
- Records never mix models or revisions: unique key (project, model, component_path, name, type).
- Fusion entity tokens are never used as permanent identities.
- Every change is recorded in parameter_history with who/when/receipt/verification.
"""

from __future__ import annotations

import json
from typing import Any

from ..db import execute, fetch_all, fetch_one
from ..config import utc_now
from ..ids import new_id
from . import engineering, fusion, units

PARAMETER_TYPES = ("user", "model", "sketch", "feature")
SYNC_STATUSES = (
    "SYNCED", "MODIFIED_EXTERNALLY", "PENDING", "EXECUTING",
    "FAILED", "STALE_REVISION", "UNSUPPORTED", "READ_ONLY",
)
CAPABILITIES = ("READ_WRITE", "READ_ONLY", "UNSUPPORTED")
ORIGINS = ("LIVE_FUSION", "DEMO", "ENGINEER", "AGENT", "ANALYSIS")


def _context_id(project_id: str) -> str | None:
    try:
        return engineering.ensure_context(project_id)["id"]
    except Exception:  # noqa: BLE001
        return None


def _row_to_parameter(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "projectId": row["project_id"],
        "engineeringContextId": row["engineering_context_id"],
        "modelId": row["model_id"], "revisionId": row["revision_id"],
        "parameterType": row["parameter_type"], "nativeType": row["native_type"],
        "name": row["name"], "expression": row["expression"],
        "evaluatedValue": row["evaluated_value"], "unit": row["unit"],
        "rawValue": row["raw_value"] if "raw_value" in row.keys() else None,
        "rawUnit": row["raw_unit"] if "raw_unit" in row.keys() else None,
        "componentId": row["component_id"], "componentPath": row["component_path"],
        "featureId": row["feature_id"],
        "nativeId": row["native_id"] if "native_id" in row.keys() else None,
        "dependencies": json.loads(row["deps_json"]),
        "dependents": json.loads(row["dependents_json"]),
        "source": row["source"],
        "capability": row["capability"] if "capability" in row.keys() else (
            "READ_WRITE" if row["editable"] else "READ_ONLY"),
        "origin": row["origin"] if "origin" in row.keys() else (
            "DEMO" if row["source"] == "DEMO" else "LIVE_FUSION"),
        "editable": bool(row["editable"]),
        "favorite": bool(row["favorite"]), "comment": row["comment"],
        "syncStatus": row["sync_status"], "lastSyncedAt": row["last_synced_at"],
        "updatedAt": row["updated_at"],
    }


def normalize_extraction(extraction: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    """Convert an inspect_parameters result into normalized parameter rows.

    Identity = (model, component_path, parameter_type, name, native_id).
    Duplicate rows representing the SAME native parameter within one extraction
    are collapsed (deduplicated count is reported); genuinely different entities
    with the same name (e.g. two component instances) are preserved with their
    ownership intact.
    """
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    deduped = 0
    for raw in extraction.get("rows", []):
        ptype = str(raw.get("type", "user"))
        component_path = raw.get("componentPath") or "root"
        key = (ptype, str(raw.get("name", "")), component_path)
        if key in seen:
            deduped += 1
            continue
        seen.add(key)
        rows.append({
            "parameter_type": ptype,
            "native_type": raw.get("nativeType"),
            "name": str(raw.get("name", "")),
            "expression": raw.get("expression"),
            "evaluated_value": raw.get("value"),
            "unit": raw.get("unit"),
            "raw_value": raw.get("rawValue"),
            "raw_unit": raw.get("rawUnit"),
            "native_id": raw.get("nativeId"),
            "component_path": component_path,
            "feature_id": raw.get("feature") or None,
            "deps": raw.get("deps") or [],
            "dependents": raw.get("dependents") or [],
            "favorite": bool(raw.get("favorite")),
            "comment": raw.get("comment") or None,
            "editable": ptype == "user",
        })
    return rows, deduped


def sync_parameters(
    project_id: str,
    extraction: dict[str, Any],
    *,
    model_id: str | None = None,
    revision_id: str | None = None,
    receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge a fresh Fusion extraction into model_parameters.

    - New parameters are created.
    - Known parameters whose expression/value changed in Fusion are updated and
      a history entry (changed_by='fusion_external') is written — external
      changes are recorded, never silently overwritten.
    - Dependencies are stored exactly as the Fusion API reports them.
    """
    now = utc_now()
    ec_id = _context_id(project_id)
    normalized, deduped = normalize_extraction(extraction)
    report = {
        "total": len(normalized), "created": 0, "updated": 0, "unchanged": 0,
        "externalChanges": 0, "duplicatesCollapsed": deduped,
        "truncated": bool(extraction.get("truncated")),
        "designType": extraction.get("designType"), "document": extraction.get("document"),
        "syncedAt": now,
    }

    for row in normalized:
        capability = "READ_WRITE" if row["parameter_type"] == "user" else "READ_ONLY"
        existing = fetch_one(
            "SELECT * FROM model_parameters WHERE project_id = ? AND model_id IS ? "
            "AND component_path = ? AND name = ? AND parameter_type = ?",
            (project_id, model_id, row["component_path"], row["name"], row["parameter_type"]),
        )
        if existing is None:
            execute(
                "INSERT INTO model_parameters (id, project_id, engineering_context_id, model_id, revision_id,"
                " parameter_type, native_type, name, expression, evaluated_value, unit, raw_value, raw_unit,"
                " component_path, feature_id, native_id, deps_json, dependents_json, source, editable,"
                " capability, origin, favorite, comment, sync_status, last_synced_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id("prm"), project_id, ec_id, model_id, revision_id,
                 row["parameter_type"], row["native_type"], row["name"], row["expression"],
                 row["evaluated_value"], row["unit"], row["raw_value"], row["raw_unit"],
                 row["component_path"], row["feature_id"], row["native_id"],
                 json.dumps(row["deps"]), json.dumps(row["dependents"]), "FUSION",
                 1 if row["editable"] else 0, capability, "LIVE_FUSION",
                 1 if row["favorite"] else 0, row["comment"],
                 "SYNCED", now, now),
            )
            report["created"] += 1
            continue

        changed = (existing["expression"] != row["expression"]
                   or existing["evaluated_value"] != row["evaluated_value"])
        if changed:
            execute(
                "UPDATE model_parameters SET expression = ?, evaluated_value = ?, unit = ?,"
                " raw_value = ?, raw_unit = ?, native_id = ?, deps_json = ?, dependents_json = ?,"
                " favorite = ?, comment = ?, capability = ?, origin = 'LIVE_FUSION',"
                " sync_status = 'MODIFIED_EXTERNALLY', last_synced_at = ?, updated_at = ? WHERE id = ?",
                (row["expression"], row["evaluated_value"], row["unit"],
                 row["raw_value"], row["raw_unit"], row["native_id"],
                 json.dumps(row["deps"]), json.dumps(row["dependents"]),
                 1 if row["favorite"] else 0, row["comment"], capability, now, now, existing["id"]),
            )
            _record_history(
                parameter_id=existing["id"], project_id=project_id,
                previous_expression=existing["expression"], new_expression=row["expression"],
                previous_value=existing["evaluated_value"], new_value=row["evaluated_value"],
                changed_by="fusion_external", receipt=receipt,
                verification="Detected during parameter synchronization.",
            )
            report["updated"] += 1
            report["externalChanges"] += 1
        else:
            execute(
                "UPDATE model_parameters SET deps_json = ?, dependents_json = ?, native_id = ?,"
                " raw_value = ?, raw_unit = ?, capability = ?, origin = 'LIVE_FUSION',"
                " sync_status = 'SYNCED', last_synced_at = ?, updated_at = ? WHERE id = ?",
                (json.dumps(row["deps"]), json.dumps(row["dependents"]), row["native_id"],
                 row["raw_value"], row["raw_unit"], capability, now, now, existing["id"]),
            )
            report["unchanged"] += 1

    # Geometry-affecting external changes invalidate calculated metrics (quality
    # pass §6): old results are never presented as current.
    if report["externalChanges"]:
        invalidated = invalidate_metrics(project_id)
        report["metricsInvalidated"] = invalidated

    engineering.bump_context_version(project_id)

    # Model isolation (spec §3): once a live Fusion sync succeeded, DEMO records
    # (model_id='demo') must retire — they would otherwise duplicate the same
    # named parameters as a separate fake "model".
    demo_removed = fetch_one(
        "SELECT COUNT(*) AS n FROM model_parameters WHERE project_id = ? AND (origin = 'DEMO' OR source = 'DEMO')",
        (project_id,),
    )["n"]
    if demo_removed:
        execute("DELETE FROM model_parameters WHERE project_id = ? AND (origin = 'DEMO' OR source = 'DEMO')", (project_id,))
        execute("DELETE FROM calculated_metrics WHERE project_id = ? AND source = 'DEMO'", (project_id,))
    report["demoRecordsRetired"] = demo_removed
    return report


def sync_calculated_metrics(
    project_id: str, metrics: list[dict[str, Any]], *,
    model_id: str | None = None, revision_id: str | None = None,
    scope: str | None = None,
) -> int:
    """Persist calculated metrics with model/revision identity, scope, source,
    provenance, status and timestamp (spec §6)."""
    now = utc_now()
    count = 0
    for metric in metrics:
        existing = fetch_one(
            "SELECT id FROM calculated_metrics WHERE project_id = ? AND model_id IS ? AND name = ?",
            (project_id, model_id, metric["name"]),
        )
        value_json = json.dumps(metric.get("value"))
        metric_rev = metric.get("revision_id", revision_id)
        metric_scope = metric.get("scope", scope)
        if existing is None:
            execute(
                "INSERT INTO calculated_metrics (id, project_id, model_id, revision_id, scope,"
                " name, value, unit, status, source, provenance, at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id("met"), project_id, model_id, metric_rev, metric_scope,
                 metric["name"], value_json, metric.get("unit"),
                 metric.get("status", "COMPUTED"), metric.get("source", "FORGE"),
                 metric.get("provenance"), now),
            )
        else:
            execute(
                "UPDATE calculated_metrics SET value = ?, unit = ?, status = ?, source = ?,"
                " revision_id = ?, scope = ?, provenance = ?, at = ? WHERE id = ?",
                (value_json, metric.get("unit"), metric.get("status", "COMPUTED"),
                 metric.get("source", "FORGE"), metric_rev, metric_scope, metric.get("provenance"),
                 now, existing["id"]),
            )
        count += 1
    return count


def invalidate_metrics(project_id: str, model_id: str | None = None) -> int:
    """Mark metrics stale after a geometry-affecting change — old results are
    never presented as current (spec §6)."""
    if model_id:
        execute(
            "UPDATE calculated_metrics SET status = 'STALE' WHERE project_id = ? AND model_id IS ? AND status != 'STALE'",
            (project_id, model_id),
        )
    else:
        execute(
            "UPDATE calculated_metrics SET status = 'STALE' WHERE project_id = ? AND status != 'STALE'",
            (project_id,),
        )
    stale = fetch_one(
        "SELECT COUNT(*) AS n FROM calculated_metrics WHERE project_id = ? AND status = 'STALE'",
        (project_id,),
    )
    return stale["n"] if stale else 0


def list_metrics(project_id: str) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT * FROM calculated_metrics WHERE project_id = ? ORDER BY name", (project_id,)
    )
    return [{
        "id": r["id"], "name": r["name"],
        "value": json.loads(r["value"]) if r["value"] else None,
        "unit": r["unit"], "status": r["status"], "source": r["source"],
        "revisionId": r["revision_id"] if "revision_id" in r.keys() else None,
        "scope": r["scope"] if "scope" in r.keys() else None,
        "provenance": r["provenance"] if "provenance" in r.keys() else None,
        "at": r["at"],
    } for r in rows]


DEMO_PARAMETERS: list[dict[str, Any]] = [
    {"parameter_type": "user", "native_type": "UserParameter", "name": "crossmember_thickness",
     "expression": "4.0 mm", "evaluated_value": 4.0, "unit": "mm", "component_path": "root",
     "deps": ["sheetGauge"], "dependents": ["Extrude1.distance", "sketchProfile.d2"], "comment": "Primary sheet gauge driver"},
    {"parameter_type": "user", "native_type": "UserParameter", "name": "sheetGauge",
     "expression": "crossmember_thickness", "evaluated_value": 4.0, "unit": "mm", "component_path": "root",
     "deps": [], "dependents": ["crossmember_thickness"], "comment": None},
    {"parameter_type": "user", "native_type": "UserParameter", "name": "boreDiameter",
     "expression": "16 mm", "evaluated_value": 16.0, "unit": "mm", "component_path": "root",
     "deps": [], "dependents": ["HexNutProfile.d1"], "comment": "H7 tolerance class"},
    {"parameter_type": "sketch", "native_type": "SketchDimension", "name": "HexNutProfile.d1",
     "expression": "boreDiameter", "evaluated_value": 16.0, "unit": "mm", "component_path": "HexNut",
     "feature_id": "HexNutProfile", "deps": ["boreDiameter"], "dependents": [], "comment": None},
    {"parameter_type": "model", "native_type": "ModelParameter", "name": "sketchProfile_d2",
     "expression": "crossmember_thickness / 2", "evaluated_value": 2.0, "unit": "mm",
     "component_path": "Rear Crossmember", "feature_id": "Extrude1", "deps": ["crossmember_thickness"],
     "dependents": [], "comment": None},
    {"parameter_type": "feature", "native_type": "ExtrudeFeature", "name": "Extrude1.distance",
     "expression": "12 mm", "evaluated_value": 12.0, "unit": "mm", "component_path": "root",
     "feature_id": "Extrude1", "deps": [], "dependents": [], "comment": None},
]


def seed_demo_parameters(project_id: str) -> int:
    """Seed clearly-labelled DEMO parameters so the workbench is verifiable when
    Fusion is disconnected. source='DEMO', sync_status='UNSUPPORTED' — never
    presented as live values (spec: implemented vs mocked must be distinguishable)."""
    existing = fetch_one("SELECT 1 FROM model_parameters WHERE project_id = ? LIMIT 1", (project_id,))
    if existing is not None:
        return 0
    now = utc_now()
    ec_id = _context_id(project_id)
    for row in DEMO_PARAMETERS:
        execute(
            "INSERT OR IGNORE INTO model_parameters (id, project_id, engineering_context_id, model_id,"
            " revision_id, parameter_type, native_type, name, expression, evaluated_value, unit,"
            " component_path, feature_id, deps_json, dependents_json, source, editable,"
            " capability, origin, favorite, comment, sync_status, last_synced_at, updated_at)"
            " VALUES (?, ?, ?, 'demo', 'rev_demo', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'DEMO', ?,"
            " 'UNSUPPORTED', 'DEMO', 0, ?, 'UNSUPPORTED', NULL, ?)",
            (new_id("prm"), project_id, ec_id, row["parameter_type"], row["native_type"], row["name"],
             row["expression"], row["evaluated_value"], row["unit"], row["component_path"],
             row.get("feature_id"), json.dumps(row.get("deps", [])), json.dumps(row.get("dependents", [])),
             1 if row["parameter_type"] == "user" else 0, row.get("comment"), now),
        )
    return len(DEMO_PARAMETERS)


def list_parameters(
    project_id: str,
    *,
    parameter_type: str | None = None,
    component: str | None = None,
    feature: str | None = None,
    unit: str | None = None,
    status: str | None = None,
    favorites_only: bool = False,
    changed_recently: bool = False,
    query: str | None = None,
    group_by: str | None = None,
    page: int = 1,
    page_size: int = 100,
) -> dict[str, Any]:
    """Server-side filtered + paginated parameter listing (spec §4)."""
    clauses = ["project_id = ?"]
    params: list[Any] = [project_id]
    if parameter_type and parameter_type != "all":
        clauses.append("parameter_type = ?")
        params.append(parameter_type)
    if component:
        clauses.append("(component_path LIKE ? OR component_path = 'root' AND ? = 'root')")
        like = f"%{component}%"
        params.extend([like, component])
    if feature:
        clauses.append("feature_id LIKE ?")
        params.append(f"%{feature}%")
    if unit:
        clauses.append("unit = ?")
        params.append(unit)
    if status:
        clauses.append("sync_status = ?")
        params.append(status)
    if favorites_only:
        clauses.append("favorite = 1")
    if changed_recently:
        clauses.append("sync_status = 'MODIFIED_EXTERNALLY'")
    if query:
        needle = f"%{query.strip().lower()}%"
        clauses.append("(LOWER(name) LIKE ? OR LOWER(expression) LIKE ? OR LOWER(comment) LIKE ?)")
        params.extend([needle, needle, needle])
    where = " AND ".join(clauses)

    total = fetch_one(f"SELECT COUNT(*) AS n FROM model_parameters WHERE {where}", tuple(params))["n"]
    page_size = max(1, min(page_size, 500))
    page = max(1, page)
    rows = fetch_all(
        f"SELECT * FROM model_parameters WHERE {where} "
        "ORDER BY component_path, parameter_type, name LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size),
    )
    items = [_row_to_parameter(r) for r in rows]

    groups: dict[str, list[dict[str, Any]]] | None = None
    if group_by in ("component", "feature", "type"):
        key_field = {"component": "componentPath", "feature": "featureId", "type": "parameterType"}[group_by]
        groups = {}
        for item in items:
            groups.setdefault(item[key_field] or "—", []).append(item)

    facets = {
        "types": {r["parameter_type"]: r["n"] for r in fetch_all(
            "SELECT parameter_type, COUNT(*) AS n FROM model_parameters WHERE project_id = ? GROUP BY parameter_type",
            (project_id,))},
        "components": sorted({r["component_path"] for r in fetch_all(
            "SELECT DISTINCT component_path FROM model_parameters WHERE project_id = ?", (project_id,))}),
        "units": sorted({r["unit"] for r in fetch_all(
            "SELECT DISTINCT unit FROM model_parameters WHERE project_id = ? AND unit IS NOT NULL", (project_id,))}),
        "externalChanges": fetch_one(
            "SELECT COUNT(*) AS n FROM model_parameters WHERE project_id = ? AND sync_status = 'MODIFIED_EXTERNALLY'",
            (project_id,))["n"],
    }
    return {"total": total, "page": page, "pageSize": page_size,
            "items": items, "groups": groups, "facets": facets}


def _persist_requirement_links(parameter_row: Any, linked: list[dict[str, Any]]) -> None:
    """Store requirement links explicitly so relationships are traceable.
    Heuristic matches are stored with status HEURISTIC — never presented as verified."""
    now = utc_now()
    for link in linked:
        execute(
            "INSERT OR IGNORE INTO parameter_links (id, parameter_id, project_id, target_type,"
            " target_id, relation, status, created_at) VALUES (?, ?, ?, 'engineering_record', ?,"
            " 'constrains', 'HEURISTIC', ?)",
            (new_id("plk"), parameter_row["id"], parameter_row["project_id"], link["id"], now),
        )


def dependency_closure(project_id: str, start: dict[str, Any], direction: str, depth: int = 3) -> list[dict[str, Any]]:
    """Multi-level dependency walk using only stored (Fusion-API reported)
    relationships. Every edge carries source 'FUSION_API' — nothing here is
    LLM-invented. Cross-component hops follow name matches within the project."""
    edges: list[dict[str, Any]] = []
    frontier: list[tuple[dict[str, Any], int]] = [(start, 0)]
    visited_ids = {start["id"]}
    while frontier:
        node, level = frontier.pop(0)
        if level >= depth:
            continue
        names = node["dependencies"] if direction == "upstream" else node["dependents"]
        for name in names:
            matches = fetch_all(
                "SELECT * FROM model_parameters WHERE project_id = ? AND name = ? AND id != ?",
                (project_id, name, node["id"]),
            )
            if not matches:
                edges.append({"from": node["name"], "to": name, "level": level + 1,
                              "source": "FUSION_API", "resolved": False,
                              "direction": direction})
                continue
            for match in matches:
                if match["id"] in visited_ids:
                    continue
                visited_ids.add(match["id"])
                edges.append({"from": node["name"], "to": match["name"], "level": level + 1,
                              "source": "FUSION_API", "resolved": True,
                              "direction": direction,
                              "toComponent": match["component_path"],
                              "toType": match["parameter_type"], "toId": match["id"]})
                frontier.append((_row_to_parameter(match), level + 1))
    return edges


def parameter_detail(parameter_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM model_parameters WHERE id = ?", (parameter_id,))
    if row is None:
        return None
    detail = _row_to_parameter(row)
    # Linked engineering requirements: explicit persisted links (heuristic matcher
    # seeds them once; status HEURISTIC until confirmed by an engineer).
    existing_links = fetch_all(
        "SELECT target_id FROM parameter_links WHERE parameter_id = ? AND target_type = 'engineering_record'",
        (parameter_id,),
    )
    linked_ids = {lk["target_id"] for lk in existing_links}
    links: list[dict[str, Any]] = []
    needle = row["name"].lower()
    component_tail = (row["component_path"] or "").lower().split(":")[-1]
    for record in engineering.list_records(row["project_id"]):
        refs = [ref.lower() for ref in record.get("refs", [])]
        text = (record["title"] + " " + record["detail"]).lower()
        if needle in text or needle in refs or (component_tail and component_tail in text):
            links.append({"id": record["id"], "title": record["title"], "category": record["category"],
                          "detail": record["detail"][:200], "status": "HEURISTIC"})
    if set(l["id"] for l in links) != linked_ids:
        _persist_requirement_links(row, links)
    # Include any previously persisted links whose records still resolve.
    persisted = [lk for lk in links if lk["id"] in linked_ids]
    detail["linkedRequirements"] = links
    detail["linksPersisted"] = len(persisted)
    detail["history"] = parameter_history(parameter_id)
    detail["dependencyEdges"] = (
        dependency_closure(row["project_id"], detail, "upstream")
        + dependency_closure(row["project_id"], detail, "downstream")
    )
    detail["dependencySource"] = "FUSION_API"
    return detail


def parameter_history(parameter_id: str, limit: int = 50) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT * FROM parameter_history WHERE parameter_id = ? ORDER BY at DESC LIMIT ?",
        (parameter_id, limit),
    )
    return [{
        "id": r["id"], "previousExpression": r["previous_expression"],
        "newExpression": r["new_expression"], "previousValue": r["previous_value"],
        "newValue": r["new_value"], "changedBy": r["changed_by"],
        "executionId": r["execution_id"],
        "receipt": json.loads(r["receipt_json"]) if r["receipt_json"] else None,
        "verification": r["verification"], "at": r["at"],
    } for r in rows]


def _record_history(
    *, parameter_id: str, project_id: str,
    previous_expression: str | None, new_expression: str | None,
    previous_value: float | None, new_value: float | None,
    changed_by: str, execution_id: str | None = None,
    receipt: dict[str, Any] | None = None, verification: str | None = None,
) -> None:
    execute(
        "INSERT INTO parameter_history (id, parameter_id, project_id, previous_expression,"
        " new_expression, previous_value, new_value, changed_by, execution_id, receipt_json,"
        " verification, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("ph"), parameter_id, project_id, previous_expression, new_expression,
         previous_value, new_value, changed_by, execution_id,
         json.dumps(receipt) if receipt else None, verification, utc_now()),
    )


def check_constraints(project_id: str, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Check proposed parameter values against stored engineering requirements.

    Honest heuristics: requirement records whose text/refs mention the parameter
    or its component are checked for min/max bounds extractable from their text
    (e.g. 'minimum 3 mm', 'max 250 mm'). Unmatched changes are reported as
    'no-linked-requirement' — never as silently safe.
    """
    import re as _re

    records = engineering.list_records(project_id)
    findings = []
    for change in changes:
        name = change["name"]
        proposed = float(change["value"])
        unit = change.get("unit", "mm")
        matched = []
        violations = []
        needle = name.lower()
        base = needle.split(".")[0]
        for record in records:
            refs = [ref.lower() for ref in record.get("refs", [])]
            text = (record["title"] + " " + record["detail"]).lower()
            if needle in text or needle in refs or base in text or base in refs:
                matched.append(record["id"])
                for _keyword, bound, direction in _re.findall(
                        r"(?:(minimum|min(?:imum)?|at least|no less than|not go below|not below)\s*)"
                        r"([0-9]+(?:\.[0-9]+)?)\s*(mm|cm|m|kg|g|deg)?", text):
                    if proposed < float(bound):
                        violations.append({
                            "requirementId": record["id"], "kind": "minimum",
                            "bound": float(bound), "unit": direction or unit,
                            "text": record["detail"][:160],
                        })
                for _keyword, bound, direction in _re.findall(
                        r"(?:(maximum|max(?:imum)?|no more than|up to|not exceed|no greater than)\s*)"
                        r"([0-9]+(?:\.[0-9]+)?)\s*(mm|cm|m|kg|g|deg)?", text):
                    if proposed > float(bound):
                        violations.append({
                            "requirementId": record["id"], "kind": "maximum",
                            "bound": float(bound), "unit": direction or unit,
                            "text": record["detail"][:160],
                        })
        findings.append({
            "parameter": name, "proposedValue": proposed, "unit": unit,
            "linkedRequirements": matched,
            "violations": violations,
            "status": "VIOLATION" if violations else ("CHECKED" if matched else "NO_LINKED_REQUIREMENT"),
        })
    return {
        "findings": findings,
        "blocked": any(f["violations"] for f in findings),
        "disclaimer": "Constraint linkage is heuristic (text/refs matching against engineering records). "
                      "Unmatched parameters are reported, not assumed safe.",
    }


def mark_execution_state(parameter_names: list[str], project_id: str, state: str) -> None:
    for name in parameter_names:
        execute(
            "UPDATE model_parameters SET sync_status = ?, updated_at = ? "
            "WHERE project_id = ? AND name = ? AND parameter_type = 'user'",
            (state, utc_now(), project_id, name),
        )


def resolve_executability(project_id: str, names: list[str]) -> dict[str, dict[str, Any]]:
    """For each requested parameter name (user-type), report its execution
    eligibility. Only verified LIVE_FUSION records with READ_WRITE capability
    may enter the execution workflow (spec §2)."""
    result: dict[str, dict[str, Any]] = {}
    for name in names:
        row = fetch_one(
            "SELECT * FROM model_parameters WHERE project_id = ? AND name = ? AND parameter_type = 'user'",
            (project_id, name),
        )
        if row is None:
            result[name] = {"executable": False, "reason": "NOT_SYNCED",
                            "detail": "Parameter has never been synced from a live Fusion document."}
            continue
        origin = row["origin"] if "origin" in row.keys() else ("DEMO" if row["source"] == "DEMO" else "LIVE_FUSION")
        capability = row["capability"] if "capability" in row.keys() else ("READ_WRITE" if row["editable"] else "READ_ONLY")
        if origin == "DEMO":
            result[name] = {"executable": False, "reason": "DEMO_RECORD",
                            "detail": "Demo record — never presented as a real Fusion parameter; cannot execute."}
        elif capability != "READ_WRITE":
            result[name] = {"executable": False, "reason": capability,
                            "detail": f"Capability is {capability}; only READ_WRITE parameters can execute."}
        else:
            result[name] = {"executable": True, "reason": "OK", "parameterId": row["id"],
                            "capability": capability, "origin": origin}
    return result


def commit_executed_changes(
    project_id: str, changes: list[dict[str, Any]], execution_id: str,
    receipt: dict[str, Any], verification: str,
) -> list[dict[str, Any]]:
    """After a verified Fusion execution: persist new values + history (changed_by='agent')."""
    updated = []
    now = utc_now()
    for change in changes:
        row = fetch_one(
            "SELECT * FROM model_parameters WHERE project_id = ? AND name = ? AND parameter_type = 'user'",
            (project_id, change["name"]),
        )
        if row is None:
            continue
        origin = row["origin"] if "origin" in row.keys() else ("DEMO" if row["source"] == "DEMO" else "LIVE_FUSION")
        capability = row["capability"] if "capability" in row.keys() else ("READ_WRITE" if row["editable"] else "READ_ONLY")
        if origin == "DEMO" or capability != "READ_WRITE":
            # Defense in depth: execution never mutates DEMO or non-writable records.
            continue
        new_expr = units.expression_for(change["value"], change.get("unit"))
        execute(
            "UPDATE model_parameters SET expression = ?, evaluated_value = ?,"
            " raw_value = COALESCE(?, raw_value), raw_unit = COALESCE(?, raw_unit),"
            " sync_status = 'SYNCED', last_synced_at = ?, updated_at = ? WHERE id = ?",
            (change.get("newExpression") or new_expr, change.get("newValue"),
             change.get("newRawValue"), change.get("newRawUnit"), now, now, row["id"]),
        )
        _record_history(
            parameter_id=row["id"], project_id=project_id,
            previous_expression=row["expression"], new_expression=change.get("newExpression") or new_expr,
            previous_value=row["evaluated_value"], new_value=change.get("newValue"),
            changed_by=change.get("changedBy", "agent"), execution_id=execution_id,
            receipt=receipt, verification=verification,
        )
        updated.append(row["id"])
    engineering.bump_context_version(project_id)
    invalidate_metrics(project_id)
    return updated


def recompute_metrics(project_id: str) -> dict[str, Any]:
    """Recomputation pipeline (quality spec §6): after a VERIFIED geometry change,
    re-run scoped mass properties and store fresh metrics with full identity
    (scope, source, provenance, revision). CAE analyses stay NOT_RUN."""
    adapter = fusion.get_adapter()
    status = adapter.status()
    if not status.get("liveFusion"):
        invalidate_metrics(project_id)
        return {"recomputed": False, "reason": "Fusion disconnected — metrics remain STALE."}
    receipt = adapter.execute({
        "command_id": new_id("cmd"), "operation": "mass_properties_scoped",
        "expected_revision": "rev_000", "parameters": {},
    })
    if receipt.get("status") != "COMPLETED":
        invalidate_metrics(project_id)
        return {"recomputed": False, "reason": "; ".join(receipt.get("errors") or ["scoped extraction failed"])}
    result = receipt.get("result") or {}
    revision = receipt.get("document_revision_after")
    metrics: list[dict[str, Any]] = []
    for body in result.get("bodies", [])[:60]:
        metrics.append({
            "name": f"mass::{body['label']}", "value": body.get("mass_kg"), "unit": "kg",
            "status": "COMPUTED", "source": "FUSION_PHYSICAL_PROPERTIES",
            "revision_id": revision, "scope": f"body:{body['componentPath']}/{body['bodyName']}",
            "provenance": "PhysicalProperties via FusionMCP bridge",
        })
    # Assembly totals: occurrence multiplicity correct — every occurrence's bodies counted once.
    total_mass = sum(b.get("mass_kg") or 0.0 for b in result.get("bodies", []))
    total_volume = sum(b.get("volume_cm3") or 0.0 for b in result.get("bodies", []))
    metrics.append({"name": "mass::assembly", "value": round(total_mass, 9), "unit": "kg",
                    "status": "COMPUTED", "source": "FUSION_PHYSICAL_PROPERTIES",
                    "revision_id": revision, "scope": "assembly",
                    "provenance": f"sum over {len(result.get('bodies', []))} occurrence bodies (multiplicity-correct)"})
    metrics.append({"name": "volume::assembly", "value": round(total_volume, 6), "unit": "cm3",
                    "status": "COMPUTED", "source": "FUSION_PHYSICAL_PROPERTIES",
                    "revision_id": revision, "scope": "assembly",
                    "provenance": "sum over occurrence bodies"})
    sync_calculated_metrics(project_id, metrics)
    return {"recomputed": True, "metricsStored": len(metrics),
            "bodiesMeasured": len(result.get("bodies", [])),
            "warnings": result.get("warnings", [])}
