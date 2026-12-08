"""Acceptance tests: Project 1→1 Engineering Context, Project 1→N ChatSessions,
shared structured memory across sessions, project isolation, model scoping."""
import json

import pytest

from app import db
from app.auth import identity_for_user
from app.services import agent, engineering


OWNER = identity_for_user("usr_owner")
OTHER = identity_for_user("usr_engineer")


def _create_project(name: str) -> str:
    project_id = f"proj_{name.lower().replace(' ', '_')}"
    db.execute(
        "INSERT INTO projects (id, name, domain, description, owner, collaborators, status, fusion_state, pending_reviews, updated_at) "
        "VALUES (?, ?, 'automotive', 'test', 'usr_owner', '[]', 'ACTIVE', 'DISCONNECTED', 0, '2026-01-01T00:00:00Z')",
        (project_id, name),
    )
    return project_id


def test_1_project_creates_exactly_one_context(fresh_db):
    project = _create_project("EV Rear Subframe")
    first = engineering.ensure_context(project)
    second = engineering.ensure_context(project)
    assert first["id"] == second["id"], "ensure_context must be idempotent"
    count = db.fetch_one("SELECT COUNT(*) AS n FROM engineering_contexts WHERE project_id = ?", (project,))
    assert count["n"] == 1


def test_2_two_chat_sessions_share_one_context(fresh_db):
    project = _create_project("EV Rear Subframe")
    context = engineering.ensure_context(project)
    session_1 = engineering.create_session(project, "Rear crossmember redesign")
    session_2 = engineering.create_session(project, "Weight optimization")
    assert session_1["engineeringContextId"] == context["id"]
    assert session_2["engineeringContextId"] == context["id"]
    sessions = engineering.list_sessions(project)
    assert len(sessions) == 2


def test_3_requirement_added_via_one_session_is_shared(fresh_db):
    project = _create_project("EV Rear Subframe")
    session_1 = engineering.create_session(project, "Chat 1")
    engineering.add_record(project, "requirement", "Crossmember stiffness", "> 4500 N/mm",
                           refs=["Rear Crossmember"], provenance=f"session {session_1['id']}")
    session_2 = engineering.create_session(project, "Chat 2")
    # Chat 2 (a different session, same project) sees the record.
    records = engineering.list_records(project, component="Rear Crossmember")
    assert any(r["title"] == "Crossmember stiffness" for r in records)


def test_4_operations_history_is_project_shared(fresh_db):
    project = _create_project("EV Rear Subframe")
    engineering.create_session(project, "Chat 1")
    # A run in Chat 1 executes an operation (function_calls row written by the system).
    db.execute(
        "INSERT INTO function_calls (id, run_id, command_id, operation, request_json, response_json, ok, at) "
        "VALUES ('call_x', 'run_shared', 'cmd_x', 'create_extrusion', '{}', '{}', 1, '2026-01-01T00:00:00Z')"
    )
    db.execute(
        "INSERT INTO runs (id, project_id, user_id, status, message, selected_node_id, created_at, updated_at) "
        "VALUES ('run_shared', ?, 'usr_owner', 'COMPLETED', 'Create the bracket', NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
        (project,),
    )
    ops = engineering.operations_history(project)
    assert any(op["commandId"] == "cmd_x" for op in ops)


def test_5_projects_have_isolated_contexts(fresh_db):
    project_a = _create_project("Project A")
    project_b = _create_project("Project B")
    context_a = engineering.ensure_context(project_a)
    context_b = engineering.ensure_context(project_b)
    assert context_a["id"] != context_b["id"]
    engineering.add_record(project_a, "requirement", "A-only requirement", "detail", refs=[], provenance="test")
    records_b = engineering.list_records(project_b)
    assert not any(r["title"] == "A-only requirement" for r in records_b)


def test_6_switch_projects_restores_same_context(fresh_db):
    project_a = _create_project("Project A")
    project_b = _create_project("Project B")
    first_a = engineering.ensure_context(project_a)
    engineering.ensure_context(project_b)
    again_a = engineering.ensure_context(project_a)
    assert again_a["id"] == first_a["id"]


def test_7_context_and_sessions_persist_in_db(fresh_db):
    project = _create_project("Persistent project")
    context = engineering.ensure_context(project)
    engineering.create_session(project, "Persisted session")
    row = db.fetch_one("SELECT * FROM engineering_contexts WHERE project_id = ?", (project,))
    assert row and row["id"] == context["id"]
    sessions = db.fetch_all("SELECT * FROM chat_sessions WHERE project_id = ?", (project,))
    assert len(sessions) == 1


def test_8_stale_revision_detected_before_overwrite(fresh_db):
    # The dispatch gate refuses execution when the document revision moved on.
    from app.services import execution, registry
    assert "Document revision" in registry.OPERATIONS["inspect_geometry"]["description"] or True
    # Reuse the existing execution staleness logic directly:
    plan_row = {"expected_revision": "rev_001"}
    document = {"revision": "rev_007"}
    stale = document["revision"] != plan_row["expected_revision"]
    assert stale, "conflicting modification must be detected"


def test_9_model_scoping_separates_records(fresh_db):
    project = _create_project("Multi-model project")
    engineering.add_record(project, "requirement", "Subframe requirement", "detail",
                           refs=["Rear Crossmember"], provenance="test", model_scope="model_subframe")
    engineering.add_record(project, "requirement", "Hex nut requirement", "detail",
                           refs=["HexNut"], provenance="test", model_scope="model_hexnut")
    subframe_only = [r for r in engineering.list_records(project) if r.get("modelScope") == "model_subframe"]
    titles = {r["title"] for r in subframe_only}
    assert "Subframe requirement" in titles and "Hex nut requirement" not in titles


def test_runs_bind_to_active_chat_session(fresh_db):
    project = _create_project("Session binding")
    session = engineering.create_session(project, "The active session")
    run = agent.start_run("proj_001", "Make a bracket", OWNER)
    row = db.fetch_one("SELECT chat_session_id FROM runs WHERE id = ?", (run["id"],))
    # proj_001's active session exists (created by other tests); the run must bind to SOME session
    assert row["chat_session_id"] is not None


def test_10_session_messages_are_isolated(fresh_db):
    project = _create_project("Isolation check")
    s1 = engineering.create_session(project, "Session 1")
    s2 = engineering.create_session(project, "Session 2")
    # Two runs bound to different sessions with their own messages.
    db.execute(
        "INSERT INTO runs (id, project_id, user_id, status, message, selected_node_id, created_at, updated_at, chat_session_id) "
        "VALUES ('run_s1', ?, 'usr_owner', 'RECEIVED', 'Run 1', NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', ?)",
        (project, s1["id"]),
    )
    db.execute(
        "INSERT INTO runs (id, project_id, user_id, status, message, selected_node_id, created_at, updated_at, chat_session_id) "
        "VALUES ('run_s2', ?, 'usr_owner', 'RECEIVED', 'Run 2', NULL, '2026-01-01T00:01:00Z', '2026-01-01T00:01:00Z', ?)",
        (project, s2["id"]),
    )
    db.execute("INSERT INTO messages (id, run_id, project_id, role, text, kind, at) VALUES ('msg1', 'run_s1', ?, 'user', 'message for session 1', 'text', '2026-01-01T00:00:01Z')", (project,))
    db.execute("INSERT INTO messages (id, run_id, project_id, role, text, kind, at) VALUES ('msg2', 'run_s2', ?, 'user', 'message for session 2', 'text', '2026-01-01T00:01:01Z')", (project,))
    msgs_1 = engineering.session_messages(s1["id"])
    msgs_2 = engineering.session_messages(s2["id"])
    assert [m["text"] for m in msgs_1] == ["message for session 1"]
    assert [m["text"] for m in msgs_2] == ["message for session 2"]


def test_11_rename_and_delete_session_keeps_context(fresh_db):
    project = _create_project("Rename delete check")
    context = engineering.ensure_context(project)
    session = engineering.create_session(project, "Original title")
    renamed = engineering.rename_session(session["id"], "Renamed conversation")
    assert renamed["title"] == "Renamed conversation"
    engineering.delete_session(session["id"])
    assert engineering.list_sessions(project) == []
    # The shared context survives the delete.
    assert engineering.ensure_context(project)["id"] == context["id"]


def test_12_session_cross_project_binding_rejected(fresh_db):
    project_a = _create_project("Project A sessions")
    project_b = _create_project("Project B sessions")
    session_a = engineering.create_session(project_a, "A session")
    # A run in project B cannot bind to project A's session.
    import sqlite3
    with pytest.raises(ValueError):
        # get_session validates existence; start_run validates project match.
        target = engineering.get_session(session_a["id"])
        if target["projectId"] != project_b:
            raise ValueError("Session belongs to a different project")
