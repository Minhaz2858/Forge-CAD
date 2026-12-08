from __future__ import annotations

from typing import Any

ALLOWED_UNITS: dict[str, set[str]] = {
    "length": {"mm", "cm", "m", "in"},
    "angle": {"deg", "rad"},
    "mass": {"kg", "g", "lb"},
    "area": {"mm2", "cm2", "m2"},
    "volume": {"mm3", "cm3", "m3"},
    "force": {"N", "kN", "lbf"},
    "pressure": {"Pa", "kPa", "MPa", "psi"},
    "temperature": {"C", "F", "K"},
    "time": {"s", "min", "h"},
    "count": {"count"},
    "dimensionless": {"ratio", "percent", "none"},
}

REGISTRY_VERSION = "1.3"

# AUTO_ALLOWLISTED autonomy (PRD 01 §7): operations a plan may contain for it
# to execute without manual approval. Deliberately explicit — a future
# destructive operation is NOT auto-approved until it is added here on purpose.
AUTO_ALLOWLIST: frozenset[str] = frozenset({
    "inspect_geometry", "mass_properties", "measure_geometry",
    "create_sketch", "create_extrusion", "create_hole_pattern",
    "create_fillet", "update_parameter", "fusion_api_probe",
    "inspect_parameters", "update_parameters_batch",
})


def plan_is_auto_allowlisted(plan: dict[str, Any]) -> bool:
    operations = plan.get("commands", [])
    return bool(operations) and all(
        cmd.get("operation", {}).get("operation") in AUTO_ALLOWLIST for cmd in operations
    )

OPERATIONS: dict[str, dict[str, Any]] = {
    "inspect_geometry": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "CAD read",
        "required": [], "description": "Read bounded geometry metadata without changing the document.",
    },
    "mass_properties": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "CAD analysis",
        "required": ["body"],
        "description": "Read mass properties of a resolved body through the connected adapter.",
    },
    "mass_properties_scoped": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "CAD analysis",
        "required": [],
        "description": "Read per-body, per-occurrence and component-definition mass properties across the assembly.",
    },
    "measure_geometry": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "CAD analysis",
        "required": ["subject", "metric"],
        "description": "Measure a typed metric (distance, angle, bounding box) on resolved entities.",
    },
    "create_sketch": {
        "version": "1.0", "risk_tier": 1, "scope": "WRITE", "group": "CAD write",
        "required": ["width", "height", "plane"],
        "description": "Create a constrained rectangular sketch on a resolved plane.",
    },
    "create_extrusion": {
        "version": "1.0", "risk_tier": 2, "scope": "WRITE", "group": "CAD write",
        "required": ["distance", "operation_type"],
        "description": "Extrude a resolved profile with a typed distance and join mode.",
    },
    "create_hole_pattern": {
        "version": "1.0", "risk_tier": 2, "scope": "WRITE", "group": "CAD write",
        "required": ["hole_count", "hole_diameter", "edge_offset"],
        "description": "Create a bounded circular hole pattern on a resolved body.",
    },
    "create_fillet": {
        "version": "1.0", "risk_tier": 1, "scope": "WRITE", "group": "CAD write",
        "required": ["radius"],
        "description": "Apply a fillet with a typed radius to resolved edges.",
    },
    "update_parameter": {
        "version": "1.0", "risk_tier": 1, "scope": "WRITE", "group": "CAD write",
        "required": ["name", "value", "unit", "dimension"],
        "description": "Update a named user parameter with an explicit unit.",
    },
    "fusion_api_probe": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "API discovery",
        "required": ["target"],
        "description": "Introspect a live Fusion API object (app/design/root/body/sketch) to discover exact member names.",
    },
    "inspect_parameters": {
        "version": "1.0", "risk_tier": 0, "scope": "READ", "group": "Parameter sync",
        "required": [],
        "description": "Extract all user/model/sketch/feature parameters with ownership and dependencies from the live design.",
    },
    "update_parameters_batch": {
        "version": "1.0", "risk_tier": 2, "scope": "WRITE", "group": "Parameter write",
        "required": ["changes"],
        "description": "Atomically update multiple named user parameters (all-or-none), preserving unit and expression semantics.",
    },
    "fusion_script": {
        "version": "1.0", "risk_tier": 3, "scope": "WRITE", "group": "API script",
        "required": ["code", "purpose"],
        "description": "Execute reviewed Python against the full documented Fusion API on Fusion's main thread. Requires manual approval.",
    },
}


def validate_operation(name: str, version: str, parameters: dict[str, Any], targets: list[dict[str, Any]]) -> None:
    operation = OPERATIONS.get(name)
    if operation is None:
        raise ValueError(f"Unknown operation: {name}")
    if version != operation["version"]:
        raise ValueError(f"Unsupported operation version {version} for {name}")

    for key in operation["required"]:
        if key not in parameters:
            raise ValueError(f"Missing required parameter: {key}")

    for key, value in parameters.items():
        if isinstance(value, dict) and {"value", "unit", "dimension"} <= value.keys():
            dimension = value["dimension"]
            if dimension not in ALLOWED_UNITS:
                raise ValueError(f"Unsupported dimension: {dimension}")
            if value["unit"] not in ALLOWED_UNITS[dimension]:
                raise ValueError(f"Unit {value['unit']} is not valid for {dimension}")
            if not isinstance(value["value"], (int, float)):
                raise ValueError(f"Quantity {key} must be numeric")

    if not isinstance(targets, list):
        raise ValueError("Targets must be a list")


def tool_inventory() -> list[dict[str, Any]]:
    inventory = [
        {"id": "t1", "name": "get_active_document", "group": "CAD read", "version": "1.0", "riskTier": 0, "scope": "READ", "status": "REGISTERED", "owner": "Fusion connector"},
        {"id": "t2", "name": "get_assembly_tree", "group": "CAD read", "version": "1.0", "riskTier": 0, "scope": "READ", "status": "REGISTERED", "owner": "Fusion connector"},
        {"id": "t3", "name": "get_selected_entities", "group": "CAD read", "version": "1.0", "riskTier": 0, "scope": "READ", "status": "REGISTERED", "owner": "Fusion connector"},
        {"id": "t4", "name": "search_project_resources", "group": "Knowledge", "version": "1.1", "riskTier": 0, "scope": "READ", "status": "REGISTERED", "owner": "Knowledge service"},
        {"id": "t5", "name": "restore_revision", "group": "Revision", "version": "1.0", "riskTier": 3, "scope": "WRITE", "status": "DISABLED", "owner": "Revision service"},
    ]
    for index, (name, metadata) in enumerate(OPERATIONS.items(), start=6):
        inventory.append({
            "id": f"t{index}", "name": name, "group": metadata["group"], "version": metadata["version"],
            "riskTier": metadata["risk_tier"], "scope": metadata["scope"], "status": "REGISTERED",
            "owner": "Execution engine" if metadata["scope"] == "WRITE" else "Fusion connector",
        })
    return inventory
