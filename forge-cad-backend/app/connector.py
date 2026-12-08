from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import utc_now
from .services import registry

STATE: dict[str, dict[str, Any]] = {
    "doc_001": {"project_id": "proj_001", "name": "EV_Rear_Subframe_v17.f3d", "revision": "rev_017", "parameters": {"wall_thickness": "4 mm"}},
    "doc_002": {"project_id": "proj_002", "name": "PumpMount_Bracket_v03.f3d", "revision": "rev_003", "parameters": {"thickness": "8 mm"}},
}
SEEN_COMMANDS: set[str] = set()

# Live Fusion 360 add-in bridge. The add-in heartbeats, claims pending
# typed commands, executes them through the real Fusion API and posts real
# receipts back. Without a fresh heartbeat this connector stays simulated.
ADDIN: dict[str, Any] = {}
ADDIN_HEARTBEAT_TTL_SECONDS = 10.0
ADDIN_WAIT_SECONDS = 15.0
PENDING_COMMANDS: dict[str, dict[str, Any]] = {}
RESULTS: dict[str, dict[str, Any]] = {}
ADDIN_DOCS: list[dict[str, Any]] = []


@asynccontextmanager
async def lifespan(_: FastAPI):
    SEEN_COMMANDS.clear()
    yield


app = FastAPI(
    title="Forge CAD Desktop Connector",
    version="2.0.0",
    lifespan=lifespan,
    telemetry={"tracing": False, "metrics": False, "logs": False},
)


@app.exception_handler(ValueError)
async def validation_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": "INVALID_COMMAND", "detail": str(exc)})


def _next_revision(current: str) -> str:
    parts = current.rsplit("_", 1)
    if len(parts) == 2 and parts[-1].isdigit():
        return f"{parts[0]}_{int(parts[-1]) + 1:03d}"
    return "rev_001"


def _addin_live() -> bool:
    last = ADDIN.get("last_heartbeat")
    if not last:
        return False
    try:
        return (time.time() - float(last)) < ADDIN_HEARTBEAT_TTL_SECONDS
    except (TypeError, ValueError):
        return False


@app.get("/ipc/v1/status")
def status() -> dict[str, Any]:
    live = _addin_live()
    return {
        "mode": "FUSION_ADDIN_LIVE" if live else "LOOPBACK_REFERENCE_CONNECTOR",
        "state": "CONNECTED",
        "boundTo": "127.0.0.1",
        "liveFusion": live,
        "addinId": ADDIN.get("addin_id") if live else None,
        "fusionVersion": ADDIN.get("fusion_version") if live else None,
        "lastHeartbeat": ADDIN.get("last_heartbeat_iso") if live else None,
        "detail": (
            "Fusion 360 add-in is connected and executing real CAD operations."
            if live else
            "Reference connector is running. It accepts typed command envelopes but does not call Autodesk Fusion. Install the Fusion 360 add-in to go live."
        ),
        "documentCount": len(ADDIN_DOCS) if live else len(STATE),
    }


@app.get("/ipc/v1/inspect/{project_id}")
def inspect(project_id: str) -> dict[str, Any]:
    live = _addin_live()
    if live:
        documents = [doc for doc in ADDIN_DOCS if doc.get("project_id", project_id) == project_id] or ADDIN_DOCS
    else:
        documents = [value for value in STATE.values() if value["project_id"] == project_id]
    return {"mode": "FUSION_ADDIN_LIVE" if live else "LOOPBACK_REFERENCE_CONNECTOR", "liveFusion": live, "documents": documents}


@app.post("/ipc/v1/addin/heartbeat")
def addin_heartbeat(payload: dict[str, Any]) -> dict[str, Any]:
    addin_id = payload.get("addinId")
    if not addin_id:
        raise ValueError("addinId is required")
    ADDIN.clear()
    ADDIN.update({
        "addin_id": addin_id,
        "fusion_version": payload.get("fusionVersion", "unknown"),
        "last_heartbeat": time.time(),
        "last_heartbeat_iso": utc_now(),
    })
    documents = payload.get("documents")
    if isinstance(documents, list):
        ADDIN_DOCS.clear()
        ADDIN_DOCS.extend(documents)
    return {"ok": True, "pendingCommands": len(PENDING_COMMANDS)}


@app.get("/ipc/v1/addin/commands")
def addin_commands() -> list[dict[str, Any]]:
    with PENDING_LOCK:
        return [item["envelope"] for item in PENDING_COMMANDS.values()]


PENDING_LOCK = threading.Lock()


@app.post("/ipc/v1/addin/results")
def addin_results(payload: dict[str, Any]) -> dict[str, Any]:
    command_id = payload.get("command_id")
    receipt = payload.get("receipt")
    if not command_id or not isinstance(receipt, dict):
        raise ValueError("command_id and receipt are required")
    receipt.setdefault("executionMode", "FUSION_ADDIN_LIVE")
    receipt.setdefault("liveFusion", True)
    RESULTS[command_id] = receipt
    with PENDING_LOCK:
        PENDING_COMMANDS.pop(command_id, None)
    return {"ok": True}


@app.post("/ipc/v1/commands")
def execute(envelope: dict[str, Any]) -> dict[str, Any]:
    command_id = envelope.get("command_id")
    if not command_id:
        raise ValueError("command_id is required")
    if command_id in SEEN_COMMANDS or command_id in RESULTS:
        return {"status": "DUPLICATE", "command_id": command_id, "executionMode": ADDIN.get("mode", "LOOPBACK_REFERENCE_CONNECTOR"), "liveFusion": _addin_live()}
    if envelope.get("schema_version") != "1.0":
        raise ValueError("Unsupported schema_version")

    operation = envelope.get("operation", "")
    version = envelope.get("operation_version", "1.0")
    parameters = envelope.get("parameters", {})
    targets = envelope.get("targets", [])
    registry.validate_operation(operation, version, parameters, targets)

    if _addin_live():
        return _execute_via_addin(envelope, command_id)

    document_id = envelope.get("document_id", "doc_001")
    document = STATE.setdefault(document_id, {"project_id": envelope.get("project_id", "proj_001"), "name": "reference document", "revision": "rev_000", "parameters": {}})
    revision_before = envelope.get("expected_revision", document["revision"])
    # Simulated mode follows the backend plan as source of truth; real
    # staleness checking happens inside the live add-in against Fusion.
    document["revision"] = revision_before

    if operation == "update_parameter" and isinstance(parameters.get("value"), dict):
        document["parameters"][str(parameters["name"])] = f"{parameters['value']['value']} {parameters['value']['unit']}"
    document["revision"] = _next_revision(revision_before)
    SEEN_COMMANDS.add(command_id)

    return {
        "schema_version": "1.0",
        "receipt_id": f"rcpt_{command_id}",
        "command_id": command_id,
        "status": "COMPLETED",
        "executionMode": "LOOPBACK_REFERENCE_CONNECTOR",
        "started_at": utc_now(),
        "finished_at": utc_now(),
        "document_revision_before": revision_before,
        "document_revision_after": document["revision"],
        "created_entities": [{"entity_ref_id": f"ref_{command_id}", "entity_type": operation}],
        "modified_entities": [],
        "warnings": ["Reference connector only. No Autodesk Fusion document was modified."],
        "errors": [],
        "recovery_required": False,
        "liveFusion": False,
    }


def _execute_via_addin(envelope: dict[str, Any], command_id: str) -> dict[str, Any]:
    """Forward a validated envelope to the live Fusion 360 add-in and wait
    for its real receipt. A timeout is reported as FAILED with recovery
    required — never as success — because the model state is unknown.
    """
    with PENDING_LOCK:
        PENDING_COMMANDS[command_id] = {"envelope": envelope, "posted_at": time.time()}

    deadline = time.time() + ADDIN_WAIT_SECONDS
    while time.time() < deadline:
        receipt = RESULTS.pop(command_id, None)
        if receipt is not None:
            SEEN_COMMANDS.add(command_id)
            return receipt
        if not _addin_live():
            break
        time.sleep(0.15)

    with PENDING_LOCK:
        PENDING_COMMANDS.pop(command_id, None)
    return {
        "schema_version": "1.0", "receipt_id": f"rcpt_{command_id}", "command_id": command_id,
        "status": "FAILED", "executionMode": "FUSION_ADDIN_LIVE", "started_at": utc_now(), "finished_at": utc_now(),
        "document_revision_before": envelope.get("expected_revision", "rev_000"),
        "document_revision_after": envelope.get("expected_revision", "rev_000"),
        "created_entities": [], "modified_entities": [], "warnings": [],
        "errors": ["Fusion 360 add-in did not respond in time; the model state is unknown and was not modified by this command."],
        "recovery_required": True, "liveFusion": False,
    }


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "Forge CAD Desktop Connector", "ipc": "/ipc/v1/status"}
