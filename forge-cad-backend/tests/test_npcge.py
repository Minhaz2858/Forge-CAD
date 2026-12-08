"""NPCGE — Native Parametric CAD Generation Engine tests.

MOCKED tests unless explicitly labeled REAL_FUSION (live evidence is separate).
"""
from __future__ import annotations

import json

import pytest

from app.services.fusion import FusionMcpBridgeAdapter


def _snippet(op: str, params: dict | None = None) -> str:
    return FusionMcpBridgeAdapter._operation_body(json.dumps(params or {}), op)


NPCGE_OPS = ("document_create_design", "sketch_create_rectangle",
             "sketch_create_circle", "extrude_profile")


@pytest.mark.parametrize("op", NPCGE_OPS)
def test_npcge_ops_exist(op):
    assert "Unsupported operation" not in _snippet(op)


def test_create_design_uses_document_add():
    snippet = _snippet("document_create_design", {"name": "NPCGE_Plate"})
    assert "documents.add" in snippet
    assert "FusionDesignDocumentType" in snippet
    assert "designType" in snippet  # parametric mode confirmed


def test_sketch_rectangle_binds_parameter_dimensions():
    snippet = _snippet("sketch_create_rectangle", {
        "document": "NPCGE_Plate", "plane": "XY",
        "widthExpression": "PlateLength", "heightExpression": "PlateWidth",
        "anchor": "ORIGIN", "parameterNames": ["PlateLength", "PlateWidth"]})
    for key in ("addTwoPointRectangle", "sketchDimensions", "addDistanceDimension",
                "expression", "profiles", "originPoint"):
        assert key in snippet, f"rectangle op must use {key}"
    # ADR-001: explicit document handle, never active-document fallback for generation
    assert '_params.get("document")' in snippet


def test_sketch_circle_binds_diameter_dimension():
    snippet = _snippet("sketch_create_circle", {
        "document": "NPCGE_Plate", "plane": "XY",
        "centerXExpression": "15 mm", "centerYExpression": "15 mm",
        "diameterExpression": "HoleDiameter", "parameterName": "HoleDiameter"})
    assert "sketchCircles" in snippet
    assert "addDiameterDimension" in snippet
    assert "expression" in snippet


def test_extrude_profile_supports_param_driven_extent_and_cut():
    snippet = _snippet("extrude_profile", {
        "document": "NPCGE_Plate", "sketchName": "BaseProfile",
        "distanceExpression": "PlateThickness", "operation": "NEW_BODY"})
    for key in ("createInput", "setDistanceExtent", "createByString",
                "FeatureOperations", "profiles"):
        assert key in snippet, f"extrude op must use {key}"
    cut = _snippet("extrude_profile", {
        "document": "NPCGE_Plate", "sketchName": "HoleSketch",
        "distanceExpression": "PlateThickness", "operation": "CUT"})
    assert "CutFeatureOperation" in cut


# --------------------------------------------- CAD-IR validator (Task 2)

from app.services import cad_ir
from app.services import cad_intent
from app.services import cad_design_planner


def test_validate_accepts_valid_plate_plan():
    plan = cad_design_planner.compose_plan(
        cad_intent.parse_design_intent(
            "Create a mounting plate 120 mm long, 80 mm wide, 8 mm thick, "
            "with four 9 mm through holes on a centered 90 by 50 mm pattern."))
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is True, result["diagnostics"]
    assert result["orderedOps"][0]["type"] == "CREATE_PARAMETER"


def test_validate_rejects_unsupported_operation():
    plan = {"schemaVersion": "1.0", "units": "mm", "operations": [
        {"id": "o1", "type": "LOFT", "args": {}}]}
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is False
    assert any(d["code"] == "UNSUPPORTED_OPERATION" for d in result["diagnostics"])


def test_validate_rejects_missing_reference():
    plan = {"schemaVersion": "1.0", "units": "mm", "operations": [
        {"id": "o1", "type": "EXTRUDE", "args": {"profileRef": "ghost", "distanceExpression": "8 mm", "operation": "NEW_BODY"}}]}
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is False
    assert any(d["code"] == "MISSING_REFERENCE" for d in result["diagnostics"])


def test_validate_rejects_undefined_parameter_expression():
    plan = {"schemaVersion": "1.0", "units": "mm", "operations": [
        {"id": "o1", "type": "CREATE_SKETCH", "args": {"plane": "XY"}},
        {"id": "o2", "type": "EXTRUDE", "dependsOn": ["o1"],
         "args": {"sketchRef": "o1", "distanceExpression": "MissingParam", "operation": "NEW_BODY"}}]}
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is False
    assert any(d["code"] == "UNDEFINED_PARAMETER" for d in result["diagnostics"])


def test_validate_rejects_circular_dependency():
    plan = {"schemaVersion": "1.0", "units": "mm", "operations": [
        {"id": "a", "type": "CREATE_SKETCH", "dependsOn": ["b"], "args": {"plane": "XY"}},
        {"id": "b", "type": "CREATE_SKETCH", "dependsOn": ["a"], "args": {"plane": "XY"}}]}
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is False
    assert any(d["code"] == "CIRCULAR_DEPENDENCY" for d in result["diagnostics"])


def test_validate_rejects_bad_schema_version():
    plan = {"schemaVersion": "9.9", "units": "mm", "operations": []}
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is False
    assert any(d["code"] == "SCHEMA_VERSION" for d in result["diagnostics"])


# --------------------------------- intent parser + planner (Task 3, Review Focus 1)

PLATE_REQUEST = ("Create a rectangular mounting plate, 120 mm long, 80 mm wide and 8 mm thick. "
                 "Add four 9 mm through-holes arranged on a centered rectangular pattern with "
                 "90 mm spacing in X and 50 mm spacing in Y. Make all six dimensions editable.")


def test_parse_design_intent_extracts_all_requirements():
    intent = cad_intent.parse_design_intent(PLATE_REQUEST)
    assert intent["requirements"]["length_mm"] == 120
    assert intent["requirements"]["width_mm"] == 80
    assert intent["requirements"]["thickness_mm"] == 8
    assert intent["requirements"]["holeCount"] == 4
    assert intent["requirements"]["holeDiameter_mm"] == 9
    assert intent["requirements"]["holePitchX_mm"] == 90
    assert intent["requirements"]["holePitchY_mm"] == 50
    assert intent["missingInformation"] == []


def test_parse_design_intent_reports_missing_information():
    intent = cad_intent.parse_design_intent("Create a plate 50 mm long and 20 mm wide.")
    assert intent["requirements"]["length_mm"] == 50
    assert intent["requirements"]["width_mm"] == 20
    assert "thickness" in " ".join(intent["missingInformation"]).lower()


def test_planner_composes_plan_from_requirements():
    intent = cad_intent.parse_design_intent(PLATE_REQUEST)
    plan = cad_design_planner.compose_plan(intent)
    types = [op["type"] for op in plan["operations"]]
    assert types.count("CREATE_PARAMETER") == 8  # 6 dims + 2 parametric hole offsets
    assert types.count("SKETCH_CIRCLE") == 4
    assert types.count("EXTRUDE") == 5  # 1 plate + 4 hole cuts
    cut_ops = [op for op in plan["operations"] if op["type"] == "SKETCH_CIRCLE"]
    xs = {op["args"]["centerXExpression"] for op in cut_ops}
    assert xs == {"HoleOffsetX", "PlateLength - HoleOffsetX"}
    offsets = [op for op in plan["operations"]
               if op["type"] == "CREATE_PARAMETER" and op["args"]["name"] == "HoleOffsetX"]
    assert offsets[0]["args"]["expression"] == "(PlateLength - HolePitchX) / 2"


def test_planner_output_changes_with_requirements():
    intent_a = cad_intent.parse_design_intent(PLATE_REQUEST)
    plan_a = cad_design_planner.compose_plan(intent_a)
    intent_b = cad_intent.parse_design_intent(PLATE_REQUEST.replace("120 mm", "200 mm"))
    plan_b = cad_design_planner.compose_plan(intent_b)
    assert json.dumps(plan_a, sort_keys=True) != json.dumps(plan_b, sort_keys=True)
    len_op_b = [op for op in plan_b["operations"]
                if op["type"] == "CREATE_PARAMETER" and op["args"]["name"] == "PlateLength"]
    assert len_op_b[0]["args"]["expression"] == "200 mm"


def test_planner_discloses_assumptions():
    intent = cad_intent.parse_design_intent("Create a plate 50 mm long and 20 mm wide.")
    plan = cad_design_planner.compose_plan(intent)
    assert plan["assumptions"], "planner must disclose proposed defaults"

from unittest.mock import patch

# ------------------------- generation engine (Task 4, spec §10/§18)

from app.services import cad_generation


class FakeGenerationAdapter:
    """Simulates Fusion state for the generation executor (MOCKED)."""

    def __init__(self):
        self.docs: dict[str, dict] = {}
        self.receipts: list[dict] = []
        self.fail_countdown: dict[str, int] = {}
        self.closed_workspaces: list[str] = []

    def status(self):
        return {"liveFusion": True, "state": "CONNECTED"}

    def _receipt(self, envelope, result):
        return {"status": "COMPLETED", "command_id": envelope["command_id"],
                "document_revision_after": "rev_001", "result": result}

    def execute(self, envelope):
        self.receipts.append(envelope)
        op = envelope["operation"]
        params = envelope["parameters"]
        if op in self.fail_countdown and self.fail_countdown[op] > 0:
            self.fail_countdown[op] -= 1
            return {"status": "FAILED", "command_id": envelope["command_id"],
                    "errors": [f"injected failure ({op})"]}
        doc = params.get("document")
        if params.get("handle"):
            doc = next((k for k, v in self.docs.items() if v.get("handle") == params["handle"]), None)
        if op == "document_create_design":
            name = f"Untitled_{len(self.docs) + 1}"
            self.docs[name] = {"params": {}, "sketches": {}, "features": [], "bodies": {}}
            self.created_index = len(self.docs) - 1
            return self._receipt(envelope, {"document": name,
                                            "documentIndex": self.created_index,
                                            "designType": "parametric"})
        if op == "document_close":
            handle = params.get("handle")
            target = None
            if handle:
                target = next((k for k, v in self.docs.items() if v.get("handle") == handle), None)
            else:
                target = params.get("document")
            if target and target in self.docs:
                self.closed_workspaces.append(target)
                del self.docs[target]
            return self._receipt(envelope, {"closed": target})
        if op == "document_register_handle":
            state = self.docs.get(params.get("document"))
            if state is None:
                return {"status": "FAILED", "command_id": envelope["command_id"],
                        "errors": ["no document to register"]}
            handle = f"hdl_{len(self.docs):04d}"
            state["handle"] = handle
            return self._receipt(envelope, {"handle": handle, "document": params.get("document")})
        state = self.docs.get(doc)
        if state is None:
            return {"status": "FAILED", "command_id": envelope["command_id"],
                    "errors": [f"workspace not found: {doc}"]}
        if op == "document_set_parameter":
            val = dict(params["value"])
            if "expression" in val:
                import re as _re
                e = str(val["expression"])
                for k, v in state["params"].items():
                    e = e.replace(k, str(v.get("value") if "value" in v else 0))
                e = _re.sub(r"[A-Za-z_][A-Za-z0-9_]*", "0", e)
                val["value"] = eval(e)  # noqa: S307 - test fixture only
                val["unit"] = "mm"
            state["params"][params["name"]] = val
            # parametric recompute: any thickness/size change re-measures bodies
            import math as _math
            import re as _re2
            def _pv(name):
                v = state["params"].get(name, {"value": 0})["value"]
                return float(v)
            T = _pv("PlateThickness")
            for body in state["bodies"].values():
                holes = body.get("holes", 0)
                # hole diameter from the last recorded circle
                d = 0.0
                for s in state["sketches"].values():
                    if s["circles"]:
                        d = s["circles"][0]["d"]
                removed = holes * _math.pi * (d / 2.0) ** 2 * T
                body["volume_mm3"] = body["bbox_mm"][0] * body["bbox_mm"][1] * T - removed
                body["bbox_mm"][2] = T
            _after = val.get("expression") or f"{val.get('value')} {val.get('unit')}"
            return self._receipt(envelope, {"parameter": params["name"],
                                            "after": _after,
                                            "created": True})
        if op == "sketch_create_rectangle":
            import re as _re
            def _resolve(expr):
                e = str(expr)
                for k, v in state["params"].items():
                    e = e.replace(k, str(v["value"]))
                e = _re.sub(r"[A-Za-z_][A-Za-z0-9_]*", "0", e)
                return eval(e)  # noqa: S307 - test fixture only
            w = _resolve(params["widthExpression"])
            h = _resolve(params["heightExpression"])
            state["sketches"][params.get("name") or "NPCGE_Sketch"] = {
                "profiles": 1, "width_mm": w, "height_mm": h, "circles": []}
            return self._receipt(envelope, {"sketchName": params.get("name") or "NPCGE_Sketch",
                                            "profiles": 1,
                                            "dimensionExpressions": [params["widthExpression"],
                                                                     params["heightExpression"]]})
        if op == "sketch_create_circle":
            import re as _re
            def _resolve2(expr):
                e = str(expr)
                for k, v in state["params"].items():
                    e = e.replace(k, str(v["value"]))
                e = _re.sub(r"[A-Za-z_][A-Za-z0-9_]*", "0", e)
                return eval(e)  # noqa: S307 - test fixture only
            cx = _resolve2(params["centerXExpression"])
            cy = _resolve2(params["centerYExpression"])
            d = _resolve2(params["diameterExpression"])
            target = state["sketches"].get(params.get("name") or params.get("sketchRef") or "")
            if target is None:
                # real behavior: a missing named sketch is created (circle-only profile)
                target = {"profiles": 1, "width_mm": 0, "height_mm": 0, "circles": []}
                state["sketches"][params.get("name") or "NPCGE_Circle"] = target
            target["circles"].append({"cx": cx, "cy": cy, "d": d})
            return self._receipt(envelope, {"sketchName": params.get("name") or target and "NPCGE_Circle",
                                            "profiles": target["profiles"], "diameter_mm": d})
        if op == "extrude_profile":
            import re as _re
            sketch = state["sketches"].get(params["sketchName"])
            if sketch is None:
                return {"status": "FAILED", "command_id": envelope["command_id"],
                        "errors": [f"sketch not found: {params['sketchName']}"]}
            e = str(params["distanceExpression"])
            for k, v in state["params"].items():
                e = e.replace(k, str(v["value"]))
            e = _re.sub(r"[A-Za-z_][A-Za-z0-9_]*", "0", e)
            distance = eval(e)  # noqa: S307 - test fixture only
            if params["operation"] == "NEW_BODY":
                volume_mm3 = sketch["width_mm"] * sketch["height_mm"] * distance
                state["bodies"]["Body1"] = {"volume_mm3": volume_mm3,
                                            "bbox_mm": [sketch["width_mm"], sketch["height_mm"], distance],
                                            "cylFaces": 0, "holes": 0}
                state["features"].append(type("F", (), {"name": "ExtrudeBase", "health": "PASSED"})())
                return self._receipt(envelope, {"featureName": "ExtrudeBase",
                                                "bodies": [{"name": "Body1"}], "health": "PASSED"})
            # CUT: hole through plate
            hole = next(c for s in state["sketches"].values() for c in s["circles"])
            body = next(iter(state["bodies"].values()))
            import math
            removed = math.pi * (hole["d"] / 2.0) ** 2 * body["bbox_mm"][2]
            body["volume_mm3"] -= removed
            body["cylFaces"] += 1
            body["holes"] += 1
            return self._receipt(envelope, {"featureName": f"HoleCut{body['holes']}",
                                            "bodies": [{"name": "Body1"}], "health": "PASSED"})
        if op == "document_inspect_features":
            return self._receipt(envelope, {"features": [{"name": f.name, "health": "PASSED"}
                                                         for f in state["features"]]})
        if op == "document_list_parameters":
            return self._receipt(envelope, {"parameters": [
                {"name": k, "expression": f"{v['value']} {v['unit']}", "value": v["value"],
                 "unit": v["unit"], "isUserParameter": True, "editable": True}
                for k, v in state["params"].items()]})
        if op == "document_inspect_bodies":
            return self._receipt(envelope, {"bodies": [
                {"name": name, "volume_cm3": round(info["volume_mm3"] / 1000.0, 6),
                 "bbox_mm": info["bbox_mm"], "faceCount": 6 + info["holes"],
                 "isSolid": True} for name, info in state["bodies"].items()],
                "counts": {"bodies": len(state["bodies"])}, "warnings": []})
        return {"status": "FAILED", "command_id": envelope["command_id"],
                "errors": [f"fake adapter: unsupported op {op}"]}


def test_generate_from_request_executes_full_plan(fresh_db):
    from app.services import fusion
    adapter = FakeGenerationAdapter()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        session = cad_generation.generate_from_request(
            "proj_001", PLATE_REQUEST, chat_session_id="chat_test_1")
    assert session["state"] == "APPLIED_UNVERIFIED"
    assert session["planValidated"] is True
    # workspace registered with a session-local handle (ADR-001): actual Fusion
    # name + documentIndex (unsaved docs share "Untitled" — index disambiguates)
    handle = session["report"]["documentHandle"]
    assert handle["documentIndex"] is not None
    assert session["documentName"] == handle["document"]
    receipts = session["operationReceipts"]
    assert len(receipts) == 20  # 8 params + 2 CREATE_SKETCH + 1 rect + 1 extrude + 4 circles + 4 cut extrudes
    assert receipts[-1]["operation"] == "EXTRUDE"
    # the generated doc actually received the parameter writes
    doc_state = list(adapter.docs.values())[0]
    assert doc_state["params"]["PlateThickness"]["value"] == 8
    assert doc_state["bodies"]["Body1"]["holes"] == 4


def test_generation_entities_registered(fresh_db):
    from app import db
    from app.services import fusion
    adapter = FakeGenerationAdapter()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        session = cad_generation.generate_from_request("proj_001", PLATE_REQUEST)
    entities = db.fetch_all("SELECT * FROM cad_generation_entities WHERE session_id = ?",
                            (session["sessionId"],))
    types = {e["entity_type"] for e in entities}
    assert {"parameter", "sketch", "feature"} <= types


def test_invalid_plan_blocks_execution_before_any_write(fresh_db):
    from app.services import fusion
    adapter = FakeGenerationAdapter()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter), \
            patch.object(cad_generation.cad_ir, "validate_plan",
                         return_value={"valid": False,
                                       "diagnostics": [{"code": "CIRCULAR_DEPENDENCY", "message": "x"}],
                                       "orderedOps": []}):
        session = cad_generation.generate_from_request("proj_001", PLATE_REQUEST)
    assert session["state"] == "FAILED_NO_CHANGE"
    assert session["planValidated"] is False
    assert adapter.docs == {}  # no workspace created, nothing written


# --------------- verification + parametric edit (Task 5, spec §20/§25.1)

def _generated_session():
    adapter = FakeGenerationAdapter()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        session = cad_generation.generate_from_request("proj_001", PLATE_REQUEST)
    return adapter, session


def test_verify_generation_all_checks_pass(fresh_db):
    adapter, session = _generated_session()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        result = cad_generation.verify_generation(session["sessionId"])
    assert result["state"] == "VERIFIED"
    checks = result["dimensionChecks"]
    for key, expected in (("length_mm", 120), ("width_mm", 80), ("thickness_mm", 8)):
        assert checks[key]["required"] == expected
        assert checks[key]["status"] == "PASS"
    assert result["holeCheck"]["requiredCount"] == 4
    assert result["holeCheck"]["measuredCount"] == 4
    assert result["holeCheck"]["status"] == "PASS"
    import math
    expected_volume = 120 * 80 * 8 - 4 * math.pi * 4.5 ** 2 * 8
    assert result["volumeCheck"]["expected_mm3"] == pytest.approx(expected_volume, rel=1e-6)
    assert result["volumeCheck"]["status"] == "PASS"
    assert result["parameterCheck"]["verified"] is True
    assert result["featureHealth"]["allHealthy"] is True


def test_verify_generation_fails_on_wrong_dimensions(fresh_db):
    adapter, session = _generated_session()
    # the generated geometry is wrong (60 mm wide instead of 80)
    doc = list(adapter.docs.values())[0]
    doc["bodies"]["Body1"]["bbox_mm"][1] = 60.0
    doc["bodies"]["Body1"]["volume_mm3"] = 120 * 60 * 8 - 4 * math.pi * 4.5 ** 2 * 8 if (math := __import__("math")) else 0
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        result = cad_generation.verify_generation(session["sessionId"])
    assert result["dimensionChecks"]["width_mm"]["status"] == "FAIL"
    assert result["state"] == "CORRECTION_REQUIRED"


def test_parametric_edit_remeasures_geometry(fresh_db):
    adapter, session = _generated_session()
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        cad_generation.verify_generation(session["sessionId"])
        result = cad_generation.apply_parametric_edit(
            session["sessionId"], "PlateThickness", 10)
    assert result["parameterVerification"]["verified"] is True
    assert result["dimensionChecks"]["thickness_mm"]["measured"] == 10
    assert result["dimensionChecks"]["thickness_mm"]["status"] == "PASS"
    import math
    expected_volume = 120 * 80 * 10 - 4 * math.pi * 4.5 ** 2 * 10
    assert result["volumeCheck"]["measured_mm3"] == pytest.approx(expected_volume, rel=1e-4)
    assert result["state"] == "VERIFIED"
    assert result["holeCheck"]["measuredCount"] == 4  # holes survived the edit


# ================== NPCGE V2: opaque document handles (Task 1, §4.1)

V2_OPS = ("document_register_handle", "document_resolve_handle")


@pytest.mark.parametrize("op", V2_OPS)
def test_v2_handle_ops_exist(op):
    assert "Unsupported operation" not in _snippet(op)


def test_register_handle_stores_document_attribute():
    snippet = _snippet("document_register_handle", {"document": "Untitled", "documentIndex": 0})
    assert "attributes.add" in snippet
    assert "ForgeCAD" in snippet
    assert "handle" in snippet


def test_resolve_handle_walks_by_attribute():
    snippet = _snippet("document_resolve_handle", {"handle": "hdl_x"})
    assert "attributes" in snippet
    assert "itemByName" in snippet
    # resolution must NOT trust name-only or index-only targeting
    assert "_params.get(\"document\")" not in snippet
    assert "found" in snippet and "valid" in snippet


def test_generation_ops_accept_handle():
    for op, params in (("sketch_create_rectangle", {"handle": "hdl_1", "widthExpression": "L", "heightExpression": "W"}),
                       ("sketch_create_circle", {"handle": "hdl_1", "centerXExpression": "0 mm", "centerYExpression": "0 mm", "diameterExpression": "D"}),
                       ("extrude_profile", {"handle": "hdl_1", "sketchName": "s", "distanceExpression": "T", "operation": "NEW_BODY"}),
                       ("document_set_parameter", {"handle": "hdl_1", "name": "n", "value": {"value": 1, "unit": "mm"}})):
        snippet = _snippet(op, params)
        assert "_params.get(\"handle\")" in snippet, f"{op} must accept the opaque handle"


# ========= V2: parametric hole positioning + sketch inspection (Task 2, §4.4/§4.5)

def test_inspect_sketch_op_exists():
    assert "Unsupported operation" not in _snippet("document_inspect_sketch",
                                                   {"document": "x", "sketchName": "s"})


def test_sketch_circle_accepts_position_parameters():
    snippet = _snippet("sketch_create_circle", {
        "handle": "h", "centerXExpression": "HoleOffsetX", "centerYExpression": "HoleOffsetY",
        "diameterExpression": "HoleDiameter", "positionXExpression": "HoleOffsetX",
        "positionYExpression": "HoleOffsetY"})
    assert "addDistanceDimension" in snippet
    assert "HorizontalDimensionOrientation" in snippet
    assert "VerticalDimensionOrientation" in snippet


def test_planner_positions_holes_parametrically():
    intent = cad_intent.parse_design_intent(PLATE_REQUEST)
    plan = cad_design_planner.compose_plan(intent)
    ops = {op["id"]: op for op in plan["operations"]}
    assert "param_HoleOffsetX" in ops
    assert ops["param_HoleOffsetX"]["args"]["expression"] == "(PlateLength - HolePitchX) / 2"
    circles = [op for op in plan["operations"] if op["type"] == "SKETCH_CIRCLE"]
    xs = {op["args"]["centerXExpression"] for op in circles}
    ys = {op["args"]["centerYExpression"] for op in circles}
    assert "HoleOffsetX" in xs and "PlateLength - HoleOffsetX" in xs
    assert "HoleOffsetY" in ys and "PlateWidth - HoleOffsetY" in ys
    # position dims bound so the geometry MOVES with the parameters (§4.4)
    assert all("positionXExpression" in c["args"] for c in circles)


def test_verify_measures_hole_positions(fresh_db):
    from app.services import fusion
    adapter = FakeGenerationAdapter()
    # extend the fake: circles record centers; inspect_sketch supported
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        session = cad_generation.generate_from_request("proj_001", PLATE_REQUEST)
        with patch.object(cad_generation, "_measure_sketch_geometry",
                          return_value={"circles": [
                              {"centerX_mm": 15, "centerY_mm": 15, "diameter_mm": 9},
                              {"centerX_mm": 105, "centerY_mm": 15, "diameter_mm": 9},
                              {"centerX_mm": 15, "centerY_mm": 65, "diameter_mm": 9},
                              {"centerX_mm": 105, "centerY_mm": 65, "diameter_mm": 9}]},
                          create=True):
            result = cad_generation.verify_generation(session["sessionId"])
    hp = result.get("holePositionCheck") or {}
    assert hp.get("measuredPitchX_mm") == 90
    assert hp.get("measuredPitchY_mm") == 50
    assert hp["status"] == "PASS"


# ========= V2: unsafe reference fallback removal (Task 3, §4.2)

def test_extrude_has_no_latest_sketch_fallback():
    snippet = _snippet("extrude_profile", {"handle": "h", "sketchName": "BaseProfile",
                                           "distanceExpression": "T", "operation": "NEW_BODY"})
    assert "most recently created sketch" not in snippet
    assert "AMBIGUOUS_REFERENCE" in snippet or "NOT_FOUND" in snippet or "not found" in snippet


# ========= V2: generalized strategies + vocabulary (Tasks 4+5, §6/§8)

SHAFT_REQUEST = ("Create a parametric stepped shaft with three coaxial cylindrical sections. "
                 "The first section is 30 mm diameter and 40 mm long, the second section is "
                 "20 mm diameter and 60 mm long, and the third section is 15 mm diameter and "
                 "25 mm long. Keep all diameters and lengths editable.")

BRACKET_REQUEST = ("Create a reinforced mounting bracket with a rectangular base measuring "
                   "120 x 80 x 8 mm. Add an 80 mm wide vertical support that extends 60 mm above "
                   "the base and is 8 mm thick. Add two triangular reinforcing gussets, each "
                   "6 mm thick. Make the principal dimensions parametrically editable.")


def test_shaft_intent_selects_revolve_strategy():
    intent = cad_intent.parse_design_intent(SHAFT_REQUEST)
    assert intent["strategy"] == "REVOLVED_SHAFT"
    assert intent["requirements"]["sections"] == [
        {"diameter_mm": 30, "length_mm": 40},
        {"diameter_mm": 20, "length_mm": 60},
        {"diameter_mm": 15, "length_mm": 25}]
    plan = cad_design_planner.compose_plan(intent)
    types = [op["type"] for op in plan["operations"]]
    assert "SKETCH_POLYGON" in types and "CREATE_REVOLVE" in types
    assert "CREATE_PARAMETER" in types
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is True, result["diagnostics"]


def test_bracket_intent_selects_extruded_bracket_strategy():
    intent = cad_intent.parse_design_intent(BRACKET_REQUEST)
    assert intent["strategy"] == "EXTRUDED_BRACKET"
    plan = cad_design_planner.compose_plan(intent)
    types = [op["type"] for op in plan["operations"]]
    assert "CREATE_OFFSET_PLANE" in types          # construction geometry
    assert types.count("SKETCH_POLYGON") == 2      # two triangular gussets
    assert "EXTRUDE" in types
    result = cad_ir.validate_plan(plan)
    assert result["valid"] is True, result["diagnostics"]


def test_planner_removes_plate_assumption_for_other_strategies():
    intent = cad_intent.parse_design_intent(SHAFT_REQUEST)
    plan = cad_design_planner.compose_plan(intent)
    types = [op["type"] for op in plan["operations"]]
    assert "SKETCH_RECTANGLE" not in types  # no plate strategy leakage


def test_polygon_and_revolve_ops_exist():
    assert "Unsupported operation" not in _snippet("sketch_create_polygon", {
        "handle": "h", "points": [["0", "0"], ["40", "0"]], "plane": "XZ"})
    assert "Unsupported operation" not in _snippet("create_offset_plane", {
        "handle": "h", "plane": "YZ", "offsetExpression": "25 mm"})
    snippet = _snippet("revolve_profile", {
        "handle": "h", "sketchName": "ShaftProfile", "axisPointA": [0, 0],
        "axisPointB": [125, 0], "angleExpression": "360 deg", "profileSelector": "MAIN_PROFILE"})
    assert "revolveFeatures" in snippet
    assert "setAngleExtent" in snippet
    assert "MAIN_PROFILE" in snippet


# ========= V2: self-correction via workspace rebuild (Task 6, §12.3)

def test_correction_rebuilds_in_fresh_workspace(fresh_db):
    adapter = FakeGenerationAdapter()
    adapter.fail_countdown = {"sketch_create_rectangle": 3}  # fail all attempts in ws 1
    with patch.object(cad_generation.fusion, "get_adapter", lambda: adapter):
        session = cad_generation.generate_from_request("proj_001", PLATE_REQUEST)
    assert session["state"] == "APPLIED_UNVERIFIED"
    assert session["revision"] == 2
    # the failed workspace was closed (reconciled) before the rebuild
    assert len(adapter.closed_workspaces) == 1
    assert session["report"]["reconciledWorkspaces"] == 1
    assert len(adapter.docs) == 1  # only the fresh rebuild workspace remains
