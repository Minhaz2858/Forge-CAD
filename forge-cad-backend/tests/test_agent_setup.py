"""Tests for completing the AI agent setup against PRD 01 and PRD 10.

Covers: LOOP-001 goal contracts, persisted run transitions (PRD 01 §5),
failure isolation for dependent commands (PRD 01 §14, PRD 10 §5),
dispatch-time hooks (LOOP-008), requirement schema completion (PRD 01 §6),
plan payload completion (PRD 01 §8), run traceability (PRD 01 §15) and the
CAD analysis tool group (PRD 01 §10).
"""

import pytest

from app.auth import identity_for_user
from app import db
from app.services import agent, approval, execution, fusion, planner, registry


OWNER = identity_for_user("usr_owner")


def _start_run(message="Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset"):
    return agent.start_run("proj_001", message, OWNER)


def test_goal_contract_created_and_persisted_for_every_run(fresh_db):
    run = _start_run()

    contract = run["goalContract"]
    assert contract is not None
    assert contract["goalId"]
    assert contract["runId"] == run["id"]
    assert contract["requester"] == OWNER.user_id
    assert contract["riskTier"] >= 1
    assert contract["budgets"]["maxToolCalls"] >= 1
    assert contract["stopConditions"]
    assert contract["escalationConditions"]
    assert contract["inScope"]
    row = db.fetch_one("SELECT contract_json FROM goal_contracts WHERE run_id = ?", (run["id"],))
    assert row is not None


def test_requirements_carry_confirmation_and_material_extraction(fresh_db):
    requirements = planner.extract_requirements("Make a 12 mm thick aluminum 6061 plate with two 6 mm holes")

    assert all("confirmation" in item for item in requirements)
    materials = [item for item in requirements if item["type"] == "material"]
    assert materials and "aluminum" in materials[0]["value"].lower()


def test_plan_contains_expected_changes_and_deliverables(fresh_db):
    plan = _start_run()["plan"]

    assert plan["expectedChanges"]
    assert plan["deliverables"]


def test_run_payload_carries_agent_meta_traceability(fresh_db):
    run = _start_run()

    meta = run["agentMeta"]
    assert meta["plannerVersion"]
    assert meta["registryVersion"]
    assert meta["connectorMode"]
    assert meta["evidenceCount"] >= 0


def test_every_run_transition_is_persisted(fresh_db):
    run = _start_run()
    approval.approve_plan(run["plan"]["id"], OWNER)

    states = [
        row["state"]
        for row in db.fetch_all("SELECT state FROM run_events WHERE run_id = ? ORDER BY rowid", (run["id"],))
    ]
    for required in (
        "RECEIVED", "UNDERSTANDING", "INSPECTING_CONTEXT", "RETRIEVING_EVIDENCE",
        "PLANNING", "PLAN_VALIDATION", "AWAITING_APPROVAL", "APPROVED",
        "EXECUTING", "VERIFYING", "COMPLETED",
    ):
        assert required in states, f"missing transition: {required}"


def test_failure_stops_dependent_commands_and_classifies_root_cause(fresh_db, monkeypatch):
    run = _start_run()
    plan = run["plan"]
    assert len(plan["operations"]) >= 2

    simulated = fusion.SimulatedFusionAdapter()

    class FailingAdapter(fusion.SimulatedFusionAdapter):
        calls = 0

        def execute(self, envelope):  # noqa: D102 - test double
            FailingAdapter.calls += 1
            if FailingAdapter.calls == 2:
                raise RuntimeError("adapter exploded mid-batch")
            return simulated.execute(envelope)

    monkeypatch.setattr(fusion, "get_adapter", lambda: FailingAdapter())

    result = approval.approve_plan(plan["id"], OWNER)

    assert result["status"] == "FAILED"
    failed = [receipt for receipt in result["receipts"] if receipt["status"] == "FAILED"]
    assert failed and failed[0]["rootCause"]
    batch_id = result["receipts"][0]["batch_id"]
    statuses = {row["status"] for row in db.fetch_all("SELECT status FROM commands WHERE batch_id = ?", (batch_id,))}
    assert "BLOCKED" in statuses
    run_state = agent.get_run(run["id"])["runState"]
    assert run_state == "EXECUTION_FAILED"


def test_unapproved_batch_dispatch_is_refused(fresh_db):
    run = _start_run()

    with pytest.raises(ValueError, match="not been approved"):
        execution.dispatch_batch(run["plan"]["batchHash"], OWNER)
    assert db.fetch_all("SELECT * FROM receipts") == []


def test_dispatch_revalidates_document_revision_before_write(fresh_db):
    run = _start_run()
    plan = run["plan"]

    # Give the project a real document row, then simulate an external revision change.
    from app.config import utc_now
    db.execute(
        "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("doc_test_001", "proj_001", "isolated_test_part.f3d", "rev_000", "Part design", "mm / kg / deg", "fp_test", ""),
    )
    db.execute("UPDATE command_batches SET status = 'APPROVED' WHERE hash = ?", (plan["batchHash"],))
    db.execute("UPDATE documents SET revision = 'rev_042' WHERE project_id = 'proj_001'")

    with pytest.raises(ValueError, match="stale"):
        execution.dispatch_batch(plan["batchHash"], OWNER)
    assert db.fetch_all("SELECT * FROM receipts") == []


def test_cad_analysis_tool_group_is_registered_and_typed(fresh_db):
    inventory = registry.tool_inventory()
    names = {item["name"] for item in inventory}
    assert {"mass_properties", "measure_geometry"} <= names

    registry.validate_operation("mass_properties", "1.0", {"body": "body_001"}, [])
    registry.validate_operation("measure_geometry", "1.0", {"subject": "body_001", "metric": "distance"}, [])
    with pytest.raises(ValueError):
        registry.validate_operation("mass_properties", "1.0", {}, [])
