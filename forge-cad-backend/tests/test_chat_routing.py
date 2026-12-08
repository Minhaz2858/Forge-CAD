"""NPCGE V2.1 — central-chat routing tests (spec §6, §17, §19).

MOCKED: FakeGenerationAdapter simulates Fusion. The `npcge_chat_routing` flag
is enabled per-test (dormant by default; typed plan flow is the product default).
"""

import pytest

from app.auth import identity_for_user
from app.services import agent, fusion
from app.services import cad_generation as npcge
from app.services.chat_routing import classify_engineering_request
from tests.test_npcge import FakeGenerationAdapter

OWNER = identity_for_user("usr_owner")


@pytest.fixture()
def routing_enabled(fresh_db):
    from app import db
    db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES"
               " ('npcge_chat_routing', '1')")
    yield
    db.execute("DELETE FROM settings WHERE key = 'npcge_chat_routing'")


@pytest.fixture()
def npcge_adapter():
    adapter = FakeGenerationAdapter()
    original = fusion.get_adapter
    fusion.get_adapter = lambda: adapter
    yield adapter
    fusion.get_adapter = original


# ------------------------------------------------------------ classification

def test_create_request_classifies_as_create_model():
    assert classify_engineering_request("Create a bracket.")["intent"] == "CREATE_MODEL"


def test_modify_request_classifies_as_modify_parameter():
    assert classify_engineering_request(
        "Make the bracket thicker.")["intent"] == "MODIFY_PARAMETER"


def test_add_request_classifies_as_add_feature():
    assert classify_engineering_request(
        "Add two mounting holes.")["intent"] == "ADD_FEATURE"


def test_question_never_triggers_generation():
    assert classify_engineering_request(
        "Why did the previous simulation fail?")["intent"] == "QUESTION"


def test_show_what_changed_is_inspection_not_generation():
    assert classify_engineering_request(
        "Show me what changed.")["intent"] == "INSPECT_GEOMETRY"


def test_retrieve_request_classifies_as_retrieve_model():
    assert classify_engineering_request(
        "Show me the bracket we created earlier.")["intent"] == "RETRIEVE_MODEL"


# ------------------------------------------------------------ chat generation

def _create_plate_in_chat():
    return agent.start_run(
        "proj_001",
        "Create a mounting plate 120 mm long, 80 mm wide and 8 mm thick with four 9 mm holes "
        "on a 90 x 50 mm pattern",
        OWNER)


def test_chat_create_generates_model_and_reports(routing_enabled, npcge_adapter):
    run = _create_plate_in_chat()
    assert run["runState"] == "NPCGE_COMPLETED"
    states = [e["state"] for e in agent.list_events(run["id"])]
    for expected in ("UNDERSTANDING_CHAT_REQUEST", "CLASSIFY_ENGINEERING_INTENT",
                     "GENERATE_CAD_IR", "VALIDATE_CAD_IR", "VERIFY_DOCUMENT_IDENTITY",
                     "EXECUTE_NEXT_OPERATION", "GENERATE_DESIGN_REPORT"):
        assert expected in states, f"missing {expected}"
    kinds = [m["kind"] for m in run["messages"]]
    assert "npcge_result" in kinds
    result_text = next(m["text"] for m in run["messages"] if m["kind"] == "npcge_result")
    assert "Measured volume" in result_text or "state" in result_text


def test_chat_question_keeps_typed_flow(routing_enabled, npcge_adapter):
    run = agent.start_run("proj_001", "Why did the previous simulation fail?", OWNER)
    assert run["runState"] != "NPCGE_COMPLETED"
    states = [e["state"] for e in agent.list_events(run["id"])]
    assert "CLASSIFY_ENGINEERING_INTENT" not in states


def test_followup_parameter_edit_through_chat(routing_enabled, npcge_adapter):
    _create_plate_in_chat()
    run = agent.start_run(
        "proj_001", "Change PlateThickness to 10 mm on the current design", OWNER)
    assert run["runState"] == "NPCGE_COMPLETED", run["messages"]
    result_text = next(m["text"] for m in run["messages"] if m["kind"] == "npcge_result")
    assert "PlateThickness" in result_text
    # revision recorded
    sessions = npcge.list_generation_sessions("proj_001")
    assert sessions[0]["revisionCount"] >= 1


def test_followup_feature_addition_through_chat(routing_enabled, npcge_adapter):
    _create_plate_in_chat()
    run = agent.start_run("proj_001", "Add two 6 mm mounting holes", OWNER)
    assert run["runState"] in ("NPCGE_COMPLETED", "NPCGE_REVIEW_REQUIRED"), run["messages"]
    result_text = next(m["text"] for m in run["messages"] if m["kind"] == "npcge_result")
    assert "hole" in result_text.lower() or "operations" in result_text.lower()


def test_ambiguous_model_resolution_asks(routing_enabled, npcge_adapter):
    _create_plate_in_chat()
    # a second VALID model in the same conversation ("it" cannot disambiguate)
    agent.start_run(
        "proj_001",
        "Create a mounting plate 200 mm long, 150 mm wide and 10 mm thick with six 8 mm holes "
        "on a 150 x 100 mm pattern",
        OWNER)
    run = agent.start_run("proj_001", "Make it thicker", OWNER)
    assert run["runState"] == "CLARIFICATION_REQUIRED"
    clarification = next(m["text"] for m in run["messages"] if m["kind"] == "clarification")
    assert "which model" in clarification.lower()


def test_cross_conversation_retrieval(routing_enabled, npcge_adapter):
    _create_plate_in_chat()
    run = agent.start_run(
        "proj_001", "Show me the mounting plate we created earlier.", OWNER)
    result_text = next(m["text"] for m in run["messages"] if m["kind"] == "npcge_result")
    assert "mounting plate" in result_text.lower()
    assert "engineering record" in result_text.lower() or "open" in result_text.lower()
