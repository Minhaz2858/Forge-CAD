from app.auth import assert_project_access, identity_for_user, require
from app.services import knowledge, registry, state
import pytest


def test_project_state_is_isolated(fresh_db):
    from app import db as db_module
    from app.config import utc_now

    db_module.execute(
        "INSERT INTO projects (id, name, domain, description, owner, collaborators, status, fusion_state, pending_reviews, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("proj_002", "Second", "Domain", "", "M. Chen", "[]", "ACTIVE", "DISCONNECTED", 0, utc_now()),
    )
    knowledge.ingest_file("proj_001", "owner_note.txt", b"owner project content", "M. Chen")
    knowledge.ingest_file("proj_002", "other_note.txt", b"other project content", "M. Chen")

    payload = state.build_state()

    assert "proj_001" in payload["resources"]
    assert "proj_002" in payload["resources"]
    assert all(item["projectId"] == "proj_002" for item in payload["resources"]["proj_002"])
    assert all(item["projectId"] == "proj_001" for item in payload["resources"]["proj_001"])
    assert all(item["filename"] == "owner_note.txt" for item in payload["resources"]["proj_001"])


def test_cross_project_resource_query_is_blocked(fresh_db):
    results = knowledge.search("proj_002", "subframe requirements", limit=10)

    assert results == []


def test_unknown_operation_is_rejected(fresh_db):
    with pytest.raises(ValueError, match="Unknown operation"):
        registry.validate_operation("delete_everything", "1.0", {}, [])


def test_invalid_typed_quantity_is_rejected(fresh_db):
    with pytest.raises(ValueError):
        registry.validate_operation(
            "create_extrusion",
            "1.0",
            {"distance": {"value": 8, "unit": "banana", "dimension": "length"}},
            [{"entity_ref_id": "sketch_001", "required_type": "profile"}],
        )


def test_read_only_identity_cannot_write(fresh_db):
    identity = identity_for_user("usr_readonly")

    with pytest.raises(PermissionError):
        require(identity, "write")


def test_project_access_is_scoped(fresh_db):
    identity = identity_for_user("usr_owner")

    assert_project_access(identity, "proj_001")
    with pytest.raises(PermissionError):
        assert_project_access(identity, "proj_unknown")
