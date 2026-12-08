"""Execution reliability: state machine, reconciliation, rollback (P0).

States (spec §2.1): PLANNED → APPROVED → EXECUTING → APPLIED_UNVERIFIED →
VERIFIED | FAILED_NO_CHANGE | PARTIALLY_APPLIED | RECONCILIATION_REQUIRED | ROLLED_BACK.
Every transition is persisted. Reconciliation NEVER assumes a failed receipt
means nothing changed: the actual document is re-read and compared.
"""

from __future__ import annotations

import json
from typing import Any

from ..db import execute, fetch_all, fetch_one
from ..config import utc_now
from ..ids import new_id
from . import fusion, parameters, units

STATES = (
    "PLANNED", "APPROVED", "EXECUTING", "APPLIED_UNVERIFIED", "VERIFIED",
    "FAILED_NO_CHANGE", "PARTIALLY_APPLIED", "RECONCILIATION_REQUIRED", "ROLLED_BACK",
)


def transition(execution_id: str, to_state: str, *, batch_id: str | None = None,
               from_state: str | None = None, note: str = "") -> None:
    execute(
        "INSERT INTO execution_states (id, execution_id, batch_id, from_state, to_state, note, at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (new_id("est"), execution_id, batch_id, from_state, to_state, note, utc_now()),
    )


def current_state(execution_id: str) -> str | None:
    row = fetch_one(
        "SELECT to_state FROM execution_states WHERE execution_id = ? ORDER BY at DESC, rowid DESC LIMIT 1",
        (execution_id,),
    )
    return row["to_state"] if row else None


def state_history(execution_id: str) -> list[dict[str, Any]]:
    return [{
        "from": r["from_state"], "to": r["to_state"], "note": r["note"], "at": r["at"],
    } for r in fetch_all(
        "SELECT from_state, to_state, note, at FROM execution_states WHERE execution_id = ? ORDER BY at, rowid",
        (execution_id,),
    )]


def _fetch_before_values(project_id: str, changes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Before-state for reconciliation: prior recorded values for each target."""
    before: dict[str, dict[str, Any]] = {}
    for change in changes:
        row = fetch_one(
            "SELECT * FROM model_parameters WHERE project_id = ? AND name = ? AND parameter_type = 'user'",
            (project_id, change["name"]),
        )
        if row is not None:
            before[change["name"]] = {
                "expression": row["expression"], "evaluatedValue": row["evaluated_value"],
                "rawValue": row["raw_value"], "rawUnit": row["raw_unit"],
            }
    return before


def reconcile(
    project_id: str, execution_id: str, batch_id: str | None,
    changes: list[dict[str, Any]], receipt: dict[str, Any],
    *, before: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare the ACTUAL document state against intended vs before values
    (spec §2.2) and classify the execution honestly."""
    if before is None:
        before = _fetch_before_values(project_id, changes)

    # Re-read the actual document state through the sync path (never assumed).
    actual: dict[str, dict[str, Any]] = {}
    connector_error: str | None = None
    try:
        extraction_receipt = None
        adapter = fusion.get_adapter()
        status = adapter.status()
        if not status.get("liveFusion"):
            connector_error = "Fusion disconnected at reconciliation time."
        else:
            extraction_receipt = adapter.execute({
                "command_id": new_id("cmd"), "operation": "inspect_parameters",
                "expected_revision": "rev_000", "parameters": {},
            })
            if extraction_receipt.get("status") == "COMPLETED":
                for row in (extraction_receipt.get("result") or {}).get("rows", []):
                    if row.get("type") == "user":
                        actual[row["name"]] = {
                            "expression": row.get("expression"), "value": row.get("value"),
                        }
            else:
                connector_error = "; ".join(extraction_receipt.get("errors") or ["re-read failed"])
    except Exception as exc:  # noqa: BLE001
        connector_error = str(exc)

    per_change: list[dict[str, Any]] = []
    landed = 0
    unknown = 0
    for change in changes:
        name = change["name"]
        intended_expr = units.expression_for(change["value"], change.get("unit"))
        before_state = before.get(name) or {}
        actual_state = actual.get(name)
        if actual_state is None:
            per_change.append({"name": name, "status": "UNKNOWN",
                               "note": connector_error or "Parameter not found in re-read."})
            unknown += 1
            continue
        actual_expr = actual_state.get("expression") or ""
        if actual_expr.strip() == intended_expr.strip():
            per_change.append({"name": name, "status": "APPLIED",
                               "actual": actual_expr, "intended": intended_expr,
                               "previous": before_state.get("expression")})
            landed += 1
        elif before_state.get("expression") and actual_expr.strip() == str(before_state["expression"]).strip():
            per_change.append({"name": name, "status": "NOT_APPLIED",
                               "actual": actual_expr, "intended": intended_expr,
                               "previous": before_state.get("expression")})
        else:
            per_change.append({"name": name, "status": "DIVERGED",
                               "actual": actual_expr, "intended": intended_expr,
                               "previous": before_state.get("expression"),
                               "note": "Document value differs from both intended and before-state."})
            landed += 1  # the document DID change relative to before

    if connector_error and unknown == len(changes):
        final_state = "RECONCILIATION_REQUIRED"
    elif landed == 0:
        final_state = "FAILED_NO_CHANGE"
    elif landed == len(changes):
        final_state = "VERIFIED"
    else:
        final_state = "PARTIALLY_APPLIED"
    if final_state not in ("VERIFIED", "FAILED_NO_CHANGE") and connector_error:
        final_state = "RECONCILIATION_REQUIRED"

    transition(execution_id, final_state, batch_id=batch_id,
               note=f"reconciled: {landed}/{len(changes)} change(s) landed" +
                    (f"; connector: {connector_error}" if connector_error else ""))

    result = {
        "executionId": execution_id, "state": final_state,
        "changes": per_change, "connectorError": connector_error,
        "landed": landed, "total": len(changes),
        "reconciledAt": utc_now(),
    }
    # Keep the reconciliation outcome on the execution record for the audit trail.
    execute(
        "INSERT INTO execution_states (id, execution_id, batch_id, from_state, to_state, note, at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (new_id("est"), execution_id, batch_id, final_state, final_state,
         json.dumps(result, default=str)[:800], utc_now()),
    )
    return result


def rollback(project_id: str, execution_id: str, changes: list[dict[str, Any]],
             *, batch_id: str | None = None) -> dict[str, Any]:
    """Safe rollback (spec §2.4): restore recorded before-values through the same
    atomic execution path, recompute, re-read, verify — never claim success
    without an actual document re-read."""
    before = _fetch_before_values(project_id, changes)
    restore_changes = []
    missing = []
    for change in changes:
        state = before.get(change["name"])
        if state and state.get("expression") and state.get("evaluatedValue") is not None:
            restore_changes.append({
                "name": change["name"],
                "value": state["evaluatedValue"],
                "unit": change.get("unit") or "mm",
            })
        else:
            missing.append(change["name"])
    if missing:
        transition(execution_id, "RECONCILIATION_REQUIRED", batch_id=batch_id,
                   note=f"rollback impossible: no recorded before-state for {', '.join(missing)}")
        return {"rolledBack": False, "state": "RECONCILIATION_REQUIRED",
                "reason": f"No recorded before-state for: {', '.join(missing)}. Engineer intervention required.",
                "missing": missing}

    transition(execution_id, "EXECUTING", batch_id=batch_id, note="rollback started")
    adapter = fusion.get_adapter()
    try:
        status = adapter.status()
        live = bool(status.get("liveFusion"))
    except Exception as exc:  # noqa: BLE001
        live = False
        connector_error = str(exc)
    if not live:
        transition(execution_id, "RECONCILIATION_REQUIRED", batch_id=batch_id,
                   note=f"rollback blocked: Fusion disconnected ({locals().get('connector_error', 'unknown')})")
        return {"rolledBack": False, "state": "RECONCILIATION_REQUIRED",
                "reason": "Fusion is disconnected — rollback cannot verify the document. "
                          "The intended restore values are recorded; reconcile manually."}

    rollback_execution_id = f"{execution_id}_rb"
    receipt = adapter.execute({
        "command_id": new_id("cmd"), "operation": "update_parameters_batch",
        "expected_revision": "rev_000", "parameters": {"changes": restore_changes},
    })
    reconciliation = reconcile(project_id, rollback_execution_id, batch_id,
                               restore_changes, receipt)
    if reconciliation["state"] == "VERIFIED":
        transition(execution_id, "ROLLED_BACK", batch_id=batch_id, note="restore verified by re-read")
        # History: the rollback itself is a change
        parameters.commit_executed_changes(
            project_id,
            [{**c, "newExpression": (receipt.get("result") or {}).get("after", {}).get(c["name"], {}).get("expression"),
              "newValue": (receipt.get("result") or {}).get("after", {}).get(c["name"], {}).get("value"),
              "changedBy": "rollback"} for c in restore_changes],
            execution_id=rollback_execution_id, receipt=receipt,
            verification="Rollback restore verified by post-execution re-read.",
        )
        return {"rolledBack": True, "state": "ROLLED_BACK", "receipt": receipt,
                "reconciliation": reconciliation}
    transition(execution_id, "RECONCILIATION_REQUIRED", batch_id=batch_id,
               note=f"rollback did not verify: {reconciliation['state']}")
    return {"rolledBack": False, "state": reconciliation["state"],
            "reason": "Rollback did not verify against the actual document — engineer intervention required.",
            "reconciliation": reconciliation}
