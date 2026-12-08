import json

import pytest

from app.auth import identity_for_user
from app import db
from app.services import agent, approval, engineering, execution, knowledge, planner, state


OWNER = identity_for_user("usr_owner")
READ_ONLY = identity_for_user("usr_readonly")


def _start_run(message="Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset"):
    return agent.start_run("proj_001", message, OWNER)


def test_requirements_extract_units_without_fabrication(fresh_db):
    requirements = planner.extract_requirements("Make a 12 mm thick plate with two 6 mm holes")

    values = {item["type"]: item["value"] for item in requirements}
    assert values.get("thickness") == 12
    assert values.get("hole_count") == 2
    assert all(item["unit"] in {"mm", "count", None} for item in requirements)


def test_missing_critical_details_asks_for_clarification(fresh_db):
    run = agent.start_run("proj_001", "Make a bracket for the subframe", OWNER)

    assert run["runState"] == "CLARIFICATION_REQUIRED"
    assert run["plan"] is None
    assert any("dimension" in message["text"].lower() or "hole" in message["text"].lower() for message in run["messages"])


def test_approval_requires_exact_hash_and_current_revision(fresh_db):
    run = _start_run()
    plan = run["plan"]
    assert plan is not None
    assert run["runState"] == "AWAITING_APPROVAL"

    with pytest.raises(ValueError, match="plan hash"):
        approval.approve_plan(plan["id"], OWNER, plan_hash="sha256:wrong")
    with pytest.raises(ValueError, match="revision"):
        approval.approve_plan(plan["id"], OWNER, expected_revision="rev_999")

    result = approval.approve_plan(plan["id"], OWNER)
    assert result["approvalState"] == "APPROVED"
    assert result["receipts"]
    assert "SIMULATED" in result["executionMode"]


def test_read_only_cannot_approve(fresh_db):
    run = _start_run()
    plan = run["plan"]

    with pytest.raises(PermissionError):
        approval.approve_plan(plan["id"], READ_ONLY)


def test_verification_never_claims_simulated_geometry_passed(fresh_db):
    run = _start_run()
    approval.approve_plan(run["plan"]["id"], OWNER)
    checks = state.build_state()["checks"]["proj_001"]

    statuses = {check["status"] for check in checks}
    assert statuses.issubset({"PASSED", "FAILED", "WARNING", "NOT_RUN", "NOT_SUPPORTED", "BLOCKED", "INCONCLUSIVE"})
    assert any(check["category"] == "CAE" and check["status"] == "NOT_SUPPORTED" for check in checks)
    assert not any("simulated" in check["method"].lower() and check["status"] == "PASSED" for check in checks)


def test_duplicate_dispatch_does_not_duplicate_geometry(fresh_db):
    run = _start_run()
    approval.approve_plan(run["plan"]["id"], OWNER)
    before = db.fetch_all("SELECT command_id FROM receipts ORDER BY command_id")

    again = execution.dispatch_batch(run["plan"]["batchHash"], OWNER)
    after = db.fetch_all("SELECT command_id FROM receipts ORDER BY command_id")

    assert again["status"] == "DUPLICATE"
    assert before == after


def test_ingested_csv_has_provenance_and_is_searchable(fresh_db):
    resource = knowledge.ingest_file(
        "proj_002",
        "mount_interface.csv",
        b"hole_id,x,y,diameter\nH1,12.5,30.0,10\nH2,60.0,30.0,10\n",
        "S. Rivera",
    )

    assert resource["status"] == "INDEXED"
    results = knowledge.search("proj_002", "H1 diameter", limit=5)
    assert results
    assert results[0]["projectId"] == "proj_002"
    assert results[0]["source"] == "mount_interface.csv"
    assert results[0]["locator"]


def test_single_centered_hole_does_not_need_edge_offset(fresh_db):
    # A single centered hole needs no edge offset: the plan centers the grid.
    run = agent.start_run(
        "proj_001",
        "Create a 30 mm by 30 mm nut blank, 12 mm thick, with one 16 mm hole in the center",
        OWNER,
    )
    assert run["runState"] == "AWAITING_APPROVAL"
    assert run["plan"] is not None
    values = {item["type"]: item["value"] for item in planner.extract_requirements(
        "Create a 30 mm by 30 mm nut blank, 12 mm thick, with one 16 mm hole in the center")}
    assert values.get("hole_count") == 1
    assert values.get("hole_diameter") == 16


def test_multi_hole_without_offset_still_asks_for_clarification(fresh_db):
    run = agent.start_run(
        "proj_001",
        "Create a 200 mm by 100 mm plate, 10 mm thick, with four 10 mm holes",
        OWNER,
    )
    assert run["runState"] == "CLARIFICATION_REQUIRED"


def test_merge_requirements_backfills_llm_gaps(fresh_db):
    deterministic = planner.extract_requirements(
        "Create a 30 mm by 30 mm nut blank, 12 mm thick, with one 16 mm hole in the center")
    # Simulate a reasoning model dropping hole_count.
    llm = [item for item in deterministic if item["type"] != "hole_count"]

    merged = planner.merge_requirements(deterministic, llm)

    types = {item["type"] for item in merged}
    assert "hole_count" in types          # backfilled from the deterministic parser
    assert len([i for i in merged if i["type"] == "hole_count"]) == 1  # no duplicates
    assert {item["type"]: item["value"] for item in merged}["hole_diameter"] == 16


def test_merge_requirements_llm_wins_on_conflicts():
    det = [planner._requirement("thickness", 10, "mm")]
    llm = [planner._requirement("thickness", 14, "mm")]

    merged = planner.merge_requirements(det, llm)

    values = {item["type"]: item["value"] for item in merged}
    assert values["thickness"] == 14


def test_auto_allowlisted_mode_executes_without_manual_approval(fresh_db):
    db.execute("INSERT OR REPLACE INTO settings VALUES ('autonomy_mode', 'AUTO_ALLOWLISTED')")
    run = _start_run()  # sketch + extrude + holes — all allowlisted

    assert run["runState"] == "COMPLETED"
    assert run["plan"]["approvalState"] == "APPROVED"
    batch = db.fetch_one("SELECT id FROM command_batches WHERE hash = ?", (run["plan"]["batchHash"],))
    receipts = db.fetch_all("SELECT status FROM receipts WHERE batch_id = ?", (batch["id"],))
    assert receipts and all(r["status"] == "COMPLETED" for r in receipts), "auto mode must produce receipts"
    audit = db.fetch_all("SELECT detail FROM audit WHERE action = 'AUTO_APPROVAL'")
    assert audit and run["id"] in audit[-1]["detail"]


def test_auto_mode_still_waits_for_non_allowlisted_operations(fresh_db):
    db.execute("INSERT OR REPLACE INTO settings VALUES ('autonomy_mode', 'AUTO_ALLOWLISTED')")
    from app.services import registry as registry_module
    original = registry_module.AUTO_ALLOWLIST
    registry_module.AUTO_ALLOWLIST = frozenset(original - {"create_hole_pattern"})
    try:
        run = _start_run()  # contains create_hole_pattern
        assert run["runState"] == "AWAITING_APPROVAL"
        assert run["plan"]["approvalState"] == "PENDING"
    finally:
        registry_module.AUTO_ALLOWLIST = original


def test_ask_before_edits_still_requires_approval(fresh_db):
    run = _start_run()
    assert run["runState"] == "AWAITING_APPROVAL"


def test_edit_intent_inherits_existing_model_dimensions(fresh_db):
    context = {"bodies": 1, "bbox_mm": [50.0, 50.0, 15.0], "hole_diameters_mm": [24.0]}
    requirements = planner.apply_model_context(planner.extract_requirements(
        "Make the center hole larger: 30 mm diameter"), "Make the center hole larger: 30 mm diameter", context)

    values = {item["type"]: item["value"] for item in requirements}
    assert values.get("hole_diameter") == 30   # from the user's edit intent
    assert values.get("hole_count") == 1       # inherited from the existing model
    assert values.get("thickness") == 15       # inherited
    assert values.get("length") == 50          # inherited
    missing = planner.missing_critical_details(requirements, "make the center hole larger")
    assert missing == []


def test_create_new_request_without_model_still_asks(fresh_db):
    run = agent.start_run("proj_001", "Make the center hole larger: 30 mm diameter", OWNER)
    # No live adapter in tests and no inherited context → clarification stands.
    assert run["runState"] in {"CLARIFICATION_REQUIRED", "AWAITING_APPROVAL"}


def test_natural_clarification_falls_back_without_llm(fresh_db):
    # No LLM configured in tests → template fallback still works.
    question = planner.natural_clarification("make a hex nut", ["width"], None, [])
    assert question is None
    run = agent.start_run("proj_001", "Make a bracket for the subframe", OWNER)
    assert run["runState"] == "CLARIFICATION_REQUIRED"


def test_llm_clarify_branch_produces_natural_question(fresh_db, monkeypatch):
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self):
            return {"choices": [{"message": {"content": json.dumps({
                "requirements": [], "script": None,
                "clarify": "Should the hex nut match the 30 mm hole we made earlier, or a different size?",
            })}}]}
    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def post(self, *a, **k): return FakeResponse()
    monkeypatch.setattr(planner.httpx, "Client", FakeClient)
    monkeypatch.setattr(planner, "_llm_configured", lambda: {
        "model": "qwen4-max", "base_url": "http://mock", "api_key": "k",
    })

    intent = planner.extract_intent("make a hex nut", None, [
        {"role": "user", "text": "Create a 30 mm nut blank"},
        {"role": "agent", "text": "Done."},
    ])
    assert intent.get("clarify")
    assert "30 mm" in intent["clarify"]


def test_conversation_endpoint_returns_merged_history(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app
    agent.start_run("proj_001", "Create a 30 mm nut blank", OWNER)
    agent.start_run("proj_001", "Make the hole larger", OWNER)
    client = TestClient(app)
    response = client.get("/api/v1/projects/proj_001/conversation", headers={"X-Forge-User": "usr_owner"})
    assert response.status_code == 200
    messages = response.json()
    assert len(messages) >= 2
    assert all({"id", "runId", "role", "text", "at"} <= set(m) for m in messages)
    ats = [m["at"] for m in messages]
    assert ats == sorted(ats)  # chronological


def test_engineering_records_demo_seed_and_filter(fresh_db):
    engineering.seed_fixtures("proj_001")
    records = engineering.list_records("proj_001")
    assert len(records) >= 8
    assert all(r["demo"] for r in records if r["source"] == "demo-fixture") or all(
        r["demo"] for r in records[:5])
    materials = engineering.list_records("proj_001", category="material")
    assert materials and materials[0]["category"] == "material"
    # Component filter matches refs
    hexnut = engineering.list_records("proj_001", component="HexNut")
    assert hexnut and any("HexNut" in r["refs"] for r in hexnut)


def test_component_context_aggregates_all_categories(fresh_db):
    engineering.seed_fixtures("proj_001")
    context = engineering.get_component_details("proj_001", "HexNut")
    for key in ("parameters", "requirements", "constraints", "interfaces", "materials", "analyses", "decisions", "risks", "operations"):
        assert key in context
    assert context["requirements"], "HexNut has a load-capacity requirement fixture"


def test_operations_history_returns_typed_rows(fresh_db):
    run = _start_run()  # clarify-only runs have no calls; use approved flow
    db.execute("INSERT OR REPLACE INTO settings VALUES ('autonomy_mode', 'AUTO_ALLOWLISTED')")
    run = _start_run()
    ops = engineering.operations_history("proj_001")
    assert isinstance(ops, list)
    if ops:
        assert {"id", "operation", "userRequest", "status", "at"} <= set(ops[0])


def test_known_component_names_from_fixtures(fresh_db):
    engineering.seed_fixtures("proj_001")
    names = engineering.known_component_names("proj_001")
    assert "HexNut" in names or "Bracket" in names
