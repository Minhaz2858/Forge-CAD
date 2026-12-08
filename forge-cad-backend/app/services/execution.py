from __future__ import annotations

import json
from typing import Any

from .. import audit
from ..auth import Identity, require
from ..config import utc_now
from ..db import dumps, execute, fetch_all, fetch_one, loads
from ..ids import new_id
from . import fusion, impact, parameters, reconciliation, registry, verification


def _plan_from_row(row: Any) -> dict[str, Any]:
    keys = row.keys()
    return {
        "id": row["id"] if "id" in keys else row["plan_id"],
        "project_id": row["project_id"],
        "goal": row["goal"] if "goal" in keys else "",
        "batchHash": row["batch_hash"] if "batch_hash" in keys else row["hash"],
        "expectedRevision": row["expected_revision"] if "expected_revision" in keys else "",
    }


def _record_run_event(run_id: str, state: str, message: str) -> None:
    # PRD 01 §5: persist every run-state transition, including execution-time states.
    execute(
        "INSERT INTO run_events (id, run_id, state, message, at) VALUES (?, ?, ?, ?, ?)",
        (new_id("evt"), run_id, state, message, utc_now()),
    )


def _normalize_receipt(receipt: dict[str, Any], command: Any, adapter_mode: str, current_revision: str) -> dict[str, Any]:
    """Adapters (and error paths) may return partial payloads; fill in the
    fields dispatch and persistence always require so a malformed receipt
    can never crash a batch or mask the real state."""
    if not isinstance(receipt, dict):
        receipt = {}
    receipt.setdefault("schema_version", "1.0")
    receipt.setdefault("receipt_id", new_id("rcpt"))
    receipt.setdefault("command_id", command["command_id"])
    receipt.setdefault("status", "FAILED")
    receipt.setdefault("executionMode", adapter_mode)
    receipt.setdefault("started_at", utc_now())
    receipt.setdefault("finished_at", utc_now())
    receipt.setdefault("document_revision_before", current_revision)
    receipt.setdefault("document_revision_after", current_revision)
    receipt.setdefault("created_entities", [])
    receipt.setdefault("modified_entities", [])
    receipt.setdefault("warnings", [])
    receipt.setdefault("errors", [])
    receipt.setdefault("recovery_required", receipt["status"] not in {"COMPLETED", "DUPLICATE"})
    receipt.setdefault("liveFusion", False)
    return receipt


def dispatch_batch(batch_hash: str, identity: Identity) -> dict[str, Any]:
    require(identity, "write")
    batch = fetch_one("SELECT * FROM command_batches WHERE hash = ? OR id = ?", (batch_hash, batch_hash))
    if batch is None:
        raise ValueError("Command batch not found")

    existing = fetch_all("SELECT command_id FROM receipts WHERE batch_id = ?", (batch["id"],))
    if existing or batch["status"] in {"COMPLETED", "PARTIALLY_COMPLETED", "FAILED"}:
        # Reliability (spec §2.2/§2.3): a previously FAILED batch must be
        # reconciled against the ACTUAL document before any retry decision —
        # never assume the write failed.
        if batch["status"] == "FAILED" and not existing:
            failed_commands = fetch_all("SELECT * FROM commands WHERE batch_id = ? ORDER BY rowid", (batch["id"],))
            failed_changes: list[dict[str, Any]] = []
            failed_receipt: dict[str, Any] = {}
            for cmd in failed_commands:
                if cmd["operation"] == "update_parameters_batch":
                    env = loads(cmd["envelope_json"], {})
                    failed_changes = (env.get("parameters") or {}).get("changes", [])
                    prev = fetch_one("SELECT response_json FROM function_calls WHERE command_id = ?", (cmd["command_id"],))
                    if prev:
                        failed_receipt = loads(prev["response_json"], {})
            if failed_changes:
                outcome = reconciliation.reconcile(
                    batch["project_id"], f"exec_{batch['id']}", batch["id"], failed_changes, failed_receipt)
                return {"status": "RECONCILED", "outcome": outcome,
                        "note": "The batch previously reported failure. Reconciliation compared the actual "
                                "document against intended and before-values — no operation was repeated."}
        reason = (
            "Batch already dispatched; no operation was repeated."
            if existing or batch["status"] in {"COMPLETED", "PARTIALLY_COMPLETED"}
            else "A previous dispatch failed. Inspect the partial model state before any retry; blind replay is not permitted."
        )
        return {"status": "DUPLICATE", "reason": reason, "receipts": []}

    if batch["status"] != "APPROVED":
        raise ValueError("Command batch has not been approved; the approval gate blocks this write")

    plan_row = fetch_one("SELECT * FROM plans WHERE id = ?", (batch["plan_id"],))
    commands = fetch_all("SELECT * FROM commands WHERE batch_id = ? ORDER BY rowid", (batch["id"],))
    document = fetch_one("SELECT * FROM documents WHERE project_id = ?", (batch["project_id"],))
    if plan_row is not None and document is not None and document["revision"] != plan_row["expected_revision"]:
        execute("UPDATE command_batches SET status = 'STALE' WHERE hash = ?", (batch["hash"],))
        raise ValueError(
            f"Document revision {document['revision']} is stale; plan expects {plan_row['expected_revision']}. "
            "Re-inspect and create a new plan."
        )

    adapter = fusion.get_adapter()
    receipts: list[dict[str, Any]] = []
    current_revision = plan_row["expected_revision"] if plan_row else "rev_000"
    status = "COMPLETED"
    failed_index: int | None = None

    if plan_row is not None and plan_row["run_id"]:
        _record_run_event(plan_row["run_id"], "EXECUTING", f"Dispatching {len(commands)} typed command(s) through {adapter.mode}")

    execute("UPDATE command_batches SET status = 'RUNNING' WHERE hash = ?", (batch["hash"],))
    execution_id = f"exec_{batch['id']}"
    reconciliation.transition(execution_id, "EXECUTING", batch_id=batch["id"],
                              note=f"dispatching {len(commands)} command(s) through {adapter.mode}")
    for index, command in enumerate(commands):
        envelope = loads(command["envelope_json"], {})
        try:
            registry.validate_operation(command["operation"], envelope.get("operation_version", "1.0"), envelope.get("parameters", {}), envelope.get("targets", []))
            receipt = _normalize_receipt(adapter.execute(envelope), command, adapter.mode, current_revision)
            receipt["batch_id"] = batch["id"]
            current_revision = receipt.get("document_revision_after", current_revision)
            if receipt["status"] == "FAILED":
                # The adapter ran and honestly reported failure; stop dependents.
                status = "FAILED"
                failed_index = index
                receipt.setdefault("rootCause", "ADAPTER_ERROR")
        except Exception as exc:  # noqa: BLE001 - adapter failures are recorded, never silently swallowed
            status = "FAILED"
            failed_index = index
            receipt = _normalize_receipt({"errors": [str(exc)]}, command, adapter.mode, current_revision)
            receipt["batch_id"] = batch["id"]
            receipt["rootCause"] = "VALIDATION_ERROR" if isinstance(exc, ValueError) else "ADAPTER_ERROR"

        execute(
            "INSERT OR IGNORE INTO receipts (id, command_id, batch_id, status, execution_mode, started_at, finished_at, "
            "revision_before, revision_after, created_entities, modified_entities, warnings, errors, recovery_required) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                receipt["receipt_id"], command["command_id"], batch["id"], receipt["status"],
                receipt.get("executionMode", adapter.mode), receipt["started_at"], receipt["finished_at"],
                receipt.get("document_revision_before", current_revision), receipt.get("document_revision_after", current_revision),
                dumps(receipt.get("created_entities", [])), dumps(receipt.get("modified_entities", [])),
                dumps(receipt.get("warnings", [])), dumps(receipt.get("errors", [])), int(receipt.get("recovery_required", False)),
            ),
        )
        # Full observability (PRD 15 §observability): every adapter invocation
        # is logged with its request envelope and the complete receipt,
        # including the generated Fusion snippet for live calls.
        execute(
            "INSERT INTO function_calls (id, run_id, command_id, operation, request_json, response_json, ok, at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id("call"), plan_row["run_id"] if plan_row else None, command["command_id"], command["operation"],
                command["envelope_json"], dumps(receipt), int(receipt["status"] == "COMPLETED"), utc_now(),
            ),
        )
        execute("UPDATE commands SET status = ? WHERE command_id = ?", (receipt["status"], command["command_id"]))

        # Reliability (spec §2.2): reconcile EVERY parameter write against the
        # actual document — success and failure paths alike. A FAILED receipt
        # must never be read as "nothing changed".
        if command["operation"] == "update_parameters_batch":
            batch_changes = (envelope.get("parameters") or {}).get("changes", [])
            try:
                outcome = reconciliation.reconcile(
                    batch["project_id"], execution_id, batch["id"], batch_changes, receipt)
                receipt["reconciliation"] = outcome
                if outcome["state"] == "VERIFIED":
                    # All changes landed (even if the receipt claimed failure): commit
                    # the bookkeeping and recompute metrics with full scope identity.
                    after = (receipt.get("result") or {}).get("after") or {}
                    for change in batch_changes:
                        info = after.get(change["name"]) or {}
                        change["newExpression"] = info.get("expression")
                        change["newValue"] = info.get("value")
                        change["newRawValue"] = info.get("rawValue")
                        change["newRawUnit"] = info.get("rawUnit")
                    parameters.commit_executed_changes(
                        batch["project_id"], batch_changes, execution_id=command["command_id"],
                        receipt=receipt,
                        verification="Reconciled: post-execution re-read matched intended values.",
                    )
                    recompute = parameters.recompute_metrics(batch["project_id"])
                    receipt["metricsRecomputed"] = recompute
                    # ECIE §8: attach receipt + actual after-state to the persisted impact analysis.
                    analysis = fetch_one(
                        "SELECT id FROM impact_analyses WHERE project_id = ? AND change_request_id = ?",
                        (batch["project_id"], batch["plan_id"]),
                    )
                    if analysis is not None:
                        impact.attach_execution(
                            analysis["id"], approval="APPROVED", receipt=receipt,
                            actual_before=None, actual_after=after,
                            verification={"summary": "Reconciled against the live Fusion document "
                                                      "and metrics recomputed.", "measured": True},
                        )
                elif outcome["state"] in ("PARTIALLY_APPLIED", "RECONCILIATION_REQUIRED") and status == "COMPLETED":
                    status = "PARTIALLY_COMPLETED"
            except Exception as exc:  # noqa: BLE001 - reconciliation must not mask the receipt
                receipt.setdefault("warnings", []).append(f"reconciliation failed: {exc}")
        receipts.append(receipt)

        if failed_index is not None:
            # PRD 01 §14 / PRD 10 §5: a failure stops all dependent commands. Never blind-replay.
            for blocked in commands[failed_index + 1:]:
                execute("UPDATE commands SET status = 'BLOCKED' WHERE command_id = ?", (blocked["command_id"],))
            break

    if plan_row is not None and plan_row["run_id"]:
        _record_run_event(
            plan_row["run_id"], "VERIFYING",
            "Running post-execution checks; dependent commands stop on failure and results are reported honestly",
        )
        _record_run_event(
            plan_row["run_id"],
            "COMPLETED" if status == "COMPLETED" else "EXECUTION_FAILED",
            f"Batch {batch['id']} finished with status {status}; receipts and checks are recorded",
        )

    verification_run_id = new_id("vrun")
    execute(
        "INSERT INTO verification_runs (id, project_id, plan_id, batch_id, baseline_revision, candidate_revision, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            verification_run_id, batch["project_id"], batch["plan_id"], batch["id"],
            plan_row["expected_revision"] if plan_row else "rev_000", current_revision, status, utc_now(),
        ),
    )
    last_receipt = receipts[-1] if receipts else {"receipt_id": "none", "executionMode": adapter.mode, "liveFusion": False}
    checks = verification.build_checks(
        project_id=batch["project_id"], run_id=verification_run_id,
        receipt=last_receipt, plan=_plan_from_row(plan_row) if plan_row else {},
    )
    for check in checks:
        execute(
            "INSERT INTO checks (id, run_id, project_id, check_id, category, name, status, measured, unit, tolerance, method, evidence_refs, limitations) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                check["id"], verification_run_id, batch["project_id"], check["id"], check["category"], check["name"],
                check["status"], check["measured"], check["unit"], check["tolerance"], check["method"],
                dumps(check["evidenceRefs"]), dumps(check["limitations"]),
            ),
        )

    revision_id = new_id("rev")
    execute(
        "INSERT INTO revisions (id, project_id, label, lifecycle, author, timestamp, summary, changed_components, command_batch, verification, parent) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            revision_id, batch["project_id"], current_revision, "WORKING", identity.name, utc_now(),
            f"Typed command batch {batch['id']} executed through {adapter.mode}.",
            dumps([item["command_id"] for item in commands]), batch["id"], status,
            plan_row["expected_revision"] if plan_row else "—",
        ),
    )
    execute("UPDATE command_batches SET status = ? WHERE hash = ?", (status, batch["hash"]))
    execute("UPDATE documents SET revision = ?, context_fingerprint = ? WHERE project_id = ?", (current_revision, f"fp_{current_revision}", batch["project_id"]))
    audit.record(
        "COMMAND_BATCH_DISPATCHED", f"{batch['id']} · {len(receipts)} receipt(s) · {adapter.mode}",
        actor=identity.user_id, project_id=batch["project_id"], simulation_only=not bool(last_receipt.get("liveFusion")),
    )
    return {
        "status": status,
        "executionMode": adapter.mode,
        "receipts": receipts,
        "verificationRunId": verification_run_id,
        "revision": current_revision,
        "revisionId": revision_id,
        "checks": checks,
    }
