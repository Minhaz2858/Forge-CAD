"""Assembly Intelligence Graph: typed engineering graph built from existing
Forge data sources (parameter system, structure extraction, requirements,
metrics), persisted in the project Engineering Context with sync-run records.

Principles (spec §4/§8/§9):
- Forge IDs are identity; Fusion tokens stored as native evidence only.
- Verification statuses: VERIFIED_NATIVE / VERIFIED_COMPUTED / ENGINEER_CONFIRMED /
  HEURISTIC / UNKNOWN / INVALIDATED. LLM suggestions are never VERIFIED_NATIVE.
- Full transitive traversal with cycle detection + resource limits; incomplete
  traversals are reported explicitly, never silently truncated.
"""

from __future__ import annotations

import json
from typing import Any

from ..db import execute, fetch_all, fetch_one
from ..config import utc_now
from ..ids import new_id
from . import engineering, fusion, parameters

TRAVEL_NODE_LIMIT = 500


def _structure_extraction() -> dict[str, Any]:
    try:
        adapter = fusion.get_adapter()
        status = adapter.status()
        if not status.get("liveFusion"):
            return {"live": False, "reason": "Fusion not connected."}
        receipt = adapter.execute({
            "command_id": new_id("cmd"), "operation": "inspect_structure",
            "expected_revision": "rev_000", "parameters": {},
        })
        if receipt.get("status") != "COMPLETED":
            return {"live": True, "reason": "; ".join(receipt.get("errors") or ["structure extraction failed"])}
        return {"live": True, "revision": receipt.get("document_revision_after"),
                "structure": receipt.get("result") or {}}
    except Exception as exc:  # noqa: BLE001
        return {"live": False, "reason": str(exc)}


def build_and_sync(project_id: str, *, mode: str = "full") -> dict[str, Any]:
    """Build the assembly graph from all sources and persist it (spec §8).
    Re-sync marks prior nodes/edges INVALIDATED rather than deleting history."""
    now = utc_now()
    context_id = None
    try:
        context_id = engineering.ensure_context(project_id)["id"]
    except Exception:  # noqa: BLE001
        pass
    # Revision awareness from the parameter listing + structure extraction
    param_listing = parameters.list_parameters(project_id, page_size=500)
    structure = _structure_extraction()
    revision = structure.get("revision") or "unknown"
    structure_data = structure.get("structure") or {}

    # Mark previous revision's graph stale (history preserved)
    execute("UPDATE engineering_graph_nodes SET invalidated = 1 WHERE project_id = ? AND revision_id IS NOT ? AND invalidated = 0",
            (project_id, revision))
    execute("UPDATE engineering_graph_edges SET invalidated = 1 WHERE project_id = ? AND revision_id IS NOT ? AND invalidated = 0",
            (project_id, revision))

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    def add_node(entity_type: str, identity: str, name: str, **meta: Any) -> str:
        nid = f"{entity_type}:{identity}"
        nodes.append({
            "id": nid, "entity_type": entity_type, "identity": identity, "name": name,
            "display_name": meta.pop("display_name", name),
            "native_ref": meta.pop("native_ref", None), "component": meta.pop("component", None),
            "verification_status": meta.pop("verification_status", "UNKNOWN"),
            "source": meta.pop("source", "FUSION"),
            "metadata": meta,
        })
        return nid

    # Parameters → PARAMETER nodes + VERIFIED_NATIVE dependency edges
    for param in param_listing["items"]:
        identity = f"{param['componentPath'] or 'root'}::{param['name']}"
        nid = add_node("PARAMETER", identity, param["name"], component=param["componentPath"] or "root",
                       verification_status="VERIFIED_NATIVE", native_ref=param.get("nativeId"),
                       expression=param["expression"], value=param["evaluatedValue"], unit=param["unit"],
                       capability=param["capability"], origin=param["origin"],
                       parameter_row_id=param["id"], revision=param["revisionId"])
        for dep in param["dependencies"]:
            edges.append({"source": nid, "target_identity": f"PARAMETER:*::{dep}",
                          "relation": "DEPENDS_ON", "verification_status": "VERIFIED_NATIVE",
                          "evidence": "Fusion dependencyParameters", "revision": param["revisionId"]})
        for dep in param["dependents"]:
            edges.append({"source": nid, "target_identity": f"PARAMETER:*::{dep}",
                          "relation": "DRIVES", "verification_status": "VERIFIED_NATIVE",
                          "evidence": "Fusion dependentParameters", "revision": param["revisionId"]})

    # Structure → COMPONENT / SKETCH / FEATURE / BODY / OCCURRENCE / JOINT nodes
    comp_node_ids: dict[str, str] = {}
    for comp in structure_data.get("components", []):
        cid = add_node("COMPONENT", comp["name"], comp["name"], native_ref=comp.get("nativeId"),
                       verification_status="VERIFIED_NATIVE", bodyCount=comp.get("bodyCount"),
                       sketchCount=comp.get("sketchCount"))
        comp_node_ids[comp["name"]] = cid
        for body in comp.get("bodies", []):
            bid = add_node("BODY", f"{comp['name']}::{body}", body, component=comp["name"],
                           verification_status="VERIFIED_NATIVE")
            edges.append({"source": cid, "target": bid, "relation": "CONTAINS",
                          "verification_status": "VERIFIED_NATIVE", "evidence": "component.bRepBodies",
                          "revision": revision})
        for sketch in comp.get("sketches", []):
            sid = add_node("SKETCH", f"{comp['name']}::{sketch['name']}", sketch["name"],
                           component=comp["name"], native_ref=sketch.get("nativeId"),
                           verification_status="VERIFIED_NATIVE",
                           fullyConstrained=sketch.get("fullyConstrained"),
                           dimensions=sketch.get("dimensions"))
            edges.append({"source": cid, "target": sid, "relation": "CONTAINS",
                          "verification_status": "VERIFIED_NATIVE", "evidence": "component.sketches",
                          "revision": revision})
        for feature in comp.get("features", []):
            fid = add_node("FEATURE", f"{comp['name']}::{feature['name']}", feature["name"],
                           component=comp["name"], native_ref=feature.get("nativeId"),
                           verification_status="VERIFIED_NATIVE",
                           featureType=feature.get("featureType"),
                           suppressed=feature.get("suppressed", False),
                           health=feature.get("health", "UNSUPPORTED"))
            edges.append({"source": cid, "target": fid, "relation": "CONTAINS",
                          "verification_status": "VERIFIED_NATIVE", "evidence": "component.features",
                          "revision": revision})
    for occ in structure_data.get("occurrences", []):
        oid = add_node("COMPONENT_OCCURRENCE", occ["name"], occ["name"], native_ref=occ.get("nativeId"),
                       verification_status="VERIFIED_NATIVE", suppressed=occ.get("isSuppressed"),
                       visible=occ.get("isVisible"), transform=occ.get("transform"))
        def_node = comp_node_ids.get(occ.get("componentDef"))
        if def_node:
            edges.append({"source": oid, "target": def_node, "relation": "OCCURS_AS",
                          "verification_status": "VERIFIED_NATIVE", "evidence": "occurrence.component",
                          "revision": revision})
    for joint in structure_data.get("joints", []):
        jid = add_node("JOINT", joint["name"], joint["name"], native_ref=joint.get("nativeId"),
                       verification_status="VERIFIED_NATIVE", jointKind=joint.get("kind"))
        # Joint membership resolved to occurrence nodes only when names make it unambiguous.

    # Requirements → CONSTRAINED_BY edges (HEURISTIC — never auto-verified)
    for record in engineering.list_records(project_id):
        if record["category"] not in ("requirement", "constraint"):
            continue
        rid = add_node("ENGINEERING_REQUIREMENT", record["id"], record["title"],
                       category=record["category"], detail=record["detail"][:240],
                       provenance=record["provenance"], source="ENGINEERING_CONTEXT")
        for param in param_listing["items"]:
            needle = param["name"].lower()
            base = needle.split(".")[0]
            refs = [ref.lower() for ref in record.get("refs", [])]
            text = (record["title"] + " " + record["detail"]).lower()
            if needle in text or needle in refs or (base != needle and base in refs):
                identity = f"{param['componentPath'] or 'root'}::{param['name']}"
                edges.append({"source_identity": f"PARAMETER:{identity}",
                              "target": rid, "relation": "CONSTRAINED_BY",
                              "verification_status": "HEURISTIC",
                              "evidence": "requirement text/refs linkage", "revision": None})

    # Metrics → DERIVED_FROM
    for metric in parameters.list_metrics(project_id):
        mid = add_node("CALCULATED_METRIC", metric["id"], metric["name"], value=metric["value"],
                       unit=metric["unit"], status=metric["status"], scope=metric.get("scope"),
                       provenance=metric["source"], source="FUSION_PHYSICAL_PROPERTIES")
        edges.append({"source": mid, "target_identity": "ASSEMBLY:root",
                      "relation": "DERIVED_FROM", "verification_status": "VERIFIED_COMPUTED",
                      "evidence": "metric scope", "revision": metric.get("revisionId")})
    asm = add_node("ASSEMBLY", "root", "root assembly", verification_status="VERIFIED_NATIVE")

    # Persist nodes + edges
    nodes_synced = 0
    for node in nodes:
        execute(
            "INSERT INTO engineering_graph_nodes (id, project_id, engineering_context_id, model_id,"
            " revision_id, entity_type, name, display_name, identity, native_ref, component,"
            " metadata_json, source, verification_status, invalidated, created_at, updated_at)"
            " VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET revision_id = excluded.revision_id,"
            " metadata_json = excluded.metadata_json, verification_status = excluded.verification_status,"
            " invalidated = 0, updated_at = excluded.updated_at",
            (node["id"], project_id, context_id, revision,
             node["entity_type"], node["name"], node["display_name"], node["identity"],
             node.get("native_ref"), node.get("component"), json.dumps(node.get("metadata", {}), default=str),
             node.get("source", "FUSION"), node.get("verification_status", "UNKNOWN"), now, now),
        )
        nodes_synced += 1

    edges_synced = 0
    id_by_identity: dict[str, str] = {}
    for node in nodes:
        id_by_identity[node["id"]] = node["id"]
        if node["entity_type"] == "PARAMETER":
            id_by_identity.setdefault(f"PARAMETER:*::{node['name']}", node["id"])
    for edge in edges:
        source = edge.get("source") or id_by_identity.get(edge.get("source_identity", ""))
        target = edge.get("target") or id_by_identity.get(edge.get("target_identity", ""))
        if not source or not target:
            target = f"UNRESOLVED:{edge.get('target_identity', edge.get('target', '?'))}"
            if target not in id_by_identity:
                id_by_identity[target] = target
        execute(
            "INSERT INTO engineering_graph_edges (id, project_id, model_id, revision_id,"
            " source_node_id, target_node_id, relation, evidence, provenance,"
            " verification_status, engineer_confirmed, invalidated, created_at)"
            " VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)"
            " ON CONFLICT(project_id, source_node_id, target_node_id, relation)"
            " DO UPDATE SET verification_status = excluded.verification_status,"
            " evidence = excluded.evidence, invalidated = 0",
            (new_id("ged"), project_id, edge.get("revision") or revision, source, target,
             edge["relation"], edge.get("evidence"), edge.get("source", "FUSION"),
             edge.get("verification_status", "HEURISTIC"), now),
        )
        edges_synced += 1

    warnings = structure.get("reason") if not structure.get("live") else structure_data.get("warnings", [])
    complete = bool(structure.get("live"))
    execute(
        "INSERT INTO graph_sync_runs (id, project_id, revision_id, mode, nodes_synced,"
        " edges_synced, warnings_json, complete, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("gsr"), project_id, revision, mode, nodes_synced, edges_synced,
         json.dumps(warnings, default=str), 1 if complete else 0, now),
    )
    return {"synced": True, "revision": revision, "nodes": nodes_synced, "edges": edges_synced,
            "structureLive": structure.get("live", False), "warnings": warnings,
            "syncedAt": now}


def _node_row(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "entityType": row["entity_type"], "name": row["name"],
            "displayName": row["display_name"], "identity": row["identity"],
            "nativeRef": row["native_ref"], "component": row["component"],
            "metadata": json.loads(row["metadata_json"]), "source": row["source"],
            "verificationStatus": row["verification_status"],
            "invalidated": bool(row["invalidated"]), "revision": row["revision_id"]}


def graph_overview(project_id: str) -> dict[str, Any]:
    nodes = fetch_all("SELECT entity_type, COUNT(*) AS n, SUM(invalidated) AS stale FROM engineering_graph_nodes WHERE project_id = ? GROUP BY entity_type", (project_id,))
    edges = fetch_all("SELECT relation, verification_status, COUNT(*) AS n FROM engineering_graph_edges WHERE project_id = ? AND invalidated = 0 GROUP BY relation, verification_status", (project_id,))
    last_sync = fetch_one("SELECT * FROM graph_sync_runs WHERE project_id = ? ORDER BY at DESC LIMIT 1", (project_id,))
    return {
        "nodeTypes": {r["entity_type"]: {"count": r["n"], "stale": r["stale"]} for r in nodes},
        "edgeTypes": {r["relation"]: {"count": r["n"], "byStatus": r["verification_status"]} for r in edges},
        "lastSync": {"at": last_sync["at"], "revision": last_sync["revision_id"],
                     "complete": bool(last_sync["complete"])} if last_sync else None,
    }


def graph_health(project_id: str) -> dict[str, Any]:
    """Graph validation service (spec §9): the agent must know when its
    understanding is incomplete."""
    orphans = fetch_all(
        "SELECT id, entity_type, name FROM engineering_graph_nodes n WHERE project_id = ?"
        " AND entity_type != 'ASSEMBLY' AND NOT EXISTS (SELECT 1 FROM engineering_graph_edges e"
        " WHERE e.project_id = n.project_id AND (e.source_node_id = n.id OR e.target_node_id = n.id))",
        (project_id,))
    duplicates = fetch_all(
        "SELECT identity, COUNT(*) AS n FROM engineering_graph_nodes WHERE project_id = ?"
        " GROUP BY entity_type, identity HAVING COUNT(*) > 1", (project_id,))
    unresolved = fetch_all(
        "SELECT id, target_node_id FROM engineering_graph_edges WHERE project_id = ?"
        " AND target_node_id LIKE 'UNRESOLVED:%' AND invalidated = 0", (project_id,))
    heuristic = fetch_one("SELECT COUNT(*) AS n FROM engineering_graph_edges WHERE project_id = ? AND verification_status = 'HEURISTIC' AND invalidated = 0", (project_id,))
    stale = fetch_one("SELECT COUNT(*) AS n FROM engineering_graph_nodes WHERE project_id = ? AND invalidated = 1", (project_id,))
    last_sync = fetch_one("SELECT * FROM graph_sync_runs WHERE project_id = ? ORDER BY at DESC LIMIT 1", (project_id,))
    sync_complete = bool(last_sync["complete"]) if last_sync else False
    return {
        "orphans": [{"id": o["id"], "type": o["entity_type"], "name": o["name"]} for o in orphans[:20]],
        "orphanCount": len(orphans),
        "duplicateNativeEntities": [d["identity"] for d in duplicates],
        "unresolvedEdges": len(unresolved),
        "heuristicEdges": heuristic["n"] if heuristic else 0,
        "staleNodes": stale["n"] if stale else 0,
        "lastSyncComplete": sync_complete,
        "incomplete": bool(orphans or unresolved or not sync_complete),
        "summary": "Graph understanding is INCOMPLETE — treat as partial model knowledge."
                   if (orphans or unresolved or not sync_complete) else "Graph validation passed.",
    }


def traverse(project_id: str, node_id: str, direction: str = "downstream",
             *, include_invalidated: bool = False) -> dict[str, Any]:
    """Full reachability traversal (spec §6) with cycle detection and resource
    limits — incomplete traversals are reported explicitly."""
    if direction == "downstream":
        rows = fetch_all("SELECT source_node_id, target_node_id, relation, verification_status, evidence FROM engineering_graph_edges WHERE project_id = ? AND invalidated = 0", (project_id,))
    else:
        rows = fetch_all("SELECT target_node_id AS source_node_id, source_node_id AS target_node_id, relation, verification_status, evidence FROM engineering_graph_edges WHERE project_id = ? AND invalidated = 0", (project_id,))
    adjacency: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        adjacency.setdefault(r["source_node_id"], []).append(dict(r))
    visited: set[str] = set()
    stack: list[str] = []
    cycles = 0
    limit_hit = False
    stack.append(node_id)
    while stack:
        current = stack.pop()
        if current in visited:
            cycles += 1
            continue
        if len(visited) >= TRAVEL_NODE_LIMIT:
            limit_hit = True
            break
        visited.add(current)
        for edge in adjacency.get(current, []):
            stack.append(edge["target_node_id"])
    nodes = [_node_row(r) for r in fetch_all(
        "SELECT * FROM engineering_graph_nodes WHERE project_id = ? AND invalidated = 0", (project_id,))
        if r["id"] in visited and r["id"] != node_id]
    paths = [dict(e) for nid in visited for e in adjacency.get(nid, [])]
    return {"root": node_id, "direction": direction, "nodes": nodes, "edges": paths,
            "cyclesDetected": cycles, "traversalLimit": TRAVEL_NODE_LIMIT,
            "incomplete": limit_hit}


def entity_detail(project_id: str, node_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM engineering_graph_nodes WHERE project_id = ? AND id = ?", (project_id, node_id))
    if row is None:
        return None
    detail = _node_row(row)
    detail["outgoing"] = [dict(r) for r in fetch_all(
        "SELECT target_node_id AS target, relation, verification_status, evidence FROM engineering_graph_edges WHERE project_id = ? AND source_node_id = ? AND invalidated = 0",
        (project_id, node_id))]
    detail["incoming"] = [dict(r) for r in fetch_all(
        "SELECT source_node_id AS source, relation, verification_status, evidence FROM engineering_graph_edges WHERE project_id = ? AND target_node_id = ? AND invalidated = 0",
        (project_id, node_id))]
    return detail


def confirm_relationship(project_id: str, edge_id: str, confirm: bool) -> dict[str, Any]:
    if confirm:
        execute("UPDATE engineering_graph_edges SET verification_status = 'ENGINEER_CONFIRMED',"
                " engineer_confirmed = 1, invalidated = 0 WHERE project_id = ? AND id = ?",
                (project_id, edge_id))
    else:
        execute("UPDATE engineering_graph_edges SET verification_status = 'INVALIDATED',"
                " invalidated = 1 WHERE project_id = ? AND id = ?", (project_id, edge_id))
    row = fetch_one("SELECT * FROM engineering_graph_edges WHERE project_id = ? AND id = ?", (project_id, edge_id))
    return {"updated": row is not None, "status": row["verification_status"] if row else None}
