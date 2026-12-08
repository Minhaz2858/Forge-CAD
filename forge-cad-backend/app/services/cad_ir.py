"""NPCGE — CAD Intermediate Representation (CAD-IR) v1.0: schema + validator.

Deterministic validation of LLM/planner-generated plans before any execution
(spec §9). Unsupported operations are explicitly diagnosed, never skipped.
Pure Python — no Fusion imports.
"""

from __future__ import annotations

import re
from typing import Any

CAD_IR_VERSION = "1.0"

SUPPORTED_OPERATIONS = {
    "CREATE_PARAMETER": {"required": ["name", "expression"]},
    "CREATE_SKETCH": {"required": ["plane"]},
    "SKETCH_RECTANGLE": {"required": ["widthExpression", "heightExpression"]},
    "SKETCH_CIRCLE": {"required": ["centerXExpression", "centerYExpression", "diameterExpression"]},
    "SKETCH_POLYGON": {"required": ["points"]},
    "CREATE_OFFSET_PLANE": {"required": ["plane", "offsetExpression"]},
    "CREATE_REVOLVE": {"required": ["sketchRef", "axisPointA", "axisPointB", "angleExpression"]},
    "EXTRUDE": {"required": ["sketchRef", "distanceExpression", "operation"]},
    "CREATE_CIRCULAR_PATTERN": {"required": ["featureRef", "axis", "countExpression",
                                             "angleExpression"]},
    "CREATE_FILLET": {"required": ["bodyName", "radiusExpression"]},
}

_OPERATION_OUTPUT = {
    "CREATE_PARAMETER": "parameter",
    "CREATE_SKETCH": "sketch",
    "SKETCH_RECTANGLE": "sketch",
    "SKETCH_CIRCLE": "sketch",
    "SKETCH_POLYGON": "sketch",
    "CREATE_OFFSET_PLANE": "construction_plane",
    "CREATE_REVOLVE": "feature",
    "EXTRUDE": "feature",
    "CREATE_CIRCULAR_PATTERN": "feature",
    "CREATE_FILLET": "feature",
}

EDGE_SELECTOR_KINDS = ("INDEX", "LENGTH_RANGE", "ALL")

_PARAM_NAME_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)\b")
_MM_NUMBER_RE = re.compile(r"^\s*-?\d+(\.\d+)?\s*(mm|cm|m|deg)?\s*$")

SELECTOR_KINDS = ("INDEX", "MAIN_PROFILE", "AREA_RANGE", "CENTROID_IN", "LOOP_COUNT")
_SELECTOR_NUMERIC_PARAMS = {
    "AREA_RANGE": ("areaMinMm2", "areaMaxMm2"),
    "CENTROID_IN": ("centroidXMm", "centroidYMm", "toleranceMm"),
    "INDEX": ("index",),
    "LOOP_COUNT": ("loops",),
}


def _validate_profile_selector(selector: Any, op_id: str,
                              diagnostics: list[dict[str, Any]]) -> None:
    """§8: deterministic selector schema — unknown kinds or missing numeric
    parameters are diagnosed, never guessed."""
    if selector is None or isinstance(selector, str):
        return
    if not isinstance(selector, dict):
        diagnostics.append({"code": "INVALID_SELECTOR",
                            "message": f"profileSelector must be a kind string or object",
                            "operationId": op_id})
        return
    kind = selector.get("kind")
    if kind not in SELECTOR_KINDS:
        diagnostics.append({"code": "INVALID_SELECTOR",
                            "message": f"selector kind {kind!r} not in {SELECTOR_KINDS}",
                            "operationId": op_id})
        return
    for param in _SELECTOR_NUMERIC_PARAMS.get(kind, ()):
        if param not in selector:
            diagnostics.append({"code": "INVALID_SELECTOR",
                                "message": f"{kind} selector missing numeric parameter {param!r}",
                                "operationId": op_id})


def _defined_parameter_names(plan: dict[str, Any]) -> set[str]:
    defined = {op["args"]["name"] for op in plan.get("operations", [])
               if op.get("type") == "CREATE_PARAMETER" and op.get("args", {}).get("name")}
    # incremental plans execute against an existing workspace whose parameters
    # were defined by earlier plan revisions (V2.1 §17.1)
    defined |= set(plan.get("predefinedParameters") or [])
    return defined


def _expression_param_refs(expression: str, defined: set[str],
                           sketch_param_names: set[str]) -> set[str]:
    """Identifiers in an expression that look like parameters (not units/numbers)."""
    if _MM_NUMBER_RE.match(expression or ""):
        return set()
    refs = set()
    for match in _PARAM_NAME_RE.finditer(expression or ""):
        name = match.group(1)
        if name in {"mm", "cm", "m", "deg"}:
            continue
        if name not in defined and name not in sketch_param_names:
            refs.add(name)
    return refs


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    diagnostics: list[dict[str, Any]] = []
    if plan.get("schemaVersion") != CAD_IR_VERSION:
        diagnostics.append({"code": "SCHEMA_VERSION",
                            "message": f"Expected CAD-IR schemaVersion {CAD_IR_VERSION}, "
                                       f"got {plan.get('schemaVersion')!r}"})
    ops = plan.get("operations") or []
    by_id: dict[str, dict[str, Any]] = {}
    for op in ops:
        op_id = op.get("id")
        if not op_id:
            diagnostics.append({"code": "MISSING_OPERATION_ID", "message": "every operation needs an id"})
            continue
        if op_id in by_id:
            diagnostics.append({"code": "DUPLICATE_OPERATION_ID", "message": f"duplicate id {op_id}"})
        by_id[op_id] = op
        op_type = op.get("type")
        if op_type not in SUPPORTED_OPERATIONS:
            diagnostics.append({"code": "UNSUPPORTED_OPERATION",
                                "message": f"operation type {op_type!r} is not in the CAD-IR v1.0 registry",
                                "operationId": op_id})
    # references + dependency graph (only over supported ops)
    defined_params = _defined_parameter_names(plan)
    sketch_param_names = set(defined_params)
    deps: dict[str, set[str]] = {}
    for op in ops:
        op_id = op.get("id")
        op_type = op.get("type")
        if op_type not in SUPPORTED_OPERATIONS or op_id not in by_id:
            continue
        args = op.get("args") or {}
        op_deps = list(op.get("dependsOn") or [])
        # argument schema
        for req in SUPPORTED_OPERATIONS[op_type]["required"]:
            if req not in args:
                diagnostics.append({"code": "MISSING_ARGUMENT",
                                    "message": f"{op_type} {op_id} missing argument {req!r}",
                                    "operationId": op_id})
        # reference semantics
        _validate_profile_selector(args.get("profileSelector"), op_id, diagnostics)
        if op_type == "CREATE_FILLET":
            selector = args.get("edgeSelector")
            if selector is not None:
                if isinstance(selector, dict):
                    if selector.get("kind") not in EDGE_SELECTOR_KINDS:
                        diagnostics.append({"code": "INVALID_SELECTOR",
                                            "message": f"edge selector kind {selector.get('kind')!r} "
                                                       f"not in {EDGE_SELECTOR_KINDS}",
                                            "operationId": op_id})
                    elif selector.get("kind") == "INDEX" and "index" not in selector:
                        diagnostics.append({"code": "INVALID_SELECTOR",
                                            "message": "INDEX edge selector missing 'index'",
                                            "operationId": op_id})
                    elif selector.get("kind") == "LENGTH_RANGE" and "minLengthMm" not in selector:
                        diagnostics.append({"code": "INVALID_SELECTOR",
                                            "message": "LENGTH_RANGE edge selector missing 'minLengthMm'",
                                            "operationId": op_id})
                else:
                    diagnostics.append({"code": "INVALID_SELECTOR",
                                        "message": "edgeSelector must be an object",
                                        "operationId": op_id})
        if op_type == "CREATE_CIRCULAR_PATTERN" and args.get("featureRef"):
            ref = args["featureRef"]
            target = by_id.get(ref)
            if target is None:
                diagnostics.append({"code": "MISSING_REFERENCE",
                                    "message": f"CREATE_CIRCULAR_PATTERN {op_id} references unknown feature {ref!r}",
                                    "operationId": op_id})
            elif target.get("type") not in ("EXTRUDE", "CREATE_REVOLVE", "CREATE_FILLET"):
                diagnostics.append({"code": "MISSING_REFERENCE",
                                    "message": f"CREATE_CIRCULAR_PATTERN {op_id} reference {ref!r} is not a feature producer",
                                    "operationId": op_id})
            else:
                op_deps.append(ref)
        if op_type in ("SKETCH_RECTANGLE", "SKETCH_CIRCLE") and args.get("sketchRef"):
            op_deps.append(args["sketchRef"])
        if op_type == "EXTRUDE":
            ref = args.get("sketchRef") or args.get("profileRef")
            if ref:
                target = by_id.get(ref)
                if target is None:
                    diagnostics.append({"code": "MISSING_REFERENCE",
                                        "message": f"EXTRUDE {op_id} references unknown sketch/profile {ref!r}",
                                        "operationId": op_id})
                elif target.get("type") not in ("CREATE_SKETCH", "SKETCH_RECTANGLE", "SKETCH_CIRCLE", "SKETCH_POLYGON"):
                    diagnostics.append({"code": "MISSING_REFERENCE",
                                        "message": f"EXTRUDE {op_id} reference {ref!r} is not a sketch/profile producer",
                                        "operationId": op_id})
                else:
                    op_deps.append(ref)
        # parameter expressions
        sketch_param_names.add(op_id)  # ops produce named outputs usable as refs
        for key, value in args.items():
            if isinstance(value, str) and ("Expression" in key or key in ("name", "expression")):
                pass  # CREATE_PARAMETER expressions define params; others reference
        for key in ("widthExpression", "heightExpression", "distanceExpression",
                    "diameterExpression", "centerXExpression", "centerYExpression"):
            value = args.get(key)
            if isinstance(value, str):
                for missing in _expression_param_refs(value, defined_params, sketch_param_names):
                    diagnostics.append({"code": "UNDEFINED_PARAMETER",
                                        "message": f"{op_type} {op_id} expression {key}={value!r} "
                                                   f"references undefined parameter {missing!r}",
                                        "operationId": op_id})
        deps[op_id] = {d for d in op_deps if d in by_id}

    # circular dependency detection (DFS)
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {op_id: WHITE for op_id in deps}

    def _visit(node: str, stack: list[str]) -> None:
        color[node] = GRAY
        for dep in deps.get(node, ()):
            if color.get(dep) == GRAY:
                diagnostics.append({"code": "CIRCULAR_DEPENDENCY",
                                    "message": f"circular dependency via {dep} -> {node}"})
            elif color.get(dep) == WHITE:
                _visit(dep, stack + [node])
        color[node] = BLACK

    for op_id in deps:
        if color[op_id] == WHITE:
            _visit(op_id, [])

    # topological order (deterministic; stable by original position)
    ordered: list[dict[str, Any]] = []
    placed: set[str] = set()
    remaining = [op for op in ops if op.get("id") in deps]
    while remaining:
        progressed = False
        for op in list(remaining):
            if deps.get(op["id"], set()) <= placed:
                ordered.append(op)
                placed.add(op["id"])
                remaining.remove(op)
                progressed = True
        if not progressed:  # only cycles remain; already diagnosed
            break
    return {"valid": not diagnostics, "diagnostics": diagnostics, "orderedOps": ordered}
