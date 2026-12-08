"""Forge CAD Bridge — Autodesk Fusion 360 add-in.

Connects the live Fusion session to the Forge CAD desktop connector
(default http://127.0.0.1:8787). The add-in heartbeats, claims pending
typed command envelopes, executes them through the real Fusion API and
posts real receipts back to the connector.

Install: copy this ForgeBridge folder into
  macOS:   ~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/
  Windows: %APPDATA%\\Autodesk\\Autodesk Fusion 360\\API\\AddIns\\
Then in Fusion: Utilities > Add-Ins > Scripts and Add-Ins > Add-Ins tab >
ForgeBridge > Run. Stop it with the same dialog (or the stop button).

Fusion stores lengths internally in centimetres; all typed millimetre
parameters are converted here so plans stay in engineering units.
"""

import json
import math
import os
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timezone

CONNECTOR_URL = os.environ.get("FORGE_CONNECTOR_URL", "http://127.0.0.1:8787").rstrip("/")
POLL_INTERVAL_SECONDS = 1.0

# Module-level execution state; single add-in instance per Fusion session.
_stop = threading.Event()
_thread = None
_revision = None          # local mirror of the document revision chain
_last_sketch = None       # adsk sketch of the base profile
_last_body = None         # adsk body produced by the last extrusion
_last_size_mm = (250.0, 120.0)
_last_thickness_cm = 0.8


def run(context):
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True)
    _thread.start()


def stop(context):
    global _thread
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=5)
        _thread = None


# ---------------------------------------------------------------- helpers

def _mm(value):
    """Millimetres to Fusion's internal centimetres."""
    return float(value) / 10.0


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _request(method, path, payload=None, timeout=8):
    url = CONNECTOR_URL + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _app():
    import adsk.core
    return adsk.core.Application.get()


def _design():
    import adsk.fusion
    return adsk.fusion.Design.cast(_app().activeProduct)


def _root():
    return _design().rootComponent


def _units_manager():
    return _design().unitsManager


def _value_input(value_cm):
    import adsk.core
    return adsk.core.ValueInput.createByReal(value_cm)


def _bump_revision(current):
    parts = current.rsplit("_", 1)
    if len(parts) == 2 and parts[-1].isdigit():
        return "{}_{:03d}".format(parts[0], int(parts[-1]) + 1)
    return "rev_001"


def _document_snapshot():
    """Best-effort identity of the active document for the heartbeat."""
    try:
        design = _design()
        if design is None:
            return []
        document = _app().activeDocument
        return [{
            "id": document.name,
            "project_id": "live",
            "name": document.name,
            "revision": _revision or "rev_000",
            "parameters": {},
        }]
    except Exception:  # noqa: BLE001 - heartbeat must never break the loop
        return []


# ------------------------------------------------------- typed operations

def _plane_for(name):
    root = _root()
    return {
        "XY": root.xYPlane,
        "XZ": root.xZPlane,
        "YZ": root.yZPlane,
    }.get(str(name).upper(), root.xYPlane)


def op_create_sketch(parameters, targets):
    global _last_sketch, _last_size_mm
    width = parameters["width"]["value"]
    height = parameters["height"]["value"]
    sketch = _root().sketches.add(_plane_for(parameters.get("plane", "XY")))
    corner = _last_sketch_start_offset()
    import adsk.core
    first = adsk.core.Point3D.create(_mm(corner[0]), _mm(corner[1]), 0)
    second = adsk.core.Point3D.create(_mm(corner[0] + width), _mm(corner[1] + height), 0)
    sketch.sketchCurves.sketchLines.addTwoPointRectangle(first, second)
    sketch.name = "forge_sketch_{}".format(sketch.name.split("_")[-1] if "_" in sketch.name else "base")
    _last_sketch = sketch
    _last_size_mm = (float(width), float(height))
    return {
        "created_entities": [{"entity_ref_id": sketch.name, "entity_type": "sketch"}],
        "modified_entities": [],
    }


def _last_sketch_start_offset():
    # Place the base rectangle in the positive quadrant with a small margin.
    return (10.0, 10.0)


def op_create_extrusion(parameters, targets):
    global _last_body, _last_thickness_cm
    import adsk.fusion

    if _last_sketch is None:
        raise RuntimeError("No Forge sketch exists; create_sketch must run first")
    profiles = _last_sketch.profiles
    if profiles.count == 0:
        raise RuntimeError("Forge sketch has no closed profile")

    distance_mm = float(parameters["distance"]["value"])
    operation_type = str(parameters.get("operation_type", "join")).lower()
    operation = (adsk.fusion.FeatureOperations.CutFeatureOperation
                 if operation_type == "cut"
                 else adsk.fusion.FeatureOperations.JoinFeatureOperation)

    extrudes = _root().features.extrudeFeatures
    created = []
    for index in range(profiles.count):
        ext_input = extrudes.createInput(profiles.item(index), operation)
        ext_input.setDistanceExtent(False, _value_input(_mm(distance_mm)))
        feature = extrudes.add(ext_input)
        created.append({"entity_ref_id": feature.name, "entity_type": "extrude"})

    bodies = _root().bodies
    if bodies.count > 0:
        _last_body = bodies.item(bodies.count - 1)
    _last_thickness_cm = _mm(distance_mm)
    return {"created_entities": created, "modified_entities": []}


def op_create_hole_pattern(parameters, targets):
    global _last_sketch
    import adsk.core
    import adsk.fusion

    count = int(parameters["hole_count"]["value"])
    diameter_mm = float(parameters["hole_diameter"]["value"])
    offset_mm = float(parameters["edge_offset"]["value"])
    if count < 1:
        raise ValueError("hole_count must be at least 1")

    width, height = _last_size_mm
    sketch = _root().sketches.add(_plane_for("XY"))
    cols = int(math.ceil(math.sqrt(count)))
    rows = int(math.ceil(count / float(cols)))
    margin_x = _mm(offset_mm + diameter_mm)
    margin_y = _mm(offset_mm + diameter_mm)
    span_x = max(_mm(width) - 2 * margin_x, cols - 1)
    span_y = max(_mm(height) - 2 * margin_y, rows - 1)

    centers = []
    for index in range(count):
        col = index % cols
        row = index // cols
        x = margin_x + (span_x * col / max(cols - 1, 1) if cols > 1 else span_x / 2.0)
        y = margin_y + (span_y * row / max(rows - 1, 1) if rows > 1 else span_y / 2.0)
        centers.append((x, y))
        sketch.sketchCurves.sketchCircles.addByCenterRadius(
            adsk.core.Point3D.create(x, y, 0), _mm(diameter_mm / 2.0))
    sketch.name = "forge_holes"

    cut_through_cm = _last_thickness_cm * 2 + 0.1
    extrudes = _root().features.extrudeFeatures
    created = []
    for index in range(sketch.profiles.count):
        ext_input = extrudes.createInput(sketch.profiles.item(index),
                                         adsk.fusion.FeatureOperations.CutFeatureOperation)
        ext_input.setDistanceExtent(False, _value_input(cut_through_cm))
        feature = extrudes.add(ext_input)
        created.append({"entity_ref_id": feature.name, "entity_type": "hole"})

    return {
        "created_entities": created,
        "modified_entities": [],
        "warnings": (["Hole grid is centered by the planner layout rule; exact positions come from the plan envelope."]
                     if count > 4 else []),
    }


def op_create_fillet(parameters, targets):
    import adsk.core
    import adsk.fusion

    radius_mm = float(parameters["radius"]["value"])
    body = _last_body
    if body is None:
        if _root().bodies.count == 0:
            raise RuntimeError("No body available to fillet")
        body = _root().bodies.item(0)

    edges = adsk.core.ObjectCollection.create()
    for index in range(body.edges.count):
        edges.add(body.edges.item(index))

    fillets = _root().features.filletFeatures
    fillet_input = fillets.createInput()
    fillet_input.addConstantRadiusEdgeSet(edges, _value_input(_mm(radius_mm)), True)
    feature = fillets.add(fillet_input)
    return {
        "created_entities": [{"entity_ref_id": feature.name, "entity_type": "fillet"}],
        "modified_entities": [],
    }


def op_update_parameter(parameters, targets):
    import adsk.core
    import adsk.fusion

    name = str(parameters["name"])
    value = parameters["value"]
    expression = "{} {}".format(value["value"], value["unit"])

    user_params = _design().userParameters
    existing = user_params.itemByName(name)
    if existing is not None:
        existing.expression = expression
        modified = [{"entity_ref_id": name, "entity_type": "user_parameter"}]
        created = []
    else:
        unit_type = {
            "length": adsk.fusion.UnitTypes.LengthUnitType,
            "angle": adsk.fusion.UnitTypes.AngleUnitType,
        }.get(value.get("dimension"), adsk.fusion.UnitTypes.UnitlessUnitType) \
            if hasattr(adsk.fusion, "UnitTypes") else None
        if unit_type is not None:
            user_params.add(name, adsk.core.ValueInput.createByString(expression), unit_type, "")
        else:
            user_params.add(name, adsk.core.ValueInput.createByString(expression),
                            adsk.fusion.UnitTypes.UnitlessUnitType, "")
        created = [{"entity_ref_id": name, "entity_type": "user_parameter"}]
        modified = []
    return {"created_entities": created, "modified_entities": modified}


def op_inspect_geometry(parameters, targets):
    design = _design()
    if design is None:
        raise RuntimeError("No active Fusion design document")
    root = design.rootComponent
    info = {
        "document": _app().activeDocument.name,
        "bodies": root.bodies.count,
        "sketches": root.sketches.count,
        "features": root.features.extrudeFeatures.count,
        "userParameters": design.userParameters.count,
    }
    return {
        "created_entities": [],
        "modified_entities": [{"entity_ref_id": json.dumps(info), "entity_type": "inspection"}],
        "warnings": [],
    }


def op_mass_properties(parameters, targets):
    body = _last_body or (_root().bodies.item(0) if _root().bodies.count > 0 else None)
    if body is None:
        raise RuntimeError("No body exists for mass properties")
    properties = body.physicalProperties
    box = body.boundingBox
    dims_mm = {
        "length_mm": round((box.maxPoint.x - box.minPoint.x) * 10.0, 3),
        "width_mm": round((box.maxPoint.y - box.minPoint.y) * 10.0, 3),
        "height_mm": round((box.maxPoint.z - box.minPoint.z) * 10.0, 3),
    }
    info = {"mass_kg": round(properties.mass, 6), "volume_cm3": round(properties.volume, 3), **dims_mm}
    return {
        "created_entities": [],
        "modified_entities": [{"entity_ref_id": json.dumps(info), "entity_type": "mass_properties"}],
    }


def op_measure_geometry(parameters, targets):
    body = _last_body or (_root().bodies.item(0) if _root().bodies.count > 0 else None)
    if body is None:
        raise RuntimeError("No body exists to measure")
    box = body.boundingBox
    metric = str(parameters.get("metric", "bounding_box"))
    if metric == "distance":
        value = round((box.maxPoint.x - box.minPoint.x) * 10.0, 3)
    elif metric == "height":
        value = round((box.maxPoint.z - box.minPoint.z) * 10.0, 3)
    else:
        value = round((box.maxPoint.y - box.minPoint.y) * 10.0, 3)
    info = {"metric": metric, "value_mm": value}
    return {
        "created_entities": [],
        "modified_entities": [{"entity_ref_id": json.dumps(info), "entity_type": "measurement"}],
    }


HANDLERS = {
    "create_sketch": op_create_sketch,
    "create_extrusion": op_create_extrusion,
    "create_hole_pattern": op_create_hole_pattern,
    "create_fillet": op_create_fillet,
    "update_parameter": op_update_parameter,
    "inspect_geometry": op_inspect_geometry,
    "mass_properties": op_mass_properties,
    "measure_geometry": op_measure_geometry,
}


def _execute(envelope):
    global _revision
    command_id = envelope["command_id"]
    started = _now()
    operation = envelope.get("operation", "")
    handler = HANDLERS.get(operation)
    if handler is None:
        return _failed_receipt(command_id, started, ["Unsupported operation: {}".format(operation)], state_changed=False)

    expected = envelope.get("expected_revision", "rev_000")
    if _revision is not None and _revision != expected:
        return _failed_receipt(
            command_id, started,
            ["Document revision is stale: add-in holds {} but plan expects {}".format(_revision, expected)],
            state_changed=False)

    try:
        result = handler(envelope.get("parameters", {}), envelope.get("targets", []))
        revision_after = _bump_revision(expected)
        _revision = revision_after
        _app().activeDocument.save(None)  # persist a checkpoint for revision traceability
        return {
            "schema_version": "1.0",
            "receipt_id": "rcpt_{}".format(command_id),
            "command_id": command_id,
            "status": "COMPLETED",
            "executionMode": "FUSION_ADDIN_LIVE",
            "started_at": started,
            "finished_at": _now(),
            "document_revision_before": expected,
            "document_revision_after": revision_after,
            "created_entities": result.get("created_entities", []),
            "modified_entities": result.get("modified_entities", []),
            "feature_health": [{"feature_ref": command_id, "state": "ok", "message": "Executed in live Fusion session"}],
            "warnings": result.get("warnings", []),
            "errors": [],
            "recovery_required": False,
            "liveFusion": True,
        }
    except Exception as exc:  # noqa: BLE001 - every failure becomes an honest receipt
        traceback.print_exc()
        return _failed_receipt(command_id, started, ["{}: {}".format(type(exc).__name__, exc)], state_changed=True)


def _failed_receipt(command_id, started, errors, state_changed):
    return {
        "schema_version": "1.0",
        "receipt_id": "rcpt_{}".format(command_id),
        "command_id": command_id,
        "status": "FAILED",
        "executionMode": "FUSION_ADDIN_LIVE",
        "started_at": started,
        "finished_at": _now(),
        "document_revision_before": _revision or "rev_000",
        "document_revision_after": _revision or "rev_000",
        "created_entities": [],
        "modified_entities": [],
        "feature_health": [{"feature_ref": command_id, "state": "error", "message": errors[0] if errors else "unknown"}],
        "warnings": [],
        "errors": errors,
        "recovery_required": state_changed,
        "liveFusion": True,
    }


def _loop():
    while not _stop.is_set():
        try:
            _request("POST", "/ipc/v1/addin/heartbeat", {
                "addinId": "forge_bridge_{}".format(os.getpid()),
                "fusionVersion": "live-session",
                "documents": _document_snapshot(),
            }, timeout=4)
        except Exception:  # noqa: BLE001 - connector may be offline; keep retrying
            _stop.wait(POLL_INTERVAL_SECONDS)
            continue

        try:
            pending = _request("GET", "/ipc/v1/addin/commands", timeout=6)
            for envelope in pending:
                receipt = _execute(envelope)
                _request("POST", "/ipc/v1/addin/results",
                         {"command_id": envelope["command_id"], "receipt": receipt}, timeout=10)
        except urllib.error.URLError:
            pass  # transient connector error; next tick retries
        except Exception:  # noqa: BLE001 - never kill the polling loop
            traceback.print_exc()
        _stop.wait(POLL_INTERVAL_SECONDS)
