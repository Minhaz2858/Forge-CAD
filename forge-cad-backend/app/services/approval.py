from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .. import audit
from ..auth import Identity, require
from ..config import utc_now
from ..db import dumps, execute, fetch_all, fetch_one, loads
from ..ids import new_id
from . import execution


def _parse_expiry(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _plan(plan_id: str):
    return fetch_one("SELECT * FROM plans WHERE id = ?", (plan_id,))


def _message(run_id: str, project_id: str, role: str, text: str, kind: str) -> None:
    execute(
        "INSERT INTO messages (id, run_id, project_id, role, text, kind, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (new_id("msg"), run_id, project_id, role, text, kind, utc_now()),
    )


def approve_plan(
    plan_id: str,
    identity: Identity,
    *,
    plan_hash: str | None = None,
    batch_hash: str | None = None,
    expected_revision: str | None = None,
) -> dict[str, Any]:
    require(identity, "approve")
    plan = _plan(plan_id)
    if plan is None:
        raise ValueError("Plan not found")
    if plan["approval_state"] != "PENDING":
        raise ValueError("Plan is no longer pending approval")

    if plan_hash is not None and plan_hash != plan["plan_hash"]:
        raise ValueError("plan hash does not match the approved plan")
    if batch_hash is not None and batch_hash != plan["batch_hash"]:
        raise ValueError("Command batch hash does not match the approved plan")
    if _parse_expiry(plan["expires_at"]) < datetime.now(timezone.utc):
        raise ValueError("Approval window has expired")

    document = fetch_one("SELECT revision FROM documents WHERE id = ?", (plan["document_id"],))
    current_revision = document["revision"] if document else plan["expected_revision"]
    if current_revision != plan["expected_revision"]:
        raise ValueError("Expected revision is stale; refresh inspection and create a new plan")
    if expected_revision is not None and expected_revision != plan["expected_revision"]:
        raise ValueError("Expected revision is stale")

    approval_id = new_id("apr")
    execute(
        "INSERT INTO approvals (id, plan_id, batch_id, approver_id, plan_hash, batch_hash, project_id, document_id, expected_revision, decision, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            approval_id, plan_id, plan["batch_hash"], identity.user_id, plan["plan_hash"], plan["batch_hash"],
            plan["project_id"], plan["document_id"], plan["expected_revision"], "APPROVED", utc_now(), plan["expires_at"],
        ),
    )
    execute("UPDATE plans SET approval_state = 'APPROVED' WHERE id = ?", (plan_id,))
    execute("UPDATE runs SET status = 'APPROVED', updated_at = ? WHERE id = ?", (utc_now(), plan["run_id"]))
    execute("INSERT INTO run_events (id, run_id, state, message, at) VALUES (?, ?, ?, ?, ?)", (new_id("evt"), plan["run_id"], "APPROVED", f"Approval recorded by {identity.name}", utc_now()))
    execute("UPDATE command_batches SET status = 'APPROVED' WHERE hash = ?", (plan["batch_hash"],))
    _message(
        plan["run_id"], plan["project_id"], "system",
        f"Approved by {identity.name} · auto" if identity.user_id == "usr_admin" and identity.role == "organization_admin" else f"Approved by {identity.name}",
        "note",
    )
    audit.record(
        "PLAN_APPROVED", f"{plan_id} · {plan['plan_hash']} · approver {identity.user_id}",
        actor=identity.user_id, project_id=plan["project_id"], simulation_only=False,
    )

    result = execution.dispatch_batch(plan["batch_hash"], identity)
    _message(
        plan["run_id"], plan["project_id"], "agent",
        ("Executed in Fusion (live) · " if result["executionMode"] == "FUSION_MCP_LIVE" else f"Executed via {result['executionMode']} · ")
        + f"{len(result['receipts'])} receipt(s) · details in the Run log",
        "verification" if result["status"] == "COMPLETED" else "note",
    )
    execute(
        "UPDATE runs SET status = ?, updated_at = ? WHERE id = ?",
        ("COMPLETED" if result["status"] == "COMPLETED" else "EXECUTION_FAILED", utc_now(), plan["run_id"]),
    )
    return {"approvalState": "APPROVED", "approvalId": approval_id, **result}


def reject_plan(plan_id: str, identity: Identity, note: str = "") -> dict[str, Any]:
    require(identity, "approve")
    plan = _plan(plan_id)
    if plan is None:
        raise ValueError("Plan not found")
    execute("UPDATE plans SET approval_state = 'REJECTED' WHERE id = ?", (plan_id,))
    execute("UPDATE runs SET status = 'REVIEW_REQUIRED', updated_at = ? WHERE id = ?", (utc_now(), plan["run_id"]))
    _message(plan["run_id"], plan["project_id"], "system", f"Plan rejected. {note}".strip(), "note")
    audit.record("PLAN_REJECTED", f"{plan_id} · no command dispatched", actor=identity.user_id, project_id=plan["project_id"], simulation_only=False)
    return {"approvalState": "REJECTED"}


def revise_plan(plan_id: str, identity: Identity, note: str = "") -> dict[str, Any]:
    require(identity, "plan")
    plan = _plan(plan_id)
    if plan is None:
        raise ValueError("Plan not found")
    execute("UPDATE plans SET approval_state = 'INVALIDATED' WHERE id = ?", (plan_id,))
    execute("UPDATE runs SET status = 'CLARIFICATION_REQUIRED', updated_at = ? WHERE id = ?", (utc_now(), plan["run_id"]))
    _message(
        plan["run_id"], plan["project_id"], "system",
        f"Plan invalidated for revision. {note or 'Provide the change and request a new plan.'} Previous approval no longer applies.",
        "note",
    )
    audit.record("PLAN_INVALIDATED", f"{plan_id} · approval invalidated", actor=identity.user_id, project_id=plan["project_id"], simulation_only=False)
    return {"approvalState": "INVALIDATED"}
