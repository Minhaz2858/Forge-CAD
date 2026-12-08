from fastapi.testclient import TestClient


def test_loopback_connector_is_idempotent(fresh_db):
    from app.connector import SEEN_COMMANDS, STATE, app

    # Reset shared connector state so this test is order-independent.
    SEEN_COMMANDS.clear()
    STATE["doc_001"]["revision"] = "rev_017"

    client = TestClient(app)
    status = client.get("/ipc/v1/status").json()
    assert status["liveFusion"] is False
    assert status["boundTo"] == "127.0.0.1"

    envelope = {
        "schema_version": "1.0",
        "command_id": "cmd_connector_test",
        "project_id": "proj_001",
        "document_id": "doc_001",
        "expected_revision": "rev_017",
        "operation": "update_parameter",
        "operation_version": "1.0",
        "targets": [],
        "parameters": {"name": "wall_thickness", "value": {"value": 4, "unit": "mm", "dimension": "length"}, "unit": "mm", "dimension": "length"},
    }
    first = client.post("/ipc/v1/commands", json=envelope)
    second = client.post("/ipc/v1/commands", json=envelope)

    assert first.status_code == 200
    assert first.json()["status"] == "COMPLETED"
    assert second.json()["status"] == "DUPLICATE"
