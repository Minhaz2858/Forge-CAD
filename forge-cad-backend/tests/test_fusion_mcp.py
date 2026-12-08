"""Tests for the FusionMCP bridge adapter.

The installed FusionMCP add-in speaks raw TCP: one JSON line in
({"id", "code"}), the code runs on Fusion's main thread, one JSON line out
({"id", "result": <stdout>, "error": <traceback|null>}).
"""

import json
import socket
import threading

import pytest

from app.services import fusion


class FakeFusionBridge:
    """Raw-TCP fake of the FusionMCP add-in server."""

    def __init__(self):
        self.received_code: list[str] = []
        self.stderr_mode: str | None = None

    def start(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(8)
        port = server.getsockname()[1]
        thread = threading.Thread(target=self._serve, args=(server,), daemon=True)
        thread.start()
        return port

    def _serve(self, server):
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            data = b""
            while b"\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                data += chunk
            request = json.loads(data.decode("utf-8"))
            self.received_code.append(request.get("code", ""))
            if self.stderr_mode == "exception":
                response = {"id": request.get("id"), "result": "", "error": "RuntimeError: simulated Fusion failure"}
            elif self.stderr_mode == "nonjson":
                response = {"id": request.get("id"), "result": "plain text output", "error": None}
            elif self.stderr_mode == "snippet_error":
                response = {"id": request.get("id"), "result": json.dumps({"error": "geometry rejected"}), "error": None}
            else:
                response = {"id": request.get("id"),
                            "result": json.dumps({"ok": True, "document": "part_v1.f3d", "bodies": 1}),
                            "error": None}
            conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
        finally:
            conn.close()


@pytest.fixture()
def bridge():
    fake = FakeFusionBridge()
    port = fake.start()
    yield fake, port


def _clear_cache():
    fusion._MCP_PROBE_CACHE.clear()


def test_status_probes_the_bridge_and_reports_live(bridge):
    fake, port = bridge
    _clear_cache()
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", port)

    status = adapter.status()

    assert status["liveFusion"] is True
    assert status["mode"] == "FUSION_MCP_LIVE"
    assert status["activeDocument"] == "part_v1.f3d"
    assert "app.version" in fake.received_code[0]
    _clear_cache()


def test_execute_sends_snippet_and_returns_live_receipt(bridge):
    fake, port = bridge
    _clear_cache()
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", port)

    receipt = adapter.execute({
        "schema_version": "1.0", "command_id": "cmd_live_1", "batch_id": "b", "idempotency_key": "i",
        "project_id": "proj_001", "document_id": "doc_001", "expected_revision": "rev_000",
        "operation": "create_sketch", "operation_version": "1.0", "targets": [],
        "parameters": {"width": {"value": 250, "unit": "mm", "dimension": "length"},
                       "height": {"value": 120, "unit": "mm", "dimension": "length"}, "plane": "XY"},
        "plan_hash": "h", "expires_at": "e",
    })

    assert receipt["status"] == "COMPLETED"
    assert receipt["liveFusion"] is True
    assert receipt["executionMode"] == "FUSION_MCP_LIVE"
    assert receipt["document_revision_after"] == "rev_001"
    code = fake.received_code[-1]
    assert "_root.sketches.add" in code
    assert "250" in code  # millimetres converted in-snippet
    _clear_cache()


def test_fusion_side_exception_becomes_failed_receipt(bridge):
    fake, port = bridge
    fake.stderr_mode = "exception"
    _clear_cache()
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", port)

    receipt = adapter.execute(_envelope("create_sketch"))

    assert receipt["status"] == "FAILED"
    assert receipt["liveFusion"] is True
    assert receipt["recovery_required"] is True
    assert any("simulated Fusion failure" in error for error in receipt["errors"])
    _clear_cache()


def test_snippet_reported_error_becomes_failed_receipt(bridge):
    fake, port = bridge
    fake.stderr_mode = "snippet_error"
    _clear_cache()
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", port)

    receipt = adapter.execute(_envelope("create_fillet"))

    assert receipt["status"] == "FAILED"
    assert any("geometry rejected" in error for error in receipt["errors"])
    _clear_cache()


def test_non_json_output_becomes_failed_receipt(bridge):
    fake, port = bridge
    fake.stderr_mode = "nonjson"
    _clear_cache()
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", port)

    receipt = adapter.execute(_envelope("inspect_geometry"))

    assert receipt["status"] == "FAILED"
    assert any("non-JSON" in error for error in receipt["errors"])
    _clear_cache()


def _envelope(operation):
    return {
        "schema_version": "1.0", "command_id": "cmd_live_x", "batch_id": "b", "idempotency_key": "i",
        "project_id": "proj_001", "document_id": "doc_001", "expected_revision": "rev_000",
        "operation": operation, "operation_version": "1.0", "targets": [],
        "parameters": {"radius": {"value": 3, "unit": "mm", "dimension": "length"}} if operation == "create_fillet" else {},
        "plan_hash": "h", "expires_at": "e",
    }


def test_get_adapter_prefers_live_bridge(monkeypatch, bridge):
    _fake, port = bridge
    _clear_cache()
    monkeypatch.delenv("FORGE_FUSION_IPC_URL", raising=False)
    monkeypatch.delenv("FORGE_FUSION_MCP_URL", raising=False)
    monkeypatch.setattr(fusion, "_mcp_endpoint", lambda: ("127.0.0.1", port))

    adapter = fusion.get_adapter()
    assert isinstance(adapter, fusion.FusionMcpBridgeAdapter)
    _clear_cache()


def test_get_adapter_falls_back_when_bridge_down(monkeypatch):
    _clear_cache()
    monkeypatch.delenv("FORGE_FUSION_IPC_URL", raising=False)
    monkeypatch.delenv("FORGE_FUSION_MCP_URL", raising=False)
    # Point at a port with no listener (the real bridge may be live on 9876).
    monkeypatch.setattr(fusion, "_mcp_endpoint", lambda: ("127.0.0.1", 1))
    adapter = fusion.get_adapter()
    assert isinstance(adapter, fusion.SimulatedFusionAdapter)
    _clear_cache()


def test_single_hole_centers_when_offset_collapses_interior():
    """Regression: edge_offset larger than the blank must center the hole,
    not push the circle outside the body."""
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", 9876)
    code = adapter._snippet_body(json.dumps({
        "hole_count": {"value": 1, "unit": "count"},
        "hole_diameter": {"value": 16, "unit": "mm", "dimension": "length"},
        "edge_offset": {"value": 20, "unit": "mm", "dimension": "length"},
    }), "create_hole_pattern")

    assert "(_min_x + _max_x) / 2.0" in code
    assert "exceeds the body dimensions" in code


def test_script_validation_blocks_dangerous_code():
    adapter = fusion.FusionMcpBridgeAdapter("127.0.0.1", 9876)
    for bad in ["import os", "open('/tmp/x','w')", "eval('1+1')", "__import__('sys')", "subprocess.run('ls')"]:
        with pytest.raises(ValueError):
            adapter._validate_script(bad)
    adapter._validate_script("print('hello')")  # clean code passes


def test_fusion_script_operation_not_auto_allowlisted():
    from app.services import registry
    assert "fusion_script" not in registry.AUTO_ALLOWLIST
    assert "fusion_api_probe" in registry.AUTO_ALLOWLIST
    assert registry.OPERATIONS["fusion_script"]["risk_tier"] == 3


def test_script_plan_builds_and_validates():
    from app.services import planner, registry
    script = {"purpose": "Create a hex nut profile", "code": "print(json.dumps({'done': True}))"}
    plan = planner.build_script_plan(
        project_id="proj_001", message="make a hex nut",
        script=script, document={"id": "doc_001", "name": "Untitled", "revision": "rev_000"},
        selected_node_id=None, requirements=[],
    )
    assert plan["riskTier"] == 3
    assert plan["operations"][0]["operation"] == "fusion_script"
    assert len(plan["commands"]) == 1
    envelope = plan["commands"][0]["envelope"]
    registry.validate_operation(envelope["operation"], envelope["operation_version"], envelope["parameters"], envelope["targets"])
