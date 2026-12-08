from __future__ import annotations

from typing import Any

from .. import db
from ..config import utc_now
from . import agent as agent_service
from . import fusion, knowledge, org, registry


def documents_for_project(project_id: str) -> list[dict[str, Any]]:
    return [dict(row) for row in db.fetch_all("SELECT * FROM documents WHERE project_id = ?", (project_id,))]


def _projects() -> list[dict[str, Any]]:
    projects = []
    for row in db.fetch_all("SELECT * FROM projects ORDER BY rowid"):
        activity = [
            {"id": item["id"], "text": item["text"], "at": item["at"], "kind": item["kind"]}
            for item in db.fetch_all("SELECT * FROM activity WHERE project_id = ? ORDER BY rowid", (row["id"],))
        ]
        pending = db.fetch_one("SELECT COUNT(*) AS count FROM plans WHERE project_id = ? AND approval_state = 'PENDING'", (row["id"],))
        projects.append({
            "id": row["id"], "name": row["name"], "domain": row["domain"], "description": row["description"],
            "owner": row["owner"], "collaborators": db.loads(row["collaborators"], []),
            "status": row["status"], "fusionState": row["fusion_state"],
            "pendingReviews": int(pending["count"]) if pending else 0,
            "updatedAt": row["updated_at"], "activity": activity,
        })
    return projects


def _resources(project_id: str) -> list[dict[str, Any]]:
    result = []
    for row in db.fetch_all("SELECT * FROM resources WHERE project_id = ? ORDER BY uploaded_at DESC", (project_id,)):
        result.append({
            "id": row["id"], "projectId": row["project_id"], "filename": row["filename"],
            "kind": row["kind"], "extension": row["extension"], "sizeLabel": row["size_label"],
            "uploader": row["uploader"], "revision": row["revision"], "status": row["status"],
            "uploadedAt": row["uploaded_at"], "error": row["error"], "detail": row["detail"],
        })
    return result


def _assembly(project_id: str) -> list[dict[str, Any]]:
    rows = db.fetch_all("SELECT * FROM assembly_nodes WHERE project_id = ? ORDER BY position", (project_id,))
    nodes: dict[str, dict[str, Any]] = {}
    roots: list[dict[str, Any]] = []
    for row in rows:
        node = db.loads(row["node_json"], {})
        node.setdefault("children", [])
        nodes[row["id"]] = node
    for row in rows:
        node = nodes[row["id"]]
        parent = nodes.get(row["parent_id"])
        if parent is not None:
            parent["children"].append(node)
        else:
            roots.append(node)
    return roots


def _options(project_id: str) -> list[dict[str, Any]]:
    return [
        {**db.loads(row["option_json"], {}), "status": row["status"]}
        for row in db.fetch_all("SELECT * FROM options WHERE project_id = ?", (project_id,))
    ]


def _checks(project_id: str) -> list[dict[str, Any]]:
    result = []
    for row in db.fetch_all("SELECT * FROM checks WHERE project_id = ? ORDER BY rowid DESC", (project_id,)):
        result.append({
            "id": row["check_id"], "category": row["category"], "name": row["name"], "status": row["status"],
            "measured": row["measured"], "unit": row["unit"], "tolerance": row["tolerance"],
            "method": row["method"], "evidenceRefs": db.loads(row["evidence_refs"], []),
            "limitations": db.loads(row["limitations"], []),
        })
    return result


def _revisions(project_id: str) -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"], "label": row["label"], "lifecycle": row["lifecycle"], "author": row["author"],
            "timestamp": row["timestamp"], "summary": row["summary"],
            "changedComponents": db.loads(row["changed_components"], []),
            "commandBatch": row["command_batch"], "verification": row["verification"], "parent": row["parent"],
        }
        for row in db.fetch_all("SELECT * FROM revisions WHERE project_id = ? ORDER BY timestamp DESC", (project_id,))
    ]


def _evidence(project_id: str, message: str) -> list[dict[str, Any]]:
    return knowledge.search(project_id, message, limit=4)


def _agent(project_id: str) -> dict[str, Any]:
    document_rows = documents_for_project(project_id)
    document = document_rows[0] if document_rows else {
        "id": "doc_new", "name": "None", "revision": "—", "design_type": "Not available", "units": "—", "id": "doc_new",
    }
    # A live FusionMCP bridge is the authoritative CAD context: inspect the
    # real session and persist its document identity for plans and runs.
    adapter = fusion.get_adapter()
    try:
        live = bool(adapter.status().get("liveFusion"))
    except Exception:  # noqa: BLE001 - unreachable bridge falls back to registry rows
        live = False
    if live:
        inspected = adapter.inspect(project_id)
        docs = inspected.get("documents") or []
        if docs and docs[0].get("name"):
            live_doc = docs[0]
            document = {
                "id": f"doc_live_{project_id}", "project_id": project_id,
                "name": live_doc.get("name", "live document"),
                "revision": live_doc.get("revision", "live"),
                "design_type": "Live Fusion session", "units": "mm / kg / deg",
                "context_fingerprint": f"live_{utc_now()}", "summary": "",
            }
            db.execute(
                "INSERT OR REPLACE INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (document["id"], project_id, document["name"], document["revision"],
                 document["design_type"], document["units"], document["context_fingerprint"], ""),
            )
    run = agent_service.latest_run(project_id)
    messages = run["messages"] if run else []
    if not messages:
        messages = [{
            "id": "sys_seed", "role": "system", "text": "No run recorded. Describe a bounded CAD change to begin.",
            "kind": "note", "at": utc_now(),
        }]
    plan = run["plan"] if run else None
    evidence = _evidence(project_id, run["message"] if run else "") if run else []
    # No synthetic "CAD snapshot" card: the active document is already shown in
    # the workspace context header, and boilerplate evidence reads as noise.
    # Evidence cards appear only when real retrieved material exists.
    if run:
        org_row = db.fetch_one("SELECT organization_id FROM users WHERE user_id = ?", (run["userId"],))
        if org_row:
            for standard in org.search_standards(org_row["organization_id"], run["message"], limit=2):
                evidence.append({
                    "id": standard["id"], "source": f"Organization standards · {standard['title']}",
                    "locator": f"org:{standard['orgId']} / {standard['status']}",
                    "quote": standard["content"], "kind": "ORG_STANDARD", "confidence": "DIRECT",
                })
    checks = _checks(project_id)
    progress = 100 if run and run["runState"] in {"COMPLETED", "VERIFYING"} else 45 if run and run["runState"] == "EXECUTING" else 0
    audit_row = db.fetch_one("SELECT detail FROM audit WHERE project_id = ? ORDER BY rowid DESC LIMIT 1", (project_id,))
    return {
        "messages": messages,
        "runState": run["runState"] if run else "RECEIVED",
        "runId": run["id"] if run else None,
        "activeDocument": document["name"], "revision": document["revision"],
        "designType": document.get("design_type", "Not available"), "units": document.get("units", "—"),
        "evidence": evidence, "plan": plan, "executionProgress": progress,
        "verificationSummary": [
            f"{item['name']} — {item['status']}" for item in checks[:6]
        ],
        "lastAudit": audit_row["detail"] if audit_row else "No run recorded.",
    }


def _audit() -> list[dict[str, Any]]:
    return [
        {
            "id": row["id"], "at": row["at"], "actor": row["actor"], "action": row["action"],
            "detail": row["detail"], "simulationOnly": bool(row["simulation_only"]),
        }
        for row in db.fetch_all("SELECT * FROM audit ORDER BY rowid DESC LIMIT 100")
    ]


def build_state() -> dict[str, Any]:
    projects = _projects()
    resources = {project["id"]: _resources(project["id"]) for project in projects}
    assembly = {project["id"]: _assembly(project["id"]) for project in projects}
    agent = {project["id"]: _agent(project["id"]) for project in projects}
    options = {project["id"]: _options(project["id"]) for project in projects}
    checks = {project["id"]: _checks(project["id"]) for project in projects}
    revisions = {project["id"]: _revisions(project["id"]) for project in projects}
    settings = {row["key"]: row["value"] for row in db.fetch_all("SELECT * FROM settings")}
    tools = [db.loads(row["tool_json"], {}) for row in db.fetch_all("SELECT * FROM tools ORDER BY id")]
    adapter = fusion.get_adapter()
    try:
        adapter_status = adapter.status()
        live_fusion = bool(adapter_status.get("liveFusion"))
        adapter_mode = adapter_status.get("mode", adapter.mode)
    except Exception:  # noqa: BLE001 - an unreachable connector must not break state
        live_fusion = False
        adapter_mode = adapter.mode
    if live_fusion:
        # All status surfaces agree: a live session means every project shows CONNECTED.
        for project in projects:
            project["fusionState"] = "CONNECTED"
    return {
        "projects": projects, "resources": resources, "assembly": assembly, "agent": agent,
        "options": options, "checks": checks, "revisions": revisions, "tools": tools or registry.tool_inventory(),
        "audit": _audit(), "autonomyMode": settings.get("autonomy_mode", "ASK_BEFORE_EDITS"),
        "backend": {
            "mode": "LOCAL_FASTAPI", "apiBase": "/api/v1", "timestamp": utc_now(),
            "fusionAdapter": adapter_mode,
            "liveFusion": live_fusion,
            "fusionVersion": adapter_status.get("fusionVersion"),
            "fusionDocument": adapter_status.get("activeDocument"),
        },
    }
