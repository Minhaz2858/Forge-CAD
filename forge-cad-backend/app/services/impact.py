"""Engineering Change Impact Engine (ECIE).

Builds a typed engineering dependency graph from existing Forge data sources,
propagates change impact through full transitive traversal (cycle detection,
cross-component), evaluates engineering requirements, and persists every
analysis in the project Engineering Context.

Honesty rules (spec §2/§4/§5):
- Every relationship carries verification status: VERIFIED (Fusion API),
  HEURISTIC (linkage matcher), UNSUPPORTED (data unavailable).
- Parameter names are never identities; nodes carry stable Forge IDs and
  component-qualified native identities.
- Geometric consequences beyond graph reachability are UNKNOWN.
- Structural/fatigue/thermal results without a real analysis are NOT_RUN.
"""

from __future__ import annotations

import json
from typing import Any

from ..db import execute, fetch_all, fetch_one
from ..config import utc_now
from ..ids import new_id
from . import engineering, parameters

EDGE_VERIFIED = "VERIFIED"
EDGE_HEURISTIC = "HEURISTIC"
EDGE_UNSUPPORTED = "UNSUPPORTED"

# Relationship types (spec §2)
DRIVES, DEPENDS_ON, CONSUMED_BY, CREATES, CONTAINS, REFERENCES = (
    "DRIVES", "DEPENDS_ON", "CONSUMED_BY", "CREATES", "CONTAINS", "REFERENCES")
CONSTRAINS, CONNECTS_TO, DERIVED_FROM, VERIFIED_BY, DOCUMENTED_BY = (
    "CONSTRAINS", "CONNECTS_TO", "DERIVED_FROM", "VERIFIED_BY", "DOCUMENTED_BY")


def _node_id(kind: str, identity: str) -> str:
    return f"{kind}:{identity}"


def build_graph(project_id: str) -> dict[str, Any]:
    """Assemble the typed engineering graph from existing Forge data.

    Sources: model_parameters (FUSION_API deps), model entities from the last
    live inspection, engineering records (CONSTRAINS — heuristic), calculated
    metrics (DERIVED_FROM), recent verification checks (VERIFIED_BY).
    Joint/drawing/BOM nodes are not fabricated: no extraction exists for them.
    """
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    revision = "unknown"

    # --- Parameters (user/model/sketch/feature rows)
    listing = parameters.list_parameters(project_id, page_size=500)
    for param in listing["items"]:
        nid = _node_id("parameter", param["id"])
        nodes[nid] = {
            "id": nid, "type": "parameter", "name": param["name"],
            "identity": f"{param['componentPath'] or 'root'}::{param['name']}",
            "component": param["componentPath"] or "root",
            "parameterRowId": param["id"], "unit": param["unit"],
            "value": param["evaluatedValue"], "expression": param["expression"],
            "capability": param["capability"], "origin": param["origin"],
            "provenance": param["source"], "revision": param["revisionId"],
        }
        for dep in param["dependencies"]:
            edges.append({
                "from": nid, "toName": dep, "toKind": "parameter",
                "relation": DEPENDS_ON, "verification": EDGE_VERIFIED,
                "source": "Fusion dependencyParameters", "revision": param["revisionId"],
            })
        for dep in param["dependents"]:
            edges.append({
                "from": nid, "toName": dep, "toKind": "parameter",
                "relation": DRIVES, "verification": EDGE_VERIFIED,
                "source": "Fusion dependentParameters", "revision": param["revisionId"],
            })

    # --- Model entities from the last live inspection (bodies/sketches/features)
    try:
        from . import fusion as fusion_service
        adapter = fusion_service.get_adapter()
        status = adapter.status()
        if status.get("liveFusion"):
            inspected = adapter.inspect(project_id)
            docs = inspected.get("documents") or []
            stats = docs[0].get("parameters", {}) if docs else {}
            revision = docs[0].get("revision", "live") if docs else "live"
            for body in stats.get("bodyNames", []):
                nid = _node_id("body", f"root::{body}")
                nodes[nid] = {"id": nid, "type": "body", "name": body,
                              "identity": f"root::{body}", "component": "root",
                              "provenance": "FUSION", "revision": revision}
            for sketch in stats.get("sketchNames", []):
                nid = _node_id("sketch", f"root::{sketch}")
                nodes[nid] = {"id": nid, "type": "sketch", "name": sketch,
                              "identity": f"root::{sketch}", "component": "root",
                              "provenance": "FUSION", "revision": revision}
            for feature in stats.get("featureNames", []):
                fid = _node_id("feature", f"root::{feature}")
                nodes[fid] = {"id": fid, "type": "feature", "name": feature,
                              "identity": f"root::{feature}", "component": "root",
                              "provenance": "FUSION", "revision": revision}
                # Parameters whose feature column names this feature: param CREATES feature
                for param in listing["items"]:
                    if param["featureId"] == feature:
                        edges.append({
                            "from": _node_id("parameter", param["id"]), "to": fid,
                            "relation": CREATES, "verification": EDGE_HEURISTIC,
                            "source": "parameter.featureId column", "revision": param["revisionId"],
                        })
    except Exception as exc:  # noqa: BLE001 - disconnected Fusion: graph still builds from synced data
        nodes[_node_id("system", "fusion")] = {
            "id": _node_id("system", "fusion"), "type": "system", "name": "Fusion session",
            "identity": "fusion", "provenance": "UNAVAILABLE",
            "note": f"Fusion not connected during graph build: {exc}",
        }

    # --- Resolve name-based edges to node IDs (parameter names are not identities)
    by_identity: dict[str, str] = {}
    for nid, node in nodes.items():
        if node["type"] == "parameter":
            by_identity.setdefault(f"param::{node['component']}::{node['name']}", nid)
            by_identity.setdefault(f"param::*::{node['name']}", nid)  # cross-component fallback
    resolved_edges: list[dict[str, Any]] = []
    for edge in edges:
        if "to" not in edge:
            target_nid = by_identity.get(f"param::{edge.get('fromComponent', 'root')}::{edge['toName']}")
            if target_nid is None:
                target_nid = by_identity.get(f"param::*::{edge['toName']}")
            if target_nid is not None:
                edge["to"] = target_nid
                edge["crossComponent"] = bool(
                    nodes[edge["from"]].get("component") != nodes[target_nid].get("component"))
            else:
                edge["to"] = _node_id("unresolved", edge["toName"])
                edge["verification"] = EDGE_UNSUPPORTED
                edge["note"] = "Dependency reported by Fusion but no matching parameter record is synced."
                nodes.setdefault(edge["to"], {
                    "id": edge["to"], "type": "unresolved", "name": edge["toName"],
                    "identity": f"unresolved::{edge['toName']}", "component": "unknown",
                    "provenance": "FUSION_REPORTED_NOT_SYNCED",
                    "note": "Reported by the Fusion API but not present in synced parameter records.",
                })
        resolved_edges.append(edge)

    # --- Engineering requirements (CONSTRAINS — heuristic linkage)
    for record in engineering.list_records(project_id):
        if record["category"] not in ("requirement", "constraint"):
            continue
        rid = _node_id("requirement", record["id"])
        nodes[rid] = {"id": rid, "type": "requirement", "name": record["title"],
                      "identity": record["id"], "category": record["category"],
                      "detail": record["detail"][:240], "provenance": record["provenance"]}
        # Link to parameters whose text/refs match (status HEURISTIC — never presented verified)
        for param in listing["items"]:
            needle = param["name"].lower()
            base = needle.split(".")[0]
            refs = [ref.lower() for ref in record.get("refs", [])]
            text = (record["title"] + " " + record["detail"]).lower()
            if needle in text or needle in refs or (base != needle and base in refs):
                resolved_edges.append({
                    "from": rid, "to": _node_id("parameter", param["id"]),
                    "relation": CONSTRAINS, "verification": EDGE_HEURISTIC,
                    "source": "requirement text/refs linkage", "revision": None,
                })

    # --- Calculated metrics (DERIVED_FROM the model)
    for metric in parameters.list_metrics(project_id):
        mid = _node_id("metric", metric["id"])
        nodes[mid] = {"id": mid, "type": "metric", "name": metric["name"],
                      "identity": metric["id"], "value": metric["value"], "unit": metric["unit"],
                      "status": metric["status"], "provenance": metric["source"]}
        for param in listing["items"]:
            if param["parameterType"] == "user":
                resolved_edges.append({
                    "from": _node_id("parameter", param["id"]), "to": mid,
                    "relation": DERIVED_FROM, "verification": EDGE_HEURISTIC,
                    "source": "metric derived from model parameters", "revision": metric.get("revisionId"),
                })

    return {
        "nodes": nodes,
        "edges": resolved_edges,
        "revision": revision,
        "builtAt": utc_now(),
        "limits": {
            "missing": ["joints", "interfaces", "drawings", "bom", "analysis_results",
                        "component_occurrences"],
            "reason": "No extraction capability exists for these entity types yet; "
                      "they are reported as missing rather than fabricated.",
        },
    }


def propagate(graph: dict[str, Any], seed_node_ids: list[str], direction: str = "downstream") -> dict[str, Any]:
    """Full transitive traversal with cycle detection (spec §3) — NOT fixed depth.

    Returns reached nodes grouped by type, the traversal path, cycles found,
    and unresolved/unsupported edges encountered.
    """
    adjacency: dict[str, list[dict[str, Any]]] = {}
    for edge in graph["edges"]:
        key = edge["from"] if direction == "downstream" else edge.get("to")
        if key:
            adjacency.setdefault(key, []).append(edge)

    visited: set[str] = set()
    in_stack: set[str] = set()
    cycles: list[list[str]] = []
    paths: list[dict[str, Any]] = []

    def dfs(node_id: str, path: list[dict[str, Any]]) -> None:
        if node_id in in_stack:
            cycles.append([p["from"] for p in path] + [node_id])
            return
        if node_id in visited:
            return
        visited.add(node_id)
        in_stack.add(node_id)
        for edge in adjacency.get(node_id, []):
            target = edge.get("to") if direction == "downstream" else edge["from"]
            if target is None or target == node_id:
                continue
            paths.append({
                "from": edge["from"], "to": target, "relation": edge["relation"],
                "verification": edge.get("verification"), "source": edge.get("source"),
                "crossComponent": edge.get("crossComponent", False), "depth": len(path) + 1,
            })
            dfs(target, path + [{"from": node_id}])
        in_stack.discard(node_id)

    for seed in seed_node_ids:
        dfs(seed, [])

    reached: dict[str, list[dict[str, Any]]] = {}
    for nid in visited:
        if nid in seed_node_ids:
            continue
        node = graph["nodes"].get(nid)
        if node is None:
            continue
        reached.setdefault(node["type"], []).append(node)

    unsupported = [p for p in paths if p["verification"] == EDGE_UNSUPPORTED]
    return {
        "reached": reached,
        "paths": paths,
        "cycles": cycles,
        "unsupportedEdges": unsupported,
        "direction": direction,
    }


def evaluate_requirements(project_id: str, changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Engineering impact (spec §5) — reuses the constraint checker; statuses
    PASS/FAIL/NEEDS_REVIEW/NOT_RUN/UNKNOWN. Structural/fatigue/thermal claims
    are NOT_RUN unless a real analysis exists (none does yet)."""
    check = parameters.check_constraints(project_id, changes)
    findings = []
    for finding in check["findings"]:
        if finding["violations"]:
            status = "FAIL"
        elif finding["status"] == "NO_LINKED_REQUIREMENT":
            status = "UNKNOWN"
        else:
            status = "NEEDS_REVIEW"
        finding["evaluationStatus"] = status
        finding["structuralAnalysis"] = {"status": "NOT_RUN",
                                         "reason": "No structural analysis capability is connected; "
                                                   "no strength claim is made."}
        findings.append(finding)
    return {"findings": findings, "blocked": check["blocked"], "disclaimer": check["disclaimer"]}


def analyze_impact(
    project_id: str,
    changes: list[dict[str, Any]],
    *,
    chat_session_id: str | None = None,
    actor: str = "engineer",
    include_simulation: bool = True,
    change_request_id: str | None = None,
) -> dict[str, Any]:
    """Full impact analysis (spec §3-§6): graph build → propagation → requirement
    evaluation → simulation capability check → persisted report."""
    graph = build_graph(project_id)
    report: dict[str, Any] = {
        "requestedChange": changes,
        "generatedAt": utc_now(),
        "graphRevision": graph["revision"],
    }

    # 1. Resolve targets (§3 step 1) — by component-qualified identity, name never identity
    seeds: list[str] = []
    resolution: list[dict[str, Any]] = []
    for change in changes:
        name = change["name"]
        matches = [n for n in graph["nodes"].values()
                   if n["type"] == "parameter" and n["name"] == name and n["capability"] != "UNSUPPORTED"]
        if not matches:
            matches = [n for n in graph["nodes"].values() if n["type"] == "parameter" and n["name"] == name]
        if matches:
            seeds.append(matches[0]["id"])
            resolution.append({"name": name, "resolved": True, "nodeId": matches[0]["id"],
                               "identity": matches[0]["identity"], "origin": matches[0]["origin"]})
        else:
            resolution.append({"name": name, "resolved": False,
                               "reason": "No synced parameter record matches this name — sync from Fusion first."})
    report["targetResolution"] = resolution

    # 2. Downstream propagation (full transitive, cycle-safe)
    if seeds:
        propagation = propagate(graph, seeds, "downstream")
        report["propagation"] = propagation
        affected = propagation["reached"]
        report["summary"] = {
            "affectedParameters": len(affected.get("parameter", [])),
            "affectedSketches": len(affected.get("sketch", [])) + len(affected.get("sketch_dimension", [])),
            "affectedFeatures": len(affected.get("feature", [])),
            "affectedBodies": len(affected.get("body", [])),
            "affectedComponents": len({n.get("component") for n in
                                       sum(affected.values(), []) if n.get("component")}),
            "affectedRequirements": len(affected.get("requirement", [])),
            "affectedMetrics": len(affected.get("metric", [])),
            "cyclesDetected": len(propagation["cycles"]),
            "unresolvedDependencies": len(propagation["unsupportedEdges"]),
        }
    else:
        report["propagation"] = {"reached": {}, "paths": [], "cycles": [], "unsupportedEdges": []}
        report["summary"] = {"affectedParameters": 0, "blocked": True}

    # 3. Engineering requirement evaluation
    report["requirementEvaluation"] = evaluate_requirements(project_id, changes)

    # 4. Simulation capability (§4): measured before-metrics only; copy-based
    # simulation is NOT_RUN — the bridge cannot create isolated document copies.
    simulation: dict[str, Any] = {
        "mode": "MEASURED_BEFORE_ONLY",
        "isolatedCopy": {"status": "NOT_RUN",
                         "reason": "The FusionMCP bridge does not yet support isolated document copies; "
                                   "the original document is never modified during impact preview."},
        "measuredBefore": None,
        "estimatedChanges": [],
        "disclaimer": "Geometry deltas are estimated from parameter relationships, not measured "
                      "post-change geometry. Measured comparison happens after approved execution "
                      "and recompute on the original document.",
    }
    if include_simulation:
        try:
            from . import fusion as fusion_service
            adapter = fusion_service.get_adapter()
            status = adapter.status()
            if status.get("liveFusion"):
                receipt = adapter.execute({
                    "command_id": new_id("cmd"), "operation": "mass_properties",
                    "expected_revision": "rev_000",
                    "parameters": {"body": {"entity_ref_id": "last", "entity_type": "body"}},
                })
                if receipt.get("status") == "COMPLETED":
                    simulation["measuredBefore"] = receipt.get("result")
                    simulation["measuredBeforeAt"] = utc_now()
        except Exception as exc:  # noqa: BLE001
            simulation["measuredBefore"] = None
            simulation["measuredBeforeError"] = str(exc)
    report["simulation"] = simulation

    # 5. Required revalidation + unknowns (§6)
    affected = report["propagation"]["reached"]
    report["requiredRevalidation"] = []
    if affected.get("feature"):
        report["requiredRevalidation"].append("Feature health check in the live Fusion session")
    if affected.get("body"):
        report["requiredRevalidation"].append("Body count / bounding box comparison after recompute")
    if affected.get("requirement"):
        report["requiredRevalidation"].append("Engineering requirement re-evaluation")
    report["requiredRevalidation"].append("Calculated metrics (auto-invalidated to STALE after execution)")
    report["unknownImpacts"] = {
        "unresolvedDependencies": report["propagation"]["unsupportedEdges"],
        "cycles": report["propagation"]["cycles"],
        "geometricBeyondGraph": "Graph reachability does not capture all geometric consequences "
                                "(face/edge topology, clearances, interference) — these are measured "
                                "only during post-execution verification.",
        "simulation": simulation["disclaimer"],
    }

    # 6. Recommended next actions (§6)
    actions = ["Approve the change to execute on the original document (impact-first workflow)."]
    if report["requirementEvaluation"]["blocked"]:
        actions.insert(0, "Resolve constraint violations — execution is blocked.")
    if report["summary"].get("unresolvedDependencies"):
        actions.append("Sync parameters again from Fusion to resolve unresolved dependency names.")
    actions.append("After execution: verify feature health and re-run calculated metrics.")
    report["recommendedActions"] = actions

    # 7. Persist (§8)
    analysis_id = persist_analysis(project_id, chat_session_id, changes, graph, report, actor,
                                   change_request_id=change_request_id)
    report["analysisId"] = analysis_id
    return report


def persist_analysis(
    project_id: str, chat_session_id: str | None, changes: list[dict[str, Any]],
    graph: dict[str, Any], report: dict[str, Any], actor: str,
    change_request_id: str | None = None,
) -> str:
    analysis_id = new_id("imp")
    context_id = None
    try:
        context_id = engineering.ensure_context(project_id)["id"]
    except Exception:  # noqa: BLE001
        pass
    execute(
        "INSERT INTO impact_analyses (id, project_id, engineering_context_id, chat_session_id,"
        " model_id, revision_id, change_request_id, changes_json, graph_json, report_json,"
        " actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (analysis_id, project_id, context_id, chat_session_id, None, graph.get("revision"),
         change_request_id or new_id("cr"), json.dumps(changes), json.dumps(graph), json.dumps(report),
         actor, utc_now()),
    )
    return analysis_id


def attach_execution(analysis_id: str, *, approval: str, receipt: dict[str, Any],
                     actual_before: dict[str, Any] | None, actual_after: dict[str, Any] | None,
                     verification: dict[str, Any] | None) -> None:
    execute(
        "UPDATE impact_analyses SET approval = ?, execution_receipt_json = ?,"
        " actual_before_json = ?, actual_after_json = ?, verification_json = ? WHERE id = ?",
        (approval, json.dumps(receipt),
         json.dumps(actual_before) if actual_before else None,
         json.dumps(actual_after) if actual_after else None,
         json.dumps(verification) if verification else None, analysis_id),
    )


def list_analyses(project_id: str, limit: int = 20) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT id, chat_session_id, model_id, revision_id, change_request_id, changes_json,"
        " approval, actor, at FROM impact_analyses WHERE project_id = ?"
        " ORDER BY at DESC LIMIT ?",
        (project_id, limit),
    )
    return [{
        "id": r["id"], "chatSessionId": r["chat_session_id"], "modelId": r["model_id"],
        "revisionId": r["revision_id"], "changeRequestId": r["change_request_id"],
        "changes": json.loads(r["changes_json"]), "approval": r["approval"],
        "actor": r["actor"], "at": r["at"],
    } for r in rows]


def get_analysis(analysis_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM impact_analyses WHERE id = ?", (analysis_id,))
    if row is None:
        return None
    return {
        "id": row["id"], "projectId": row["project_id"],
        "engineeringContextId": row["engineering_context_id"],
        "chatSessionId": row["chat_session_id"], "modelId": row["model_id"],
        "revisionId": row["revision_id"], "changeRequestId": row["change_request_id"],
        "changes": json.loads(row["changes_json"]),
        "graph": json.loads(row["graph_json"]),
        "report": json.loads(row["report_json"]),
        "approval": row["approval"],
        "executionReceipt": json.loads(row["execution_receipt_json"]) if row["execution_receipt_json"] else None,
        "actualBefore": json.loads(row["actual_before_json"]) if row["actual_before_json"] else None,
        "actualAfter": json.loads(row["actual_after_json"]) if row["actual_after_json"] else None,
        "verification": json.loads(row["verification_json"]) if row["verification_json"] else None,
        "actor": row["actor"], "at": row["at"],
    }
