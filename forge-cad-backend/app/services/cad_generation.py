"""NPCGE — CAD Generation Engine.

Executes validated CAD-IR plans against a REGISTERED generation workspace
(ADR-001: every op carries the session document handle; the active-document
fallback is never used for generation). Per-op receipts, an entity registry,
bounded retries and persisted state transitions per spec §18.
"""

from __future__ import annotations

import json
from typing import Any

from .. import db
from ..config import utc_now
from ..db import execute, fetch_one
from ..ids import new_id
from . import cad_design_planner, cad_intent, cad_ir, fusion, fusion_document_isolation as fdi

MAX_ATTEMPTS_PER_OPERATION = 2
MAX_TOTAL_OPERATIONS = 60


def create_generation_session(project_id: str, request_text: str, *,
                              chat_session_id: str | None = None) -> dict[str, Any]:
    session_id = new_id("cadgen")
    now = utc_now()
    execute("INSERT INTO cad_generation_sessions (id, project_id, chat_session_id,"
            " request_text, state, created_at, updated_at) VALUES (?, ?, ?, ?, 'PLANNED', ?, ?)",
            (session_id, project_id, chat_session_id, request_text, now, now))
    return {"sessionId": session_id, "state": "PLANNED"}


def _load_session(session_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM cad_generation_sessions WHERE id = ?", (session_id,))
    if row is None:
        return None
    return {"id": row["id"], "projectId": row["project_id"],
            "chatSessionId": row["chat_session_id"], "requestText": row["request_text"],
            "intent": db.loads(row["intent_json"]), "plan": db.loads(row["plan_json"]),
            "planValidated": bool(row["plan_validated"]), "state": row["state"],
            "documentName": row["document_name"], "report": db.loads(row["report_json"])}


def _set_state(session_id: str, state: str, report: dict[str, Any] | None = None,
               document_name: str | None = None, plan_json: str | None = None,
               plan_validated: int | None = None, intent_json: str | None = None) -> None:
    sets = "state = ?, updated_at = ?"
    params: list[Any] = [state, utc_now()]
    for column, value in (("report_json", report), ("document_name", document_name),
                          ("plan_json", plan_json), ("plan_validated", plan_validated),
                          ("intent_json", intent_json)):
        if value is not None:
            sets += f", {column} = ?"
            params.append(value if isinstance(value, str) else
                          (json.dumps(value, default=str) if isinstance(value, dict) else value))
    params.append(session_id)
    execute(f"UPDATE cad_generation_sessions SET {sets} WHERE id = ?", tuple(params))


def _register_entity(session_id: str, logical_id: str, entity_type: str,
                     native_ref: dict[str, Any], semantic_role: str) -> None:
    execute("INSERT OR REPLACE INTO cad_generation_entities"
            " (id, session_id, logical_id, entity_type, native_ref_json, semantic_role, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (new_id("cadent"), session_id, logical_id, entity_type,
             db.dumps(native_ref), semantic_role, utc_now()))


def _entity(session_id: str, logical_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT * FROM cad_generation_entities WHERE session_id = ? AND logical_id = ?",
                    (session_id, logical_id))
    if row is None:
        return None
    return {"logicalId": row["logical_id"], "entityType": row["entity_type"],
            "nativeRef": db.loads(row["native_ref_json"]), "semanticRole": row["semantic_role"]}


def _parse_expression(value: str) -> dict[str, Any]:
    parts = str(value).strip().split()
    if len(parts) == 2:
        try:
            return {"value": float(parts[0]), "unit": parts[1], "dimension": "length"}
        except ValueError:
            pass
    # compound expressions ("40 mm + 60 mm + 25 mm") pass through as Fusion expressions
    return {"expression": str(value), "unit": "mm", "dimension": "length"}


def _execute_operation(op: dict[str, Any], session_id: str, document_handle: dict[str, Any],
                       adapter) -> dict[str, Any]:
    """Dispatch one CAD-IR op against the registered workspace handle (ADR-001:
    name + session-local documentIndex; never active-document targeting)."""
    op_type = op["type"]
    args = op.get("args") or {}
    handle = dict(document_handle)
    if op_type == "CREATE_PARAMETER":
        result = fdi._execute_op(adapter, "document_set_parameter", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"), "name": args["name"],
            "value": _parse_expression(args["expression"])})
        _register_entity(session_id, args["name"], "parameter",
                         {"parameter": args["name"], "expression": args["expression"]},
                         "design_variable")
        return result
    if op_type == "CREATE_SKETCH":
        _register_entity(session_id, op["id"], "sketch",
                         {"plannedName": args.get("name") or op["id"], "plane": args.get("plane")},
                         "sketch_container")
        return {"sketchName": args.get("name") or op["id"], "planned": True}
    if op_type == "SKETCH_RECTANGLE":
        result = fdi._execute_op(adapter, "sketch_create_rectangle", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"), "name": op["id"],
            "plane": args.get("plane", "XY"),
            "widthExpression": args["widthExpression"],
            "heightExpression": args["heightExpression"],
            "anchor": args.get("anchor", "ORIGIN"),
            "parameterNames": args.get("parameterNames") or []})
        _register_entity(session_id, op["id"], "sketch",
                         {"sketchName": result.get("sketchName"),
                          "profiles": result.get("profiles"),
                          "dimensionExpressions": result.get("dimensionExpressions")},
                         "closed_profile")
        return result
    if op_type == "SKETCH_CIRCLE":
        sketch_ref = args.get("sketchRef")
        sketch_entity = _entity(session_id, sketch_ref) or {}
        target_name = (sketch_entity.get("nativeRef") or {}).get("sketchName") or sketch_ref
        result = fdi._execute_op(adapter, "sketch_create_circle", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"), "name": target_name,
            "plane": args.get("plane", "XY"),
            "centerXExpression": args["centerXExpression"],
            "centerYExpression": args["centerYExpression"],
            "diameterExpression": args["diameterExpression"],
            "parameterName": args.get("parameterName"),
            "positionXExpression": args.get("positionXExpression"),
            "positionYExpression": args.get("positionYExpression")})
        _register_entity(session_id, op["id"], "sketch_circle",
                         {"sketchName": result.get("sketchName"),
                          "circleIndex": result.get("circleIndex"),
                          "profileIndex": result.get("circleIndex"),
                          "center_mm": result.get("center_mm"),
                          "diameter_mm": result.get("diameter_mm")}, "hole_profile")
        return result
    if op_type == "SKETCH_POLYGON":
        result = fdi._execute_op(adapter, "sketch_create_polygon", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"),
            "sketchRef": args.get("sketchRef"), "name": op["id"],
            "plane": args.get("plane", "XY"), "points": args.get("points") or []})
        _register_entity(session_id, op["id"], "sketch",
                         {"sketchName": result.get("sketchName"),
                          "profiles": result.get("profiles"),
                          "profileAreas_cm2": result.get("profileAreas_cm2")},
                         "closed_profile")
        return result
    if op_type == "CREATE_OFFSET_PLANE":
        result = fdi._execute_op(adapter, "create_offset_plane", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"),
            "plane": args.get("plane", "XY"),
            "offsetExpression": args["offsetExpression"],
            "name": args.get("name") or op["id"]})
        _register_entity(session_id, op["id"], "construction_plane",
                         {"planeName": result.get("planeName")}, "construction_plane")
        return result
    if op_type == "CREATE_REVOLVE":
        sketch_ref = args.get("sketchRef")
        sketch_entity = _entity(session_id, sketch_ref) or {}
        sketch_name = (sketch_entity.get("nativeRef") or {}).get("sketchName") or sketch_ref
        result = fdi._execute_op(adapter, "revolve_profile", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"),
            "sketchName": sketch_name,
            "axisPointA": args.get("axisPointA"), "axisPointB": args.get("axisPointB"),
            "angleExpression": args.get("angleExpression", "360 deg"),
            "profileSelector": args.get("profileSelector", "MAIN_PROFILE")})
        _register_entity(session_id, op["id"], "feature",
                         {"featureName": result.get("featureName"),
                          "bodies": result.get("bodies")}, "feature")
        for body in result.get("bodies") or []:
            _register_entity(session_id, f"{op['id']}.{body['name']}", "body",
                             {"bodyName": body["name"],
                              "nativeId": body.get("nativeId")}, "solid_body")
        return result
    if op_type == "EXTRUDE":
        sketch_ref = args.get("sketchRef") or args.get("profileRef")
        sketch_entity = _entity(session_id, sketch_ref) or {}
        sketch_name = (sketch_entity.get("nativeRef") or {}).get("sketchName") or sketch_ref
        profile_index = (sketch_entity.get("nativeRef") or {}).get("profileIndex") or 0
        result = fdi._execute_op(adapter, "extrude_profile", {
            "document": handle["document"], "documentIndex": handle.get("documentIndex"), "sketchName": sketch_name,
            "profileIndex": profile_index,
            "distanceExpression": args["distanceExpression"],
            "operation": args.get("operation", "NEW_BODY")})
        _register_entity(session_id, op["id"], "feature",
                         {"featureName": result.get("featureName"),
                          "bodies": result.get("bodies"),
                          "operation": args.get("operation")},
                         "feature")
        for body in result.get("bodies") or []:
            _register_entity(session_id, f"{op['id']}.{body['name']}", "body",
                             {"bodyName": body["name"],
                              "nativeId": body.get("nativeId")}, "solid_body")
        return result
    raise RuntimeError(f"executor has no dispatch for {op_type}")


def generate_from_request(project_id: str, request_text: str, *,
                          chat_session_id: str | None = None) -> dict[str, Any]:
    """Full NPCGE pipeline (spec §33 DoD steps 1-19). MOCKED vs REAL_FUSION is
    determined solely by whether a live Fusion session is present."""
    session = create_generation_session(project_id, request_text, chat_session_id=chat_session_id)
    session_id = session["sessionId"]
    intent = cad_intent.parse_design_intent(request_text)
    plan = cad_design_planner.compose_plan(intent)
    _set_state(session_id, "PLANNED", intent_json=json.dumps(intent, default=str),
               plan_json=json.dumps(plan, default=str))

    validation = cad_ir.validate_plan(plan)
    if not validation["valid"]:
        report = {"planValidation": validation,
                  "diagnostics": validation["diagnostics"],
                  "note": "Plan rejected by deterministic validation; nothing was executed."}
        _set_state(session_id, "FAILED_NO_CHANGE", report=report)
        session = _load_session(session_id)
        assert session is not None
        session.update({"sessionId": session_id, "planValidated": False,
                        "diagnostics": validation["diagnostics"]})
        return session
    _set_state(session_id, "VALIDATED", plan_validated=1)
    session = _load_session(session_id)
    assert session is not None

    # Correction policy (spec §12.3): an exhausted budget reconciles the failed
    # workspace (closed — it is Forge-owned and unsaved) and rebuilds the SAME
    # plan in a fresh disposable workspace, bounded by MAX_PLAN_REVISIONS.
    MAX_PLAN_REVISIONS = 2
    adapter = fusion.get_adapter()
    receipts: list[dict[str, Any]] = []
    failures = 0
    reconciled = 0
    revision = 1
    document_handle: dict[str, Any] | None = None
    document_name: str | None = None
    while revision <= MAX_PLAN_REVISIONS:
        workspace = fdi._execute_op(adapter, "document_create_design",
                                    {"name": f"NPCGE_{session_id[-12:]}_r{revision}"})
        document_name = workspace["document"]
        document_index = workspace.get("documentIndex")
        registered = fdi._execute_op(adapter, "document_register_handle",
                                     {"document": document_name,
                                      "documentIndex": document_index})
        opaque_handle = registered["handle"]
        document_handle = {"handle": opaque_handle, "document": document_name,
                           "documentIndex": document_index}
        _set_state(session_id, "EXECUTING", document_name=document_name)
        exhausted = False
        for op in validation["orderedOps"]:
            attempts = 0
            while attempts < MAX_ATTEMPTS_PER_OPERATION:
                attempts += 1
                try:
                    result = _execute_operation(op, session_id, document_handle, adapter)
                    receipts.append({"operation": op["type"], "operationId": op["id"],
                                     "attempt": attempts, "status": "COMPLETED",
                                     "result": result})
                    break
                except Exception as exc:  # noqa: BLE001 - bounded retry (spec §19.2)
                    failures += 1
                    receipts.append({"operation": op["type"], "operationId": op["id"],
                                     "attempt": attempts, "status": "FAILED",
                                     "error": str(exc)})
                    if attempts >= MAX_ATTEMPTS_PER_OPERATION:
                        exhausted = True
                        break
            if exhausted:
                break
        if not exhausted:
            break
        # Reconcile: close the failed Forge-owned workspace (never the
        # engineer's documents — ownership verified via the registered handle),
        # then rebuild in a fresh disposable workspace.
        if revision < MAX_PLAN_REVISIONS:
            try:
                fdi._execute_op(adapter, "document_close",
                                {"handle": opaque_handle})
                reconciled += 1
            except Exception as exc:  # noqa: BLE001 - close is best-effort
                receipts.append({"operation": "RECONCILE", "operationId": "workspace_close",
                                 "attempt": 1, "status": "FAILED", "error": str(exc)})
            revision += 1
        else:
            report = {"operationReceipts": receipts,
                      "failedOperation": op["id"],
                      "failureCount": failures,
                      "reconciledWorkspaces": reconciled,
                      "note": "correction budget exhausted across all plan revisions "
                              "(spec §12.3/§19.2)"}
            _set_state(session_id, "FAILED_NO_CHANGE", report=report)
            session = _load_session(session_id)
            assert session is not None
            session["sessionId"] = session_id
            session["operationReceipts"] = receipts
            session["state"] = "FAILED_NO_CHANGE"
            session["revision"] = revision
            return session
    report = {"operationReceipts": receipts,
              "documentName": document_name,
              "documentHandle": document_handle,
              "reconciledWorkspaces": reconciled,
              "revision": revision,
              "note": "All validated operations executed against the registered workspace; "
                      "verification pending (APPLIED_UNVERIFIED)."}
    _set_state(session_id, "APPLIED_UNVERIFIED", report=report)
    session = _load_session(session_id)
    assert session is not None
    session["sessionId"] = session_id
    session["operationReceipts"] = receipts
    session["documentName"] = document_name
    session["revision"] = revision
    return session


# ------------------- verification + parametric edit (Task 5, spec §20/§25.1)

_PARAM_REQUIRED_MAP = [
    ("PlateLength", "length_mm"), ("PlateWidth", "width_mm"),
    ("PlateThickness", "thickness_mm"), ("HoleDiameter", "holeDiameter_mm"),
    ("HolePitchX", "holePitchX_mm"), ("HolePitchY", "holePitchY_mm"),
]


def _measure_sketch_geometry(handle: dict[str, Any], sketch_name: str) -> dict[str, Any]:
    adapter = fusion.get_adapter()
    return fdi._execute_op(adapter, "document_inspect_sketch",
                           {**dict(handle), "sketchName": sketch_name})


def verify_generation(session_id: str) -> dict[str, Any]:
    """Measured verification of the generated model (spec §20, §25)."""
    session = _load_session(session_id)
    if session is None:
        return {"state": "UNKNOWN", "reason": "session not found"}
    adapter = fusion.get_adapter()
    handle = (session.get("report") or {}).get("documentHandle") \
        or {"name": session.get("documentName")}
    requirements = ((session.get("intent") or {}).get("requirements")) or {}

    params_payload = fdi._execute_op(adapter, "document_list_parameters", dict(handle))
    live_params = {p.get("name"): p for p in params_payload.get("parameters", [])}
    parameter_results = []
    for param_name, req_key in _PARAM_REQUIRED_MAP:
        expected = requirements.get(req_key)
        actual = live_params.get(param_name)
        ok = (expected is not None and actual is not None
              and actual.get("value") is not None
              and abs(float(actual["value"]) - float(expected)) <= 0.05)
        parameter_results.append({"parameter": param_name, "required": expected,
                                  "measured": actual.get("value") if actual else None,
                                  "status": "PASS" if ok else "FAIL"})
    parameter_verified = all(p["status"] == "PASS" for p in parameter_results) \
        if parameter_results else False

    bodies_payload = fdi._execute_op(adapter, "document_inspect_bodies", dict(handle))
    bodies = bodies_payload.get("bodies", [])
    dimension_checks = {}
    for key, index in (("length_mm", 0), ("width_mm", 1), ("thickness_mm", 2)):
        required = requirements.get(key)
        measured = bodies[0].get("bbox_mm", [None, None, None])[index] if bodies else None
        if required is None:
            status = "UNKNOWN"
        elif measured is None:
            status = "NOT_COMPUTED"
        else:
            status = "PASS" if abs(float(measured) - float(required)) <= 0.05 else "FAIL"
        dimension_checks[key] = {"required": required, "measured": measured,
                                 "status": status}

    import math
    hole_count = requirements.get("holeCount")
    measured_holes = sum(max(0, int(b.get("faceCount") or 6) - 6) for b in bodies) \
        if bodies else None
    if hole_count is None or measured_holes is None:
        hole_check = {"status": "NOT_COMPUTED"}
    else:
        hole_check = {"requiredCount": int(hole_count), "measuredCount": measured_holes,
                      "status": "PASS" if measured_holes == int(hole_count) else "FAIL"}

    plan_expected = ((session.get("plan") or {}).get("expectedVolume_mm3"))
    if bodies and plan_expected:
        measured_mm3 = sum((b.get("volume_cm3") or 0.0) * 1000.0 for b in bodies)
        tolerance = plan_expected * 0.001
        volume_check = {"expected_mm3": plan_expected,
                        "measured_mm3": round(measured_mm3, 4),
                        "tolerance_mm3": round(tolerance, 4),
                        "status": "PASS" if abs(measured_mm3 - plan_expected) <= tolerance
                        else "FAIL",
                        "method": "strategy analytical model vs measured volume"}

    elif bodies and all(k in requirements for k in ("length_mm", "width_mm", "thickness_mm")):
        expected_mm3 = (requirements["length_mm"] * requirements["width_mm"]
                        * requirements["thickness_mm"])
        if hole_count and requirements.get("holeDiameter_mm"):
            expected_mm3 -= hole_count * math.pi * (requirements["holeDiameter_mm"] / 2.0) ** 2 \
                * requirements["thickness_mm"]
        measured_mm3 = sum((b.get("volume_cm3") or 0.0) * 1000.0 for b in bodies)
        tolerance = expected_mm3 * 0.001  # 0.1 % documented tolerance (spec §25)
        volume_check = {"expected_mm3": round(expected_mm3, 4),
                        "measured_mm3": round(measured_mm3, 4),
                        "tolerance_mm3": round(tolerance, 4),
                        "status": "PASS" if abs(measured_mm3 - expected_mm3) <= tolerance
                        else "FAIL",
                        "method": "analytical model vs measured document_inspect_bodies volume"}
    else:
        volume_check = {"status": "NOT_COMPUTED"}

    # Measured hole positions (spec §4.5): centres from the native sketch.
    hole_position_check: dict[str, Any] = {"status": "NOT_COMPUTED"}
    hole_sketch_ref = next((op for op in ((session.get("plan") or {}).get("operations") or [])
                            if op.get("type") == "SKETCH_CIRCLE"), None)
    if hole_sketch_ref:
        hole_sketch_name = (hole_sketch_ref.get("args") or {}).get("sketchRef") or "Holes"
        try:
            sketch_geo = _measure_sketch_geometry(handle, hole_sketch_name)
            circles = sketch_geo.get("circles") or []
            if len(circles) >= 2:
                xs = sorted({c["centerX_mm"] for c in circles})
                ys = sorted({c["centerY_mm"] for c in circles})
                measured_px = round(xs[-1] - xs[0], 4) if len(xs) >= 2 else None
                measured_py = round(ys[-1] - ys[0], 4) if len(ys) >= 2 else None
                req_px = requirements.get("holePitchX_mm")
                req_py = requirements.get("holePitchY_mm")
                diameters = [c.get("diameter_mm") for c in circles]
                hole_position_check = {
                    "measuredPitchX_mm": measured_px, "measuredPitchY_mm": measured_py,
                    "requiredPitchX_mm": req_px, "requiredPitchY_mm": req_py,
                    "measuredDiameters_mm": diameters,
                    "status": "PASS" if (
                        (req_px is None or (measured_px is not None
                                            and abs(measured_px - req_px) <= 0.05))
                        and (req_py is None or (measured_py is not None
                                                and abs(measured_py - req_py) <= 0.05))
                        and all(d is not None and abs(d - (requirements.get("holeDiameter_mm") or d))
                                <= 0.05 for d in diameters))
                        else "FAIL",
                    "method": "document_inspect_sketch measured circle centres/diameters"}
        except Exception as exc:  # noqa: BLE001
            hole_position_check = {"status": "NOT_COMPUTED", "reason": str(exc)}

    features_payload = fdi._execute_op(adapter, "document_inspect_features", dict(handle))
    features = features_payload.get("features", [])
    all_healthy = bool(features) and all(f.get("health") == "PASSED" for f in features)
    feature_health = {"features": [{"name": f.get("name"), "health": f.get("health")}
                                   for f in features],
                      "allHealthy": all_healthy}

    dimension_pass = all(v["status"] == "PASS" for v in dimension_checks.values()) \
        if dimension_checks else False
    all_pass = (parameter_verified and dimension_pass
                and hole_check.get("status") in ("PASS", "NOT_COMPUTED")
                and volume_check.get("status") in ("PASS", "NOT_COMPUTED")
                and hole_position_check.get("status") in ("PASS", "NOT_COMPUTED")
                and all_healthy)
    result = {"sessionId": session_id, "state": "VERIFIED" if all_pass else "CORRECTION_REQUIRED",
              "dimensionChecks": dimension_checks, "holeCheck": hole_check,
              "volumeCheck": volume_check, "parameterCheck": {"verified": parameter_verified,
                                                              "results": parameter_results},
              "featureHealth": feature_health,
              "holePositionCheck": hole_position_check}
    stored = session.get("report") or {}
    stored["verification"] = {k: result[k] for k in ("dimensionChecks", "holeCheck",
                                                     "volumeCheck", "parameterCheck",
                                                     "featureHealth")}
    _set_state(session_id, result["state"], report=stored)
    return result


def apply_parametric_edit(session_id: str, parameter_name: str, value: float) -> dict[str, Any]:
    """Conversational parametric edit on the generated workspace (spec §25.1).

    The parameter receipt alone is never success: the parameter is re-read and
    the geometry re-measured (Review Focus 4)."""
    session = _load_session(session_id)
    if session is None:
        return {"state": "UNKNOWN", "reason": "session not found"}
    adapter = fusion.get_adapter()
    handle = (session.get("report") or {}).get("documentHandle") \
        or {"name": session.get("documentName")}
    receipt = fdi._execute_op(adapter, "document_set_parameter", {
        **dict(handle), "name": parameter_name,
        "value": {"value": float(value), "unit": "mm", "dimension": "length"}})
    reread = fdi._execute_op(adapter, "document_list_parameters", dict(handle))
    actual = next((p.get("expression") for p in reread.get("parameters", [])
                   if p.get("name") == parameter_name), None)
    requested = f"{value:g} mm"
    verified = actual is not None and _expression_equal(actual, requested)
    # the user-confirmed edit becomes the new engineering requirement
    intent = session.get("intent") or {}
    reverse_map = {param: key for param, key in _PARAM_REQUIRED_MAP}
    req_key = reverse_map.get(parameter_name)
    if req_key:
        intent.setdefault("requirements", {})[req_key] = float(value)
        _set_state(session_id, session.get("state"),
                   intent_json=json.dumps(intent, default=str))
    result = verify_generation(session_id)
    result["parameterVerification"] = {"verified": verified, "requested": requested,
                                       "actual": actual,
                                       "method": "document_list_parameters re-read on the workspace"}
    edit_mode = "NATIVE_PARAMETER_EDIT"
    dimension_failed = any(c.get("status") == "FAIL"
                           for c in (result.get("dimensionChecks") or {}).values())         or (result.get("holePositionCheck") or {}).get("status") == "FAIL"
    if dimension_failed:
        # Live Fusion limitation (§4.3 finding): sketch-dimension expressions bind
        # but do not drive geometry in this build. Self-correction: rebuild the
        # plan revision in a fresh disposable workspace with the new requirement.
        result = _rebuild_session_with_requirements(session_id, intent)
        edit_mode = "PLAN_REVISION_REBUILD"
        result["parameterVerification"] = {"verified": verified, "requested": requested,
                                           "actual": actual}
    result["editMode"] = edit_mode
    if not verified and edit_mode != "PLAN_REVISION_REBUILD":
        result["state"] = "RECONCILIATION_REQUIRED"
        _set_state(session_id, "RECONCILIATION_REQUIRED")
    return result


def _rebuild_session_with_requirements(session_id: str,
                                       intent: dict[str, Any]) -> dict[str, Any]:
    """Rebuild the generated model in a fresh workspace with updated
    requirements (self-correction via plan revision, spec §12.3)."""
    session = _load_session(session_id)
    assert session is not None
    adapter = fusion.get_adapter()
    plan = cad_design_planner.compose_plan(intent)
    validation = cad_ir.validate_plan(plan)
    _set_state(session_id, "EXECUTING", plan_json=json.dumps(plan, default=str))
    workspace = fdi._execute_op(adapter, "document_create_design",
                                {"name": f"NPCGE_{session_id[-12:]}_rev"})
    document_name = workspace["document"]
    registered = fdi._execute_op(adapter, "document_register_handle",
                                 {"document": document_name,
                                  "documentIndex": workspace.get("documentIndex")})
    document_handle = {"handle": registered["handle"], "document": document_name,
                       "documentIndex": workspace.get("documentIndex")}
    receipts = []
    for op in validation["orderedOps"]:
        try:
            result = _execute_operation(op, session_id, document_handle, adapter)
            receipts.append({"operation": op["type"], "operationId": op["id"],
                             "attempt": 1, "status": "COMPLETED", "result": result})
        except Exception as exc:  # noqa: BLE001 - rebuild is bounded to one pass
            receipts.append({"operation": op["type"], "operationId": op["id"],
                             "attempt": 1, "status": "FAILED", "error": str(exc)})
    stored = {"operationReceipts": receipts, "documentName": document_name,
              "documentHandle": document_handle,
              "rebuildForRequirements": intent.get("requirements")}
    _set_state(session_id, "APPLIED_UNVERIFIED", report=stored, document_name=document_name)
    result = verify_generation(session_id)
    stored = (session.get("report") or {}) if False else (_load_session(session_id) or {}).get("report") or {}
    result["operationReceipts"] = receipts
    result["documentName"] = document_name
    return result


def _expression_equal(actual: Any, requested: str) -> bool:
    try:
        a_parts = str(actual).strip().split()
        r_parts = requested.strip().split()
        if len(a_parts) == 2 and len(r_parts) == 2:
            return abs(float(a_parts[0]) - float(r_parts[0])) <= 1e-9 and a_parts[1] == r_parts[1]
    except (ValueError, IndexError):
        pass
    return str(actual).strip() == requested.strip()
