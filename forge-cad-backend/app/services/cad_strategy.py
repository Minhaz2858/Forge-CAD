"""NPCGE V2 — Generalized design strategies.

Strategy patterns compose standard CAD-IR operations from the shared modeling
vocabulary (spec §6.1: reusable primitives, never per-component generators).
Every composer emits the same typed CAD-IR the single executor runs.
"""

from __future__ import annotations

from typing import Any


def _param(operations: list[dict[str, Any]], name: str, expression: str,
           assumptions: list[str] | None = None, note: str | None = None) -> None:
    operations.append({"id": f"param_{name}", "type": "CREATE_PARAMETER",
                       "args": {"name": name, "expression": expression}})
    if note and assumptions is not None:
        assumptions.append(note)


def compose_revolved_shaft(intent: dict[str, Any]) -> dict[str, Any]:
    import math
    requirements = intent.get("requirements") or {}
    sections = requirements.get("sections") or []
    operations: list[dict[str, Any]] = []
    assumptions: list[str] = []
    if not sections:
        sections = [{"diameter_mm": 30, "length_mm": 40},
                    {"diameter_mm": 20, "length_mm": 60},
                    {"diameter_mm": 15, "length_mm": 25}]
        assumptions.append("Shaft sections not fully specified — proposed a 3-section "
                           "30/20/15 mm stepped shaft (editable).")
    length_params = []
    for index, section in enumerate(sections, start=1):
        operations.append({"id": f"param_Section{index}Diameter", "type": "CREATE_PARAMETER",
                           "args": {"name": f"Section{index}Diameter",
                                    "expression": f"{section['diameter_mm']:g} mm"}})
        operations.append({"id": f"param_Section{index}Length", "type": "CREATE_PARAMETER",
                           "args": {"name": f"Section{index}Length",
                                    "expression": f"{section['length_mm']:g} mm"}})
        length_params.append(f"Section{index}Length")
    operations.append({"id": "param_ShaftTotalLength", "type": "CREATE_PARAMETER",
                       "args": {"name": "ShaftTotalLength",
                                "expression": " + ".join(length_params)}})
    operations.append({"id": "sketch_ShaftProfile", "type": "CREATE_SKETCH",
                       "args": {"plane": "XZ", "name": "ShaftProfile"}})
    # Stepped cross-section polygon: axis along sketch X, radii as param expressions.
    x = "0"
    points: list[list[str]] = [["0", f"Section1Diameter / 2"]]
    prev_r = f"Section1Diameter / 2"
    x_offsets = []
    cumulative = []
    running = "0"
    for index in range(len(sections)):
        running = f"{running} + Section{index + 1}Length" if index else f"Section{index + 1}Length"
        cumulative.append(running)
    for index in range(len(sections)):
        r = f"Section{index + 1}Diameter / 2"
        start_x = cumulative[index - 1] if index > 0 else "0"
        end_x = cumulative[index]
        if index > 0 and prev_r != r:
            points.append([start_x, r])       # shoulder
        points.append([end_x, r])             # along the section
        prev_r = r
    points.append([cumulative[-1], "0"])      # drop to axis
    points.append(["0", "0"])                 # back along the axis (closed)
    operations.append({"id": "polygon_ShaftProfile", "type": "SKETCH_POLYGON",
                       "dependsOn": ["sketch_ShaftProfile"] + [f"param_Section{i}Diameter"
                                                               for i in range(1, len(sections) + 1)],
                       "args": {"sketchRef": "sketch_ShaftProfile", "plane": "XZ",
                                "points": points}})
    operations.append({"id": "revolve_Shaft", "type": "CREATE_REVOLVE",
                       "dependsOn": ["polygon_ShaftProfile"],
                       "args": {"sketchRef": "polygon_ShaftProfile",
                                "axisPointA": ["0", "0"],
                                "axisPointB": ["ShaftTotalLength", "0"],
                                "angleExpression": "360 deg",
                                "profileSelector": "MAIN_PROFILE"}})
    assumptions.append("Revolve strategy chosen: a stepped cross-section around the "
                       "shaft axis produces all coaxial sections in one parametric feature.")
    expected_volume = sum(math.pi * (s["diameter_mm"] / 2.0) ** 2 * s["length_mm"]
                          for s in sections)
    return {
        "schemaVersion": "1.0", "planId": "plan_npcge_shaft", "units": "mm",
        "assumptions": assumptions,
        "expectedVolume_mm3": round(expected_volume, 3),
        "unresolvedRequirements": intent.get("unresolvedRequirements") or [],
        "operations": operations,
    }


def compose_extruded_bracket(intent: dict[str, Any]) -> dict[str, Any]:
    requirements = intent.get("requirements") or {}
    operations: list[dict[str, Any]] = []
    assumptions: list[str] = []

    def add_param(name: str, expression: str, note: str | None = None) -> None:
        _param(operations, name, expression, assumptions, note)

    base_l = requirements.get("length_mm", 120)
    base_w = requirements.get("width_mm", 80)
    base_t = requirements.get("thickness_mm", 8)
    add_param("BaseLength", f"{base_l:g} mm" if base_l else "120 mm")
    add_param("BaseWidth", f"{base_w:g} mm" if base_w else "80 mm")
    add_param("BaseThickness", f"{base_t:g} mm" if base_t else "8 mm")
    support_w = requirements.get("supportWidth_mm", 80)
    support_h = requirements.get("supportHeight_mm", 60)
    support_t = requirements.get("supportThickness_mm", 8)
    add_param("SupportWidth", f"{support_w:g} mm",
              "Support width not stated — proposed 80 mm (editable).")
    add_param("SupportHeight", f"{support_h:g} mm",
              "Support height not stated — proposed 60 mm above the base (editable).")
    add_param("SupportThickness", f"{support_t:g} mm",
              "Support thickness not stated — proposed 8 mm (editable).")
    gusset_t = requirements.get("gussetThickness_mm", 6)
    add_param("GussetThickness", f"{gusset_t:g} mm",
              "Gusset thickness not stated — proposed 6 mm (editable).")
    add_param("SupportStartX", "(BaseLength - SupportWidth) / 2")

    # Base plate on XY
    operations.append({"id": "sketch_Base", "type": "CREATE_SKETCH",
                       "args": {"plane": "XY", "name": "BaseProfile"}})
    operations.append({"id": "rect_Base", "type": "SKETCH_RECTANGLE",
                       "dependsOn": ["sketch_Base"],
                       "args": {"sketchRef": "sketch_Base", "plane": "XY",
                                "widthExpression": "BaseLength",
                                "heightExpression": "BaseWidth", "anchor": "ORIGIN"}})
    operations.append({"id": "extrude_Base", "type": "EXTRUDE",
                       "dependsOn": ["rect_Base"],
                       "args": {"sketchRef": "rect_Base",
                                "distanceExpression": "BaseThickness",
                                "operation": "NEW_BODY"}})
    # Vertical support: construction plane offset from XZ at the back edge, then join.
    operations.append({"id": "plane_Support", "type": "CREATE_OFFSET_PLANE",
                       "dependsOn": ["extrude_Base"],
                       "args": {"plane": "XZ",
                                "offsetExpression": "BaseWidth - SupportThickness",
                                "name": "SupportPlane"}})
    operations.append({"id": "sketch_Support", "type": "CREATE_SKETCH",
                       "dependsOn": ["plane_Support"],
                       "args": {"plane": "SupportPlane", "name": "SupportProfile"}})
    operations.append({"id": "rect_Support", "type": "SKETCH_RECTANGLE",
                       "dependsOn": ["sketch_Support"],
                       "args": {"sketchRef": "sketch_Support", "plane": "SupportPlane",
                                "widthExpression": "SupportWidth",
                                "heightExpression": "SupportHeight",
                                "startXExpression": "SupportStartX",
                                "startYExpression": "BaseThickness", "anchor": "ORIGIN"}})
    operations.append({"id": "extrude_Support", "type": "EXTRUDE",
                       "dependsOn": ["rect_Support"],
                       "args": {"sketchRef": "rect_Support",
                                "distanceExpression": "SupportThickness",
                                "operation": "JOIN"}})
    # Two triangular gussets flanking the support (AI_PROPOSED geometry).
    gusset_points = [
        ["BaseWidth - SupportThickness", "BaseThickness"],
        ["BaseWidth - SupportThickness", "BaseThickness + SupportHeight / 2"],
        ["BaseWidth - GussetThickness", "BaseThickness"],
    ]
    for index, offset in enumerate(("SupportStartX - GussetThickness",
                                    "SupportStartX + SupportWidth")):
        operations.append({"id": f"plane_Gusset{index + 1}", "type": "CREATE_OFFSET_PLANE",
                           "dependsOn": ["extrude_Support"],
                           "args": {"plane": "YZ", "offsetExpression": offset,
                                    "name": f"GussetPlane{index + 1}"}})
        operations.append({"id": f"sketch_Gusset{index + 1}", "type": "CREATE_SKETCH",
                           "dependsOn": [f"plane_Gusset{index + 1}"],
                           "args": {"plane": f"GussetPlane{index + 1}",
                                    "name": f"GussetProfile{index + 1}"}})
        operations.append({"id": f"polygon_Gusset{index + 1}", "type": "SKETCH_POLYGON",
                           "dependsOn": [f"sketch_Gusset{index + 1}"],
                           "args": {"sketchRef": f"sketch_Gusset{index + 1}",
                                    "plane": f"GussetPlane{index + 1}",
                                    "points": gusset_points}})
        operations.append({"id": f"extrude_Gusset{index + 1}", "type": "EXTRUDE",
                           "dependsOn": [f"polygon_Gusset{index + 1}"],
                           "args": {"sketchRef": f"polygon_Gusset{index + 1}",
                                    "distanceExpression": "GussetThickness",
                                    "operation": "JOIN"}})
    assumptions.append(
        "Gusset profile proposed: right triangles from the base top to half the support "
        "height, flanking the support on both sides (AI_PROPOSED, editable).")
    assumptions.append(
        "Support positioned at the back edge of the base, centred along its length "
        "(AI_PROPOSED).")
    gusset_area = 0.5 * support_h / 2.0 * support_w  # right triangle legs (AI_PROPOSED)
    expected_volume = (base_l * base_w * base_t
                       + support_w * support_h * support_t
                       + 2 * gusset_area * gusset_t)
    return {
        "schemaVersion": "1.0", "planId": "plan_npcge_bracket", "units": "mm",
        "assumptions": assumptions,
        "expectedVolume_mm3": round(expected_volume, 3),
        "unresolvedRequirements": intent.get("unresolvedRequirements") or [],
        "operations": operations,
    }


def compose_circular_flange(intent: dict[str, Any]) -> dict[str, Any]:
    """CIRCULAR_FLANGE pattern: outer circle + bore cut + ONE parametric bolt-hole
    cut on the pitch circle, replicated by a native feature-level circular
    pattern (V2.1 §12: pattern instances stay associative to the parent feature,
    so mutating PitchCircleDiameter moves every hole centre)."""
    import math
    requirements = intent.get("requirements") or {}
    operations: list[dict[str, Any]] = []
    assumptions: list[str] = []
    outer = requirements.get("outerDiameter_mm", 120)
    bore = requirements.get("boreDiameter_mm", 40)
    thick = requirements.get("thickness_mm", 12)
    hole_d = requirements.get("holeDiameter_mm", 9)
    pcd = requirements.get("pitchCircleDiameter_mm", 90)
    count = int(requirements.get("holeCount", 6))

    def add_param(name: str, expression: str, note: str | None = None) -> None:
        _param(operations, name, expression, assumptions, note)

    add_param("OuterDiameter", f"{outer:g} mm")
    add_param("BoreDiameter", f"{bore:g} mm")
    add_param("FlangeThickness", f"{thick:g} mm")
    add_param("BoltHoleDiameter", f"{hole_d:g} mm")
    add_param("PitchCircleDiameter", f"{pcd:g} mm")
    operations.append({"id": "sketch_Flange", "type": "CREATE_SKETCH",
                       "args": {"plane": "XY", "name": "FlangeProfile"}})
    operations.append({"id": "circle_Outer", "type": "SKETCH_CIRCLE",
                       "dependsOn": ["sketch_Flange"],
                       "args": {"sketchRef": "sketch_Flange", "plane": "XY",
                                "centerXExpression": "0 mm", "centerYExpression": "0 mm",
                                "diameterExpression": "OuterDiameter",
                                "parameterName": "OuterDiameter"}})
    operations.append({"id": "extrude_Flange", "type": "EXTRUDE",
                       "dependsOn": ["circle_Outer"],
                       "args": {"sketchRef": "circle_Outer",
                                "distanceExpression": "FlangeThickness",
                                "operation": "NEW_BODY"}})
    operations.append({"id": "sketch_Bore", "type": "CREATE_SKETCH",
                       "dependsOn": ["extrude_Flange"],
                       "args": {"plane": "XY", "name": "BoreProfile"}})
    operations.append({"id": "circle_Bore", "type": "SKETCH_CIRCLE",
                       "dependsOn": ["sketch_Bore"],
                       "args": {"sketchRef": "sketch_Bore", "plane": "XY",
                                "centerXExpression": "0 mm", "centerYExpression": "0 mm",
                                "diameterExpression": "BoreDiameter",
                                "parameterName": "BoreDiameter"}})
    operations.append({"id": "extrude_Bore", "type": "EXTRUDE",
                       "dependsOn": ["circle_Bore"],
                       "args": {"sketchRef": "circle_Bore",
                                "distanceExpression": "FlangeThickness",
                                "operation": "CUT"}})
    operations.append({"id": "sketch_BoltHoles", "type": "CREATE_SKETCH",
                       "dependsOn": ["extrude_Bore"],
                       "args": {"plane": "XY", "name": "BoltHoleProfile"}})
    # parent hole at 0 deg on the pitch circle — the pattern replicates it
    operations.append({"id": "circle_BoltHole1", "type": "SKETCH_CIRCLE",
                       "dependsOn": ["sketch_BoltHoles", "param_PitchCircleDiameter"],
                       "args": {"sketchRef": "sketch_BoltHoles", "plane": "XY",
                                "centerXExpression": "PitchCircleDiameter / 2",
                                "centerYExpression": "0 mm",
                                "diameterExpression": "BoltHoleDiameter",
                                "parameterName": "BoltHoleDiameter"}})
    operations.append({"id": "extrude_BoltHole1", "type": "EXTRUDE",
                       "dependsOn": ["circle_BoltHole1"],
                       "args": {"sketchRef": "circle_BoltHole1",
                                "distanceExpression": "FlangeThickness",
                                "operation": "CUT"}})
    operations.append({"id": "pattern_BoltHoles", "type": "CREATE_CIRCULAR_PATTERN",
                       "dependsOn": ["extrude_BoltHole1"],
                       "args": {"featureRef": "extrude_BoltHole1", "axis": "Z",
                                "countExpression": str(count),
                                "angleExpression": "360 deg"}})
    assumptions.append(
        "Bolt holes are a native associative circular pattern of one parametric "
        "parent hole: changing PitchCircleDiameter moves every hole centre "
        f"({count} occurrences over 360 deg).")
    expected_volume = (math.pi / 4.0
                       * (outer ** 2 - bore ** 2 - count * hole_d ** 2) * thick)
    return {
        "schemaVersion": "1.0", "planId": "plan_npcge_flange", "units": "mm",
        "assumptions": assumptions,
        "expectedVolume_mm3": round(expected_volume, 3),
        "unresolvedRequirements": intent.get("unresolvedRequirements") or [],
        "operations": operations,
    }
