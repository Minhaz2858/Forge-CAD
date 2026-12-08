from __future__ import annotations

import json
import os
import re
import socket
import time
from typing import Any, Protocol

import httpx

from ..config import fusion_ipc_url, utc_now
from ..ids import new_id

DEFAULT_FUSION_MCP_URL = "http://127.0.0.1:9876"
_MCP_PROBE_CACHE: dict[str, Any] = {}
_MCP_PROBE_TTL_SECONDS = 5.0


class FusionAdapter(Protocol):
    mode: str

    def status(self) -> dict[str, Any]: ...

    def inspect(self, project_id: str) -> dict[str, Any]: ...

    def execute(self, envelope: dict[str, Any]) -> dict[str, Any]: ...


class SimulatedFusionAdapter:
    """In-process reference adapter. It never calls Autodesk Fusion."""

    mode = "SIMULATED_FUSION_ADAPTER"

    def status(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "state": "NO_ACTIVE_DOCUMENT",
            "liveFusion": False,
            "detail": "No Autodesk Fusion desktop session is connected. Commands are recorded as simulated receipts.",
        }

    def inspect(self, project_id: str) -> dict[str, Any]:
        from . import state

        documents = state.documents_for_project(project_id)
        return {"mode": self.mode, "documents": documents, "liveFusion": False}

    def execute(self, envelope: dict[str, Any]) -> dict[str, Any]:
        started = utc_now()
        revision_before = envelope.get("expected_revision", "rev_000")
        suffix = revision_before.rsplit("_", 1)
        revision_after = f"{suffix[0]}_{int(suffix[-1]) + 1:03d}" if len(suffix) == 2 and suffix[-1].isdigit() else "rev_001"
        return {
            "schema_version": "1.0",
            "receipt_id": new_id("rcpt"),
            "command_id": envelope["command_id"],
            "status": "COMPLETED",
            "executionMode": self.mode,
            "started_at": started,
            "finished_at": utc_now(),
            "document_revision_before": revision_before,
            "document_revision_after": revision_after,
            "created_entities": [{"entity_ref_id": f"sim_{envelope['command_id']}", "entity_type": envelope["operation"]}],
            "modified_entities": [],
            "feature_health": [{"feature_ref": envelope["command_id"], "state": "inconclusive", "message": "Simulated only"}],
            "warnings": ["No Autodesk Fusion document was modified. This receipt records a simulated operation."],
            "errors": [],
            "recovery_required": False,
            "liveFusion": False,
        }


class HttpFusionAdapter:
    """Loopback adapter for the reference desktop connector."""

    mode = "LOOPBACK_REFERENCE_CONNECTOR"

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def status(self) -> dict[str, Any]:
        response = httpx.get(f"{self.base_url}/ipc/v1/status", timeout=3)
        response.raise_for_status()
        return response.json()

    def inspect(self, project_id: str) -> dict[str, Any]:
        response = httpx.get(f"{self.base_url}/ipc/v1/inspect/{project_id}", timeout=3)
        response.raise_for_status()
        return response.json()

    def execute(self, envelope: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(f"{self.base_url}/ipc/v1/commands", json=envelope, timeout=20)
        response.raise_for_status()
        return response.json()


class FusionMcpBridgeAdapter:
    """Live adapter for the FusionMCP add-in inside Autodesk Fusion 360.

    Protocol (verified against the installed FusionMCP.py): raw TCP on
    127.0.0.1:9876. One JSON line in — {"id", "code"} — the add-in hops the
    Python ``code`` onto Fusion's main thread (adsk in scope) and returns one
    JSON line out — {"id", "result": <stdout>, "error": <traceback|null>}.

    Forge generates every snippet from registry-validated typed envelopes;
    user free text never reaches exec(). Geometry maths use Fusion's internal
    centimetres, converting from the plan's millimetres.
    """

    mode = "FUSION_MCP_LIVE"
    REQUEST_TIMEOUT_SECONDS = 30.0

    def __init__(self, host: str = "127.0.0.1", port: int = 9876):
        self.host = host
        self.port = port

    # ------------------------------------------------------------ transport

    def _exchange(self, code: str) -> dict[str, Any]:
        request_id = f"forge_{new_id('')}"
        payload = json.dumps({"id": request_id, "code": code}) + "\n"
        with socket.create_connection((self.host, self.port), timeout=self.REQUEST_TIMEOUT_SECONDS) as conn:
            conn.settimeout(self.REQUEST_TIMEOUT_SECONDS)
            conn.sendall(payload.encode("utf-8"))
            buffer = b""
            while b"\n" not in buffer:
                chunk = conn.recv(65536)
                if not chunk:
                    raise ConnectionError("FusionMCP bridge closed the connection without a response")
                buffer += chunk
        line = buffer.split(b"\n", 1)[0].decode("utf-8", errors="replace")
        # Transport-level only: Fusion-side exceptions travel in the "error"
        # field so callers can classify them into honest receipts.
        return json.loads(line)

    def _run(self, code: str) -> dict[str, Any]:
        """Run code on Fusion's main thread; parse printed JSON from stdout."""
        response = self._exchange(code)
        stdout = response.get("result") or ""
        error = response.get("error")
        parsed: dict[str, Any] = {}
        parse_error = None
        for line in reversed([line for line in stdout.splitlines() if line.strip()]):
            try:
                candidate = json.loads(line)
                if isinstance(candidate, dict):
                    parsed = candidate
                    break
            except json.JSONDecodeError:
                continue
        if stdout and not parsed:
            parse_error = f"Fusion snippet printed non-JSON output: {stdout[:200]}"
        return {"parsed": parsed, "stdout": stdout, "error": error, "parse_error": parse_error}

    # ------------------------------------------------------------- snippets

    @staticmethod
    def _snippet_body(params_json: str, operation: str) -> str:
        body = FusionMcpBridgeAdapter._operation_body(params_json, operation)
        return body + '\nprint(_fjson.dumps(_out))\n'

    @staticmethod
    def _operation_body(params_json: str, operation: str) -> str:
        common = f"""
import json as _fjson
import adsk.core as _fcore
import adsk.fusion as _ffusion

_params = _fjson.loads({params_json!r})
_out = {{}}
try:
    _root = root if root is not None else design.rootComponent
except Exception:
    _root = None  # no active parametric design in the session (e.g. pre-create)
"""
        if operation == "create_sketch":
            return common + """
_w = float(_params["width"]["value"]) / 10.0
_h = float(_params["height"]["value"]) / 10.0
_plane = {"XY": _root.xYConstructionPlane, "XZ": _root.xZConstructionPlane, "YZ": _root.yZConstructionPlane}.get(str(_params.get("plane", "XY")).upper(), _root.xYConstructionPlane)
_sk = _root.sketches.add(_plane)
_p1 = _fcore.Point3D.create(1.0, 1.0, 0)
_p2 = _fcore.Point3D.create(1.0 + _w, 1.0 + _h, 0)
_sk.sketchCurves.sketchLines.addTwoPointRectangle(_p1, _p2)
_out = {"sketch": _sk.name, "sketches": _root.sketches.count}
"""
        if operation == "create_extrusion":
            return common + """
_d = float(_params["distance"]["value"]) / 10.0
_mode = str(_params.get("operation_type", "join")).lower()
_sk = _root.sketches.item(_root.sketches.count - 1) if _root.sketches.count else None
if _sk is None or _sk.profiles.count == 0:
    raise RuntimeError("No closed profile available; create_sketch must run first")
_op = _ffusion.FeatureOperations.CutFeatureOperation if _mode == "cut" else _ffusion.FeatureOperations.JoinFeatureOperation
_ext = _root.features.extrudeFeatures
_created = []
for _i in range(_sk.profiles.count):
    _in = _ext.createInput(_sk.profiles.item(_i), _op)
    _in.setDistanceExtent(False, _fcore.ValueInput.createByReal(_d))
    _f = _ext.add(_in)
    _created.append(_f.name)
_out = {"extrudes": _created, "bodies": _root.bRepBodies.count}
"""
        if operation == "create_hole_pattern":
            return common + """
import math as _fmath
_n = int(_params["hole_count"]["value"])
_dia = float(_params["hole_diameter"]["value"]) / 10.0
_off = (float(_params["edge_offset"]["value"]) + float(_params["hole_diameter"]["value"])) / 10.0
_body = _root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None
if _body is None:
    raise RuntimeError("No body exists; create_sketch and create_extrusion must run first")
_box = _body.boundingBox
_min_x, _min_y = _box.minPoint.x, _box.minPoint.y
_max_x, _max_y = _box.maxPoint.x, _box.maxPoint.y
_w = _max_x - _min_x
_h = _max_y - _min_y
_cols = int(_fmath.ceil(_fmath.sqrt(_n))) or 1
_rows = int(_fmath.ceil(_n / float(_cols))) or 1
if _dia >= min(_w, _h):
    raise RuntimeError("Hole diameter {} mm exceeds the body dimensions {} x {} mm; refusing to cut".format(
        round(_dia * 10, 1), round(_w * 10, 1), round(_h * 10, 1)))
_span_x = max(_w - 2 * _off, 0.0)
_span_y = max(_h - 2 * _off, 0.0)
_sk = _root.sketches.add(_root.xYConstructionPlane)
for _i in range(_n):
    _c = _i % _cols
    _r = _i // _cols
    if _span_x > 0:
        _x = _min_x + _off + (_span_x * _c / (_cols - 1) if _cols > 1 else _span_x / 2.0)
    else:
        _x = (_min_x + _max_x) / 2.0  # interior collapsed: center instead of pushing outside
    if _span_y > 0:
        _y = _min_y + _off + (_span_y * _r / (_rows - 1) if _rows > 1 else _span_y / 2.0)
    else:
        _y = (_min_y + _max_y) / 2.0
    _sk.sketchCurves.sketchCircles.addByCenterRadius(_fcore.Point3D.create(_x, _y, 0), _dia / 2.0)
_through = 3.0  # 30 mm cut depth in cm; exceeds typical plate thickness
_ext = _root.features.extrudeFeatures
_cut = []
for _i in range(_sk.profiles.count):
    _in = _ext.createInput(_sk.profiles.item(_i), _ffusion.FeatureOperations.CutFeatureOperation)
    _in.setDistanceExtent(False, _fcore.ValueInput.createByReal(_through))
    _f = _ext.add(_in)
    _cut.append(_f.name)
_out = {"holes": _cut, "count": len(_cut), "grid_extent_cm": [round(_min_x, 2), round(_min_y, 2), round(_max_x, 2), round(_max_y, 2)]}
"""
        if operation == "create_fillet":
            return common + """
_r = float(_params["radius"]["value"]) / 10.0
_body = _root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None
if _body is None:
    raise RuntimeError("No body available to fillet")
_edges = _fcore.ObjectCollection.create()
for _i in range(_body.edges.count):
    _edges.add(_body.edges.item(_i))
_fillets = _root.features.filletFeatures
_in = _fillets.createInput()
_in.addConstantRadiusEdgeSet(_edges, _fcore.ValueInput.createByReal(_r), True)
_f = _fillets.add(_in)
_out = {"fillet": _f.name}
"""
        if operation == "update_parameter":
            return common + """
_name = str(_params["name"])
_val = _params["value"]
_expr = "{} {}".format(_val["value"], _val["unit"])
_up = design.userParameters
_existing = _up.itemByName(_name)
if _existing is not None:
    _existing.expression = _expr
    _out = {"parameter": _name, "updated": True}
else:
    # Fusion 2706+: unit STRING accepted directly; enum path kept as fallback.
    try:
        _unit_str = {"length": "mm", "angle": "deg"}.get(_val.get("dimension"), "")
        _up.add(_name, _fcore.ValueInput.createByString(_expr), _unit_str, "")
    except Exception:
        _unit = {"length": _ffusion.UnitTypes.LengthUnitType, "angle": _ffusion.UnitTypes.AngleUnitType}.get(_val.get("dimension"), _ffusion.UnitTypes.UnitlessUnitType)
        _up.add(_name, _fcore.ValueInput.createByString(_expr), _unit, "")
    _out = {"parameter": _name, "created": True}
"""
        if operation == "inspect_geometry":
            return common + """
_doc = app.activeDocument.name if app.activeDocument else "unknown"
_names = lambda coll, limit=15: [coll.item(_i).name for _i in range(min(coll.count, limit))]
_out = {"document": _doc, "bodies": _root.bRepBodies.count, "sketches": _root.sketches.count,
        "extrudes": _root.features.extrudeFeatures.count, "parameters": design.userParameters.count,
        "bodyNames": _names(_root.bRepBodies), "sketchNames": _names(_root.sketches),
        "featureNames": _names(_root.features.extrudeFeatures)}
_body = _root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None
if _body is not None:
    _box = _body.boundingBox
    _out["bbox_mm"] = [round((_box.maxPoint.x - _box.minPoint.x) * 10.0, 1),
                       round((_box.maxPoint.y - _box.minPoint.y) * 10.0, 1),
                       round((_box.maxPoint.z - _box.minPoint.z) * 10.0, 1)]
    _dias = set()
    for _i in range(_body.edges.count):
        try:
            _c = _fcore.Circle3D.cast(_body.edges.item(_i).geometry)
        except Exception:
            _c = None
        if _c is not None:
            _dias.add(round(_c.radius * 20.0, 1))
    _out["holeDiameters_mm"] = sorted(_dias)
    _param_rows = []
    for _i in range(min(design.userParameters.count, 40)):
        _p = design.userParameters.item(_i)
        try:
            _unit = _p.unit or "mm"
            _value = _p.value * 10.0 if _unit in ("mm", "cm") else _p.value
        except Exception:
            continue
        _param_rows.append({"name": _p.name, "value": round(_value, 3), "unit": _unit,
                            "expression": _p.expression or "", "scope": "Model", "source": "Fusion"})
    _out["parameterRows"] = _param_rows
"""
        if operation == "mass_properties":
            return common + """
_body = _root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None
if _body is None:
    raise RuntimeError("No body exists for mass properties")
_phys = _body.physicalProperties
_box = _body.boundingBox
_out = {"mass_kg": round(_phys.mass, 6), "volume_cm3": round(_phys.volume, 3),
        "length_mm": round((_box.maxPoint.x - _box.minPoint.x) * 10.0, 3),
        "width_mm": round((_box.maxPoint.y - _box.minPoint.y) * 10.0, 3),
        "height_mm": round((_box.maxPoint.z - _box.minPoint.z) * 10.0, 3)}
"""
        if operation == "measure_geometry":
            return common + """
_body = _root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None
if _body is None:
    raise RuntimeError("No body exists to measure")
_box = _body.boundingBox
_metric = str(_params.get("metric", "length"))
_dims = {"length": _box.maxPoint.x - _box.minPoint.x, "width": _box.maxPoint.y - _box.minPoint.y, "height": _box.maxPoint.z - _box.minPoint.z}
_out = {"metric": _metric, "value_mm": round(_dims.get(_metric, 0.0) * 10.0, 3)}
"""
        if operation == "inspect_parameters":
            return common + """
_doc = app.activeDocument.name if app.activeDocument else "unknown"
LIMIT = 600
_rows = []
_out = {"document": _doc, "designType": str(design.designType), "rows": _rows, "truncated": False}

_FACTORS = {"mm": 0.1, "cm": 1.0, "m": 100.0, "in": 2.54, "ft": 30.48}
_SQ = {"mm2": 0.01, "cm2": 1.0, "m2": 10000.0, "in2": 6.4516}
_CU = {"mm3": 0.001, "cm3": 1.0, "m3": 1000000.0, "in3": 16.387064}
_ANG = {"deg": 0.017453292519943295, "rad": 1.0}
_MASS = {"kg": 1.0, "g": 0.001, "lb": 0.45359237}
_INTERNAL = {"length": "cm", "area": "cm2", "volume": "cm3", "angle": "rad", "mass": "kg"}

def _dimension_of(_u):
    if _u in _FACTORS: return "length"
    if _u in _SQ: return "area"
    if _u in _CU: return "volume"
    if _u in _ANG: return "angle"
    if _u in _MASS: return "mass"
    return None

def _display_value(param):
    \"\"\"(display value in the DECLARED unit, declared unit, raw internal value, internal unit).
    Parameter.value is Fusion-internal (cm/cm2/cm3/rad/kg); Parameter.unit is the
    declared display unit — conversion is explicit, never silent.\"\"\"
    try:
        _u = (param.unit or "").strip()
        _v = param.value
        if _v is None:
            return None, (_u or None), None, None
        _dim = _dimension_of(_u)
        if _dim is not None:
            _table = {"length": _FACTORS, "area": _SQ, "volume": _CU, "angle": _ANG, "mass": _MASS}[_dim]
            return round(_v / _table[_u], 6), _u, round(_v, 9), _INTERNAL[_dim]
        return round(_v, 6), (_u or None), round(_v, 9), None
    except Exception:
        return None, None, None, None

def _dep_names(coll):
    _n = []
    try:
        for _i in range(coll.count):
            _d = coll.item(_i)
            if _d is not None and _d.name:
                _n.append(_d.name)
    except Exception:
        pass
    return _n

# --- 1. User parameters (ALL, not just root-bounded first 40)
try:
    for _i in range(design.userParameters.count):
        if len(_rows) >= LIMIT:
            _out["truncated"] = True
            break
        _p = design.userParameters.item(_i)
        _v, _u, _rv, _ru = _display_value(_p)
        _rows.append({"type": "user", "nativeType": "UserParameter", "name": _p.name,
                      "expression": _p.expression or "", "value": _v, "unit": _u,
                      "rawValue": _rv, "rawUnit": _ru,
                      "nativeId": getattr(_p, "entityToken", None) or _p.name,
                      "componentPath": "", "feature": "", "comment": _p.comment or "",
                      "favorite": bool(getattr(_p, "isFavorite", False)),
                      "deps": _dep_names(_p.dependencyParameters),
                      "dependents": _dep_names(_p.dependentParameters)})
except Exception as _exc:
    _out.setdefault("warnings", []).append("userParameters: {}".format(_exc))

# --- 2. Per-component model parameters (root + every occurrence)
_comps = [(root, "")]
for _i in range(_root.occurrences.count):
    _occ = _root.occurrences.item(_i)
    _comps.append((_occ.component, _occ.name or _occ.component.name))
for _comp, _path in _comps:
    try:
        _mp = _comp.modelParameters
    except Exception:
        continue
    for _i in range(min(_mp.count, 120)):
        if len(_rows) >= LIMIT:
            _out["truncated"] = True
            break
        _p = _mp.item(_i)
        _v, _unit, _rv, _ru = _display_value(_p)
        _rows.append({"type": "model", "nativeType": "ModelParameter", "name": _p.name,
                      "expression": _p.expression or "", "value": _v, "unit": _unit,
                      "rawValue": _rv, "rawUnit": _ru,
                      "nativeId": getattr(_p, "entityToken", None) or _p.name,
                      "componentPath": _path or "root", "feature": _p.createdBy if isinstance(getattr(_p, "createdBy", None), str) else getattr(getattr(_p, "createdBy", None), "name", "") or "",
                      "comment": "", "favorite": False,
                      "deps": _dep_names(_p.dependencyParameters),
                      "dependents": _dep_names(_p.dependentParameters)})
    if len(_rows) >= LIMIT:
        break

# --- 3. Feature parameters (bounded): extrude distances, fillet radii, pattern counts
def _feat_rows(features, kind, extract):
    for _i in range(min(features.count, 80)):
        if len(_rows) >= LIMIT:
            return
        _f = features.item(_i)
        for _kv in extract(_f):
            _kv["feature"] = _f.name
            _kv["type"] = "feature"
            _kv["nativeType"] = kind
            _kv["componentPath"] = "root"
            _kv["comment"] = ""
            _kv["favorite"] = False
            _kv["deps"] = []
            _kv["dependents"] = []
            _rows.append(_kv)

def _ext_params(_f):
    _o = []
    try:
        _d = _f.extentOne
        _q = getattr(_d, "distance", None) or getattr(_d, "distanceOne", None)
        if _q is not None and _q.value is not None:
            _o.append({"name": _f.name + ".distance", "expression": _q.expression or "",
                       "value": round(_q.value * 10.0, 4), "unit": "mm"})
    except Exception:
        pass
    return _o

def _fillet_params(_f):
    _o = []
    try:
        for _r in _f.radiusSets:
            _o.append({"name": _f.name + ".radius", "expression": getattr(_r, "expression", "") or "",
                       "value": round(_r.value * 10.0, 4), "unit": "mm"})
    except Exception:
        pass
    return _o

def _pattern_params(_f):
    _o = []
    try:
        _o.append({"name": _f.name + ".quantity", "expression": _f.quantity.expression or "",
                   "value": _f.quantity.value, "unit": "count"})
        _o.append({"name": _f.name + ".spacing", "expression": _f.spacing.expression or "",
                   "value": round(_f.spacing.value * 10.0, 4), "unit": "mm"})
    except Exception:
        pass
    return _o

_feat_rows(_root.features.extrudeFeatures, "ExtrudeFeature", _ext_params)
_feat_rows(_root.features.filletFeatures, "FilletFeature", _fillet_params)
try:
    _feat_rows(_root.features.rectangularPatternFeatures, "RectangularPatternFeature", _pattern_params)
except Exception:
    pass

# --- 4. Sketch dimensions (root sketches, bounded)
try:
    for _si in range(min(_root.sketches.count, 40)):
        _sk = _root.sketches.item(_si)
        _dims = _sk.sketchDimensions
        for _di in range(min(_dims.count, 30)):
            if len(_rows) >= LIMIT:
                break
            _dim = _dims.item(_di)
            try:
                _param = _dim.parameters.item(0)
                _v, _u, _rv, _ru = _display_value(_param)
                _rows.append({"type": "sketch", "nativeType": "SketchDimension", "name": _sk.name + ".dim" + str(_di + 1),
                              "expression": _param.expression or "", "value": _v, "unit": _u,
                              "rawValue": _rv, "rawUnit": _ru,
                              "nativeId": getattr(_param, "entityToken", None) or (_sk.name + ".dim" + str(_di + 1)),
                              "componentPath": "root", "feature": _sk.name, "comment": "",
                              "favorite": False, "deps": [], "dependents": []})
            except Exception:
                continue
except Exception as _exc:
    _out.setdefault("warnings", []).append("sketchDimensions: {}".format(_exc))
"""

        if operation == "mass_properties_scoped":
            return common + """
_out = {"bodies": [], "assembly": None, "warnings": []}
_definitions_done = set()
_total_volume = 0.0
_total_mass = 0.0
_total_area = 0.0
_occurrence_count = 0

def _phys_of(_body, _label, _component_path, _occurrence):
    try:
        _pp = _body.physicalProperties
        _box = _body.boundingBox
        _cog = _pp.centerOfMass
        _entry = {
            "label": _label, "componentPath": _component_path,
            "occurrence": _occurrence or "", "bodyName": _body.name,
            "nativeId": getattr(_body, "entityToken", None) or _body.name,
            "volume_cm3": round(_pp.volume, 6),
            "area_cm2": round(_pp.area, 6),
            "mass_kg": round(_pp.mass, 9),
            "cog_cm": [round(_cog.x, 6), round(_cog.y, 6), round(_cog.z, 6)],
            "bbox_cm": [round(_box.minPoint.x, 4), round(_box.minPoint.y, 4), round(_box.minPoint.z, 4),
                        round(_box.maxPoint.x, 4), round(_box.maxPoint.y, 4), round(_box.maxPoint.z, 4)],
            "bbox_mm": [round((_box.maxPoint.x - _box.minPoint.x) * 10.0, 3),
                        round((_box.maxPoint.y - _box.minPoint.y) * 10.0, 3),
                        round((_box.maxPoint.z - _box.minPoint.z) * 10.0, 3)],
        }
        try:
            _m = _body.material
            if _m is not None:
                _entry["material"] = _m.name
                try:
                    _entry["density_g_cm3"] = round(_m.density, 6)
                except Exception:
                    pass
        except Exception:
            pass
        return _entry
    except Exception as _exc:
        _out["warnings"].append("{}: {}".format(_label, _exc))
        return None

# Root bodies (component scope "root")
for _bi in range(_root.bRepBodies.count):
    _body = _root.bRepBodies.item(_bi)
    _e = _phys_of(_body, "root/" + _body.name, "root", None)
    if _e is not None:
        _out["bodies"].append(_e)

# Every occurrence: per-occurrence scope; component-definition totals computed once
for _oi in range(_root.occurrences.count):
    _occ = _root.occurrences.item(_oi)
    _comp = _occ.component
    _occurrence_count += 1
    _cname = _occ.name or _comp.name
    _def_key = _comp.name
    for _bi in range(_comp.bRepBodies.count):
        _body = _comp.bRepBodies.item(_bi)
        _e = _phys_of(_body, _cname + "/" + _body.name, _cname, _cname)
        if _e is not None:
            _out["bodies"].append(_e)
    # component-definition aggregate counted once (occurrence multiplicity NOT summed)
    if _def_key not in _definitions_done:
        _definitions_done.add(_def_key)
        _def_volume = 0.0
        _def_mass = 0.0
        for _bi in range(_comp.bRepBodies.count):
            try:
                _pp = _comp.bRepBodies.item(_bi).physicalProperties
                _def_volume += _pp.volume
                _def_mass += _pp.mass
            except Exception:
                pass
        _out.setdefault("componentDefinitions", []).append({
            "component": _def_key, "volume_cm3": round(_def_volume, 6), "mass_kg": round(_def_mass, 9),
            "occurrencesInAssembly": sum(1 for _j in range(_root.occurrences.count)
                                         if (_root.occurrences.item(_j).component.name == _comp.name)),
        })

_occurrences_list = _out.get("componentDefinitions") or []
_out["assembly"] = {
    "occurrenceCount": _occurrence_count,
    "note": "Assembly totals require occurrence multiplicity weighting; see componentDefinitions. "
            "Root bodies are reported separately.",
    "rootBodyCount": _root.bRepBodies.count,
    "componentDefinitionCount": len(_occurrences_list),
}
"""
        if operation == "inspect_structure":
            return common + """
_out = {"components": [], "occurrences": [], "sketches": [], "features": [], "joints": [], "warnings": []}

def _safe(fn, default=None):
    try:
        return fn()
    except Exception as _exc:
        _out["warnings"].append("{}: {}".format(fn.__name__ if hasattr(fn, "__name__") else "extract", _exc))
        return default

# --- Component definitions (distinct)
_seen_defs = set()
def _extract_comp(_comp, _label):
    if _label in _seen_defs:
        return
    _seen_defs.add(_label)
    _sk = []
    for _si in range(min(_comp.sketches.count, 40)):
        _s = _comp.sketches.item(_si)
        try:
            _fully = _s.areDimensionsFullyConstrained if hasattr(_s, "areDimensionsFullyConstrained") else None
        except Exception:
            _fully = None
        _sk.append({"name": _s.name, "nativeId": getattr(_s, "entityToken", None),
                    "dimensions": _s.sketchDimensions.count, "fullyConstrained": _fully})
    _feats = []
    for _ti in range(min(_comp.features.count, 120)):
        _f = _comp.features.item(_ti)
        _feats.append({"name": _f.name, "featureType": str(_f.featureType) if hasattr(_f, "featureType") else type(_f).__name__,
                       "nativeId": getattr(_f, "entityToken", None), "health": "ok",
                       "suppressed": bool(getattr(_f, "isSuppressed", False))})
    _bodies = [_comp.bRepBodies.item(_bi).name for _bi in range(min(_comp.bRepBodies.count, 30))]
    _out["components"].append({"name": _label, "nativeId": getattr(_comp, "entityToken", None) or _label,
                               "sketches": _sk, "features": _feats, "bodies": _bodies,
                               "bodyCount": _comp.bRepBodies.count, "sketchCount": _comp.sketches.count})

_extract_comp(root, "root")
for _oi in range(min(_root.occurrences.count, 60)):
    _occ = _root.occurrences.item(_oi)
    _out["occurrences"].append({
        "name": _occ.name or _occ.component.name,
        "componentDef": _occ.component.name,
        "nativeId": getattr(_occ, "entityToken", None),
        "isSuppressed": bool(getattr(_occ, "isSuppressed", False)),
        "isVisible": bool(getattr(_occ, "isVisible", True)),
        "transform": [round(_v, 4) for _v in (
            _occ.transform2.getAsArray() if hasattr(_occ.transform2, "getAsArray") else [])[:16]],
    })
    _extract_comp(_occ.component, _occ.component.name)

# --- Joints (native assembly relationships — never inferred)
try:
    for _ji in range(min(_root.asBuiltJoints.count + _root.joints.count, 40)):
        pass
except Exception:
    pass
for _ji in range(min(_root.asBuiltJoints.count, 20)):
    _j = _root.asBuiltJoints.item(_ji)
    _out["joints"].append({"name": _j.name, "kind": "AsBuiltJoint", "nativeId": getattr(_j, "entityToken", None)})
for _ji in range(min(_root.joints.count, 20)):
    _j = _root.joints.item(_ji)
    _out["joints"].append({"name": _j.name, "kind": str(getattr(_j, "jointMotion", None) and _j.jointMotion.jointType or "Joint"),
                           "nativeId": getattr(_j, "entityToken", None)})
"""
        if operation == "update_parameters_batch":
            return common + """
_changes = _params["changes"]
_results = []
_failed = None
_warnings = []

_FACTORS = {"mm": 0.1, "cm": 1.0, "m": 100.0, "in": 2.54, "ft": 30.48}
_SQ = {"mm2": 0.01, "cm2": 1.0, "m2": 10000.0, "in2": 6.4516}
_CU = {"mm3": 0.001, "cm3": 1.0, "m3": 1000000.0, "in3": 16.387064}
_ANG = {"deg": 0.017453292519943295, "rad": 1.0}
_MASS = {"kg": 1.0, "g": 0.001, "lb": 0.45359237}
_INTERNAL = {"length": "cm", "area": "cm2", "volume": "cm3", "angle": "rad", "mass": "kg"}

def _dimension_of(_u):
    if _u in _FACTORS: return "length"
    if _u in _SQ: return "area"
    if _u in _CU: return "volume"
    if _u in _ANG: return "angle"
    if _u in _MASS: return "mass"
    return None

def _display_value(param):
    \"\"\"(display value in DECLARED unit, declared unit, raw internal value, internal unit).\"\"\"
    try:
        _u = (param.unit or "").strip()
        _v = param.value
        if _v is None:
            return None, (_u or None), None, None
        _dim = _dimension_of(_u)
        if _dim is not None:
            _table = {"length": _FACTORS, "area": _SQ, "volume": _CU, "angle": _ANG, "mass": _MASS}[_dim]
            return round(_v / _table[_u], 6), _u, round(_v, 9), _INTERNAL[_dim]
        return round(_v, 6), (_u or None), round(_v, 9), None
    except Exception:
        return None, None, None, None

def _current_expression(param):
    return param.expression or ""

def _unit_mismatch(_expr, _declared, _name):
    _t = str(_expr).strip().split()
    if len(_t) > 1:
        _trailing = _t[-1].strip().lower()
        if _declared and _trailing != _declared.strip().lower():
            _warnings.append("{}: expression unit '{}' differs from declared unit '{}' — Fusion converts; the evaluated value is reported in the declared unit.".format(_name, _trailing, _declared))

# Capability detection: WorkingModel.modifyParameters (all-or-none) when available
_modify = None
try:
    _wm = design.workingModel
    if _wm is not None and hasattr(_wm, "modifyParameters"):
        _modify = _wm.modifyParameters
except Exception:
    _modify = None

_resolved = []
for _c in _changes:
    _p = design.userParameters.itemByName(_c["name"])
    if _p is None:
        _failed = "Parameter not found: {}".format(_c["name"])
        break
    _unit_mismatch("{} {}".format(_c["value"], _c.get("unit", "")), _p.unit, _c["name"])
    _resolved.append((_p, _c))

if _failed is None:
    _originals = [(_p, _current_expression(_p)) for _p, _c in _resolved]
    if _modify is not None:
        try:
            _coll = _fcore.ObjectCollection.create()
            for _p, _c in _resolved:
                _coll.add(_p)
            _modify(_coll)
            for _p, _c in _resolved:
                _p.expression = "{} {}".format(_c["value"], _c["unit"])
            _out = {"mode": "WorkingModel.modifyParameters", "results": [
                {"name": _c["name"], "newExpression": _p.expression, "ok": True} for _p, _c in _resolved]}
        except Exception as _exc:
            _failed = "modifyParameters failed (atomic): {}".format(_exc)
    else:
        # Fallback: sequential writes with rollback
        for _p, _c in _resolved:
            try:
                _p.expression = "{} {}".format(_c["value"], _c["unit"])
                _results.append({"name": _c["name"], "newExpression": _p.expression, "ok": True})
            except Exception as _exc:
                _failed = "write failed on {}: {}".format(_c["name"], _exc)
                break
        if _failed is not None:
            for _p, _orig in _originals:
                try:
                    _p.expression = _orig
                except Exception:
                    pass
            _results = []
        else:
            _out = {"mode": "sequential_with_rollback", "results": _results}

if _failed is not None:
    _out = {"error": _failed, "mode": "failed"}
else:
    _after = {}
    for _p, _c in _resolved:
        _v, _u, _rv, _ru = _display_value(_p)
        _after[_c["name"]] = {"expression": _p.expression, "value": _v, "unit": _u,
                              "rawValue": _rv, "rawUnit": _ru}
    _out["after"] = _after
    if _warnings:
        _out["warnings"] = _warnings
"""
        if operation == "document_inspect":
            return common + """
_out = {"document": None, "identity": None, "isSaved": False, "counts": {},
        "externalReferences": [], "dataFolders": [], "warnings": []}
_target_name = _params.get("document")
_doc = None
if _target_name:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        if _d.name == _target_name:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Target document not found: {}".format(_target_name))
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_out["document"] = _doc.name
_df = None
try:
    _df = getattr(_doc, "dataFile", None)
except Exception:
    _df = None  # "Failed to get temporary file" while cloud processing is pending
_out["identity"] = {"name": _doc.name,
                    "versionId": getattr(_df, "versionId", None) if _df is not None else None,
                    "dataFileName": getattr(_df, "name", None) if _df is not None else None}
_out["isSaved"] = bool(getattr(_doc, "isSaved", True))
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_root = _doc_design.rootComponent
_out["counts"] = {"components": _root.allComponents.count if hasattr(_root, "allComponents") else _root.occurrences.count + 1,
                  "occurrences": _root.occurrences.count,
                  "bodies": _root.bRepBodies.count,
                  "sketches": _root.sketches.count,
                  "features": _root.features.count,
                  "userParameters": _doc_design.userParameters.count,
                  "joints": _root.joints.count + _root.asBuiltJoints.count}
try:
    _out["counts"]["timelineItems"] = _doc_design.timeline.count
except Exception as _exc:
    _out["warnings"].append("timeline: {}".format(_exc))
for _oi in range(_root.occurrences.count):
    _occ = _root.occurrences.item(_oi)
    try:
        _is_ext = bool(getattr(_occ, "isReferencedComponent", False)) or \
            bool(getattr(_occ, "isExternalReference", False))
    except Exception:
        _is_ext = False
    if _is_ext:
        _src = None
        try:
            _src_comp = getattr(_occ, "sourceComponent", None)
            _src = getattr(_src_comp, "name", None) if _src_comp is not None else None
        except Exception:
            _src = None
        _src = _src or getattr(_occ, "sourceDocumentName", None) or getattr(_occ, "name", "")
        _out["externalReferences"].append({"occurrence": _occ.name, "isExternal": True,
                                           "sourceDocument": _src})
# Data folders of the active project (copy destination candidates)
try:
    _proj = app.data.activeProject
    if _proj is not None:
        _root_folder = getattr(_proj, "rootFolder", None) or _proj
        for _fi in range(_root_folder.dataFolders.count):
            _f = _root_folder.dataFolders.item(_fi)
            _out["dataFolders"].append({"name": _f.name, "projectId": getattr(_proj, "id", None) or _proj.name})
except Exception as _exc:
    _out["warnings"].append("dataFolders: {}".format(_exc))
"""

        if operation == "document_export_archive":
            return common + """
import os as _fos
_path = str(_params["archive_path"])
_em = getattr(design, "exportManager", None)
if _em is None and hasattr(_ffusion, "ExportManager") and hasattr(_ffusion.ExportManager, "get"):
    _em = _ffusion.ExportManager.get()
if _em is None or not hasattr(_em, "createFusionArchiveExportOptions"):
    raise RuntimeError("ExportManager unavailable in this Fusion version; archive export is not supported")
_opts = _em.createFusionArchiveExportOptions(_path)
_ok = _em.execute(_opts)
if not _ok:
    raise RuntimeError("Fusion archive export failed for {}".format(_path))
_ext_refs = 0
try:
    for _oi in range(_root.occurrences.count):
        _occ = _root.occurrences.item(_oi)
        if bool(getattr(_occ, "isReferencedComponent", False)) or \
                bool(getattr(_occ, "isExternalReference", False)):
            _ext_refs += 1
except Exception:
    pass
_fmt = "F3Z" if _ext_refs > 0 or _path.lower().endswith(".f3z") else "F3D"
_out = {"archive_path": _path, "format": _fmt,
        "bytes": _fos.path.getsize(_path) if _fos.path.exists(_path) else None,
        "externalReferenceCount": _ext_refs}
if _ext_refs > 0 and not _path.lower().endswith(".f3z"):
    _out["warnings"] = ["Source has {} external references; an F3Z archive is required, path extension is not .f3z".format(_ext_refs)]
"""

        if operation == "document_import_archive":
            return common + """
_path = str(_params["archive_path"])
_im = None
for _getter in (lambda: getattr(app, "importManager", None),
                lambda: getattr(design, "importManager", None),
                lambda: getattr(_ffusion, "ImportManager", None) and getattr(_ffusion.ImportManager, "get", lambda: None)()):
    try:
        _candidate = _getter()
    except Exception:
        _candidate = None
    if _candidate is not None:
        _im = _candidate
        break
if _im is None or not hasattr(_im, "createFusionArchiveImportOptions"):
    raise RuntimeError("ImportManager unavailable in this Fusion version; archive import is not supported")
_opts = _im.createFusionArchiveImportOptions(_path)
_new_doc = _im.importToNewDocument(_opts)
if _new_doc is None:
    raise RuntimeError("Archive import returned no document for {}".format(_path))
_out = {"document": _new_doc.name, "isSaved": bool(getattr(_new_doc, "isSaved", False))}
"""

        if operation == "document_import_archive_to_folder":
            return common + """
_path = str(_params["archive_path"])
_folder_name = str(_params["folder_name"])
_save_name = str(_params["save_name"])
_im = None
for _getter in (lambda: getattr(app, "importManager", None),
                lambda: getattr(design, "importManager", None),
                lambda: getattr(_ffusion, "ImportManager", None) and getattr(_ffusion.ImportManager, "get", lambda: None)()):
    try:
        _candidate = _getter()
    except Exception:
        _candidate = None
    if _candidate is not None:
        _im = _candidate
        break
if _im is None or not hasattr(_im, "createFusionArchiveImportOptions"):
    raise RuntimeError("ImportManager unavailable in this Fusion version; archive import is not supported")
_opts = _im.createFusionArchiveImportOptions(_path)
_new_doc = _im.importToNewDocument(_opts)
if _new_doc is None:
    raise RuntimeError("Archive import returned no document for {}".format(_path))
_open_name = _new_doc.name  # keep the OBJECT reference; name resolution is unsafe (duplicates)
_proj = app.data.activeProject
_saved = False
_folder = None
if _proj is not None:
    _folder_root = getattr(_proj, "rootFolder", None) or _proj
    try:
        for _i in range(_folder_root.dataFolders.count):
            _f = _folder_root.dataFolders.item(_i)
            if _f.name == _folder_name:
                _folder = _f
                break
        if _folder is None and hasattr(_folder_root.dataFolders, "add"):
            _folder = _folder_root.dataFolders.add(_folder_name)
    except Exception as _fexc:
        _out = {"document": _open_name, "renamed": False, "saved": False,
                "warning": "folder resolution failed: {}".format(_fexc)}
if _folder is not None:
    try:
        _saved = bool(_new_doc.saveAs(_save_name, _folder, "", ""))
    except Exception as _sexc:
        _out = {"document": _open_name, "renamed": False, "saved": False,
                "warning": "saveAs raised: {}".format(_sexc)}
if "warning" not in _out:
    _renamed = _new_doc.name == _save_name
    _df = None
    try:
        _df = getattr(_new_doc, "dataFile", None)
    except Exception:
        _df = None
    _out = {"document": _new_doc.name, "openName": _open_name, "renamed": _renamed,
            "saved": _saved, "isSaved": bool(getattr(_new_doc, "isSaved", False)),
            "versionId": getattr(_df, "versionId", None) if _df is not None else None,
            "folder": _folder_name, "project": getattr(_proj, "name", None)}
    if not _renamed and _saved:
        _out["warning"] = "saveAs reported success but the open document kept its old name; use the returned identity"
"""

        if operation == "document_save_as":
            return common + """
_name = str(_params["document"])
_save_name = str(_params["save_name"])
_folder_name = str(_params["folder_name"])
_doc = None
for _i in range(app.documents.count):
    _d = app.documents.item(_i)
    if _d.name == _name:
        _doc = _d
        break
if _doc is None:
    raise RuntimeError("Target document not found: {}".format(_name))
_proj = app.data.activeProject
if _proj is None:
    raise RuntimeError("No active Fusion project to save the simulation copy into")
_folder = None
_proj_folder_root = getattr(_proj, "rootFolder", None) or _proj
for _i in range(_proj_folder_root.dataFolders.count):
    _f = _proj_folder_root.dataFolders.item(_i)
    if _f.name == _folder_name:
        _folder = _f
        break
if _folder is None:
    if not hasattr(_proj_folder_root.dataFolders, "add"):
        raise RuntimeError("Folder '{}' not found in project and folder creation is not supported".format(_folder_name))
    _folder = _proj_folder_root.dataFolders.add(_folder_name)
_ok = _doc.saveAs(_save_name, _folder, "", "")
if not _ok:
    raise RuntimeError("saveAs failed for '{}' into '{}'".format(_save_name, _folder_name))
_df = None
try:
    _df = getattr(_doc, "dataFile", None)
except Exception:
    _df = None  # cloud processing may still be pending; identity follows on later inspects
_out = {"document": _doc.name, "dataFile": getattr(_df, "name", None) if _df is not None else None,
        "versionId": getattr(_df, "versionId", None) if _df is not None else None,
        "folder": _folder_name, "project": getattr(_proj, "name", None)}
"""

        if operation == "document_inspect_bodies":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_bodies = []
_root = _doc_design.rootComponent
for _bi in range(_root.bRepBodies.count):
    _b = _root.bRepBodies.item(_bi)
    try:
        _pp = _b.physicalProperties
        _box = _b.boundingBox
        _entry = {"name": _b.name,
                  "nativeId": getattr(_b, "entityToken", None) or _b.name,
                  "volume_cm3": round(_pp.volume, 6),
                  "area_cm2": round(_pp.area, 6),
                  "bbox_mm": [round((_box.maxPoint.x - _box.minPoint.x) * 10.0, 3),
                              round((_box.maxPoint.y - _box.minPoint.y) * 10.0, 3),
                              round((_box.maxPoint.z - _box.minPoint.z) * 10.0, 3)],
                  "faceCount": _b.faces.count,
                  "edgeCount": _b.edges.count,
                  "isSolid": bool(getattr(_b, "isSolid", False))}
        try:
            _m = _b.material
            if _m is not None:
                _entry["material"] = _m.name
        except Exception:
            pass
        _bodies.append(_entry)
    except Exception as _exc:
        _out = {"bodies": _bodies, "counts": {"bodies": len(_bodies)}, "warnings": [str(_exc)]}
if True:
    _out = {"bodies": _bodies, "counts": {"bodies": len(_bodies)}, "warnings": []}
"""

        if operation == "document_inspect_features":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_features = []
_health = {"PASSED": 0, "FAILED": 0, "WARNING": 0, "UNKNOWN": 0}
_tl = _doc_design.timeline
def _tl_index_of(_entity):
    try:
        for _ti in range(_tl.count):
            if _tl.item(_ti).entity is _entity:
                return _ti
    except Exception:
        pass
    return None
_root = _doc_design.rootComponent
for _fi in range(_root.features.count):
    _f = _root.features.item(_fi)
    _errors = []
    _warnings = []
    try:
        for _mi in range(_f.errorMessages.count):
            _errors.append(str(_f.errorMessages.item(_mi)))
        for _wi in range(_f.warningMessages.count):
            _warnings.append(str(_f.warningMessages.item(_wi)))
    except Exception:
        pass
    _health_s = "FAILED" if _errors else ("WARNING" if _warnings else "PASSED")
    _health[_health_s] = _health.get(_health_s, 0) + 1
    _features.append({"name": _f.name,
                      "featureType": getattr(_f, "featureType", None) or type(_f).__name__,
                      "health": _health_s,
                      "errors": _errors,
                      "warnings": _warnings,
                      "timelineIndex": _tl_index_of(_f)})
_out = {"features": _features, "healthCounts": _health,
        "counts": {"features": len(_features)}}
"""

        if operation == "document_list_parameters":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_params_list = []
def _param_entry(_p, _is_user, _editable):
    # value is returned in mm for lengths; angles and other units are passed
    # through with their own unit string (never mislabeled as mm).
    _u = getattr(_p, "unit", "") or "mm"
    try:
        _raw = _p.value
        if _u == "mm":
            _val = round(_raw * 10.0, 6)   # internal length unit is cm
        elif _u == "cm":
            _val = round(_raw, 6)
        elif _u == "m":
            _val = round(_raw / 100.0, 6)
        else:
            _val = round(_raw, 6)          # deg / unitless: already natural units
    except Exception:
        _val = None
    return {"name": _p.name, "expression": _p.expression, "value": _val,
            "unit": _u, "isUserParameter": _is_user, "editable": _editable}
for _pi in range(_doc_design.userParameters.count):
    _params_list.append(_param_entry(_doc_design.userParameters.item(_pi), True, True))
_all = _doc_design.allParameters if hasattr(_doc_design, "allParameters") else None
if _all is not None:
    for _pi in range(_all.count):
        _p = _all.item(_pi)
        if _doc_design.userParameters.itemByName(_p.name) is not None:
            continue  # already captured as a user parameter
        _params_list.append(_param_entry(_p, False,
                                         bool(getattr(_p, "isParametric", True))))
_out = {"parameters": _params_list, "count": len(_params_list)}
"""

        if operation == "document_inspect_assembly_bodies":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_bodies = []
_warnings = []
_occurrences_seen = 0
_failures = 0

def _body_entry(_proxy, _occ_path, _occ_name):
    _pp = _proxy.physicalProperties
    _box = _proxy.boundingBox
    _entry = {"occurrencePath": _occ_path, "occurrenceName": _occ_name,
              "bodyName": _proxy.name,
              "nativeId": getattr(_proxy, "entityToken", None) or _proxy.name,
              "componentId": getattr(_proxy.parentComponent, "entityToken", None)
              if _proxy.parentComponent is not None else None,
              "volume_cm3": round(_pp.volume, 6),
              "area_cm2": round(_pp.area, 6),
              "mass_kg": round(_pp.mass, 9),
              "cog_cm": [round(_pp.centerOfMass.x, 6), round(_pp.centerOfMass.y, 6), round(_pp.centerOfMass.z, 6)],
              "bbox_cm": [round(_box.minPoint.x, 4), round(_box.minPoint.y, 4), round(_box.minPoint.z, 4),
                          round(_box.maxPoint.x, 4), round(_box.maxPoint.y, 4), round(_box.maxPoint.z, 4)],
              "bbox_mm": [round((_box.maxPoint.x - _box.minPoint.x) * 10.0, 3),
                          round((_box.maxPoint.y - _box.minPoint.y) * 10.0, 3),
                          round((_box.maxPoint.z - _box.minPoint.z) * 10.0, 3)],
              "faceCount": _proxy.faces.count, "edgeCount": _proxy.edges.count,
              "isSolid": bool(getattr(_proxy, "isSolid", False)),
              "coordinateFrame": "ROOT_ASSEMBLY_CONTEXT",
              "geometrySignature": None}
    try:
        _m = _proxy.material
        if _m is not None:
            _entry["material"] = _m.name
            try:
                _entry["density_g_cm3"] = round(_m.density, 6)
            except Exception:
                pass
    except Exception:
        pass
    try:
        _pbb = getattr(_proxy, "preciseBoundingBox", None)
        if _pbb is not None:
            _entry["preciseBoundingBox_cm"] = [round(_pbb.minPoint.x, 4), round(_pbb.minPoint.y, 4), round(_pbb.minPoint.z, 4),
                                               round(_pbb.maxPoint.x, 4), round(_pbb.maxPoint.y, 4), round(_pbb.maxPoint.z, 4)]
    except Exception:
        pass
    _sig_src = [_entry["volume_cm3"], _entry["area_cm2"], _entry["faceCount"],
                _entry["edgeCount"], _entry["bbox_mm"]]
    _entry["geometrySignature"] = _fjson.dumps(_sig_src, sort_keys=True)
    return _entry

# Occurrence proxies already express geometry in ROOT ASSEMBLY CONTEXT:
# never apply occurrence.transform2 to proxy geometry (double-transform bug).
def _walk(_occ, _path):
    global _occurrences_seen, _failures
    _occurrences_seen += 1
    _occ_name = _occ.name
    _full = "{}/{}".format(_path, _occ_name) if _path else _occ_name
    try:
        _t2 = getattr(_occ, "transform2", None)
        _matrix = None
        if _t2 is not None:
            _rows = []
            for _r in range(3):
                _row = []
                for _c in range(4):
                    _cell = _t2.cell(_r, _c) if hasattr(_t2, "cell") else None
                    _row.append(round(_cell, 8) if _cell is not None else None)
                _rows.append(_row)
            _matrix = _rows
    except Exception as _te:
        _matrix = None
        _warnings.append("transform2 {}: {}".format(_occ_name, _te))
    for _bi in range(_occ.bRepBodies.count):
        try:
            _b = _occ.bRepBodies.item(_bi)
            _e = _body_entry(_b, _full, _occ_name)
            _e["isReferencedComponent"] = bool(getattr(_occ, "isReferencedComponent", False))
            _e["transform2"] = _matrix
            _bodies.append(_e)
        except Exception as _exc:
            _failures += 1
            _warnings.append("{}: {}".format(_full, _exc))
    for _ci in range(_occ.childOccurrences.count):
        _walk(_occ.childOccurrences.item(_ci), _full)

_root = _doc_design.rootComponent
_top = _root.asOccurrences() if hasattr(_root, "asOccurrences") else None
_top_items = ([_top.item(_i) for _i in range(_top.count)] if _top is not None
              else [_root.occurrences.item(_i) for _i in range(_root.occurrences.count)])
for _top_occ in _top_items:
    _walk(_top_occ, "")
# Root-component native bodies (not part of any occurrence proxy walk above)
for _bi in range(_root.bRepBodies.count):
    try:
        _b = _root.bRepBodies.item(_bi)
        _bodies.append(_body_entry(_b, "root", "root"))
    except Exception as _exc:
        _failures += 1
        _warnings.append("root: {}".format(_exc))
_out = {"bodies": _bodies, "warnings": _warnings,
        "coverage": {"occurrencesDiscovered": _occurrences_seen,
                     "bodiesExtracted": len(_bodies),
                     "failures": _failures,
                     "complete": _failures == 0,
                     "rootContextProxies": True}}
"""

        if operation == "document_inspect_occurrence_transforms":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_occ_list = []
def _walk_t(_occ, _path):
    _occ_name = _occ.name
    _full = "{}/{}".format(_path, _occ_name) if _path else _occ_name
    _matrix = None
    try:
        _t2 = getattr(_occ, "transform2", None)
        if _t2 is not None:
            _matrix = [[round(_t2.cell(_r, _c), 8) for _c in range(4)] for _r in range(3)]
    except Exception:
        pass
    _occ_list.append({"name": _occ_name, "path": _full, "transform2": _matrix,
                      "isReferencedComponent": bool(getattr(_occ, "isReferencedComponent", False))})
    for _ci in range(_occ.childOccurrences.count):
        _walk_t(_occ.childOccurrences.item(_ci), _full)
_root = _doc_design.rootComponent
_top = _root.asOccurrences() if hasattr(_root, "asOccurrences") else None
_top_items = ([_top.item(_i) for _i in range(_top.count)] if _top is not None
              else [_root.occurrences.item(_i) for _i in range(_root.occurrences.count)])
for _top_occ in _top_items:
    _walk_t(_top_occ, "")
_out = {"occurrences": _occ_list, "count": len(_occ_list)}
"""

        if operation == "document_analyze_interference":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
_wanted = _params.get("occurrence_names")
_occs = adsk.core.ObjectCollection.create()
_added = 0
_root = _doc_design.rootComponent
def _collect(_occ):
    global _added
    if _wanted is None or _occ.name in _wanted:
        _occs.add(_occ)
        _added += 1
    for _ci in range(_occ.childOccurrences.count):
        _collect(_occ.childOccurrences.item(_ci))
_top = _root.asOccurrences() if hasattr(_root, "asOccurrences") else None
_top_items = ([_top.item(_i) for _i in range(_top.count)] if _top is not None
              else [_root.occurrences.item(_i) for _i in range(_root.occurrences.count)])
for _top_occ in _top_items:
    _collect(_top_occ)
if _added < 2:
    raise RuntimeError("Interference analysis needs at least 2 occurrences; found {}".format(_added))
_input = _doc_design.createInterferenceInput(_occs)
try:
    _input.areCoincidentFacesIncluded = False
except Exception:
    pass
_results = _doc_design.analyzeInterference(_input)
_pairs = []
for _ri in range(_results.count):
    _res = _results.item(_ri)
    _b1 = _ffusion.BRepBody.cast(_res.entityOne)
    _b2 = _ffusion.BRepBody.cast(_res.entityTwo)
    _ivol = None
    try:
        _ivol = round(_res.interferenceBody.volume, 6)
    except Exception:
        pass
    _pairs.append({"bodyOne": _b1.name if _b1 is not None else str(_res.entityOne),
                   "occurrenceOne": _b1.parentComponent.name if _b1 is not None and _b1.parentComponent is not None else None,
                   "bodyTwo": _b2.name if _b2 is not None else str(_res.entityTwo),
                   "occurrenceTwo": _b2.parentComponent.name if _b2 is not None and _b2.parentComponent is not None else None,
                   "volume_cm3": _ivol})
_out = {"status": "MEASURED", "pairs": _pairs,
        "pairsAnalyzed": _added, "areCoincidentFacesIncluded": False,
        "interferenceCount": len(_pairs), "coverage": {"scope": "all" if _wanted is None else "named",
                                                       "complete": True}}
"""

        if operation == "document_measure_clearance":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc_design = design
try:
    if getattr(_doc, "products", None) is not None and _doc.products.count:
        _cast = _ffusion.Design.cast(_doc.products.item(0))
        if _cast is not None:
            _doc_design = _cast
except Exception:
    pass
def _resolve_body(_spec):
    _occ_name = str(_spec.get("occurrence") or "")
    _body_name = str(_spec.get("body") or "")
    _root = _doc_design.rootComponent
    _found = []
    def _walk_b(_occ, _path):
        _full = "{}/{}".format(_path, _occ.name) if _path else _occ.name
        _base = _occ.name.split(":")[0]  # Fusion appends ":1" occurrence suffixes
        if (_occ_name in ("", "root") and _occ.name == "root") \
                or (_occ_name and (_occ.name == _occ_name or _base == _occ_name
                                   or _full.endswith("/" + _occ_name)
                                   or _full.endswith(_occ_name))):
            for _bi in range(_occ.bRepBodies.count):
                _b = _occ.bRepBodies.item(_bi)
                if _body_name in ("", _b.name):
                    _found.append(_b)
        for _ci in range(_occ.childOccurrences.count):
            _walk_b(_occ.childOccurrences.item(_ci), _full)
    _top = _root.asOccurrences() if hasattr(_root, "asOccurrences") else None
    _top_items = ([_top.item(_i) for _i in range(_top.count)] if _top is not None
                  else [_root.occurrences.item(_i) for _i in range(_root.occurrences.count)])
    for _occ_i in _top_items:
        _walk_b(_occ_i, "")
    if _occ_name in ("", "root"):
        for _bi in range(_root.bRepBodies.count):
            _b = _root.bRepBodies.item(_bi)
            if _body_name in ("", _b.name):
                _found.append(_b)
    if len(_found) != 1:
        raise RuntimeError("Entity resolution ambiguous ({} matches) for occurrence='{}' body='{}'".format(len(_found), _occ_name, _body_name))
    return _found[0]
_b1 = _resolve_body(_params["entity_one"])
_b2 = _resolve_body(_params["entity_two"])
_mgr = getattr(app, "measureManager", None)
if _mgr is None or not hasattr(_mgr, "measureMinimumDistance"):
    raise RuntimeError("MeasureManager unavailable in this Fusion version")
_res = _mgr.measureMinimumDistance(_b1, _b2)
_dist_cm = _res.value
_p1 = getattr(_res, "positionOne", None)
_p2 = getattr(_res, "positionTwo", None)
_out = {"status": "MEASURED",
        "distance_mm": round(_dist_cm * 10.0, 6),
        "unit": "mm",
        "positionOne_cm": [round(_p1.x, 6), round(_p1.y, 6), round(_p1.z, 6)] if _p1 is not None else None,
        "positionTwo_cm": [round(_p2.x, 6), round(_p2.y, 6), round(_p2.z, 6)] if _p2 is not None else None,
        "coordinateFrame": "ROOT_ASSEMBLY_CONTEXT",
        "bodyOne": _b1.name, "bodyTwo": _b2.name}
"""

        if operation == "document_inspect_sketch":
            return common + """
_handle = _params.get("handle")
_target_name = _params.get("sketchName")
_doc = None
if _handle:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved".format(_handle))
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_sk = None
for _si in range(_root.sketches.count):
    _s = _root.sketches.item(_si)
    if _s.name == str(_params.get("sketchName") or ""):
        _sk = _s
        break
if _sk is None:
    raise RuntimeError("Sketch not found: {}".format(_params.get("sketchName")))
_circles = []
for _ci in range(_sk.sketchCurves.sketchCircles.count):
    _c = _sk.sketchCurves.sketchCircles.item(_ci)
    _circles.append({"circleIndex": _ci,
                     "centerX_mm": round(_c.center.x * 10.0, 4),
                     "centerY_mm": round(_c.center.y * 10.0, 4),
                     "diameter_mm": round(_c.radius * 20.0, 4)})
_out = {"sketchName": _sk.name, "circles": _circles,
        "profiles": _sk.profiles.count,
        "dimensionCount": _sk.sketchDimensions.count,
        "constraintCount": _sk.geometricConstraints.count,
        "document": _doc.name}
"""

        if operation == "sketch_create_polygon":
            return common + """
_handle = _params.get("handle")
_doc = None
if _handle:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved".format(_handle))
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_plane = str(_params.get("plane") or "XY")
_plane_obj = {"XY": _root.xYConstructionPlane, "XZ": _root.xZConstructionPlane,
              "YZ": _root.yZConstructionPlane}.get(_plane)
if _plane_obj is None:
    _plane_obj = _root.constructionPlanes.item(0)
    for _ci in range(_root.constructionPlanes.count):
        _cp = _root.constructionPlanes.item(_ci)
        try:
            if _cp.name == _plane:
                _plane_obj = _cp
                break
        except Exception:
            pass
if _plane_obj is None:
    raise RuntimeError("Sketch plane not found: {}".format(_plane))
_sk = _root.sketches.add(_plane_obj)
try:
    _sk.name = str(_params.get("name") or "NPCGE_Polygon")
except Exception:
    pass
_um = _d.unitsManager
_points = _params.get("points") or []
if len(_points) < 3:
    raise RuntimeError("A closed polygon needs at least 3 points")

def _eval_cm(_expr):
    _clean = str(_expr).strip()
    _p = None
    try:
        _p = _d.userParameters.itemByName(_clean)
    except Exception:
        _p = None
    if _p is None:
        try:
            _all = getattr(_d, "allParameters", None)
            _p = _all.itemByName(_clean) if _all is not None else None
        except Exception:
            _p = None
    if _p is not None:
        return round(_p.value, 6)
    try:
        return round(_um.evaluateExpression(_clean, "mm"), 6)
    except Exception:
        return None
_coords = []
for _pt in _points:
    _x = _eval_cm(_pt[0])
    _y = _eval_cm(_pt[1])
    if _x is None or _y is None:
        raise RuntimeError("Cannot evaluate polygon point {} -> {}, {}".format(_pt, _x, _y))
    _coords.append((_x, _y))
_lines = _sk.sketchCurves.sketchLines
_prev = None
for _x, _y in _coords:
    _pt = adsk.core.Point3D.create(_x, _y, 0)
    if _prev is not None:
        _lines.addByTwoPoints(_prev, _pt)
    _prev = _pt
_lines.addByTwoPoints(_prev, adsk.core.Point3D.create(_coords[0][0], _coords[0][1], 0))
_areas = []
try:
    for _pi in range(_sk.profiles.count):
        _areas.append(round(_sk.profiles.item(_pi).areaProperties().area, 6))
except Exception:
    _areas = []
_out = {"sketchName": _sk.name, "sketchToken": getattr(_sk, "entityToken", None),
        "lines": len(_coords), "profiles": _sk.profiles.count,
        "profileAreas_cm2": _areas, "document": _doc.name}
"""

        if operation == "create_offset_plane":
            return common + """
_handle = _params.get("handle")
_doc = None
if _handle:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved".format(_handle))
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_base = str(_params.get("plane") or "XY")
_base_obj = {"XY": _root.xYConstructionPlane, "XZ": _root.xZConstructionPlane,
             "YZ": _root.yZConstructionPlane}.get(_base)
if _base_obj is None:
    raise RuntimeError("Unsupported base plane: {}".format(_base))
_offset = str(_params.get("offsetExpression") or "10 mm")
_planes = _root.constructionPlanes
_cp_input = _planes.createInput()
_cp_input.setByOffset(_base_obj, adsk.core.ValueInput.createByString(_offset))
_cp = _planes.add(_cp_input)
try:
    _cp.name = str(_params.get("name") or "NPCGE_Plane")
except Exception:
    pass
_out = {"planeName": _cp.name, "planeToken": getattr(_cp, "entityToken", None),
        "basePlane": _base, "offsetExpression": _offset, "document": _doc.name}
"""

        if operation == "revolve_profile":
            return common + """
_handle = _params.get("handle")
_doc = None
if _handle:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved".format(_handle))
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_sketch_name = str(_params.get("sketchName") or "")
_sk = None
for _si in range(_root.sketches.count):
    _s = _root.sketches.item(_si)
    if _s.name == _sketch_name:
        _sk = _s
        break
if _sk is None:
    _available = [_root.sketches.item(_i).name for _i in range(_root.sketches.count)]
    raise RuntimeError("REFERENCE_NOT_FOUND: sketch '{}' does not exist; available: {}".format(_sketch_name, _available))
_profile_index = int(_params.get("profileIndex") or 0)
_selector = str(_params.get("profileSelector") or "INDEX")
# §8 selector resolution — kinds: INDEX / MAIN_PROFILE / AREA_RANGE (mm²) /
# CENTROID_IN (mm + tolerance) / LOOP_COUNT. Outcomes: EXACT_RESOLUTION,
# VERIFIED_STRUCTURAL, AMBIGUOUS (>1 candidates → structured refusal),
# NOT_FOUND. Never first-match on ambiguity.
_selector_obj = _params.get("profileSelectorObj") or {"kind": str(_params.get("profileSelector") or "INDEX")}
if not isinstance(_selector_obj, dict):
    _selector_obj = {"kind": str(_selector_obj)}
_kind = str(_selector_obj.get("kind") or "INDEX")
_resolution_outcome = "EXACT_RESOLUTION"
_selector_candidates = []
if _kind in ("MAIN_PROFILE", "AREA_RANGE", "CENTROID_IN", "LOOP_COUNT"):
    _profile_infos = []
    for _pi in range(_sk.profiles.count):
        try:
            _ap = _sk.profiles.item(_pi).areaProperties()
            _area_cm2 = float(_ap.area)
            _cx_cm, _cy_cm = float(_ap.centroid.x), float(_ap.centroid.y)
        except Exception:
            continue
        _loops = _sk.profiles.item(_pi).profileLoops.count
        _profile_infos.append({"index": _pi, "areaMm2": _area_cm2 * 100.0,
                               "centroidXMm": _cx_cm * 10.0, "centroidYMm": _cy_cm * 10.0,
                               "loops": _loops})
    if _kind == "MAIN_PROFILE":
        if not _profile_infos:
            raise RuntimeError("REFERENCE_NOT_FOUND: no closed profiles in sketch '{}'".format(_sketch_name))
        _best = max(_profile_infos, key=lambda p: p["areaMm2"])
        _profile_index = _best["index"]
        _resolution_outcome = "VERIFIED_STRUCTURAL"
    elif _kind == "AREA_RANGE":
        _lo, _hi = float(_selector_obj.get("areaMinMm2")), float(_selector_obj.get("areaMaxMm2"))
        _hits = [p for p in _profile_infos if _lo <= p["areaMm2"] <= _hi]
        _selector_candidates = _hits
        if len(_hits) > 1:
            raise RuntimeError("AMBIGUOUS_PROFILE: {} profiles match AREA_RANGE [{}, {}] mm2; candidates: {}".format(
                len(_hits), _lo, _hi, [(p["index"], round(p["areaMm2"], 2)) for p in _hits]))
        if not _hits:
            raise RuntimeError("PROFILE_NOT_FOUND: no profile within AREA_RANGE [{}, {}] mm2; available: {}".format(
                _lo, _hi, [(p["index"], round(p["areaMm2"], 2)) for p in _profile_infos]))
        _profile_index = _hits[0]["index"]
    elif _kind == "CENTROID_IN":
        _tol = float(_selector_obj.get("toleranceMm") or 0.5)
        _tx, _ty = float(_selector_obj.get("centroidXMm")), float(_selector_obj.get("centroidYMm"))
        _hits = [p for p in _profile_infos
                 if abs(p["centroidXMm"] - _tx) <= _tol and abs(p["centroidYMm"] - _ty) <= _tol]
        _selector_candidates = _hits
        if len(_hits) > 1:
            raise RuntimeError("AMBIGUOUS_PROFILE: {} profiles near centroid ({}, {}) +/-{} mm; candidates: {}".format(
                len(_hits), _tx, _ty, _tol, [(p["index"], p["centroidXMm"], p["centroidYMm"]) for p in _hits]))
        if not _hits:
            raise RuntimeError("PROFILE_NOT_FOUND: no profile near centroid ({}, {}) +/-{} mm; available: {}".format(
                _tx, _ty, _tol, [(p["index"], p["centroidXMm"], p["centroidYMm"]) for p in _profile_infos]))
        _profile_index = _hits[0]["index"]
    elif _kind == "LOOP_COUNT":
        _n = int(_selector_obj.get("loops"))
        _hits = [p for p in _profile_infos if p["loops"] == _n]
        _selector_candidates = _hits
        if len(_hits) > 1:
            raise RuntimeError("AMBIGUOUS_PROFILE: {} profiles with {} loops; candidates: {}".format(
                len(_hits), _n, [p["index"] for p in _hits]))
        if not _hits:
            raise RuntimeError("PROFILE_NOT_FOUND: no profile with {} loops; available: {}".format(
                _n, [(p["index"], p["loops"]) for p in _profile_infos]))
        _profile_index = _hits[0]["index"]
_profile = _sk.profiles.item(min(_profile_index, _sk.profiles.count - 1))
_axis_points = _params.get("axisPointA") and _params.get("axisPointB")
_um = _d.unitsManager
def _eval_cm(_expr):
    _clean = str(_expr).strip()
    _p = None
    try:
        _p = _d.userParameters.itemByName(_clean)
    except Exception:
        _p = None
    if _p is not None:
        return _p.value
    try:
        return _um.evaluateExpression(_clean, "mm")
    except Exception:
        return None
if _axis_points:
    _a = _params.get("axisPointA")
    _b = _params.get("axisPointB")
    _ax_cm = [_eval_cm(_a[0]), _eval_cm(_a[1])]
    _bx_cm = [_eval_cm(_b[0]), _eval_cm(_b[1])]
    # Reuse an existing collinear sketch line as the axis (drawing a second line
    # across the profile splits it and makes the revolve profile invalid).
    _axis_line = None
    for _li in range(_sk.sketchCurves.sketchLines.count):
        _l = _sk.sketchCurves.sketchLines.item(_li)
        try:
            _s = _l.startSketchPoint.geometry
            _e = _l.endSketchPoint.geometry
            if (abs(_s.y) < 1e-6 and abs(_e.y) < 1e-6
                    and abs(_s.x) < 1e-6 or (abs(_s.y - _ax_cm[1]) < 1e-6
                                             and abs(_e.y - _bx_cm[1]) < 1e-6)):
                _axis_line = _l
                break
        except Exception:
            continue
    if _axis_line is None:
        _axis_line = _sk.sketchCurves.sketchLines.addByTwoPoints(
            adsk.core.Point3D.create(_ax_cm[0], _ax_cm[1], 0),
            adsk.core.Point3D.create(_bx_cm[0], _bx_cm[1], 0))
else:
    raise RuntimeError("revolve requires axisPointA/axisPointB")
_angle = str(_params.get("angleExpression") or "360 deg")
_rev = _root.features.revolveFeatures
_in = _rev.createInput(_profile, _axis_line, _ffusion.FeatureOperations.NewBodyFeatureOperation)
try:
    _in.setAngleExtent(False, adsk.core.ValueInput.createByString(_angle))
except Exception:
    _in.setAngleExtent(False, adsk.core.ValueInput.createByReal(360.0))
_feature = _rev.add(_in)
_bodies = []
if _feature.bodies is not None:
    for _bi in range(_feature.bodies.count):
        _b = _feature.bodies.item(_bi)
        _bodies.append({"name": _b.name, "nativeId": getattr(_b, "entityToken", None)})
_err_count = 0
try:
    _err_count = _feature.errorMessages.count
except Exception:
    _err_count = 0
_out = {"featureName": _feature.name, "angleExpression": _angle,
        "profileSelector": _kind, "profileIndex": _profile_index,
        "resolutionOutcome": _resolution_outcome,
        "selectorCandidates": _selector_candidates,
        "sketchUsed": _sk.name, "bodies": _bodies,
        "health": "FAILED" if _err_count else "PASSED", "document": _doc.name}
"""

        if operation == "create_circular_pattern":
            return common + """
# §9/§12: feature-level associative circular pattern. The parent feature's
# occurrences recompute from it — moving the parent moves every instance.
_feature_name = str(_params.get("featureName") or "")
_count_expr = str(_params.get("countExpression") or "6")
_angle_expr = str(_params.get("angleExpression") or "360 deg")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_feature = None
for _fi in range(_root.features.count):
    _f = _root.features.item(_fi)
    if _f.name == _feature_name:
        _feature = _f
        break
if _feature is None:
    raise RuntimeError("REFERENCE_NOT_FOUND: feature '{}' not found in timeline".format(_feature_name))
try:
    _count = int(float(_count_expr))
except Exception:
    _count = 6
if _count < 2:
    raise RuntimeError("INVALID_ARGUMENT: circular pattern count must be >= 2, got {}".format(_count))
_axis_input = _root.constructionAxes.createInput()
try:
    _origin = adsk.core.Point3D.create(0, 0, 0)
    _tip = adsk.core.Point3D.create(0, 0, 1.0)
    _axis_input.setByTwoPoints(_origin, _tip)
    _axis = _root.constructionAxes.add(_axis_input)
except Exception as _aexc:
    raise RuntimeError("AXIS_CREATION_FAILED: {}".format(_aexc))
_coll = adsk.core.ObjectCollection.create()
_coll.add(_feature)
_patterns = _root.features.circularPatternFeatures
_pin = _patterns.createInput(_coll, _axis)
_pin.setDistanceExtent(False, adsk.core.ValueInput.createByString(_angle_expr))
_pin.quantity = adsk.core.ValueInput.createByReal(float(_count))
_pin.isSymmetric = False
try:
    _pin.quantityOne = adsk.core.ValueInput.createByReal(float(_count))
except Exception:
    pass
try:
    _pf = _patterns.add(_pin)
except Exception as _pexc:
    raise RuntimeError("CircularPattern failed: {} (count expr: {})".format(_pexc, _count_expr))
_out = {"featureName": _pf.name, "parentFeature": _feature_name,
        "occurrences": _count, "axis": "Z", "document": _doc.name,
        "bodies": [{"name": _b.name} for _b in (_pf.bodies or [])]}
"""

        if operation == "create_fillet":
            return common + """
# §9: constant-radius fillet with an edge selector (INDEX / LENGTH_RANGE / ALL).
_body_name = str(_params.get("bodyName") or "Body1")
_selector = _params.get("edgeSelector") or {"kind": "ALL"}
if not isinstance(_selector, dict):
    _selector = {"kind": str(_selector)}
_radius_expr = str(_params.get("radiusExpression") or "3 mm")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_body = None
for _bi in range(_root.bRepBodies.count):
    _b = _root.bRepBodies.item(_bi)
    if _b.name == _body_name:
        _body = _b
        break
if _body is None:
    raise RuntimeError("REFERENCE_NOT_FOUND: body '{}' not found".format(_body_name))
_edges = adsk.core.ObjectCollection.create()
_edge_list = []
_sel_kind = str(_selector.get("kind") or "ALL")
for _ei in range(_body.edges.count):
    _e = _body.edges.item(_ei)
    _len_mm = 0.0
    try:
        _len_mm = _e.length * 10.0
    except Exception:
        pass
    _take = (_sel_kind == "ALL"
             or (_sel_kind == "INDEX" and _ei == int(_selector.get("index")))
             or (_sel_kind == "LENGTH_RANGE" and _len_mm >= float(_selector.get("minLengthMm") or 0)))
    if _take:
        _edges.add(_e)
        _edge_list.append({"index": _ei, "lengthMm": round(_len_mm, 3)})
if _edges.count == 0:
    raise RuntimeError("EDGE_SELECTOR_EMPTY: no edges matched {} (body has {} edges)".format(
        _selector, _body.edges.count))
_fillets = _root.features.filletFeatures
_fin = _fillets.createInput()
_fin.addConstantRadiusEdgeSet(_edges, adsk.core.ValueInput.createByString(_radius_expr), True)
try:
    _ff = _fillets.add(_fin)
except Exception as _fexc:
    raise RuntimeError("Fillet failed: {} (selector: {}, radius: {})".format(_fexc, _selector, _radius_expr))
_out = {"featureName": _ff.name, "body": _body_name, "radiusExpression": _radius_expr,
        "edgeSelector": _sel_kind, "filletedEdges": _edge_list,
        "document": _doc.name,
        "bodies": [{"name": _b.name} for _b in (_ff.bodies or [])]}
"""

        if operation == "document_probe_identity":
            return common + """
# NPCGE V2.1 (spec §4.1): identity evidence for a document — every ForgeCAD
# attribute, product state and save state. Read-only.
_target_name = _params.get("document")
_target_index = _params.get("documentIndex")
_handle = _params.get("handle")
_doc = None
if _handle:
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        _attr = None
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
elif _target_name:
    _candidates = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                   if _d.name == _target_name]
    if len(_candidates) == 1:
        _doc = _candidates[0]
    elif _target_index is not None:
        _doc = app.documents.item(int(_target_index))
if _doc is None:
    raise RuntimeError("document_probe_identity: no unique document target")
_attrs = []
for _i in range(_doc.attributes.count):
    _a = _doc.attributes.item(_i)
    try:
        _attrs.append({"group": _a.groupName, "name": _a.name, "value": _a.value})
    except Exception:
        pass
_is_valid = True
try:
    _is_valid = bool(_doc.isValid)
except Exception:
    _is_valid = False
_out = {"document": _doc.name, "attributes": _attrs, "isValid": _is_valid,
        "products": _doc.products.count, "isSaved": bool(_doc.isSaved)}
"""

        if operation == "document_select_face":
            return common + """
# §8.2 face selectors: structured candidates — surface type, normal, area,
# centroid, parent body. Ambiguity is the CALLER's decision; this op never picks.
_target_body = _params.get("bodyName")
_normal = _params.get("normalDirection")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_faces = []
_bodies = [_root.bRepBodies.item(_i) for _i in range(_root.bRepBodies.count)]
for _b in _bodies:
    if _target_body and _b.name != _target_body:
        continue
    for _fi in range(_b.faces.count):
        _f = _b.faces.item(_fi)
        try:
            _geom = _f.geometry
            _stype = _geom.surfaceType
            _normal = _f.normal  # varies for parametric surfaces
            _nx, _ny, _nz = (_normal.x, _normal.y, _normal.z) if _normal else (None, None, None)
            _area_cm2 = _f.areaProperties().area
            _faces.append({"body": _b.name, "index": _fi,
                           "surfaceType": str(_stype),
                           "normal_cm": [_nx, _ny, _nz],
                           "areaMm2": _area_cm2 * 100.0,
                           "nativeId": getattr(_f, "entityToken", None)})
        except Exception:
            continue
_out = {"candidates": _faces, "count": len(_faces),
        "resolutionOutcome": "GEOMETRIC_MATCH" if _faces else "NOT_FOUND",
        "document": _doc.name}
"""

        if operation == "document_select_edge":
            return common + """
# §8.3 edge selectors: structured candidates — curve type, length, radius,
# parent body. The caller refines; this op enumerates.
_target_body = _params.get("bodyName")
_min_len = _params.get("minLengthMm")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_edges = []
_bodies = [_root.bRepBodies.item(_i) for _i in range(_root.bRepBodies.count)]
for _b in _bodies:
    if _target_body and _b.name != _target_body:
        continue
    for _ei in range(_b.edges.count):
        _e = _b.edges.item(_ei)
        try:
            _geom = _e.geometry
            _etype = _geom.curveType
            _len_cm = _e.length
            _radius_cm = None
            try:
                _radius_cm = _geom.circle.radius if _etype == adsk.core.Curve3DTypes.CircleCurve3DType else None
            except Exception:
                _radius_cm = None
            _edges.append({"body": _b.name, "index": _ei,
                           "curveType": str(_etype),
                           "lengthMm": _len_cm * 10.0,
                           "radiusMm": (_radius_cm * 10.0) if _radius_cm else None,
                           "nativeId": getattr(_e, "entityToken", None)})
        except Exception:
            continue
if _min_len is not None:
    _edges = [e for e in _edges if e["lengthMm"] >= float(_min_len)]
_out = {"candidates": _edges, "count": len(_edges),
        "resolutionOutcome": "GEOMETRIC_MATCH" if _edges else "NOT_FOUND",
        "document": _doc.name}
"""

        if operation == "document_register_handle":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1 and _target_index is not None:
        _doc = app.documents.item(int(_target_index))
    elif len(_matches) > 1:
        raise RuntimeError("Document name '{}' is ambiguous; pass documentIndex".format(_target_name))
    elif _target_index is not None:
        _doc = app.documents.item(int(_target_index))
if _doc is None:
    raise RuntimeError("No document to register a handle for")
import uuid as _uuid
_force_new = bool(_params.get("force_new"))
_session_token = _params.get("sessionToken")
_handle = "hdl_{}".format(_uuid.uuid4().hex[:12])
try:
    _existing = _doc.attributes.itemByName("ForgeCAD", "handle")
    if _existing is not None and not _force_new:
        _handle = _existing.value  # re-registering returns the stable handle
    else:
        if _existing is not None and _force_new:
            _existing.deleteMe()
        _doc.attributes.add("ForgeCAD", "handle", _handle)
    if _session_token:
        try:
            _stale = _doc.attributes.itemByName("ForgeCAD", "session")
            if _stale is not None:
                _stale.deleteMe()
        except Exception:
            pass
        _doc.attributes.add("ForgeCAD", "session", str(_session_token))
except Exception as _aexc:
    raise RuntimeError("Handle registration failed: {}".format(_aexc))
_index = None
for _i in range(app.documents.count):
    if app.documents.item(_i).name == _doc.name:
        pass
_out = {"handle": _handle, "document": _doc.name,
        "documentIndexHint": _params.get("documentIndex"),
        "note": "handle is authoritative; name/index are lookup hints only"}
"""

        if operation == "document_resolve_handle":
            return common + """
_handle = str(_params.get("handle") or "")
if not _handle:
    raise RuntimeError("handle is required")
# NPCGE V2.1 (spec §4.2): scan ALL open documents — a handle is not assumed
# globally unique. Copies/imports may inherit the attribute; resolution is
# refused when more than one document carries it.
_matches = []
for _i in range(app.documents.count):
    _d = app.documents.item(_i)
    _attr = None
    try:
        _attr = _d.attributes.itemByName("ForgeCAD", "handle")
    except Exception:
        _attr = None
    if _attr is not None and _attr.value == _handle:
        _matches.append((_d, _i))
if len(_matches) > 1:
    _out = {"found": False, "ambiguous": True, "handle": _handle,
            "matches": len(_matches),
            "reason": "AMBIGUOUS_DOCUMENT_HANDLE: {} open documents carry handle {}".format(len(_matches), _handle)}
else:
    _found = _matches[0] if _matches else None
    if _found is None:
        _out = {"found": False, "ambiguous": False, "handle": _handle, "matches": 0,
                "reason": "no open document carries this handle (closed, replaced, or session restart)"}
    else:
        _doc, _index = _found
        _valid = True
        try:
            _valid = bool(_doc.isValid) and _doc.products.count > 0
        except Exception:
            _valid = False
        _out = {"found": True, "valid": _valid, "handle": _handle, "matches": 1,
                "ambiguous": False,
                "document": _doc.name, "documentIndex": _index,
                "designType": "parametric" if _doc.products.count else None}
"""

        if operation == "document_create_design":
            return common + """
_name = str(_params.get("name") or "NPCGE_Design")
_count_before = app.documents.count
_new = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
_d = _ffusion.Design.cast(_new.products.item(0))
if _d is None:
    raise RuntimeError("Created document is not in parametric design mode")
_d.designType = _ffusion.DesignTypes.ParametricDesignType
# SWIG proxies break `is` identity comparisons across items — the new document
# is appended last in the collection (verified live on 2706).
_index = app.documents.count - 1 if app.documents.count > _count_before else None
if _index is None:
    raise RuntimeError("Document creation did not register a new document")
_out = {"document": _new.name, "documentIndex": _index,
        "designType": "parametric",
        "requestedName": _name, "note": "unsaved workspace; identity is the session handle (name + documentIndex)"}
"""

        if operation == "sketch_create_rectangle":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Generation workspace not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_plane = str(_params.get("plane") or "XY")
_plane_obj = {"XY": _root.xYConstructionPlane, "XZ": _root.xZConstructionPlane,
              "YZ": _root.yZConstructionPlane}.get(_plane)
if _plane_obj is None:
    for _ci in range(_root.constructionPlanes.count):
        _cp = _root.constructionPlanes.item(_ci)
        try:
            if _cp.name == _plane:
                _plane_obj = _cp
                break
        except Exception:
            pass
if _plane_obj is None:
    raise RuntimeError("Unsupported sketch plane: {}".format(_plane))
_sk = _root.sketches.add(_plane_obj)
try:
    _sk.name = str(_params.get("name") or "NPCGE_Sketch")
except Exception:
    pass
_w = str(_params.get("widthExpression") or "100 mm")
_h = str(_params.get("heightExpression") or "100 mm")
_sx = str(_params.get("startXExpression") or "0 mm")
_sy = str(_params.get("startYExpression") or "0 mm")
_um_rect = _d.unitsManager
def _rect_eval_cm(_expr):
    _clean = str(_expr).strip()
    _p = None
    try:
        _p = _d.userParameters.itemByName(_clean)
    except Exception:
        _p = None
    if _p is None:
        try:
            _all = getattr(_d, "allParameters", None)
            _p = _all.itemByName(_clean) if _all is not None else None
        except Exception:
            _p = None
    if _p is not None:
        return _p.value
    try:
        return _um_rect.evaluateExpression(_clean, "mm")
    except Exception:
        return 0.0
_sx_cm = _rect_eval_cm(_sx)
_sy_cm = _rect_eval_cm(_sy)
_w_cm = _rect_eval_cm(_w)
_h_cm = _rect_eval_cm(_h)
if _w_cm <= 0 or _h_cm <= 0:
    raise RuntimeError("Cannot evaluate rectangle dimensions: {} {}".format(_w, _h))
# Draw at the EVALUATED parametric size. Live limitation (2706): sketch-dimension
# expressions bind but do not drive geometry, so parametric edits are realized by
# plan-revision rebuilds with re-evaluated dimensions (spec §12.3).
_r = _sk.sketchCurves.sketchLines.addTwoPointRectangle(
    adsk.core.Point3D.create(_sx_cm, _sy_cm, 0),
    adsk.core.Point3D.create(_sx_cm + _w_cm, _sy_cm + _h_cm, 0))
_dims = []
try:
    _p_origin = _sk.originPoint
    _p_far = _r.item(0).endSketchPoint
    # Horizontal/Vertical orientations measure X and Y independently (ALIGNED
    # dims measure the diagonal - live finding via parametric mutations).
    _text = adsk.core.Point3D.create(6.0, -1.0, 0)
    _dim = _sk.sketchDimensions.addDistanceDimension(
        _p_origin, _p_far,
        int(_ffusion.DimensionOrientations.HorizontalDimensionOrientation),
        _text, True)
    try:
        _dim.expression = _w
        _dims.append(_dim.expression)
    except Exception as _we:
        _dims.append("WIDTH_BIND_FAILED: {}".format(_we))
    _text2 = adsk.core.Point3D.create(-1.0, 4.0, 0)
    _dim2 = _sk.sketchDimensions.addDistanceDimension(
        _p_origin, _p_far,
        int(_ffusion.DimensionOrientations.VerticalDimensionOrientation),
        _text2, True)
    try:
        _dim2.expression = _h
        _dims.append(_dim2.expression)
    except Exception as _he:
        _dims.append("HEIGHT_BIND_FAILED: {}".format(_he))
except Exception as _dexc:
    _dims.append("DIM_FAILED: {}".format(_dexc))
_out = {"sketchName": _sk.name, "sketchToken": getattr(_sk, "entityToken", None),
        "lines": _r.count, "profiles": _sk.profiles.count,
        "dimensionExpressions": _dims,
        "widthRequested": _w, "heightRequested": _h,
        "document": _doc.name}
"""

        if operation == "sketch_create_circle":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Generation workspace not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_plane = str(_params.get("plane") or "XY")
_plane_obj = {"XY": _root.xYConstructionPlane, "XZ": _root.xZConstructionPlane,
              "YZ": _root.yZConstructionPlane}.get(_plane)
if _plane_obj is None:
    raise RuntimeError("Unsupported sketch plane: {}".format(_plane))
_sketch_name = str(_params.get("name") or "")
_sk = None
if _sketch_name:
    for _si in range(_root.sketches.count):
        _s = _root.sketches.item(_si)
        if _s.name == _sketch_name:
            _sk = _s
            break
if _sk is None:
    _sk = _root.sketches.add(_plane_obj)
try:
    _sk.name = _sketch_name or "NPCGE_Circle"
except Exception:
    pass
_cx = str(_params.get("centerXExpression") or "0 mm")
_cy = str(_params.get("centerYExpression") or "0 mm")
_cd = str(_params.get("diameterExpression") or "10 mm")
_um = _d.unitsManager
def _eval_cm(_expr):
    # Evaluate any expression to INTERNAL cm (Fusion evaluateExpression returns
    # internal units regardless of the requested target unit - live finding on
    # 2706). Parameter references are read natively.
    _clean = str(_expr).strip()
    _p = None
    if _clean and not _clean[0].isdigit() and _clean[0] != "-":
        try:
            _p = _d.userParameters.itemByName(_clean)
        except Exception:
            _p = None
        if _p is None:
            try:
                _all = getattr(_d, "allParameters", None)
                _p = _all.itemByName(_clean) if _all is not None else None
            except Exception:
                _p = None
    if _p is not None:
        try:
            return round(_p.value, 6)
        except Exception:
            return None
    try:
        return round(_um.evaluateExpression(_clean, "mm"), 6)
    except Exception:
        return None
_cx_cm = _eval_cm(_cx)
_cy_cm = _eval_cm(_cy)
_r_cm = (_eval_cm(_cd) or 0.0) / 2.0
if _cx_cm is None or _cy_cm is None or _r_cm <= 0:
    raise RuntimeError("Cannot evaluate circle expressions: {} {} {}".format(_cx, _cy, _cd))
_circle = _sk.sketchCurves.sketchCircles.addByCenterRadius(
    adsk.core.Point3D.create(_cx_cm, _cy_cm, 0), _r_cm)
_circle_added = True
# Position dimensions bound to user parameters: the hole centre MOVES when the
# driving parameters change (spec §4.4 parametric positioning).
_position_dims = []
_pxo = _params.get("positionXExpression")
_pyo = _params.get("positionYExpression")
try:
    _center_pt = _circle.centerSketchPoint
    _origin_pt = _sk.originPoint
    if _pxo:
        _dx = _sk.sketchDimensions.addDistanceDimension(
            _origin_pt, _center_pt,
            int(_ffusion.DimensionOrientations.HorizontalDimensionOrientation),
            adsk.core.Point3D.create(_cx_cm / 2.0, _cy_cm - 0.5, 0), True)
        try:
            _dx.parameter.expression = str(_pxo)
            _position_dims.append(_dx.parameter.expression)
        except Exception as _pe:
            _position_dims.append("X_BIND_FAILED: {}".format(_pe))
    if _pyo:
        _dy = _sk.sketchDimensions.addDistanceDimension(
            _origin_pt, _center_pt,
            int(_ffusion.DimensionOrientations.VerticalDimensionOrientation),
            adsk.core.Point3D.create(_cx_cm - 0.5, _cy_cm / 2.0, 0), True)
        try:
            _dy.parameter.expression = str(_pyo)
            _position_dims.append(_dy.parameter.expression)
        except Exception as _pe:
            _position_dims.append("Y_BIND_FAILED: {}".format(_pe))
except Exception as _pexc:
    _position_dims.append("POSITION_DIM_FAILED: {}".format(_pexc))
_dim_expr = None
try:
    _dim = _sk.sketchDimensions.addDiameterDimension(
        _circle, adsk.core.Point3D.create(_cx_cm + _r_cm, _cy_cm, 0), True)
    try:
        _dim.parameter.expression = _cd  # SketchDiameterDimension has no .expression
        _dim_expr = _dim.parameter.expression
    except Exception as _bexc:
        _dim_expr = "DIAM_BIND_FAILED: {}".format(_bexc)
except Exception as _dexc:
    _dim_expr = "DIAM_DIM_FAILED: {}".format(_dexc)
_out = {"sketchName": _sk.name, "sketchToken": getattr(_sk, "entityToken", None),
        "circleToken": getattr(_circle, "entityToken", None),
        "circleIndex": _sk.sketchCurves.sketchCircles.count - 1,
        "center_mm": [round(_cx_cm * 10.0, 4), round(_cy_cm * 10.0, 4)],
        "diameter_mm": round(_r_cm * 20.0, 4),
        "diameterExpression": _dim_expr, "profiles": _sk.profiles.count,
        "positionDimensions": _position_dims,
        "document": _doc.name}
"""

        if operation == "extrude_profile":
            return common + """
_name = str(_params.get("document") or "")
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_d = _ffusion.Design.cast(_doc.products.item(0))
_root = _d.rootComponent
_sketch_name = str(_params.get("sketchName") or "")
_sk = None
for _si in range(_root.sketches.count):
    _s = _root.sketches.item(_si)
    if _s.name == _sketch_name:
        _sk = _s
        break
if _sk is None:
    # NO fallback to "latest sketch" (spec §4.2): a failed semantic reference is
    # a structured error — silently selecting another entity is forbidden.
    _available = [_root.sketches.item(_i).name for _i in range(_root.sketches.count)]
    raise RuntimeError("REFERENCE_NOT_FOUND: sketch '{}' does not exist in the "
                       "registered workspace; available sketches: {}".format(_sketch_name, _available))
if _sk.profiles.count < 1:
    raise RuntimeError("Sketch '{}' has no closed profile".format(_sk.name))
_profile_index = int(_params.get("profileIndex") or 0)
_profile = _sk.profiles.item(min(_profile_index, _sk.profiles.count - 1))
_dist = str(_params.get("distanceExpression") or "10 mm")
_operation = str(_params.get("operation") or "NEW_BODY")
_op = {"NEW_BODY": _ffusion.FeatureOperations.NewBodyFeatureOperation,
       "CUT": _ffusion.FeatureOperations.CutFeatureOperation,
       "JOIN": _ffusion.FeatureOperations.JoinFeatureOperation}.get(_operation)
if _op is None:
    raise RuntimeError("Unsupported extrude operation: {}".format(_operation))
_ex = _root.features.extrudeFeatures
_in = _ex.createInput(_profile, _op)
_bound_expression = None
try:
    _in.setDistanceExtent(False, adsk.core.ValueInput.createByString(_dist))
except Exception:
    # Two-step parametric binding (live finding): after sketch-dimension
    # auto-parameters exist, createByString(<param>) can fail with
    # "invalid expression". Evaluate the value, extrude, then bind the
    # feature's extent parameter expression to the user parameter.
    _value_mm = _d.unitsManager.evaluateExpression(_dist, "mm")
    _in.setDistanceExtent(False, adsk.core.ValueInput.createByReal(_value_mm / 10.0))
_feature = _ex.add(_in)
try:
    _extent_distance = getattr(getattr(_feature, "extentOne", None), "distance", None)
    if _extent_distance is not None:
        _extent_distance.expression = _dist
        _bound_expression = _extent_distance.expression
    else:
        _bound_expression = "BIND_FAILED: no extentOne.distance on the feature"
except Exception as _bexc:
    _bound_expression = "BIND_FAILED: {}".format(_bexc)
_bodies = []
if _feature.bodies is not None:
    for _bi in range(_feature.bodies.count):
        _b = _feature.bodies.item(_bi)
        _bodies.append({"name": _b.name, "nativeId": getattr(_b, "entityToken", None)})
_err_count = 0
try:
    _err_count = _feature.errorMessages.count
except Exception:
    _err_count = 0
_out = {"featureName": _feature.name, "operation": _operation,
        "distanceExpression": _dist, "boundExpression": _bound_expression,
        "sketchUsed": _sk.name, "bodies": _bodies,
        "health": "FAILED" if _err_count else "PASSED", "document": _doc.name}
"""

        if operation == "document_activate":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_doc.activate()
_out = {"activated": app.activeDocument.name if app.activeDocument else _target_name}
if _target_name is not None and app.activeDocument is not None and app.activeDocument.name != _target_name:
    raise RuntimeError("Activation failed: active document is '{}' not '{}'".format(app.activeDocument.name, _target_name))
"""

        if operation == "document_set_parameter":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_target_design = _ffusion.Design.cast(_doc.products.item(0)) if getattr(_doc, "products", None) and _doc.products.count else None
if _target_design is None:
    raise RuntimeError("Document '{}' does not contain a parametric design".format(_name))
_pname = str(_params["name"])
_pval = _params["value"]
_expr = str(_pval.get("expression")) if _pval.get("expression") is not None \
    else "{} {}".format(_pval["value"], _pval["unit"])
_up = _target_design.userParameters
_existing = _up.itemByName(_pname)
_before = _existing.expression if _existing is not None else None
if _existing is not None:
    _existing.expression = _expr
    _after_param = _existing
else:
    _model_param = None
    _all = getattr(_target_design, "allParameters", None)
    if _all is not None:
        try:
            _model_param = _all.itemByName(_pname)
        except Exception:
            _model_param = None
    if _model_param is not None and bool(getattr(_model_param, "isParametric", True)):
        # Sketch-dimension / model parameter: set the expression on it directly.
        _before = _model_param.expression
        _model_param.expression = _expr
        _after_param = _model_param
    else:
        # Fusion 2706+: userParameters.add accepts a unit STRING; the UnitTypes
        # enum no longer exists on adsk.fusion (verified live).
        _unit_str = {"length": "mm", "angle": "deg"}.get(_pval.get("dimension"), "")
        try:
            _after_param = _up.add(_pname, _fcore.ValueInput.createByString(_expr), _unit_str, "")
        except Exception:
            _unit_enum = getattr(_ffusion, "UnitTypes", None)
            _enum_val = (getattr(_unit_enum, "LengthUnitType", None) if _pval.get("dimension") == "length"
                         else getattr(_unit_enum, "AngleUnitType", None) if _pval.get("dimension") == "angle"
                         else getattr(_unit_enum, "UnitlessUnitType", None))
            _after_param = _up.add(_pname, _fcore.ValueInput.createByString(_expr), _enum_val, "")
_out = {"parameter": _pname, "before": _before, "after": _after_param.expression,
        "document": _doc.name, "created": _before is None}
"""

        if operation == "document_close":
            return common + """
_handle = _params.get("handle")
_target_name = None if _params.get("handle") else _params.get("document")
_target_index = None if _params.get("handle") else _params.get("documentIndex")
_doc = None
if _handle:
    # ADR-002 (V2): the opaque handle is the authoritative identity. Name and
    # index are demoted to lookup hints. Unresolvable handles STOP execution.
    for _i in range(app.documents.count):
        _d = app.documents.item(_i)
        try:
            _attr = _d.attributes.itemByName("ForgeCAD", "handle")
        except Exception:
            _attr = None
        if _attr is not None and _attr.value == _handle:
            _doc = _d
            break
    if _doc is None:
        raise RuntimeError("Registered handle '{}' unresolved: the document was closed, "
                           "replaced, or the connector session restarted".format(_handle))
    try:
        if not _doc.isValid:
            raise RuntimeError("invalid document")
    except Exception as _vexc:
        raise RuntimeError("Registered handle '{}' resolves to an invalid document: {}".format(_handle, _vexc))
elif _target_name:
    _matches = [_d for _d in (app.documents.item(_i) for _i in range(app.documents.count))
                if _d.name == _target_name]
    if len(_matches) == 1:
        _doc = _matches[0]
    elif len(_matches) > 1:
        if _target_index is not None:
            _doc = app.documents.item(int(_target_index))
            if _doc is None or _doc.name != _target_name:
                raise RuntimeError("documentIndex handle no longer matches the document name")
        else:
            raise RuntimeError("Document name '{}' is ambiguous ({} open documents share it); "
                               "a session-local documentIndex handle is required".format(_target_name, len(_matches)))
    else:
        raise RuntimeError("Target document not found: {}".format(_target_name))
elif _target_index is not None:
    _doc = app.documents.item(int(_target_index))
    if _doc is None:
        raise RuntimeError("documentIndex handle invalid")
else:
    _doc = app.activeDocument  # session-local handle: the active document
if _doc is None:
    raise RuntimeError("No active Fusion document")
_closed_name = _doc.name
_doc.close(False)  # never save on close
_out = {"closed": _closed_name, "saved": False}
"""
        return common + f'\nraise RuntimeError("Unsupported operation: {operation}")\n'

    # ------------------------------------------------- full-API operations

    _SCRIPT_BLOCKLIST = [
        r"\bimport\s+os\b", r"\bimport\s+sys\b", r"\bos\.", r"\bsys\.", r"subprocess", r"\bsocket\b", r"shutil",
        r"urllib", r"requests", r"importlib", r"__import__", r"\bopen\(",
        r"\beval\(", r"\bexec\(", r"__builtins__", r"\bglobals\(",
        r"\blocals\(", r"\bcompile\(", r"\binput\(",
    ]
    _PROBE_TARGETS = {
        "app": "app",
        "ui": "ui",
        "design": "design",
        "root": "_root",
        "body": "(_root.bRepBodies.item(_root.bRepBodies.count - 1) if _root.bRepBodies.count else None)",
        "sketch": "(_root.sketches.item(_root.sketches.count - 1) if _root.sketches.count else None)",
        "extrudefeatures": "(_root.features.extrudeFeatures)",
    }

    @staticmethod
    def _validate_script(code: str) -> None:
        """Guardlist for the fusion_script operation (PRD 15 §script safety):
        bounded length, no escape hatches out of the modeling namespace."""
        if len(code) > 8000:
            raise ValueError("Script too long (max 8000 characters)")
        for pattern in FusionMcpBridgeAdapter._SCRIPT_BLOCKLIST:
            if re.search(pattern, code):
                raise ValueError(f"Blocked pattern in script: {pattern}")
        try:
            compile(code, "<fusion_script>", "exec")
        except SyntaxError as exc:
            raise ValueError(f"Script has a syntax error: {exc}") from exc

    def _execute_probe(self, parameters: dict[str, Any], command_id: str, revision_before: str) -> dict[str, Any]:
        target = str(parameters.get("target", "root")).lower()
        expression = self._PROBE_TARGETS.get(target)
        if expression is None:
            raise ValueError(f"Unknown probe target: {target}; use one of {sorted(self._PROBE_TARGETS)}")
        code = (
            "import json as _fjson\n"
            f"_obj = {expression}\n"
            '_members = sorted([_m for _m in dir(_obj) if not _m.startswith("_")]) if _obj else []\n'
            'print(_fjson.dumps({"target": "' + target + '", "type": type(_obj).__name__ if _obj else None, "members": _members[:120]}))\n'
        )
        result = self._run(code)
        if result["error"] or result.get("parse_error"):
            raise RuntimeError(result["error"] or result["parse_error"])
        return {"probe": result["parsed"], "functionCall": {"transport": f"tcp://{self.host}:{self.port}", "snippet": code}}

    def _execute_script(self, parameters: dict[str, Any], command_id: str, revision_before: str) -> dict[str, Any]:
        code = str(parameters.get("code", ""))
        self._validate_script(code)
        wrapped = (
            "import json as _fjson\n"
            "_forge_result = None\n"
            "try:\n"
            + "".join(f"    {_line}\n" for _line in code.splitlines())
            + "except Exception:\n"
            "    import traceback as _ftb\n"
            "    _forge_result = {'error': _ftb.format_exc()}\n"
            "if _forge_result is None:\n"
            "    _forge_result = {'ok': True}\n"
            "print(_fjson.dumps(_forge_result))\n"
        )
        result = self._run(wrapped)
        if result["error"]:
            raise RuntimeError(result["error"])
        parsed = result["parsed"] or {"stdout": result["stdout"][-800:]}
        if parsed.get("error"):
            raise RuntimeError(f"Script reported an error: {parsed['error']}")
        return {"scriptResult": parsed, "functionCall": {"transport": f"tcp://{self.host}:{self.port}", "snippet": wrapped}}

    # ------------------------------------------------------------- adapter

    def status(self) -> dict[str, Any]:
        result = self._run(
            "import json as _fjson\n"
            '_doc = app.activeDocument.name if app.activeDocument else "no active document"\n'
            'print(_fjson.dumps({"ok": True, "fusion_version": app.version, "document": _doc}))\n'
        )
        if result["error"]:
            raise RuntimeError(f"FusionMCP probe failed: {result['error']}")
        info = result["parsed"] or {}
        return {
            "mode": self.mode,
            "state": "CONNECTED",
            "liveFusion": True,
            "detail": "Live Autodesk Fusion session via the FusionMCP bridge (main-thread code execution).",
            "fusionVersion": info.get("fusion_version"),
            "activeDocument": info.get("document"),
        }

    def inspect(self, project_id: str) -> dict[str, Any]:
        try:
            result = self._run(self._snippet_body("{}", "inspect_geometry"))
            if result["error"] or result.get("parse_error"):
                raise RuntimeError(result["error"] or result["parse_error"])
            doc = result["parsed"]
            return {
                "mode": self.mode, "liveFusion": True,
                "documents": [{"id": doc.get("document", "live"), "project_id": project_id,
                               "name": doc.get("document", "live document"), "revision": "live",
                               "parameters": doc}],
            }
        except Exception:  # noqa: BLE001 - inspection is best-effort
            return {"mode": self.mode, "liveFusion": True, "documents": []}

    def execute(self, envelope: dict[str, Any]) -> dict[str, Any]:
        started = utc_now()
        command_id = envelope["command_id"]
        operation = envelope.get("operation", "")
        revision_before = envelope.get("expected_revision", "rev_000")
        params = dict(envelope.get("parameters", {}))
        if operation == "create_hole_pattern":
            params.setdefault("width", 250)
            params.setdefault("height", 120)
        if operation == "fusion_api_probe":
            probe = self._execute_probe(params, command_id, revision_before)
            revision_after = self._next_revision(revision_before)
            return {
                "schema_version": "1.0", "receipt_id": f"rcpt_{command_id}", "command_id": command_id,
                "status": "COMPLETED", "executionMode": self.mode,
                "started_at": started, "finished_at": utc_now(),
                "document_revision_before": revision_before, "document_revision_after": revision_before,
                "created_entities": [], "modified_entities": [],
                "feature_health": [{"feature_ref": command_id, "state": "ok", "message": "API probe completed"}],
                "warnings": [], "errors": [], "recovery_required": False, "liveFusion": True,
                "result": probe["probe"], "functionCall": probe["functionCall"],
            }
        if operation == "fusion_script":
            script = self._execute_script(params, command_id, revision_before)
            revision_after = self._next_revision(revision_before)
            return {
                "schema_version": "1.0", "receipt_id": f"rcpt_{command_id}", "command_id": command_id,
                "status": "COMPLETED", "executionMode": self.mode,
                "started_at": started, "finished_at": utc_now(),
                "document_revision_before": revision_before, "document_revision_after": revision_after,
                "created_entities": [{"entity_ref_id": f"live_{command_id}", "entity_type": "fusion_script"}],
                "modified_entities": [],
                "feature_health": [{"feature_ref": command_id, "state": "ok", "message": "Script executed on Fusion main thread"}],
                "warnings": ["Script executed through the full Fusion API. Verify the model afterwards."],
                "errors": [], "recovery_required": False, "liveFusion": True,
                "result": script["scriptResult"], "functionCall": script["functionCall"],
            }
        if operation == "inspect_parameters":
            try:
                result = self._run(self._snippet_body("{}", "inspect_parameters"))
            except Exception as exc:  # noqa: BLE001
                return self._failed_receipt(command_id, started, revision_before, [f"Bridge error: {exc}"])
            if result["error"] or result.get("parse_error"):
                return self._failed_receipt(
                    command_id, started, revision_before,
                    [result["error"] or result["parse_error"] or "unknown"], live=True)
            parsed = result["parsed"]
            if parsed.get("error"):
                return self._failed_receipt(command_id, started, revision_before, [str(parsed["error"])], live=True)
            return {
                "schema_version": "1.0", "receipt_id": f"rcpt_{command_id}", "command_id": command_id,
                "status": "COMPLETED", "executionMode": self.mode,
                "started_at": started, "finished_at": utc_now(),
                "document_revision_before": revision_before, "document_revision_after": revision_before,
                "created_entities": [], "modified_entities": [],
                "feature_health": [{"feature_ref": command_id, "state": "ok", "message": "Parameter extraction completed"}],
                "warnings": parsed.get("warnings", []),
                "errors": [], "recovery_required": False, "liveFusion": True,
                "result": parsed, "functionCall": {"transport": f"tcp://{self.host}:{self.port}"},
            }
        code = self._snippet_body(json.dumps(params), operation)
        try:
            result = self._run(code)
        except Exception as exc:  # noqa: BLE001 - bridge errors become honest receipts
            return self._failed_receipt(command_id, started, revision_before, [f"Bridge error: {exc}"])

        if result["error"]:
            # Fusion-side exception: the model may be partially changed (PRD 01 §14).
            detail = result["error"].strip().splitlines()[-1] if result["error"] else "unknown"
            return self._failed_receipt(command_id, started, revision_before, [f"Fusion reported: {detail}"], live=True)
        if result.get("parse_error"):
            return self._failed_receipt(command_id, started, revision_before, [result["parse_error"]], live=True)

        parsed = result["parsed"]
        if parsed.get("error"):
            return self._failed_receipt(command_id, started, revision_before, [str(parsed["error"])], live=True)

        revision_after = self._next_revision(revision_before)
        return {
            "schema_version": "1.0",
            "receipt_id": f"rcpt_{command_id}",
            "command_id": command_id,
            "status": "COMPLETED",
            "executionMode": self.mode,
            "started_at": started,
            "finished_at": utc_now(),
            "document_revision_before": revision_before,
            "document_revision_after": revision_after,
            "created_entities": [{"entity_ref_id": f"live_{command_id}", "entity_type": operation}],
            "modified_entities": [],
            "feature_health": [{"feature_ref": command_id, "state": "ok",
                                "message": f"Executed on Fusion main thread: {parsed}"}],
            "warnings": ["Executed in your live Fusion session via the FusionMCP bridge. "
                         "Verify feature health in the Verification screen."],
            "errors": [],
            "recovery_required": False,
            "liveFusion": True,
            "result": parsed,
            "functionCall": {"transport": f"tcp://{self.host}:{self.port}", "snippet": code},
        }

    @staticmethod
    def _next_revision(current: str) -> str:
        parts = current.rsplit("_", 1)
        if len(parts) == 2 and parts[-1].isdigit():
            return f"{parts[0]}_{int(parts[-1]) + 1:03d}"
        return "rev_001"

    @staticmethod
    def _failed_receipt(command_id: str, started: str, revision: str, errors: list[str], *, live: bool = False) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "receipt_id": f"rcpt_{command_id}",
            "command_id": command_id,
            "status": "FAILED",
            "executionMode": "FUSION_MCP_LIVE",
            "started_at": started,
            "finished_at": utc_now(),
            "document_revision_before": revision,
            "document_revision_after": revision,
            "created_entities": [],
            "modified_entities": [],
            "feature_health": [{"feature_ref": command_id, "state": "error", "message": errors[0] if errors else "unknown"}],
            "warnings": [],
            "errors": errors,
            "recovery_required": live,
            "liveFusion": live,
        }


def _mcp_reachable(host: str, port: int) -> bool:
    now = time.time()
    cached = _MCP_PROBE_CACHE.get((host, port))
    if cached and now - cached["at"] < _MCP_PROBE_TTL_SECONDS:
        return bool(cached["live"])
    live = False
    try:
        FusionMcpBridgeAdapter(host, port).status()
        live = True
    except Exception:  # noqa: BLE001 - unreachable bridge means simulated mode
        live = False
    _MCP_PROBE_CACHE[(host, port)] = {"at": now, "live": live}
    return live


def get_adapter() -> FusionAdapter:
    host, port = _mcp_endpoint()
    if _mcp_reachable(host, port):
        return FusionMcpBridgeAdapter(host, port)
    ipc_url = fusion_ipc_url()
    if ipc_url:
        return HttpFusionAdapter(ipc_url)
    return SimulatedFusionAdapter()


def _mcp_endpoint() -> tuple[str, int]:
    configured = os.environ.get("FORGE_FUSION_MCP_URL")
    if configured:
        parsed = configured.replace("http://", "").replace("https://", "").replace("tcp://", "")
        host, _, port_part = parsed.partition(":")
        return host or "127.0.0.1", int(port_part) if port_part.isdigit() else 9876
    return "127.0.0.1", 9876
