"""NPCGE — Engineering Design Planner.

Composes a CAD-IR v1.0 plan DYNAMICALLY from parsed engineering intent
(spec §7). No hardcoded plan JSON: different requirements produce different
plans; proposed defaults are disclosed as assumptions, never silently invented.
"""

from __future__ import annotations

from typing import Any

from . import cad_ir, cad_strategy

_PLATE_PARAM_MAP = [
    ("PlateLength", "length_mm", "120 mm"),
    ("PlateWidth", "width_mm", "80 mm"),
    ("PlateThickness", "thickness_mm", "8 mm"),
]


def compose_plan(intent: dict[str, Any], *, request_text: str | None = None,
                 llm_plan_override: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compose a validated-ready CAD-IR plan from parsed requirements.

    V2.1 (spec §5): two planning paths.
    Path A — reusable pattern (strategy library) composes standard primitives;
    provenance records whether the pattern was selected by the LLM or the
    deterministic parser.
    Path B — direct generalized composition: no pattern matches, the LLM composes
    a CAD-IR plan from the capability manifest; provenance LLM_DIRECT_COMPOSITION.
    When no LLM plan can be produced the plan is UNSUPPORTED (zero operations —
    nothing is executed; the request is reported, never silently downgraded)."""
    strategy = intent.get("strategy")
    pattern_dispatch = {"REVOLVED_SHAFT": cad_strategy.compose_revolved_shaft,
                        "EXTRUDED_BRACKET": cad_strategy.compose_extruded_bracket,
                        "CIRCULAR_FLANGE": cad_strategy.compose_circular_flange}
    llm_selected = intent.get("intentSource") == "LLM_STRUCTURED"
    if strategy in pattern_dispatch:
        plan = pattern_dispatch[strategy](intent)
        plan["planningProvenance"] = ("LLM_PATTERN_ASSISTED" if llm_selected
                                      else "DETERMINISTIC_PATTERN")
        return plan
    if strategy == "PLATE_WITH_PATTERN":
        plan = _compose_plate_plan(intent)
        plan["planningProvenance"] = ("LLM_PATTERN_ASSISTED" if llm_selected
                                      else "DETERMINISTIC_PATTERN")
        return plan
    # Path B — direct generalized composition (no predefined component family)
    direct_plan = llm_plan_override
    if direct_plan is None and request_text:
        from . import cad_intent
        direct_plan = cad_intent.compose_cad_ir_llm(request_text)
    if direct_plan and direct_plan.get("operations"):
        direct_plan.setdefault("schemaVersion", cad_ir.CAD_IR_VERSION)
        direct_plan.setdefault("planId", "plan_llm_direct")
        direct_plan.setdefault("units", "mm")
        direct_plan.setdefault("assumptions", [])
        if cad_ir.validate_plan(direct_plan)["valid"]:
            direct_plan["planningProvenance"] = "LLM_DIRECT_COMPOSITION"
            return direct_plan
    return {
        "schemaVersion": cad_ir.CAD_IR_VERSION,
        "planId": "plan_unsupported",
        "units": "mm",
        "assumptions": [],
        "operations": [],
        "planningProvenance": "UNSUPPORTED",
        "unsupportedReason": ("no reusable pattern matched and no valid direct CAD-IR "
                              "composition was produced from the capability manifest"),
    }


def _compose_plate_plan(intent: dict[str, Any]) -> dict[str, Any]:
    requirements = intent.get("requirements") or {}
    operations: list[dict[str, Any]] = []
    assumptions: list[str] = []

    param_names: dict[str, str] = {}
    for param_name, key, default in _PLATE_PARAM_MAP:
        value = requirements.get(key)
        expression = f"{value:g} mm" if value is not None else default
        if value is None:
            assumptions.append(f"{param_name} not specified in the request — proposed "
                               f"default {default} (editable).")
        operations.append({"id": f"param_{param_name}", "type": "CREATE_PARAMETER",
                           "args": {"name": param_name, "expression": expression}})
        param_names[key] = param_name

    hole_count = requirements.get("holeCount")
    hole_dia = requirements.get("holeDiameter_mm")
    pitch_x = requirements.get("holePitchX_mm")
    pitch_y = requirements.get("holePitchY_mm")
    holes_requested = bool(hole_count)

    if holes_requested:
        if hole_dia is None:
            hole_dia = 9.0
            assumptions.append("Hole diameter not specified — proposed 9 mm "
                               "(typical M8 clearance; editable HoleDiameter).")
        operations.append({"id": "param_HoleDiameter", "type": "CREATE_PARAMETER",
                           "args": {"name": "HoleDiameter",
                                    "expression": f"{hole_dia:g} mm"}})
        param_names["holeDiameter_mm"] = "HoleDiameter"
        if pitch_x is None or pitch_y is None:
            pitch_x = pitch_x or round(requirements.get("length_mm", 120.0) * 0.75, 3)
            pitch_y = pitch_y or round(requirements.get("width_mm", 80.0) * 0.75, 3)
            assumptions.append(f"Hole pattern pitch not fully specified — proposed "
                               f"{pitch_x} × {pitch_y} mm centered rectangular pattern.")
        operations.append({"id": "param_HolePitchX", "type": "CREATE_PARAMETER",
                           "args": {"name": "HolePitchX", "expression": f"{pitch_x:g} mm"}})
        operations.append({"id": "param_HolePitchY", "type": "CREATE_PARAMETER",
                           "args": {"name": "HolePitchY", "expression": f"{pitch_y:g} mm"}})
        operations.append({"id": "param_HoleOffsetX", "type": "CREATE_PARAMETER",
                           "args": {"name": "HoleOffsetX",
                                    "expression": "(PlateLength - HolePitchX) / 2"}})
        operations.append({"id": "param_HoleOffsetY", "type": "CREATE_PARAMETER",
                           "args": {"name": "HoleOffsetY",
                                    "expression": "(PlateWidth - HolePitchY) / 2"}})
        param_names["holePitchX_mm"] = "HolePitchX"
        param_names["holePitchY_mm"] = "HolePitchY"

    operations.append({"id": "sketch_Base", "type": "CREATE_SKETCH",
                       "args": {"plane": "XY", "name": "BaseProfile"}})
    operations.append({"id": "rect_Base", "type": "SKETCH_RECTANGLE",
                       "dependsOn": ["sketch_Base"],
                       "args": {"sketchRef": "sketch_Base", "plane": "XY",
                                "widthExpression": param_names.get("length_mm", "PlateLength"),
                                "heightExpression": param_names.get("width_mm", "PlateWidth"),
                                "anchor": "ORIGIN",
                                "parameterNames": [param_names.get("length_mm", "PlateLength"),
                                                   param_names.get("width_mm", "PlateWidth")]}})
    operations.append({"id": "extrude_Base", "type": "EXTRUDE",
                       "dependsOn": ["rect_Base"],
                       "args": {"sketchRef": "rect_Base",
                                "distanceExpression": param_names.get("thickness_mm", "PlateThickness"),
                                "operation": "NEW_BODY"}})

    if holes_requested:
        operations.append({"id": "sketch_Holes", "type": "CREATE_SKETCH",
                           "dependsOn": ["extrude_Base"],
                           "args": {"plane": "XY", "name": "HoleProfile"}})
        margin_x = f"(PlateLength - HolePitchX) / 2"
        margin_y = f"(PlateWidth - HolePitchY) / 2"
        corners = [("HoleOffsetX", "HoleOffsetY"),
                   ("PlateLength - HoleOffsetX", "HoleOffsetY"),
                   ("HoleOffsetX", "PlateWidth - HoleOffsetY"),
                   ("PlateLength - HoleOffsetX", "PlateWidth - HoleOffsetY")]
        for index, (cx, cy) in enumerate(corners[:max(int(hole_count), 0)]):
            operations.append({
                "id": f"hole_{index + 1}", "type": "SKETCH_CIRCLE",
                "dependsOn": ["sketch_Holes", "param_HoleDiameter",
                              "param_HoleOffsetX", "param_HoleOffsetY"],
                "args": {"sketchRef": "sketch_Holes", "plane": "XY",
                         "centerXExpression": cx, "centerYExpression": cy,
                         "diameterExpression": "HoleDiameter",
                         "parameterName": "HoleDiameter",
                         "positionXExpression": cx, "positionYExpression": cy}})
            operations.append({
                "id": f"hole_cut_{index + 1}", "type": "EXTRUDE",
                "dependsOn": [f"hole_{index + 1}"],
                "args": {"sketchRef": f"hole_{index + 1}",
                         "distanceExpression": "PlateThickness",
                         "operation": "CUT"}})
        assumptions.append("Holes are cut through the full plate thickness "
                           "(through-hole semantics via PlateThickness-bound CUT).")

    return {
        "schemaVersion": cad_ir.CAD_IR_VERSION,
        "planId": "plan_npcge_generated",
        "units": "mm",
        "assumptions": assumptions,
        "unresolvedRequirements": intent.get("unresolvedRequirements") or [],
        "operations": operations,
    }
