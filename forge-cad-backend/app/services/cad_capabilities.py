"""NPCGE V2.1 — Operation Capability Manifest (spec §5.2).

The generalized planner plans ONLY from this manifest. It is the single source
of truth for what the modeling vocabulary can express, kept bidirectionally
consistent with cad_ir.SUPPORTED_OPERATIONS by test.
"""

from __future__ import annotations

import json
from typing import Any

OpCapability = dict[str, Any]

CAPABILITY_MANIFEST: dict[str, OpCapability] = {
    "CREATE_PARAMETER": {
        "name": "CREATE_PARAMETER",
        "description": ("Create a named user parameter (design variable). Expressions "
                        "may reference previously created parameters, e.g. "
                        "'(PlateLength - HolePitchX) / 2'."),
        "arguments": {"name": "string", "expression": "expression-string"},
        "requiredArgs": ["name", "expression"],
        "outputs": ["parameter"],
        "preconditions": ["name is unique in the workspace",
                          "referenced parameters already defined"],
        "verificationMethods": ["document_list_parameters re-read (expression + value)"],
        "failureModes": ["duplicate name", "undefined parameter reference",
                         "invalid expression syntax"],
        "recovery": ["rename parameter", "define referenced parameter first",
                     "simplify expression"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "CREATE_SKETCH": {
        "name": "CREATE_SKETCH",
        "description": ("Open a sketch container on a named plane ('XY', 'XZ', 'YZ') or "
                        "a registered construction-plane reference."),
        "arguments": {"plane": "plane-name", "name": "string"},
        "requiredArgs": ["plane"],
        "outputs": ["sketch"],
        "preconditions": ["plane exists or construction plane registered"],
        "verificationMethods": ["document_inspect_sketch"],
        "failureModes": ["unknown plane", "construction plane not yet created"],
        "recovery": ["create construction plane first", "use a base plane"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "SKETCH_RECTANGLE": {
        "name": "SKETCH_RECTANGLE",
        "description": ("Draw a closed two-point rectangle anchored at ORIGIN (or an "
                        "explicit corner expression pair) with parametric width/height "
                        "dimensions bound to named parameters."),
        "arguments": {"sketchRef": "op-id", "plane": "plane-name",
                      "widthExpression": "expression-string",
                      "heightExpression": "expression-string",
                      "anchor": "ORIGIN|corner", "parameterNames": "string-list"},
        "requiredArgs": ["widthExpression", "heightExpression"],
        "outputs": ["sketch", "profile"],
        "preconditions": ["sketch exists", "expressions resolve to positive lengths"],
        "verificationMethods": ["document_inspect_sketch (line endpoints)",
                                "bbox via document_inspect_bodies"],
        "failureModes": ["sketch not found", "zero/negative extent",
                         "dimension does not drive geometry (live build defect — "
                         "plan-revision rebuild is the supported edit path)"],
        "recovery": ["recreate sketch with corrected expressions",
                     "plan-revision rebuild"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "SKETCH_CIRCLE": {
        "name": "SKETCH_CIRCLE",
        "description": ("Draw a circle with parametric centre and diameter expressions; "
                        "position dimensions bind the centre to parameters."),
        "arguments": {"sketchRef": "op-id", "plane": "plane-name",
                      "centerXExpression": "expression-string",
                      "centerYExpression": "expression-string",
                      "diameterExpression": "expression-string",
                      "parameterName": "string", "positionXExpression": "expression-string",
                      "positionYExpression": "expression-string"},
        "requiredArgs": ["centerXExpression", "centerYExpression", "diameterExpression"],
        "outputs": ["sketch", "profile"],
        "preconditions": ["sketch exists", "centre lies on the sketch plane"],
        "verificationMethods": ["document_inspect_sketch measured centres/diameters"],
        "failureModes": ["sketch not found", "position dimensions bind but do not "
                         "drive (live defect)", "overlapping profiles"],
        "recovery": ["recreate with corrected centre expressions", "plan-revision rebuild"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "SKETCH_POLYGON": {
        "name": "SKETCH_POLYGON",
        "description": ("Draw a closed polygon from explicit point pairs (mm, sketch "
                        "coordinates). Used for revolved profiles, gussets and any "
                        "custom closed profile."),
        "arguments": {"sketchRef": "op-id", "plane": "plane-name", "points": "point-list"},
        "requiredArgs": ["points"],
        "outputs": ["sketch", "profile"],
        "preconditions": ["points form a closed non-self-intersecting loop"],
        "verificationMethods": ["document_inspect_sketch (profile areas)"],
        "failureModes": ["self-intersecting loop", "open loop", "collinear axis line "
                         "splits the profile (revolve)"],
        "recovery": ["correct point coordinates", "avoid axis-crossing geometry"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "CREATE_OFFSET_PLANE": {
        "name": "CREATE_OFFSET_PLANE",
        "description": ("Create a construction plane offset from a base plane by a "
                        "parametric expression."),
        "arguments": {"plane": "plane-name", "offsetExpression": "expression-string",
                      "name": "string"},
        "requiredArgs": ["plane", "offsetExpression"],
        "outputs": ["construction_plane"],
        "preconditions": ["base plane exists", "offset resolves to a length"],
        "verificationMethods": ["plane position via document_inspect (probe)"],
        "failureModes": ["unknown base plane", "invalid offset expression"],
        "recovery": ["correct base plane or offset"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "CREATE_REVOLVE": {
        "name": "CREATE_REVOLVE",
        "description": ("Revolve a closed profile around an axis defined by two points "
                        "in the sketch, by an angle expression (usually '360 deg'). The "
                        "axis line must be collinear with profile edges touching it."),
        "arguments": {"sketchRef": "op-id", "axisPointA": "point", "axisPointB": "point",
                      "angleExpression": "expression-string",
                      "profileSelector": "selector-object"},
        "requiredArgs": ["sketchRef", "axisPointA", "axisPointB", "angleExpression"],
        "outputs": ["feature", "body"],
        "preconditions": ["closed profile exists", "axis touches/crosses profile edge",
                          "profile does not cross the axis"],
        "verificationMethods": ["measured volume vs analytical model",
                                "document_inspect_features health"],
        "failureModes": ["invalid profile", "axis splits profile", "self-intersecting "
                         "revolution"],
        "recovery": ["fix profile geometry", "select different profile via selector"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "EXTRUDE": {
        "name": "EXTRUDE",
        "description": ("Extrude a sketch profile by a parametric distance. operation: "
                        "NEW_BODY (new solid), JOIN (fuse into existing body), CUT "
                        "(subtract through the extent)."),
        "arguments": {"sketchRef": "op-id", "distanceExpression": "expression-string",
                      "operation": "NEW_BODY|JOIN|CUT", "profileIndex": "integer"},
        "requiredArgs": ["sketchRef", "distanceExpression", "operation"],
        "outputs": ["feature", "body"],
        "preconditions": ["closed profile exists", "extent resolves positive",
                          "JOIN target body exists", "CUT intersects target solid"],
        "verificationMethods": ["document_inspect_bodies (volume/bbox/body count)",
                                "document_inspect_features health",
                                "JOIN: body count must not increase",
                                "CUT: volume must decrease"],
        "failureModes": ["profile not found (REFERENCE_NOT_FOUND)", "zero extent",
                         "CUT misses the target solid", "JOIN creates disconnected lumps"],
        "recovery": ["reselect profile via refined selector", "extend distance",
                     "plan-revision rebuild"],
        "runtimeStatus": "VERIFIED_LIVE",
    },
    "CREATE_CIRCULAR_PATTERN": {
        "name": "CREATE_CIRCULAR_PATTERN",
        "description": ("Feature-level circular pattern: replicate a previously created "
                        "feature (e.g. a bolt-hole CUT) N times around the Z axis over an "
                        "angle. Instances stay associative to the parent feature — "
                        "moving the parent moves every instance."),
        "arguments": {"featureRef": "op-id (feature producer)", "axis": "Z",
                      "countExpression": "expression-string (count)",
                      "angleExpression": "expression-string (total angle)"},
        "requiredArgs": ["featureRef", "axis", "countExpression", "angleExpression"],
        "outputs": ["feature"],
        "preconditions": ["parent feature exists and is healthy",
                          "count >= 2", "angle resolves to an angle"],
        "verificationMethods": ["document_inspect_features health",
                                "measured volume vs analytical model",
                                "hole-centre geometry re-measured after mutation"],
        "failureModes": ["parent feature not found", "invalid axis", "count < 2",
                         "instances overlap existing geometry"],
        "recovery": ["fix parent feature", "reduce count", "plan-revision rebuild"],
        "runtimeStatus": "PLANNED",
    },
    "CREATE_FILLET": {
        "name": "CREATE_FILLET",
        "description": ("Constant-radius fillet on selected edges of a body. Edge "
                        "selectors: INDEX (single edge), LENGTH_RANGE (all edges of at "
                        "least a length), ALL (every edge)."),
        "arguments": {"bodyName": "string", "edgeSelector": "selector-object",
                      "radiusExpression": "expression-string"},
        "requiredArgs": ["bodyName", "radiusExpression"],
        "outputs": ["feature"],
        "preconditions": ["body exists", "selected edges accept the radius",
                          "radius < local geometry allows"],
        "verificationMethods": ["document_inspect_features health",
                                "volume decrease check"],
        "failureModes": ["radius too large for geometry", "edge selection empty"],
        "recovery": ["reduce radius", "refine edge selector", "remove fillet op"],
        "runtimeStatus": "PLANNED",
    },
}


def manifest_for_planner() -> str:
    """Compact JSON rendering for the planning prompt (spec §5.2)."""
    return json.dumps(list(CAPABILITY_MANIFEST.values()), indent=1)
