"""Fusion connector live bridge: a registered Fusion 360 add-in receives
typed commands and returns real receipts; without an add-in the connector
stays honestly simulated.
"""

import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.connector import ADDIN_WAIT_SECONDS, PENDING_COMMANDS, RESULTS, ADDIN, SEEN_COMMANDS, STATE, app


ENVELOPE = {
    "schema_version": "1.0",
    "command_id": "cmd_bridge_test_1",
    "batch_id": "batch_bridge",
    "idempotency_key": "idem_bridge",
    "project_id": "proj_001",
    "document_id": "doc_001",
    "expected_revision": "rev_017",
    "operation": "create_sketch",
    "operation_version": "1.0",
    "targets": [],
    "parameters": {
        "width": {"value": 250, "unit": "mm", "dimension": "length"},
        "height": {"value": 120, "unit": "mm", "dimension": "length"},
        "plane": "XY",
    },
    "plan_hash": "sha256:bridge",
    "expires_at": "2026-12-31T00:00:00Z",
}


@pytest.fixture()
def client():
    SEEN_COMMANDS.clear()
    PENDING_COMMANDS.clear()
    RESULTS.clear()
    ADDIN.clear()
    STATE["doc_001"]["revision"] = "rev_017"
    with TestClient(app) as test_client:
        yield test_client
    PENDING_COMMANDS.clear()
    RESULTS.clear()
    ADDIN.clear()


def _register_addin(client: TestClient) -> None:
    response = client.post("/ipc/v1/addin/heartbeat", json={
        "addinId": "addin_test", "fusionVersion": "test", "documents": [],
    })
    assert response.status_code == 200


def test_status_without_addin_is_honestly_simulated(client):
    payload = client.get("/ipc/v1/status").json()
    assert payload["liveFusion"] is False


def test_heartbeat_makes_connector_live(client):
    _register_addin(client)
    payload = client.get("/ipc/v1/status").json()
    assert payload["liveFusion"] is True
    assert payload["mode"] == "FUSION_ADDIN_LIVE"
    assert payload["addinId"] == "addin_test"


def test_command_is_forwarded_to_addin_and_receipt_returned(client, monkeypatch):
    monkeypatch.setattr("app.connector.ADDIN_WAIT_SECONDS", 5)
    _register_addin(client)

    holder: dict = {}

    def call():
        holder["response"] = client.post("/ipc/v1/commands", json=ENVELOPE)

    thread = threading.Thread(target=call)
    thread.start()
    time.sleep(0.4)

    pending = client.get("/ipc/v1/addin/commands").json()
    assert len(pending) == 1
    assert pending[0]["command_id"] == "cmd_bridge_test_1"

    receipt = {
        "schema_version": "1.0", "receipt_id": "rcpt_live_1", "command_id": "cmd_bridge_test_1",
        "status": "COMPLETED", "started_at": "2026-12-06T00:00:00Z", "finished_at": "2026-12-06T00:00:01Z",
        "document_revision_before": "rev_017", "document_revision_after": "rev_018",
        "created_entities": [{"entity_ref_id": "sketch_live", "entity_type": "create_sketch"}],
        "modified_entities": [], "warnings": [], "errors": [], "recovery_required": False, "liveFusion": True,
    }
    ack = client.post("/ipc/v1/addin/results", json={"command_id": "cmd_bridge_test_1", "receipt": receipt})
    assert ack.status_code == 200

    thread.join(timeout=10)
    result = holder["response"].json()
    assert result["status"] == "COMPLETED"
    assert result["liveFusion"] is True
    assert result["executionMode"] == "FUSION_ADDIN_LIVE"
    assert result["document_revision_after"] == "rev_018"
    assert "cmd_bridge_test_1" not in PENDING_COMMANDS


def test_addin_timeout_returns_failed_receipt_never_success(client, monkeypatch):
    monkeypatch.setattr("app.connector.ADDIN_WAIT_SECONDS", 1)
    _register_addin(client)

    holder: dict = {}

    def call():
        holder["response"] = client.post("/ipc/v1/commands", json=ENVELOPE)

    thread = threading.Thread(target=call)
    thread.start()
    thread.join(timeout=15)
    result = holder["response"].json()
    assert result["status"] == "FAILED"
    assert result["liveFusion"] is False
    assert result["recovery_required"] is True
    assert any("did not respond" in error for error in result["errors"])


def test_without_addin_commands_stay_simulated(client):
    response = client.post("/ipc/v1/commands", json=ENVELOPE).json()
    assert response["status"] == "COMPLETED"
    assert response["liveFusion"] is False
    assert "No Autodesk Fusion" in response["warnings"][0]


def test_dispatch_survives_partial_adapter_receipt(fresh_db):
    """Regression: a stale-revision partial payload from a live adapter must
    become an honest FAILED receipt, never crash the batch."""
    from app.services import fusion as fusion_service
    from app.auth import identity_for_user
    from app.services import agent, approval
    from app import db as db_module

    owner = identity_for_user("usr_owner")
    run = agent.start_run("proj_001", "Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset", owner)
    plan = run["plan"]

    class StaleAdapter:
        mode = "LIVE_PARTIAL_TEST"

        def status(self):
            return {"mode": self.mode, "liveFusion": True}

        def inspect(self, project_id):
            return {"mode": self.mode, "documents": [], "liveFusion": True}

        def execute(self, envelope):
            # Partial payload exactly like the old stale-revision response.
            return {"status": "FAILED", "command_id": envelope["command_id"],
                    "executionMode": self.mode, "liveFusion": False,
                    "errors": ["Document revision is stale"], "recovery_required": False}

    monkey = pytest.MonkeyPatch()
    monkey.setattr(fusion_service, "get_adapter", lambda: StaleAdapter())
    try:
        result = approval.approve_plan(plan["id"], owner)
        assert result["status"] == "FAILED"
        assert result["receipts"] and result["receipts"][0]["receipt_id"]
        assert result["receipts"][0]["errors"]
        assert db_module.fetch_one("SELECT status FROM runs WHERE id = ?", (run["id"],))["status"] == "EXECUTION_FAILED"
    finally:
        monkey.undo()
