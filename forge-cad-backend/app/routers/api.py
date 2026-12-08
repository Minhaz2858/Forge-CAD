from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from .. import audit, db
from ..auth import Identity, assert_project_access, identity_for_user, require
from ..config import utc_now
from ..ids import new_id
from ..services import agent, approval, engineering, fusion, fusion_document_isolation, geometry_simulation, graph, impact, knowledge, llmsettings, parameters, reconciliation, registry, state

router = APIRouter(prefix="/api/v1")


def current_identity(x_forge_user: str | None = Header(default=None, alias="X-Forge-User")) -> Identity:
    return identity_for_user(x_forge_user)


def authorize(identity: Identity, project_id: str, permission: str = "read") -> None:
    assert_project_access(identity, project_id)
    require(identity, permission)


class RunRequest(BaseModel):
    message: str
    selectedNodeId: str | None = None
    sessionId: str | None = None


class ApprovalRequest(BaseModel):
    decision: str = "APPROVE"
    planHash: str | None = None
    batchHash: str | None = None
    expectedRevision: str | None = None
    note: str = ""


class ReviseRequest(BaseModel):
    note: str = ""


class AutonomyRequest(BaseModel):
    mode: str


class AuditRequest(BaseModel):
    action: str
    detail: str
    projectId: str | None = None


class ProjectRequest(BaseModel):
    name: str
    domain: str = "General engineering"
    description: str = ""


class LlmSettingsRequest(BaseModel):
    baseUrl: str
    apiKey: str
    model: str = "gpt-4o-mini"


@router.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "api": "local-fastapi", "timestamp": utc_now()}


@router.get("/state")
def get_state(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    return state.build_state()


@router.get("/projects")
def list_projects(identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return state._projects()


@router.post("/projects", status_code=201)
def create_project(payload: ProjectRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "plan")
    project_id = new_id("proj")
    db.execute(
        "INSERT INTO projects (id, name, domain, description, owner, collaborators, status, fusion_state, pending_reviews, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (project_id, payload.name, payload.domain, payload.description, identity.name, db.dumps([]), "ACTIVE", "DISCONNECTED", 0, utc_now()),
    )
    engineering.ensure_context(project_id)
    db.execute(
        "INSERT INTO activity VALUES (?, ?, ?, ?, ?)",
        (new_id("act"), project_id, "Project created through Forge API", utc_now(), "success"),
    )
    audit.record("PROJECT_CREATED", f"{project_id} · {payload.name}", actor=identity.user_id, project_id=project_id, simulation_only=False)
    return next(item for item in state._projects() if item["id"] == project_id)


@router.post("/projects/{project_id}/archive")
def archive_project(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    authorize(identity, project_id, "manage")
    db.execute("UPDATE projects SET status = 'ARCHIVED', updated_at = ? WHERE id = ?", (utc_now(), project_id))
    audit.record("PROJECT_ARCHIVED", project_id, actor=identity.user_id, project_id=project_id, simulation_only=False)
    return {"id": project_id, "status": "ARCHIVED"}


@router.post("/projects/{project_id}/resources", status_code=201)
async def upload_resource(
    project_id: str,
    file: UploadFile = File(...),
    identity: Identity = Depends(current_identity),
) -> dict[str, Any]:
    authorize(identity, project_id, "write")
    content = await file.read()
    if not content:
        raise ValueError("Uploaded file is empty")
    if len(content) > 25 * 1024 * 1024:
        raise ValueError("Uploaded file exceeds 25 MB")
    raw = knowledge.ingest_file(project_id, file.filename or "upload.txt", content, identity.name)
    resource = {
        "id": raw["id"], "projectId": raw["project_id"], "filename": raw["filename"],
        "kind": raw["kind"], "extension": raw["extension"], "sizeLabel": raw["size_label"],
        "uploader": raw["uploader"], "revision": raw["revision"], "status": raw["status"],
        "uploadedAt": raw["uploaded_at"], "error": raw["error"], "detail": raw["detail"],
    }
    audit.record(
        "RESOURCE_UPLOADED", f"{resource['id']} · {resource['filename']} · {resource['status']}",
        actor=identity.user_id, project_id=project_id, simulation_only=False,
    )
    return resource


@router.get("/projects/{project_id}/resources")
def list_resources(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    authorize(identity, project_id)
    return state._resources(project_id)


@router.get("/projects/{project_id}/resources/search")
def search_resources(project_id: str, query: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    authorize(identity, project_id)
    return knowledge.search(project_id, query)


@router.post("/resources/{resource_id}/retry-processing")
def retry_resource(resource_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    resource = knowledge.get_resource(resource_id)
    if resource is None:
        raise ValueError("Resource not found")
    authorize(identity, resource["project_id"], "write")
    updated = knowledge.retry_processing(resource_id)
    audit.record("RESOURCE_RETRY", f"{resource_id} · {updated['status']}", actor=identity.user_id, project_id=resource["project_id"], simulation_only=False)
    return updated  # type: ignore[return-value]


@router.post("/projects/{project_id}/agent-runs", status_code=201)
def start_run(project_id: str, payload: RunRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return agent.start_run(project_id, payload.message, identity, payload.selectedNodeId, payload.sessionId)


@router.get("/projects/{project_id}/agent-runs")
def list_runs(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return agent.list_runs(project_id)


@router.get("/projects/{project_id}/conversation")
def get_conversation(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return agent.project_conversation(project_id)


@router.get("/agent-runs/{run_id}/trace")
def get_run_trace(run_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    run = agent.run_trace(run_id)
    authorize(identity, run["run"]["project_id"])
    return run


@router.get("/agent-runs/{run_id}")
def get_run(run_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    run = agent.get_run(run_id)
    authorize(identity, run["projectId"])
    return run


@router.get("/agent-runs/{run_id}/events")
def get_events(run_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    run = agent.get_run(run_id)
    authorize(identity, run["projectId"])
    return agent.list_events(run_id)


@router.get("/agent-runs/{run_id}/stream")
def stream_run(run_id: str, identity: Identity = Depends(current_identity)) -> StreamingResponse:
    """Server-sent events for run-state transitions (PRD 07 run events)."""
    require(identity, "read")
    run = agent.get_run(run_id)
    authorize(identity, run["projectId"])
    terminal_states = {"COMPLETED", "EXECUTION_FAILED", "CANCELLED", "REVIEW_REQUIRED"}

    def event_source():
        yield f"data: {json.dumps({'state': run['runState'], 'message': 'snapshot'})}\n\n"
        last_rowid = 0
        deadline = time.time() + 60
        while time.time() < deadline:
            rows = db.fetch_all(
                "SELECT rowid, state, message FROM run_events WHERE run_id = ? AND rowid > ? ORDER BY rowid",
                (run_id, last_rowid),
            )
            for row in rows:
                last_rowid = row["rowid"]
                yield f"data: {json.dumps({'state': row['state'], 'message': row['message']})}\n\n"
            current = db.fetch_one("SELECT status FROM runs WHERE id = ?", (run_id,))
            if current and current["status"] in terminal_states:
                yield f"data: {json.dumps({'state': current['status'], 'terminal': True})}\n\n"
                return
            time.sleep(0.4)
        yield f"data: {json.dumps({'state': 'STREAM_TIMEOUT', 'terminal': True})}\n\n"

    return StreamingResponse(event_source(), media_type="text/event-stream")


def _plan_row(plan_id: str):
    row = db.fetch_one("SELECT * FROM plans WHERE id = ?", (plan_id,))
    if row is None:
        raise ValueError("Plan not found")
    return row


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    row = _plan_row(plan_id)
    authorize(identity, row["project_id"])
    return {
        "id": row["id"], "goal": row["goal"], "target": row["target"],
        "understanding": row["understanding"], "requirements": db.loads(row["requirements"], []),
        "protectedRefs": db.loads(row["protected_refs"], []), "operations": db.loads(row["operations"], []),
        "assumptions": db.loads(row["assumptions"], []), "verificationSteps": db.loads(row["verification_steps"], []),
        "expectedChanges": db.loads(row["expected_changes"], []) if "expected_changes" in row.keys() else [],
        "deliverables": db.loads(row["deliverables"], []) if "deliverables" in row.keys() else [],
        "planHash": row["plan_hash"], "batchHash": row["batch_hash"], "expectedRevision": row["expected_revision"],
        "expiresAt": row["expires_at"], "riskTier": row["risk_tier"], "approvalState": row["approval_state"],
    }


@router.post("/plans/{plan_id}/approve")
def approve(plan_id: str, payload: ApprovalRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    _plan_row(plan_id)
    return approval.approve_plan(
        plan_id, identity, plan_hash=payload.planHash, batch_hash=payload.batchHash,
        expected_revision=payload.expectedRevision,
    )


@router.post("/plans/{plan_id}/reject")
def reject(plan_id: str, payload: ReviseRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return approval.reject_plan(plan_id, identity, payload.note)


@router.post("/plans/{plan_id}/revise")
def revise(plan_id: str, payload: ReviseRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return approval.revise_plan(plan_id, identity, payload.note)


@router.post("/agent-runs/{run_id}/approval")
def run_approval(run_id: str, payload: ApprovalRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    run = agent.get_run(run_id)
    authorize(identity, run["projectId"], "approve")
    if run["plan"] is None:
        raise ValueError("This run has no plan to approve")
    plan_id = run["plan"]["id"]
    if payload.decision.upper() == "REJECT":
        return approval.reject_plan(plan_id, identity, payload.note)
    if payload.decision.upper() == "REVISE":
        return approval.revise_plan(plan_id, identity, payload.note)
    return approval.approve_plan(
        plan_id, identity, plan_hash=payload.planHash, batch_hash=payload.batchHash,
        expected_revision=payload.expectedRevision,
    )


@router.get("/options")
def list_options(projectId: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    authorize(identity, projectId)
    return state._options(projectId)


@router.post("/options/{option_id}/select")
def select_option(option_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "plan")
    row = db.fetch_one("SELECT * FROM options WHERE id = ?", (option_id,))
    if row is None:
        raise ValueError("Option not found")
    authorize(identity, row["project_id"], "plan")
    db.execute("UPDATE options SET status = 'SELECTED' WHERE project_id = ?", (row["project_id"],))
    payload = db.loads(row["option_json"], {})
    payload["status"] = "SELECTED"
    db.execute("UPDATE options SET option_json = ? WHERE id = ?", (db.dumps(payload), option_id))
    audit.record("OPTION_SELECTED", option_id, actor=identity.user_id, project_id=row["project_id"], simulation_only=False)
    return payload


@router.post("/options/{option_id}/reject")
def reject_option(option_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "plan")
    row = db.fetch_one("SELECT * FROM options WHERE id = ?", (option_id,))
    if row is None:
        raise ValueError("Option not found")
    authorize(identity, row["project_id"], "plan")
    payload = db.loads(row["option_json"], {})
    payload["status"] = "REJECTED"
    db.execute("UPDATE options SET status = 'REJECTED', option_json = ? WHERE id = ?", (db.dumps(payload), option_id))
    audit.record("OPTION_REJECTED", option_id, actor=identity.user_id, project_id=row["project_id"], simulation_only=False)
    return payload


@router.get("/projects/{project_id}/revisions")
def list_revisions(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    authorize(identity, project_id)
    return state._revisions(project_id)


@router.post("/revisions/{revision_id}/verification-runs", status_code=201)
def create_verification_run(revision_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "plan")
    row = db.fetch_one("SELECT * FROM revisions WHERE id = ?", (revision_id,))
    if row is None:
        raise ValueError("Revision not found")
    authorize(identity, row["project_id"], "plan")
    run_id = new_id("vrun")
    db.execute(
        "INSERT INTO verification_runs (id, project_id, plan_id, batch_id, baseline_revision, candidate_revision, status, created_at) VALUES (?, ?, NULL, ?, ?, ?, 'NOT_RUN', ?)",
        (run_id, row["project_id"], row["command_batch"], row["parent"], row["label"], utc_now()),
    )
    audit.record("VERIFICATION_RUN_CREATED", f"{run_id} · {revision_id}", actor=identity.user_id, project_id=row["project_id"], simulation_only=False)
    return {"id": run_id, "projectId": row["project_id"], "status": "NOT_RUN"}


@router.get("/verification-runs/{run_id}")
def get_verification_run(run_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    row = db.fetch_one("SELECT * FROM verification_runs WHERE id = ?", (run_id,))
    if row is None:
        raise ValueError("Verification run not found")
    authorize(identity, row["project_id"])
    checks = [
        {
            "id": item["id"], "category": item["category"], "name": item["name"], "status": item["status"],
            "measured": item["measured"], "unit": item["unit"], "tolerance": item["tolerance"],
            "method": item["method"], "evidenceRefs": db.loads(item["evidence_refs"], []),
            "limitations": db.loads(item["limitations"], []),
        }
        for item in db.fetch_all("SELECT * FROM checks WHERE run_id = ?", (run_id,))
    ]
    return {"id": row["id"], "projectId": row["project_id"], "status": row["status"], "checks": checks}


@router.get("/governance/tools")
def list_tools(identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return registry.tool_inventory()


@router.get("/governance/audit")
def list_audit(identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return state._audit()


@router.get("/governance/identity")
def get_identity(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    return {
        "userId": identity.user_id, "name": identity.name, "role": identity.role,
        "organizationId": identity.organization_id, "permissions": sorted(identity.permissions),
    }


@router.put("/governance/autonomy")
def set_autonomy(payload: AutonomyRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "manage")
    if payload.mode not in {"READ_ONLY", "ASK_BEFORE_EDITS", "AUTO_ALLOWLISTED"}:
        raise ValueError("Unsupported autonomy mode")
    db.execute("INSERT OR REPLACE INTO settings VALUES ('autonomy_mode', ?)", (payload.mode,))
    audit.record("AUTONOMY_MODE_CHANGED", payload.mode, actor=identity.user_id, simulation_only=False)
    return {"mode": payload.mode}


@router.get("/governance/llm")
def get_llm_settings(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    return llmsettings.status()


@router.put("/governance/llm")
def put_llm_settings(payload: LlmSettingsRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "manage")
    try:
        result = llmsettings.save(payload.baseUrl, payload.apiKey, payload.model)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    llmsettings.touch()
    audit.record("LLM_SETTINGS_UPDATED", f"{result['source']} · {payload.baseUrl} · model {payload.model}", actor=identity.user_id, simulation_only=False)
    return result


@router.delete("/governance/llm")
def delete_llm_settings(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "manage")
    result = llmsettings.clear()
    audit.record("LLM_SETTINGS_CLEARED", result["source"], actor=identity.user_id, simulation_only=False)
    return result


@router.post("/audit", status_code=201)
def append_audit(payload: AuditRequest, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    audit_id = audit.record(payload.action, payload.detail, actor=identity.user_id, project_id=payload.projectId, simulation_only=False)
    return {"id": audit_id, "action": payload.action}


@router.get("/fusion/screenshot")
def fusion_screenshot(identity: Identity = Depends(current_identity)) -> Response:
    """Capture the live Fusion viewport and stream it as PNG.

    The FusionMCP bridge renders the app's active viewport to a known path;
    backend and Fusion share this machine, so the file is read directly.
    """
    require(identity, "read")
    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        if not status.get("liveFusion"):
            raise ValueError("No live Fusion session; connect the FusionMCP bridge first")
        result = adapter._run(
            "import json as _fjson\n"
            '_vp = app.activeViewport\n'
            "_vp.fit()\n"
            '_path = "/tmp/forge_cad_viewport.png"\n'
            "_vp.saveAsImageFile(_path, 1200, 800)\n"
            'print(_fjson.dumps({"saved": _path}))\n'
        )
        if result["error"]:
            raise ValueError(f"Fusion could not capture the viewport: {result['error']}")
        from pathlib import Path
        image = Path("/tmp/forge_cad_viewport.png")
        if not image.exists():
            raise ValueError("Fusion did not produce the capture file")
        return Response(content=image.read_bytes(), media_type="image/png")
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - honest errors, never fake captures
        raise ValueError(f"Viewport capture failed: {exc}") from exc


@router.get("/chat-sessions/{session_id}/messages")
def get_session_messages(session_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    session = engineering.get_session(session_id)
    authorize(identity, session["projectId"])
    return {
        "session": session,
        "messages": engineering.session_messages(session_id),
        "plan": engineering.session_plan(session_id),
    }


@router.patch("/chat-sessions/{session_id}")
def update_chat_session(session_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    session = engineering.get_session(session_id)
    authorize(identity, session["projectId"])
    if "pinned" in payload:
        session = engineering.set_session_pinned(session_id, bool(payload["pinned"]))
    if "title" in payload:
        session = engineering.rename_session(session_id, str(payload["title"] or "Untitled"))
    return session


@router.delete("/chat-sessions/{session_id}")
def delete_chat_session(session_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    session = engineering.get_session(session_id)
    authorize(identity, session["projectId"])
    engineering.delete_session(session_id)
    return {"deleted": session_id, "engineeringContextId": session["engineeringContextId"]}


@router.get("/projects/{project_id}/chat-sessions")
def list_chat_sessions(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return engineering.list_sessions(project_id)


@router.post("/projects/{project_id}/chat-sessions", status_code=201)
def create_chat_session(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    authorize(identity, project_id)
    return engineering.create_session(project_id, str(payload.get("title") or "New conversation"))


# --------------------------- Parameter management ---------------------------

@router.post("/projects/{project_id}/parameters/sync")
def sync_parameters(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Extract all parameters from the live Fusion document and persist them."""
    require(identity, "write")
    authorize(identity, project_id)
    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        if not status.get("liveFusion"):
            return {
                "synced": False,
                "reason": "Fusion is not connected. No parameters were written; "
                          "the UI will not display stale values as live.",
                "liveFusion": False,
            }
    except Exception as exc:  # noqa: BLE001
        return {"synced": False, "reason": f"Fusion status check failed: {exc}", "liveFusion": False}

    envelope = {"command_id": new_id("cmd"), "operation": "inspect_parameters",
                "expected_revision": "rev_000", "parameters": {}}
    receipt = adapter.execute(envelope)
    if receipt.get("status") != "COMPLETED":
        return {"synced": False, "reason": "; ".join(receipt.get("errors") or ["extraction failed"]),
                "liveFusion": True, "receipt": receipt}
    extraction = receipt.get("result") or {}
    report = parameters.sync_parameters(project_id, extraction, receipt=receipt)

    # Calculated metrics from the same live session (honest: only what Fusion reports).
    metrics = []
    try:
        mass_receipt = adapter.execute({
            "command_id": new_id("cmd"), "operation": "mass_properties",
            "expected_revision": "rev_000", "parameters": {"body": {"entity_ref_id": "last", "entity_type": "body"}},
        })
        if mass_receipt.get("status") == "COMPLETED":
            mass = mass_receipt.get("result") or {}
            revision_now = mass_receipt.get("document_revision_after")
            if mass.get("mass_kg") is not None:
                metrics.append({"name": "mass", "value": mass["mass_kg"], "unit": "kg",
                                "source": "FUSION_PHYSICAL_PROPERTIES", "status": "COMPUTED",
                                "revision_id": revision_now, "scope": "last body",
                                "provenance": "PhysicalProperties via FusionMCP bridge"})
            if mass.get("volume_cm3") is not None:
                metrics.append({"name": "volume", "value": mass["volume_cm3"], "unit": "cm3",
                                "source": "FUSION_PHYSICAL_PROPERTIES", "status": "COMPUTED",
                                "revision_id": revision_now, "scope": "last body",
                                "provenance": "PhysicalProperties via FusionMCP bridge"})
    except Exception:  # noqa: BLE001 - metrics are best-effort
        pass
    if metrics:
        parameters.sync_calculated_metrics(project_id, metrics)

    design_type = report.get("designType", "")
    if "Direct" in design_type:
        report["note"] = ("This document is a direct-model / imported design without a parametric "
                          "feature history. User parameters may be absent or limited; model geometry "
                          "is still inspected and reported accurately.")
    return {"synced": True, "liveFusion": True, "report": report, "metrics": len(metrics)}


@router.get("/projects/{project_id}/parameters")
def list_parameters(project_id: str, request: Request, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    query = request.query_params
    if query.get("seedDemo") == "true":
        parameters.seed_demo_parameters(project_id)
    result = parameters.list_parameters(
        project_id,
        parameter_type=query.get("type"),
        component=query.get("component") or None,
        feature=query.get("feature") or None,
        unit=query.get("unit") or None,
        status=query.get("status") or None,
        favorites_only=query.get("favorites") == "true",
        changed_recently=query.get("changedRecently") == "true",
        query=query.get("q") or None,
        group_by=query.get("groupBy") or None,
        page=int(query.get("page", 1)),
        page_size=int(query.get("pageSize", 100)),
    )
    # Connection status is a session-level concept — computed live, never stored.
    try:
        status = fusion.get_adapter().status()
        result["connection"] = "CONNECTED" if status.get("liveFusion") else "DISCONNECTED"
    except Exception:  # noqa: BLE001
        result["connection"] = "DISCONNECTED"
    return result


@router.get("/projects/{project_id}/metrics")
def list_metrics(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return parameters.list_metrics(project_id)


# --------------------------- Change impact engine (ECIE) ---------------------------

@router.post("/projects/{project_id}/impact")
def analyze_change_impact(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Full impact analysis for a proposed change: typed graph, transitive
    propagation with cycle detection, requirement evaluation, simulation
    capability report — persisted in the project Engineering Context."""
    require(identity, "write")
    authorize(identity, project_id)
    changes = payload.get("changes") or []
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="changes[] is required")
    return impact.analyze_impact(
        project_id, changes,
        chat_session_id=payload.get("chatSessionId"),
        actor=identity.user_id,
    )


@router.get("/projects/{project_id}/impact")
def list_impact_analyses(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return impact.list_analyses(project_id)


@router.get("/impact/{analysis_id}")
def get_impact_analysis(analysis_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    analysis = impact.get_analysis(analysis_id)
    if analysis is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Impact analysis not found")
    authorize(identity, analysis["projectId"])
    return analysis


# ------------------- Execution reliability (P0) -------------------

def _batch_for_execution(execution_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    batch_id = execution_id[5:] if execution_id.startswith("exec_") else execution_id
    batch = db.fetch_one("SELECT * FROM command_batches WHERE hash = ? OR id = ?", (batch_id, batch_id))
    if batch is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Execution/batch not found")
    changes: list[dict[str, Any]] = []
    for cmd in db.fetch_all("SELECT * FROM commands WHERE batch_id = ? ORDER BY rowid", (batch["id"],)):
        if cmd["operation"] == "update_parameters_batch":
            envelope = json.loads(cmd["envelope_json"])
            changes = (envelope.get("parameters") or {}).get("changes", [])
    return batch, changes


@router.post("/executions/{execution_id}/reconcile")
def reconcile_execution(execution_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Re-read the ACTUAL Fusion document and classify what really happened
    (spec §2.2) — required before any retry of an uncertain execution."""
    require(identity, "write")
    batch, changes = _batch_for_execution(execution_id)
    authorize(identity, batch["project_id"], "write")
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="This execution contains no parameter changes to reconcile.")
    return reconciliation.reconcile(batch["project_id"], f"exec_{batch['id']}", batch["id"], changes, {})


@router.post("/executions/{execution_id}/rollback")
def rollback_execution(execution_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Verified rollback: restore recorded before-values, recompute, re-read,
    verify (spec §2.4). Never claims success without an actual document re-read."""
    require(identity, "write")
    batch, changes = _batch_for_execution(execution_id)
    authorize(identity, batch["project_id"], "write")
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="This execution contains no parameter changes to roll back.")
    return reconciliation.rollback(batch["project_id"], f"exec_{batch['id']}", changes, batch_id=batch["id"])


@router.get("/executions/{execution_id}/states")
def execution_states(execution_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return reconciliation.state_history(execution_id)


@router.get("/projects/{project_id}/mass-properties")
def mass_properties_scoped(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Live scoped mass properties: per-body, per-occurrence, component
    definitions (multiplicity-correct) and assembly totals (spec §3)."""
    require(identity, "read")
    authorize(identity, project_id)
    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        if not status.get("liveFusion"):
            return {"measured": False, "reason": "Fusion is not connected — no scoped metrics available."}
    except Exception as exc:  # noqa: BLE001
        return {"measured": False, "reason": f"Fusion status check failed: {exc}"}
    receipt = adapter.execute({
        "command_id": new_id("cmd"), "operation": "mass_properties_scoped",
        "expected_revision": "rev_000", "parameters": {},
    })
    if receipt.get("status") != "COMPLETED":
        return {"measured": False, "reason": "; ".join(receipt.get("errors") or ["extraction failed"])}
    return {"measured": True, "revision": receipt.get("document_revision_after"),
            "result": receipt.get("result"), "at": utc_now()}


# ------------------- Assembly Intelligence Graph -------------------

@router.post("/projects/{project_id}/graph/sync")
def sync_graph(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    authorize(identity, project_id)
    return graph.build_and_sync(project_id)


@router.get("/projects/{project_id}/graph/overview")
def graph_overview(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    return graph.graph_overview(project_id)


@router.get("/projects/{project_id}/graph/health")
def graph_health(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    return graph.graph_health(project_id)


@router.get("/projects/{project_id}/graph/traverse")
def graph_traverse(project_id: str, node_id: str, direction: str = "downstream", identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    return graph.traverse(project_id, node_id, direction)


@router.get("/projects/{project_id}/graph/entity")
def graph_entity(project_id: str, node_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    detail = graph.entity_detail(project_id, node_id)
    if detail is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Graph node not found")
    return detail


@router.post("/projects/{project_id}/simulations")
def create_simulation(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Run the GCISE workflow: baseline capture + isolation gate + evidence-labeled
    report. The original Fusion document is never modified during simulation."""
    require(identity, "write")
    authorize(identity, project_id)
    changes = payload.get("changes") or []
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="changes[] is required")
    return geometry_simulation.run_simulation(
        project_id, changes, chat_session_id=payload.get("chatSessionId"), actor=identity.user_id)


@router.get("/projects/{project_id}/simulations")
def list_simulations(project_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return geometry_simulation.list_simulations(project_id)


@router.get("/simulations/{sim_id}")
def get_simulation(sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    sim = geometry_simulation.get_simulation(sim_id)
    if sim is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Simulation not found")
    authorize(identity, sim["projectId"])
    return sim


@router.post("/simulations/{sim_id}/discard")
def discard_simulation(sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    sim = geometry_simulation.get_simulation(sim_id)
    if sim is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Simulation not found")
    authorize(identity, sim["projectId"], "write")
    return geometry_simulation.discard_simulation(sim_id)


# ------------------------------------------- document isolation engine (§4.1)

def _require_simulation(sim_id: str, project_id: str, identity: Identity) -> dict[str, Any]:
    from fastapi import HTTPException
    sim = geometry_simulation.get_simulation(sim_id)
    if sim is None or sim["projectId"] != project_id:
        raise HTTPException(status_code=404, detail="Simulation not found")
    authorize(identity, project_id)
    return sim


@router.get("/projects/{project_id}/isolation/capabilities")
def isolation_capabilities(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    return fusion_document_isolation.inspect_copy_capabilities(project_id)


@router.post("/projects/{project_id}/simulations/{sim_id}/isolate")
def isolate_simulation(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Create + verify the isolated copy for this simulation (spec §11 steps 3-7)."""
    require(identity, "write")
    _require_simulation(sim_id, project_id, identity)
    pipeline = fusion_document_isolation.create_isolated_copy(sim_id, project_id)
    result: dict[str, Any] = {"simulationId": sim_id, "pipeline": pipeline,
                              "verification": None, "copy": None}
    if pipeline.get("status") == "COPY_CREATED":
        fusion_document_isolation.register_copy(sim_id, project_id, pipeline)
        verification = fusion_document_isolation.verify_isolation(sim_id, project_id, pipeline)
        _v = verification.get("verification") or {}
        try:
            fusion_document_isolation.set_copy_isolation(
                sim_id, verification.get("status") or "UNKNOWN", verification.get("report"),
                structural_status=_v.get("structural"), mutation_status=_v.get("mutationTest"))
        except Exception:  # noqa: BLE001 - persistence best-effort
            pass
        result["verification"] = verification
        result["copy"] = fusion_document_isolation.get_copy(sim_id)
    return result


@router.get("/projects/{project_id}/simulations/{sim_id}/isolation")
def isolation_report(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    sim = _require_simulation(sim_id, project_id, identity)
    require(identity, "read")
    return {
        "simulationId": sim_id,
        "isolationStatus": sim.get("isolation"),
        "copy": fusion_document_isolation.get_copy(sim_id),
    }


@router.post("/projects/{project_id}/simulations/{sim_id}/close-copy")
def close_simulation_copy(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    _require_simulation(sim_id, project_id, identity)
    return fusion_document_isolation.close_copy(sim_id)


@router.post("/projects/{project_id}/simulations/{sim_id}/discard-copy")
def discard_simulation_copy(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    _require_simulation(sim_id, project_id, identity)
    return fusion_document_isolation.discard_isolated_copy(sim_id)


# ------------------------------------------- AGSIE spatial intelligence (§29-30)

@router.get("/projects/{project_id}/protected-interfaces")
def list_protected_interfaces(project_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    from ..services import spatial_intelligence
    return {"items": spatial_intelligence.list_interfaces(project_id)}


@router.post("/projects/{project_id}/protected-interfaces")
def register_protected_interface(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    authorize(identity, project_id)
    if not payload.get("entityPair"):
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="entityPair is required")
    from ..services import spatial_intelligence
    return spatial_intelligence.register_interface(
        project_id, payload,
        engineering_context_id=payload.get("engineeringContextId"))


@router.delete("/projects/{project_id}/protected-interfaces/{interface_id}")
def retire_protected_interface(project_id: str, interface_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    authorize(identity, project_id)
    from ..services import spatial_intelligence
    if not spatial_intelligence.delete_interface(project_id, interface_id):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Protected interface not found")
    return {"retired": interface_id}


@router.post("/projects/{project_id}/simulations/{sim_id}/spatial")
def run_spatial_analysis(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Run the AGSIE spatial phases against the existing simulation copy (§28)."""
    require(identity, "write")
    sim = _require_simulation(sim_id, project_id, identity)
    from fastapi import HTTPException
    copy_row = fusion_document_isolation.get_copy(sim_id)
    copy_doc = (copy_row or {}).get("simulationDocumentId")
    if not copy_doc:
        raise HTTPException(status_code=409,
                            detail="No simulation copy identity available — create and "
                                   "verify isolation first (POST .../isolate).")
    baseline = sim.get("baseline") or {}
    report = sim.get("report") or {}
    applied = (report.get("isolation") or {}).get("appliedChanges") or []
    adapter = fusion.get_adapter()
    spatial_result = geometry_simulation._spatial_intelligence_phase(
        baseline, copy_doc, None, applied, project_id, adapter, fusion_document_isolation)
    report["spatialIntelligence"] = spatial_result
    db.execute("UPDATE geometry_simulations SET report_json = ?, updated_at = ? WHERE id = ?",
               (db.dumps(report), utc_now(), sim_id))
    return {"simulationId": sim_id, "spatialIntelligence": spatial_result}


@router.get("/projects/{project_id}/simulations/{sim_id}/spatial")
def get_spatial_results(project_id: str, sim_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    sim = _require_simulation(sim_id, project_id, identity)
    require(identity, "read")
    report = sim.get("report") or {}
    return {"simulationId": sim_id,
            "spatialIntelligence": report.get("spatialIntelligence"),
            "isolationStatus": (report.get("isolation") or {}).get("status")}


# --------------------------------------- NPCGE generation endpoints (spec §33)

@router.post("/projects/{project_id}/cad-generate")
def cad_generate(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Natural language -> CAD-IR -> validated native generation -> verification."""
    require(identity, "write")
    authorize(identity, project_id)
    request_text = payload.get("request")
    if not request_text:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="request is required")
    from fastapi import HTTPException
    from ..services import cad_generation
    session = cad_generation.generate_from_request(
        project_id, request_text, chat_session_id=payload.get("chatSessionId"))
    if session.get("state") == "APPLIED_UNVERIFIED":
        try:
            verification = cad_generation.verify_generation(session["sessionId"])
            session["state"] = verification["state"]
            session["verification"] = verification
        except Exception as exc:  # noqa: BLE001 - honest verification failure
            session["verification"] = {"status": "NOT_COMPUTED", "reason": str(exc)}
    elif session.get("state") == "FAILED_NO_CHANGE":
        session["verification"] = {"status": "NOT_RUN"}
    else:
        session["verification"] = {"status": "NOT_RUN"}
    return session


@router.get("/projects/{project_id}/cad-generations/{session_id}")
def get_cad_generation(project_id: str, session_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    from ..services import cad_generation
    session = cad_generation._load_session(session_id)
    if session is None or session["projectId"] != project_id:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Generation session not found")
    return session


@router.post("/projects/{project_id}/cad-generations/{session_id}/parametric-edit")
def cad_parametric_edit(project_id: str, session_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "write")
    authorize(identity, project_id)
    parameter = payload.get("parameter")
    value = payload.get("value")
    if not parameter or value is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="parameter and value are required")
    from ..services import cad_generation
    return cad_generation.apply_parametric_edit(session_id, parameter, float(value))


@router.get("/projects/{project_id}/cad-generations")
def list_cad_generations(project_id: str, q: str | None = None,
                         identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Cross-conversation engineering memory over generated models (spec §19)."""
    authorize(identity, project_id)
    from ..services import cad_generation
    sessions = cad_generation.list_generation_sessions(project_id, query=q)
    return {"sessions": sessions, "count": len(sessions)}


@router.post("/projects/{project_id}/graph/relationship")
def confirm_relationship(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Engineer confirms or rejects a HEURISTIC relationship (spec §7)."""
    require(identity, "write")
    authorize(identity, project_id)
    edge_id = payload.get("edgeId")
    if not edge_id:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="edgeId is required")
    return graph.confirm_relationship(project_id, edge_id, bool(payload.get("confirm", True)))


@router.get("/parameters/{parameter_id}")
def parameter_detail(parameter_id: str, identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    detail = parameters.parameter_detail(parameter_id)
    if detail is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Parameter not found")
    authorize(identity, detail["projectId"])
    return detail


@router.get("/parameters/{parameter_id}/history")
def parameter_history(parameter_id: str, identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    detail = parameters.parameter_detail(parameter_id)
    if detail is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Parameter not found")
    authorize(identity, detail["projectId"])
    return detail["history"]


@router.post("/projects/{project_id}/parameters/propose")
def propose_parameter_change(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Constraint-check a proposed parameter change before approval (spec §6 steps 5-7)."""
    require(identity, "write")
    authorize(identity, project_id)
    changes = payload.get("changes") or []
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="changes[] is required")
    check = parameters.check_constraints(project_id, changes)
    # Attach dependency context for each change so the UI can show impact.
    for finding in check["findings"]:
        row = db.fetch_one(
            "SELECT * FROM model_parameters WHERE project_id = ? AND name = ? AND parameter_type = 'user'",
            (project_id, finding["parameter"]),
        )
        finding["parameterId"] = row["id"] if row else None
        finding["dependencies"] = json.loads(row["deps_json"]) if row else []
        finding["dependents"] = json.loads(row["dependents_json"]) if row else []
        finding["feature"] = row["feature_id"] if row else None
        finding["componentPath"] = row["component_path"] if row else None
    return check


@router.post("/projects/{project_id}/parameters/apply")
def apply_parameter_change(project_id: str, payload: dict[str, Any], identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    """Execute an approved parameter change against the live Fusion document.

    Gates (spec §2): only verified LIVE_FUSION records with READ_WRITE
    capability can execute — DEMO, UNSUPPORTED and READ_ONLY records are
    rejected before any adapter call. Never reports success based on frontend
    state: the receipt plus a post-execution re-read are required (§6 steps 11-14).
    """
    require(identity, "write")
    authorize(identity, project_id)
    changes = payload.get("changes") or []
    if not changes:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="changes[] is required")

    executability = parameters.resolve_executability(project_id, [c["name"] for c in changes])
    blocked = [{"name": n, **info} for n, info in executability.items() if not info["executable"]]
    if blocked:
        return {
            "executed": False,
            "reason": "Execution blocked: " + "; ".join(
                f"{b['name']} ({b['reason']} — {b['detail']})" for b in blocked),
            "blocked": blocked,
        }

    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        live = bool(status.get("liveFusion"))
    except Exception:  # noqa: BLE001
        live = False
    if not live:
        return {
            "executed": False,
            "reason": "Fusion is not connected. The change was NOT applied to any document; "
                      "no parameter values were modified.",
            "connection": "DISCONNECTED",
        }

    command_id = new_id("cmd")
    envelope = {
        "command_id": command_id, "operation": "update_parameters_batch",
        "expected_revision": str(payload.get("expectedRevision") or "rev_000"),
        "parameters": {"changes": changes},
    }
    receipt = adapter.execute(envelope)
    if receipt.get("status") != "COMPLETED":
        parameters.mark_execution_state([c["name"] for c in changes], project_id, "FAILED")
        return {"executed": False, "reason": "; ".join(receipt.get("errors") or ["execution failed"]),
                "receipt": receipt, "connection": "CONNECTED"}

    result = receipt.get("result") or {}
    after = result.get("after") or {}
    for change in changes:
        info = after.get(change["name"]) or {}
        change["newExpression"] = info.get("expression")
        change["newValue"] = info.get("value")
    verification = ("Post-execution re-read from the live Fusion document: "
                    + ", ".join(f"{n}={v.get('expression')}" for n, v in after.items()))
    updated_ids = parameters.commit_executed_changes(
        project_id, changes, execution_id=command_id, receipt=receipt, verification=verification)
    return {"executed": True, "receipt": receipt, "verification": verification,
            "updatedParameterIds": updated_ids, "mode": result.get("mode"),
            "connection": "CONNECTED",
            "unitWarnings": result.get("warnings", [])}


@router.get("/projects/{project_id}/engineering")
def get_engineering_context(
    project_id: str,
    category: str | None = None,
    component: str | None = None,
    identity: Identity = Depends(current_identity),
) -> dict[str, Any]:
    require(identity, "read")
    authorize(identity, project_id)
    engineering.seed_fixtures(project_id)
    context = engineering.ensure_context(project_id)
    return {
        "context": context,
        "records": engineering.list_records(project_id, category=category, component=component),
        "categories": engineering.ENGINEERING_CATEGORIES,
        "labels": engineering.CATEGORY_LABELS,
    }


@router.get("/projects/{project_id}/operations")
def get_operations_history(
    project_id: str,
    identity: Identity = Depends(current_identity),
) -> list[dict[str, Any]]:
    require(identity, "read")
    authorize(identity, project_id)
    return engineering.operations_history(project_id)


@router.get("/agent/component-context")
def get_component_context(
    project_id: str,
    component: str,
    identity: Identity = Depends(current_identity),
) -> dict[str, Any]:
    """Aggregated engineering context for one component (agent tool interface)."""
    require(identity, "read")
    authorize(identity, project_id)
    engineering.seed_fixtures(project_id)
    return engineering.get_component_details(project_id, component)


@router.get("/fusion/live-model")
def fusion_live_model(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        if not status.get("liveFusion"):
            return {"connected": False}
    except Exception:
        return {"connected": False}
    inspect = adapter.inspect("live")
    documents = inspect.get("documents") or []
    stats = documents[0].get("parameters", {}) if documents else {}
    return {
        "connected": True,
        "document": status.get("activeDocument"),
        "fusionVersion": status.get("fusionVersion"),
        "bodies": stats.get("bodies"),
        "sketches": stats.get("sketches"),
        "extrudes": stats.get("extrudes"),
        "parameters": stats.get("parameters"),
        "bodyNames": stats.get("bodyNames", []),
        "sketchNames": stats.get("sketchNames", []),
        "featureNames": stats.get("featureNames", []),
        "bboxMm": stats.get("bbox_mm"),
        "holeDiametersMm": stats.get("holeDiameters_mm", []),
    }


@router.get("/connector/status")
def connector_status(identity: Identity = Depends(current_identity)) -> dict[str, Any]:
    require(identity, "read")
    return fusion.get_adapter().status()


@router.get("/devices")
def list_devices(identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return [dict(row) for row in db.fetch_all("SELECT * FROM devices")]


@router.get("/fusion-sessions")
def list_fusion_sessions(identity: Identity = Depends(current_identity)) -> list[dict[str, Any]]:
    require(identity, "read")
    return [dict(row) for row in db.fetch_all("SELECT * FROM fusion_sessions")]
