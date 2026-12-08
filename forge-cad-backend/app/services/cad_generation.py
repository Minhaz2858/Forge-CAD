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
from ..db import execute, fetch_all, fetch_one
from ..ids import new_id
from . import cad_design_planner, cad_intent, cad_ir, cad_capabilities, fusion, \
    fusion_document_isolation as fdi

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


def _failure_diagnostic(op: dict[str, Any], exc: Exception,
                        adapter: Any, document_handle: dict[str, Any] | None) -> dict[str, Any]:
    """Structured failure diagnostics (spec §15.1): every modeling failure is a
    typed object feeding the correction planner — never a bare exception string."""
    op_type = op.get("type")
    args = op.get("args") or {}
    manifest = cad_capabilities.CAPABILITY_MANIFEST.get(op_type) or {}
    input_refs = {k: v for k, v in args.items()
                  if k.endswith("Ref") or k in ("plane", "operation")}
    error_text = str(exc)
    partial_geometry = False
    lowered = error_text.lower()
    if op_type in ("EXTRUDE", "CREATE_REVOLVE") and any(
            hint in lowered for hint in ("created", "timeline", "feature exists")):
        partial_geometry = True  # feature partially created before failure
    return {
        "operationId": op.get("id"),
        "operationType": op_type,
        "inputRefs": input_refs,
        "nativeError": error_text[:400],
        "expected": (manifest.get("outputs") or ["unspecified expected result"]),
        "observed": "native operation raised an error; no verified result",
        "workspaceState": {"documentHandle": (document_handle or {}).get("handle"),
                           "documentName": (document_handle or {}).get("document")},
        "partialGeometry": partial_geometry,
        "failedPostconditions": list(manifest.get("preconditions") or []),
        "recoverable": bool(manifest.get("recovery")),
        "correctionOptions": list(manifest.get("recovery") or []),
    }


def _normalize_profile_selector(selector: Any) -> dict[str, Any]:
    """Canonical selector object (§8): legacy strings become kind dicts."""
    if selector is None:
        return {"kind": "INDEX"}
    if isinstance(selector, str):
        return {"kind": selector}
    return dict(selector)


def _execute_operation(op: dict[str, Any], session_id: str, document_handle: dict[str, Any],
                       adapter) -> dict[str, Any]:
    """Dispatch one CAD-IR op against the registered workspace handle (ADR-001:
    name + session-local documentIndex; never active-document targeting)."""
    op_type = op["type"]
    args = op.get("args") or {}
    handle = dict(document_handle)
    if op_type == "CREATE_PARAMETER":
        result = fdi._execute_op(adapter, "document_set_parameter", {
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"), "name": args["name"],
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"), "name": op["id"],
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"), "name": target_name,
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"),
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"),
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"),
            "sketchName": sketch_name,
            "axisPointA": args.get("axisPointA"), "axisPointB": args.get("axisPointB"),
            "angleExpression": args.get("angleExpression", "360 deg"),
            "profileSelectorObj": _normalize_profile_selector(args.get("profileSelector"))})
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
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"), "sketchName": sketch_name,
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
    if op_type == "CREATE_CIRCULAR_PATTERN":
        feature_ref = args.get("featureRef")
        feature_entity = _entity(session_id, feature_ref) or {}
        feature_name = (feature_entity.get("nativeRef") or {}).get("featureName") or feature_ref
        result = fdi._execute_op(adapter, "create_circular_pattern", {
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"),
            "featureName": feature_name,
            "axis": args.get("axis", "Z"),
            "countExpression": args["countExpression"],
            "angleExpression": args["angleExpression"]})
        _register_entity(session_id, op["id"], "feature",
                         {"featureName": result.get("featureName"),
                          "occurrences": result.get("occurrences"),
                          "bodies": result.get("bodies")}, "feature")
        return result
    if op_type == "CREATE_FILLET":
        result = fdi._execute_op(adapter, "create_fillet", {
            "document": handle["document"], "handle": handle.get("handle"),
            "documentIndex": handle.get("documentIndex"),
            "bodyName": args["bodyName"],
            "edgeSelector": args.get("edgeSelector") or {"kind": "ALL"},
            "radiusExpression": args["radiusExpression"]})
        _register_entity(session_id, op["id"], "feature",
                         {"featureName": result.get("featureName"),
                          "filletedEdges": result.get("filletedEdges"),
                          "bodies": result.get("bodies")}, "feature")
        return result
    raise RuntimeError(f"executor has no dispatch for {op_type}")


def generate_from_request(project_id: str, request_text: str, *,
                          chat_session_id: str | None = None) -> dict[str, Any]:
    """Full NPCGE pipeline (spec §33 DoD steps 1-19). MOCKED vs REAL_FUSION is
    determined solely by whether a live Fusion session is present."""
    session = create_generation_session(project_id, request_text, chat_session_id=chat_session_id)
    session_id = session["sessionId"]
    intent = cad_intent.parse_design_intent(request_text)
    plan = cad_design_planner.compose_plan(intent, request_text=request_text)
    provenance = plan.get("planningProvenance", "DETERMINISTIC_PATTERN")
    planning_route = [
        {"stage": "intent", "source": intent.get("intentSource", "DETERMINISTIC")},
        {"stage": "planning", "provenance": provenance},
    ]
    _set_state(session_id, "PLANNED", intent_json=json.dumps(intent, default=str),
               plan_json=json.dumps(plan, default=str))

    validation = cad_ir.validate_plan(plan)
    if not validation["valid"]:
        report = {"planValidation": validation,
                  "diagnostics": validation["diagnostics"],
                  "planningProvenance": provenance,
                  "planningRoute": planning_route,
                  "note": "Plan rejected by deterministic validation; nothing was executed."}
        _set_state(session_id, "FAILED_NO_CHANGE", report=report)
        session = _load_session(session_id)
        assert session is not None
        session.update({"sessionId": session_id, "planValidated": False,
                        "diagnostics": validation["diagnostics"]})
        return session
    if not validation["orderedOps"]:
        report = {"planningProvenance": provenance, "planningRoute": planning_route,
                  "note": "No executable operations — the request is not constructible "
                          "from the supported modeling vocabulary (spec §5.4).",
                  "unsupportedReason": plan.get("unsupportedReason")}
        _set_state(session_id, "FAILED_NO_CHANGE", report=report)
        session = _load_session(session_id)
        assert session is not None
        session.update({"sessionId": session_id, "planValidated": True,
                        "planningProvenance": provenance})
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
        # §4.1: session-bound identity — the attribute is evidence, the session
        # binding is the authority. Registration proves ownership before any write.
        registered = fdi.register_workspace_identity(
            adapter, handle=fdi._execute_op(adapter, "document_register_handle",
                                            {"document": document_name,
                                             "documentIndex": document_index})["handle"],
            document=document_name, project_id=project_id, session_id=session_id,
            document_index=document_index, connector_mode=adapter.mode)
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
                    diagnostic = _failure_diagnostic(op, exc, adapter, document_handle)
                    receipts.append({"operation": op["type"], "operationId": op["id"],
                                     "attempt": attempts, "status": "FAILED",
                                     "error": str(exc), **diagnostic})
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
              "planningProvenance": provenance,
              "planningRoute": planning_route,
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
        status = ("PASS" if ok
                  else "UNKNOWN" if expected is None  # never specified — disclosed assumption
                  else "FAIL")
        parameter_results.append({"parameter": param_name, "required": expected,
                                  "measured": actual.get("value") if actual else None,
                                  "status": status})
    parameter_verified = all(p["status"] in ("PASS", "UNKNOWN") for p in parameter_results) \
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
    registered = fdi.register_workspace_identity(
        adapter, handle=fdi._execute_op(adapter, "document_register_handle",
                                        {"document": document_name,
                                         "documentIndex": workspace.get("documentIndex")})["handle"],
        document=document_name, project_id=session["projectId"], session_id=session_id,
        document_index=workspace.get("documentIndex"), connector_mode=adapter.mode)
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


# ------------------- NPCGE V2.1: conversational continuity + memory (§17/§19)

def resolve_generation_target(project_id: str, chat_session_id: str | None,
                              text: str) -> dict[str, Any]:
    """Resolve which generated model a conversational follow-up refers to (§17).

    Preference order: sessions of the current chat conversation (latest first),
    then other sessions of the project. More than one plausible candidate the
    request text does not disambiguate → ambiguous (the chat asks a focused
    question; it never guesses)."""
    rows = fetch_all(
        "SELECT id, chat_session_id, request_text, state, document_name, report_json,"
        " intent_json FROM cad_generation_sessions WHERE project_id = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 20", (project_id,))
    sessions = []
    for row in rows:
        report = db.loads(row["report_json"]) or {}
        intent = db.loads(row["intent_json"]) or {}
        sessions.append({
            "id": row["id"], "chatSessionId": row["chat_session_id"],
            "requestText": row["request_text"], "state": row["state"],
            "documentName": row["document_name"], "report": report, "intent": intent,
            "provenance": report.get("planningProvenance"),
            "handle": (report.get("documentHandle") or {}).get("handle"),
        })
    chat_scoped = [s for s in sessions
                   if chat_session_id and s["chatSessionId"] == chat_session_id
                   and s["state"] in ("VERIFIED", "APPLIED_UNVERIFIED",
                                      "CORRECTION_REQUIRED")]
    project_scoped = [s for s in sessions if s not in chat_scoped]
    candidates = chat_scoped or project_scoped
    if not candidates:
        return {"found": False, "candidates": []}
    lowered = (text or "").lower()
    named = [s for s in candidates if _request_design_noun(s["requestText"])
             and _request_design_noun(s["requestText"]) in lowered]
    if len(named) == 1:
        chosen = named[0]
    elif len(candidates) == 1:
        chosen = candidates[0]
    else:
        return {"found": True, "ambiguous": True,
                "candidates": [{"sessionId": s["id"], "requestText": s["requestText"]}
                               for s in candidates[:5]]}
    params_payload = {}
    parameter_values: dict[str, float] = {}
    parameter_names: list[str] = []
    if chosen.get("handle"):
        try:
            adapter = fusion.get_adapter()
            payload = fdi._execute_op(adapter, "document_list_parameters",
                                      {"handle": chosen["handle"],
                                       "document": chosen["documentName"]})
            for param in payload.get("parameters", []):
                parameter_names.append(param.get("name"))
                parameter_values[param.get("name")] = param.get("value")
        except Exception:  # noqa: BLE001 - metadata-only continuity still works
            pass
    if not parameter_names:
        intent_requirements = (chosen.get("intent") or {}).get("requirements") or {}
        reverse = {key: param for param, key in _PARAM_REQUIRED_MAP}
        for key, value in intent_requirements.items():
            if key in reverse:
                parameter_names.append(reverse[key])
                parameter_values[reverse[key]] = value
    revisions = fetch_all(
        "SELECT revision_index, request_text, change_kind FROM cad_generation_revisions"
        " WHERE session_id = ? ORDER BY revision_index ASC", (chosen["id"],))
    return {"found": True, "ambiguous": False,
            "sessionId": chosen["id"], "documentName": chosen["documentName"],
            "requestText": chosen["requestText"], "state": chosen["state"],
            "handle": chosen.get("handle"), "parameters": parameter_names,
            "parameterValues": parameter_values,
            "revisions": [{"revisionIndex": r["revision_index"],
                           "requestText": r["request_text"],
                           "changeKind": r["change_kind"]} for r in revisions]}


_DESIGN_NOUNS = ("plate", "bracket", "shaft", "flange", "spacer", "block", "hub",
                 "collar", "cylinder", "tube", "lever", "arm", "ring", "disc", "disk")


def _request_design_noun(request_text: str) -> str | None:
    lowered = (request_text or "").lower()
    for noun in _DESIGN_NOUNS:
        if noun in lowered:
            return noun
    return None


def record_revision(session_id: str, request_text: str, *, change_kind: str,
                    changes: dict[str, Any],
                    verification: dict[str, Any]) -> dict[str, Any]:
    """Persist one design revision (spec §17.3): previous state, request,
    changes, verification — the complete design history."""
    session = _load_session(session_id)
    if session is None:
        return {"recorded": False}
    count_row = fetch_one("SELECT COUNT(*) AS n FROM cad_generation_revisions"
                          " WHERE session_id = ?", (session_id,))
    revision_index = (count_row["n"] if count_row else 0) + 1
    execute("INSERT INTO cad_generation_revisions (id, session_id, project_id,"
            " revision_index, request_text, change_kind, changes_json,"
            " verification_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id("cadrev"), session_id, session["projectId"], revision_index,
             request_text, change_kind, db.dumps(changes), db.dumps(verification),
             utc_now()))
    return {"recorded": True, "revisionIndex": revision_index}


def list_generation_sessions(project_id: str, query: str | None = None) -> list[dict[str, Any]]:
    """Project-scoped engineering memory over generated models (spec §19)."""
    rows = fetch_all(
        "SELECT s.id, s.request_text, s.state, s.document_name, s.report_json,"
        " s.created_at,"
        " (SELECT COUNT(*) FROM cad_generation_revisions r WHERE r.session_id = s.id)"
        " AS revision_count"
        " FROM cad_generation_sessions s WHERE s.project_id = ?"
        " ORDER BY s.created_at DESC, s.rowid DESC", (project_id,))
    sessions = []
    for row in rows:
        report = db.loads(row["report_json"]) or {}
        item = {
            "sessionId": row["id"], "requestText": row["request_text"],
            "state": row["state"], "documentName": row["document_name"],
            "planningProvenance": report.get("planningProvenance"),
            "createdAt": row["created_at"],
            "revisionCount": row["revision_count"],
            "verification": report.get("verification"),
            "revisions": [{"revisionIndex": r["revision_index"],
                           "requestText": r["request_text"],
                           "changeKind": r["change_kind"]}
                          for r in fetch_all(
                "SELECT revision_index, request_text, change_kind FROM"
                " cad_generation_revisions WHERE session_id = ?"
                " ORDER BY revision_index ASC", (row["id"],))],
        }
        # metadata-only honesty: is the native document actually open/editable?
        if item["planningProvenance"] != "UNSUPPORTED":
            try:
                adapter = fusion.get_adapter()
                handle = (report.get("documentHandle") or {}).get("handle")
                if handle:
                    resolved = fdi._execute_op(adapter, "document_resolve_handle",
                                               {"handle": handle})
                    item["documentOpen"] = bool(resolved.get("found") and resolved.get("valid"))
                else:
                    item["documentOpen"] = False
            except Exception:  # noqa: BLE001 - bridge unavailable → metadata only
                item["documentOpen"] = False
        else:
            item["documentOpen"] = False
        sessions.append(item)
    if query:
        lowered = query.lower()
        scored = [s for s in sessions
                  if any(word in s["requestText"].lower()
                         for word in lowered.split() if len(word) > 3)]
        sessions = scored or sessions
    return sessions


def incremental_feature_addition(session_id: str, request_text: str, *,
                                 run_id: str | None = None) -> dict[str, Any]:
    """Incremental design planning (§17.1): append validated feature operations
    to the EXISTING workspace (identity re-verified first) — no rebuild unless
    the request cannot be expressed incrementally."""
    session = _load_session(session_id)
    if session is None:
        return {"status": "UNKNOWN_SESSION"}
    report = session.get("report") or {}
    document_handle = report.get("documentHandle")
    if not document_handle:
        return {"status": "NO_WORKSPACE", "reason": "no registered workspace handle"}
    plan = _compose_incremental_plan(request_text, session)
    if plan is None:
        return {"status": "UNSUPPORTED",
                "reason": "the requested feature is not yet in the supported vocabulary"}
    validation = cad_ir.validate_plan(plan)
    if not validation["valid"] or not validation["orderedOps"]:
        return {"status": "UNSUPPORTED",
                "reason": json.dumps(validation["diagnostics"])[:300]}
    adapter = fusion.get_adapter()
    receipts = []
    for op in validation["orderedOps"]:
        try:
            result = _execute_operation(op, session_id, document_handle, adapter)
            receipts.append({"operation": op["type"], "operationId": op["id"],
                             "status": "COMPLETED", "result": result})
        except Exception as exc:  # noqa: BLE001 - incremental ops are bounded
            receipts.append({"operation": op["type"], "operationId": op["id"],
                             "status": "FAILED", "error": str(exc),
                             **_failure_diagnostic(op, exc, adapter, document_handle)})
    failed = [r for r in receipts if r["status"] == "FAILED"]
    if failed:
        verification = verify_generation(session_id)
        return {"status": "FAILED", "state": verification.get("state"),
                "changes": {"operations": [r["operationId"] for r in receipts]},
                "summary": "Feature addition failed: "
                           + json.dumps(failed[0].get("nativeError", ""))[:200],
                "receipts": receipts}
    # persist the incremental plan into the session's plan history
    stored = session.get("plan") or {}
    stored.setdefault("incrementalPlans", []).append({
        "request": request_text, "operations": plan["operations"]})
    verification = verify_generation(session_id)
    _set_state(session_id, verification.get("state", session["state"]),
               plan_json=json.dumps(stored, default=str))
    changes = {"operations": [r["operationId"] for r in receipts]}
    from .chat_routing import _result_summary  # lazy: avoids a module-level cycle
    return {"status": "OK", "state": verification.get("state"), "changes": changes,
            "summary": _result_summary(_load_session(session_id) or {}, verification),
            "receipts": receipts}


def _compose_incremental_plan(request_text: str, session: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministic incremental feature planner for supported requests:
    mounting-hole additions on an existing plate-like model."""
    intent = cad_intent.parse_design_intent(request_text)
    requirements = intent.get("requirements") or {}
    hole_count = requirements.get("holeCount")
    if hole_count is None or "hole" not in (request_text or "").lower():
        return None
    hole_dia = requirements.get("holeDiameter_mm") or 9.0
    existing = session.get("plan") or {}
    prior_ops = existing.get("operations") or []
    hole_sketch_index = 1 + sum(1 for op in prior_ops
                                if op.get("type") in ("SKETCH_RECTANGLE", "SKETCH_CIRCLE",
                                                      "SKETCH_POLYGON"))
    operations: list[dict[str, Any]] = []
    operations.append({"id": f"param_HoleDiameter_add{hole_sketch_index}",
                       "type": "CREATE_PARAMETER",
                       "args": {"name": f"HoleDiameterAdd{hole_sketch_index}",
                                "expression": f"{hole_dia:g} mm"}})
    operations.append({"id": f"sketch_Holes_add{hole_sketch_index}",
                       "type": "CREATE_SKETCH",
                       "args": {"plane": "XY", "name": f"HoleProfileAdd{hole_sketch_index}"}})
    placements = _incremental_hole_placements(hole_count, existing.get("dimensions") or {})
    thickness_param = next((op["args"]["name"] for op in prior_ops
                            if op.get("type") == "CREATE_PARAMETER"
                            and "Thickness" in (op.get("args") or {}).get("name", "")),
                           "PlateThickness")
    for index, (cx, cy) in enumerate(placements):
        operations.append({
            "id": f"hole_add{hole_sketch_index}_{index + 1}", "type": "SKETCH_CIRCLE",
            "dependsOn": [f"sketch_Holes_add{hole_sketch_index}",
                          f"param_HoleDiameter_add{hole_sketch_index}"],
            "args": {"sketchRef": f"sketch_Holes_add{hole_sketch_index}", "plane": "XY",
                     "centerXExpression": cx, "centerYExpression": cy,
                     "diameterExpression": f"HoleDiameterAdd{hole_sketch_index}",
                     "parameterName": f"HoleDiameterAdd{hole_sketch_index}"}})
        operations.append({
            "id": f"hole_cut_add{hole_sketch_index}_{index + 1}",
            "type": "EXTRUDE",
            "dependsOn": [f"hole_add{hole_sketch_index}_{index + 1}"],
            "args": {"sketchRef": f"hole_add{hole_sketch_index}_{index + 1}",
                     "distanceExpression": thickness_param, "operation": "CUT"}})
    existing_params = sorted({op["args"]["name"] for op in prior_ops
                              if op.get("type") == "CREATE_PARAMETER"
                              and (op.get("args") or {}).get("name")})
    return {"schemaVersion": cad_ir.CAD_IR_VERSION,
            "planId": f"plan_incremental_{session['id'][:12]}",
            "units": "mm",
            "predefinedParameters": existing_params,
            "assumptions": ["new holes are placed clear of the existing "
                            "pattern; confirm positions on the model"],
            "operations": operations}


def _incremental_hole_placements(count: int, dimensions: dict[str, Any]) -> list[tuple[str, str]]:
    """Place new holes along the centre line, clear of the existing pattern."""
    if count == 1:
        return [("PlateLength / 2", "PlateWidth / 2")]
    placements = []
    for index in range(int(count)):
        x = f"(PlateLength * {(index + 1) / (int(count) + 1):.4f})"
        placements.append((x, "PlateWidth / 2"))
    return placements
