from __future__ import annotations


from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from typing import Any

import httpx

from ..config import llm_config, utc_now
from ..db import fetch_all
from ..ids import new_id
from .registry import OPERATIONS, validate_operation, ALLOWED_UNITS
from . import llmsettings

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8}
_CRITICAL = ["length", "width", "thickness", "hole_count", "hole_diameter", "edge_offset"]
_MATERIAL_PATTERN = re.compile(
    r"\b(aluminum(?:\s+alloy)?|steel|stainless\s+steel|brass|titanium|abs|polycarbonate|nylon|delrin|pom)"
    r"(\s+(?:6061|7075|1018|304|316|a36))?",
)
PLANNER_VERSION = "2.0"


def _requirement(req_type: str, value: Any, unit: str | None, source: str = "user") -> dict[str, Any]:
    return {
        "id": f"REQ-{req_type}",
        "type": req_type,
        "value": value,
        "unit": unit,
        "source": source,
        "status": "ACCEPTED",
        "mandatory": True,
        "confirmation": "USER_MESSAGE" if source == "user" else "REQUIRES_CONFIRMATION",
    }


def extract_requirements(message: str) -> list[dict[str, Any]]:
    text = message.lower()
    requirements: list[dict[str, Any]] = []

    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:mm|millimet(?:er|re)s?)", text):
        value = float(match.group(1))
        value = int(value) if value.is_integer() else value
        prefix = text[max(0, match.start() - 24): match.start()]
        suffix = text[match.end(): match.end() + 20]
        near_before = prefix[-14:]
        near_after = suffix[:14]
        if "thick" in near_after or "thick" in near_before:
            req_type = "thickness"
        elif "offset" in near_after or "edge" in near_after or "offset" in near_before:
            req_type = "edge_offset"
        elif "hole" in near_after or "diameter" in near_after or "hole" in near_before:
            req_type = "hole_diameter"
        elif "length" in near_before or "long" in near_before:
            req_type = "length"
        elif "width" in near_before or "wide" in near_before:
            req_type = "width"
        else:
            req_type = "dimension"
        if req_type == "dimension" or not any(item["type"] == req_type for item in requirements):
            requirements.append(_requirement(req_type, value, "mm"))

    generic = [item for item in requirements if item["type"] == "dimension"]
    for item, inferred in zip(generic, ["length", "width"]):
        item["type"] = inferred
        item["id"] = f"REQ-{inferred}"

    hole_match = re.search(r"(\d+|one|two|three|four|five|six|eight)\s+(?:\d+(?:\.\d+)?\s*mm\s+)?(?:through\s+)?holes?", text)
    if hole_match:
        token = hole_match.group(1)
        count = _NUMBER_WORDS.get(token, int(token) if token.isdigit() else None)
        if count is not None:
            requirements.append(_requirement("hole_count", count, "count"))

    explicit_material = re.search(r"material[:\s]+([a-z0-9 \-]{2,30}?)(?=[,.;]|$|\s+with\s+|\s+plate|\s+bracket)", text)
    if explicit_material:
        requirements.append(_requirement("material", explicit_material.group(1).strip().title(), None))
    else:
        material_match = _MATERIAL_PATTERN.search(text)
        if material_match:
            requirements.append(_requirement("material", " ".join(part for part in material_match.groups() if part).title(), None))

    return requirements


_LLM_TYPES: dict[str, str] = {
    "length": "length", "width": "length", "thickness": "length",
    "hole_diameter": "length", "edge_offset": "length",
    "hole_count": "count", "material": "dimensionless",
}


def _llm_configured() -> dict[str, str] | None:
    # Settings table first (governance UI), environment variables as fallback.
    return llmsettings.effective_config() or llm_config()


def recent_conversation(project_id: str, limit: int = 12) -> list[dict[str, str]]:
    """Last messages across ALL runs of the project, oldest first — the
    agent's short-term memory (ChatGPT-style continuous thread)."""
    rows = fetch_all(
        "SELECT role, text, at FROM messages WHERE project_id = ? ORDER BY at DESC, rowid DESC LIMIT ?",
        (project_id, limit),
    )
    return [{"role": r["role"], "text": r["text"], "at": r["at"]} for r in reversed(rows)]


def natural_clarification(
    message: str, missing: list[str], model_context: dict[str, Any] | None,
    conversation: list[dict[str, str]] | None = None,
) -> str | None:
    """Ask the LLM for one concise, human question about only what is truly
    missing — instead of naming registry fields. Returns None without an LLM."""
    config = _llm_configured()
    if config is None:
        return None
    human_names = {
        "length": "the overall length", "width": "the overall width",
        "thickness": "the thickness", "hole_count": "how many holes",
        "hole_diameter": "the hole diameter", "edge_offset": "the hole spacing from the edge",
    }
    model_block = json.dumps(model_context, ensure_ascii=False) if model_context else "no live model yet"
    convo = "\n".join(f"{m['role']}: {m['text'][:160]}" for m in (conversation or [])[-8:])
    prompt = (
        "You are Forge, a CAD engineering assistant. The user's request cannot be planned yet because "
        "these specifics are missing: "
        + ", ".join(human_names.get(m, m) for m in missing)
        + ". Using the conversation and the current model state, ask ONE short, natural, friendly question "
          "that would let you proceed — reference what already exists instead of naming registry fields. "
          "Do not ask about anything already known. Reply with the question only, no preamble."
        + "\nCurrent model state: " + model_block
        + ("\nRecent conversation:\n" + convo if convo else "")
        + "\nUser request: " + message
    )
    try:
        with httpx.Client(timeout=20) as client:
            response = client.post(
                f"{config['base_url']}/chat/completions",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={"model": config["model"], "messages": [{"role": "user", "content": prompt}], "temperature": 0.2},
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"].strip()
        return content[:500] or None
    except Exception:  # noqa: BLE001 - template fallback below
        return None


def extract_intent(message: str, model_context: dict[str, Any] | None = None, conversation: list[dict[str, str]] | None = None, engineering_context: dict[str, Any] | None = None, known_parameters: list[str] | None = None) -> dict[str, Any]:
    """One LLM call deciding between a typed plan and a full-API script.

    Returns {'requirements': [...]|None, 'script': {'purpose','code'}|None,
    'parameterChange': {...}|None}.
    When the request cannot be FAITHFULLY built from the typed operation set
    (rectangles, extrudes, circular hole patterns, fillets, parameters — e.g.
    polygons, revolves, sweeps, slots, text), the model proposes a script
    instead of letting typed ops approximate the geometry badly.
    """
    config = _llm_configured()
    if config is None:
        return {"requirements": None, "script": None, "clarify": None}
    context_block = ""
    if model_context and (model_context.get("bodies") or 0) >= 1:
        context_block = (
            "Existing model state (what we already have in the live Fusion session): "
            + json.dumps(model_context, ensure_ascii=False)
            + ". Use this first: inherit unchanged dimensions from it whenever the request "
              "does not state them. "
        )
    conversation_block = ""
    if conversation:
        transcript = "\n".join(f"{m['role']}: {m['text'][:200]}" for m in conversation[-10:])
        conversation_block = (
            "Recent conversation with the user (remember what was already built and agreed):\n"
            + transcript + "\n"
        )
    prompt = (
        "You are a Fusion 360 API expert. Respond with JSON only, exactly one of: "
        'A) {"requirements": [{"type": one of ["length","width","thickness","hole_count",'
        '"hole_diameter","edge_offset","material"], "value": number, "unit": string}], "script": null} '
        "— use this when the request can be FAITHFULLY built from: a RECTANGULAR sketch (the typed "
        "create_sketch draws rectangles ONLY — never squares standing in for other shapes), an extrude, "
        "a circular hole pattern, a fillet, and named parameters. "
        'B) {"requirements": [], "script": {"purpose": "one line", "code": "python source"}} '
        "— use this when faithful construction needs the broader Fusion API. Examples: hexagonal or "
        "any polygon profile (a 6-sided nut is NOT a 24x24 square), revolve, sweep, loft, slots, text, "
        "threads, patterns other than circular grids, complex or curved profiles. When in doubt between "
        "a bad approximation and a script, choose the script. "
        'C) {"requirements": [], "script": null, "clarify": "one short natural question"} '
        "— use this ONLY when, even after using the model state and conversation history, a value you "
        "need is genuinely unknown or the request conflicts with what exists. Never clarify about "
        "something the model state or conversation already answers. "
        'D) {"parameterChange": {"changes": [{"name": "<exact user-parameter name>", "value": number, '
        '"unit": "mm"}], "note": "one line"}} '
        "— use this when the request modifies EXISTING named parameters (e.g. reduce a thickness parameter, "
        "change hole diameter, adjust a dimension) rather than creating new geometry. Only pick names that "
        "appear in the known parameter list when one is provided. "
        "The script runs on Fusion's main thread with app, ui, design, product, root (rootComponent), "
        "adsk in scope; lengths are centimetres internally (mm / 10); print(json.dumps(...)) at the end. "
        "Never use os, sys, subprocess, open, eval, exec or network modules. "
        "Never invent values that are not stated or inherited from the model. "
        + _FUSION_API_COOKBOOK + " " + context_block
        + (("\nKnown user parameters (prefer these exact names for parameterChange): "
            + json.dumps(known_parameters) + "\n") if known_parameters else "")
        + (("\nEngineering context for the mentioned component (source-tagged, demo items are labelled): "
            + json.dumps(engineering_context, ensure_ascii=False) + "\n") if engineering_context else "")
        + "Message: " + message
    )
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{config['base_url']}/chat/completions",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={"model": config["model"], "messages": [{"role": "user", "content": prompt}], "temperature": 0},
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        payload = json.loads(content)
        script_payload = payload.get("script")
        if isinstance(script_payload, dict) and script_payload.get("code") and script_payload.get("purpose"):
            return {"requirements": None, "script": {
                "purpose": str(script_payload["purpose"])[:200], "code": str(script_payload["code"]),
            }}
        param_payload = payload.get("parameterChange")
        if isinstance(param_payload, dict):
            changes = []
            for item in param_payload.get("changes", []) if isinstance(param_payload.get("changes"), list) else []:
                try:
                    name = str(item["name"]).strip()
                    value = float(item["value"])
                    unit = str(item.get("unit", "mm")).strip()
                    if name and value > 0:
                        changes.append({"name": name, "value": value, "unit": unit})
                except (KeyError, TypeError, ValueError):
                    continue
            if changes:
                return {"requirements": None, "script": None,
                        "parameterChange": {"changes": changes, "note": str(param_payload.get("note", ""))[:200]}}
        clarify = payload.get("clarify")
        if isinstance(clarify, str) and clarify.strip():
            return {"requirements": None, "script": None, "clarify": clarify.strip()[:400]}
        raw_items = payload.get("requirements", [])
        validated: list[dict[str, Any]] = []
        for item in raw_items if isinstance(raw_items, list) else []:
            try:
                req_type = str(item["type"]).lower()
                dimension = _LLM_TYPES.get(req_type)
                if dimension is None:
                    continue
                unit = item.get("unit")
                if dimension == "dimensionless":
                    unit = None
                elif unit not in ALLOWED_UNITS.get(dimension, set()):
                    continue
                value = item["value"]
                if dimension != "dimensionless" and not isinstance(value, (int, float)):
                    continue
                validated.append(_requirement(req_type, value, unit))
            except (KeyError, TypeError, ValueError):
                continue
        return {"requirements": validated or None, "script": None}
    except Exception:  # noqa: BLE001 - any LLM failure falls back to the deterministic planner
        return {"requirements": None, "script": None, "clarify": None}


def extract_requirements_llm(message: str, model_context: dict[str, Any] | None = None) -> list[dict[str, Any]] | None:
    """Bounded LLM intent interpretation (PRD 01 §2).

    Returns validated structured requirements, or None so the caller falls
    back to the deterministic planner. The LLM output is never trusted
    directly: unknown types, invalid units and non-numeric values are
    dropped before anything enters a plan.
    """
    config = _llm_configured()
    if config is None:
        return None

    context_block = ""
    if model_context and (model_context.get("bodies") or 0) >= 1:
        context_block = (
            "Existing model state (the user is editing THIS model): "
            + json.dumps(model_context, ensure_ascii=False)
            + ". If the message asks to change the existing model and omits dimensions, "
              "inherit unchanged dimensions from the model state and output the complete "
              "final requirement set. "
        )
    prompt = (
        "Extract CAD requirements from the user message. Respond with JSON only: "
        '{"requirements": [{"type": one of ["length","width","thickness","hole_count",'
        '"hole_diameter","edge_offset","material"], "value": number or string, "unit": string}]. '
        "Never invent values that are not stated. "
        + context_block
        + "Message: "
    )
    try:
        with httpx.Client(timeout=10) as client:
            response = client.post(
                f"{config['base_url']}/chat/completions",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={
                    "model": config["model"],
                    "messages": [{"role": "user", "content": prompt + message}],
                    "temperature": 0,
                },
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        payload = json.loads(content)
        raw_items = payload.get("requirements", [])
    except Exception:  # noqa: BLE001 - any LLM failure falls back to the deterministic planner
        return None

    validated: list[dict[str, Any]] = []
    for item in raw_items if isinstance(raw_items, list) else []:
        try:
            req_type = str(item["type"]).lower()
            dimension = _LLM_TYPES.get(req_type)
            if dimension is None:
                continue
            unit = item.get("unit")
            if dimension == "dimensionless":
                unit = None
            elif unit not in ALLOWED_UNITS.get(dimension, set()):
                continue
            value = item["value"]
            if dimension != "dimensionless" and not isinstance(value, (int, float)):
                continue
            validated.append(_requirement(req_type, value, unit))
        except (KeyError, TypeError, ValueError):
            continue
    return validated


def merge_requirements(deterministic: list[dict[str, Any]], llm: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Union by requirement type: the LLM interpretation wins on conflicts,
    the deterministic parser fills anything the LLM missed (reasoning models
    occasionally drop a field). Both lists are already registry-validated."""
    if not llm:
        return deterministic
    merged = {item["type"]: item for item in deterministic}
    for item in llm:
        merged[item["type"]] = item
    return list(merged.values())


EDIT_INTENT_WORDS = ("make", "change", "larger", "smaller", "bigger", "thicker", "thinner",
                     "wider", "increase", "decrease", "reduce", "enlarge", "edit", "update", "round")


def apply_model_context(requirements: list[dict[str, Any]], message: str, model_context: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Edit-intent awareness (PRD 01 §2 completion): when a live model exists
    and the message asks to change it, missing dimensions are inherited from
    the model's real state instead of triggering clarification."""
    if not model_context or (model_context.get("bodies") or 0) < 1:
        return requirements
    text = message.lower()
    if not any(word in text for word in EDIT_INTENT_WORDS):
        return requirements
    present = {item["type"] for item in requirements}
    bbox = model_context.get("bbox_mm") or []
    holes = model_context.get("hole_diameters_mm") or []
    fills: list[tuple[str, float, str]] = []
    if "length" not in present and len(bbox) > 0:
        fills.append(("length", bbox[0], "mm"))
    if "width" not in present and len(bbox) > 1:
        fills.append(("width", bbox[1], "mm"))
    if "thickness" not in present and len(bbox) > 2:
        fills.append(("thickness", bbox[2], "mm"))
    if "hole_diameter" not in present and holes:
        fills.append(("hole_diameter", max(holes), "mm"))
    if "hole_count" not in present and holes:
        fills.append(("hole_count", len(holes), "count"))
    if "edge_offset" not in present and holes:
        fills.append(("edge_offset", 20, "mm"))
    inherited = [_requirement(t, v, u) for t, v, u in fills if v is not None]
    if inherited:
        inherited[0]["inheritedFromModel"] = True
    return list(requirements) + inherited


def missing_critical_details(requirements: list[dict[str, Any]], message: str) -> list[str]:
    text = message.lower()
    if not any(word in text for word in ("bracket", "plate", "mount", "hole", "nut")):
        return []
    present = {item["type"] for item in requirements}
    values = {item["type"]: item.get("value") for item in requirements}
    hole_intent = "hole" in text or "nut" in text
    missing: list[str] = []
    for name in _CRITICAL:
        if name in present:
            continue
        if name == "edge_offset":
            # A single hole is centered by the plan, and an explicitly centered
            # pattern needs no offset: placement is derived from the body.
            if values.get("hole_count", 0) in (None, 0, 1) or "center" in text:
                continue
        if name in ("hole_count", "hole_diameter") and not hole_intent:
            # A plain plate or bracket without holes needs no hole specification.
            continue
        missing.append(name)
    return missing


def clarification_message(missing: list[str]) -> str:
    return (
        "I can scope this change, but critical details are missing: "
        + ", ".join(missing)
        + ". Provide the overall dimensions and hole specification before I create a write plan. "
        "I will not invent geometry values or touch the existing components."
    )


def _quantity(value: Any, unit: str, dimension: str) -> dict[str, Any]:
    return {"value": value, "unit": unit, "dimension": dimension}


def _hash(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{sha256(encoded).hexdigest()}"


_FUSION_API_COOKBOOK = (
    "Fusion API object families (Autodesk Fusion API Object Model reference): "
    "Application/UI: Application, UserInterface, ViewPort, Camera, commands, palettes, CustomEvent. "
    "Documents/data: Documents, Document, FusionDocument, DataProject, DataFile. "
    "Design structure: Design (cast from app.activeProduct), Component, Occurrence, rootComponent. "
    "B-Rep: BRepBody (bRepBodies), BRepFace, BRepEdge, BRepVertex. "
    "Sketches: Sketch, SketchLine, SketchCircle, SketchArc, SketchText, SketchFittedSpline, profiles, constraints, dimensions. "
    "Construction: ConstructionPlane, ConstructionAxis, ConstructionPoint. "
    "Features: ExtrudeFeatures, HoleFeatures, FilletFeatures, ChamferFeatures, RevolveFeatures, "
    "ShellFeatures, SweepFeatures, LoftFeatures, PatternFeatures (rectangular/circular), CoilFeatures, ThreadFeatures. "
    "Assembly: Joints, AsBuiltJoints, RigidGroups. "
    "Measure/material: MeasureManager, MaterialLibraries, Appearances, PhysicalProperties. "
    "Export: exportManager (STL/STEP/SAT), DataFiles. "
    "Math: Point3D, Vector3D, Matrix3D, Line3D, Circle3D, ValueInput. "
    "IMPORTANT units: Fusion stores lengths in centimetres internally; convert mm values by dividing by 10. "
    "Available namespace in executed scripts: app, ui, design (Design or None), product, root (rootComponent), adsk, adsk.core, adsk.fusion. "
    "Print a JSON summary at the end, e.g. print(json.dumps({'done': True, 'detail': ...}))."
)


def plan_script_operation(message: str, model_context: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Second-stage LLM planning: when no typed operation can express the
    request, ask the model to write a bounded Fusion API script. Returns
    {'purpose', 'code'} or None. The code is still guardlist-validated and
    tier-3 approval-gated before execution."""
    config = _llm_configured()
    if config is None:
        return None
    context_block = ""
    if model_context:
        context_block = (
            "Current model state: " + json.dumps(model_context, ensure_ascii=False)
            + ". Build on this model rather than recreating it when the request is an edit. "
        )
    prompt = (
        "You are a Fusion 360 API expert. Write Python code (running on Fusion's main thread) that performs the "
        "user's request using the documented Fusion API. Respond with JSON only: "
        '{"purpose": "one-line description", "code": "python code as a string"}. '
        "The code must define the result with print(json.dumps(...)) at the end. "
        "Never use os, sys, subprocess, open, eval, exec or network modules. "
        + _FUSION_API_COOKBOOK + " " + context_block
        + "User request: " + message
    )
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                f"{config['base_url']}/chat/completions",
                headers={"Authorization": f"Bearer {config['api_key']}"},
                json={"model": config["model"], "messages": [{"role": "user", "content": prompt}], "temperature": 0},
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        payload = json.loads(content)
        code = payload.get("code")
        purpose = payload.get("purpose")
        if not code or not purpose:
            return None
        return {"purpose": str(purpose)[:200], "code": str(code)}
    except Exception:  # noqa: BLE001 - script planning is best-effort
        return None


def build_script_plan(
    *,
    project_id: str,
    message: str,
    script: dict[str, Any],
    document: dict[str, Any],
    selected_node_id: str | None,
    requirements: list[dict[str, Any]],
) -> dict[str, Any]:
    """Single-operation plan around a reviewed Fusion API script (tier 3)."""
    operation = {
        "operation": "fusion_script", "version": "1.0", "target": document.get("name", "live session"),
        "parameters": {"code": script["code"], "purpose": script["purpose"]}, "targets": [],
    }
    validate_operation(operation["operation"], operation["version"], operation["parameters"], operation["targets"])
    command_id = f"cmd_{new_id('')}"
    envelope = {
        "schema_version": "1.0", "command_id": command_id, "batch_id": "", "idempotency_key": "",
        "project_id": project_id, "document_id": document.get("id", "doc_001"),
        "expected_revision": document.get("revision", "rev_000"),
        "operation": "fusion_script", "operation_version": "1.0", "targets": [],
        "parameters": operation["parameters"], "plan_hash": "", "expires_at": "",
    }
    batch_hash = _hash([envelope])
    plan_hash = _hash({
        "project_id": project_id, "message": message, "requirements": requirements,
        "operations": [operation], "document": document, "selected_node_id": selected_node_id,
        "batch_hash": batch_hash,
    })
    envelope["batch_id"] = batch_hash
    envelope["idempotency_key"] = _hash(envelope)
    envelope["plan_hash"] = plan_hash
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
    envelope["expires_at"] = expires_at
    operation_row = {
        "id": command_id.replace("cmd_", "op_"), "operation": "fusion_script", "version": "1.0",
        "target": operation["target"], "parameters": script["purpose"], "riskTier": 3,
    }
    return {
        "id": new_id("plan"), "goal": script["purpose"], "target": document.get("name", "live session"),
        "understanding": "No typed operation matched this request; the plan uses a reviewed Fusion API script against the documented object model.",
        "requirements": requirements, "protectedRefs": [], "operations": [operation_row],
        "assumptions": ["Script is guardlist-validated and requires manual approval (tier 3)."],
        "verificationSteps": ["Inspect the resulting model in the live Fusion session", "Confirm feature health after the script"],
        "planHash": plan_hash, "batchHash": batch_hash, "expectedRevision": document.get("revision", "rev_000"),
        "expiresAt": expires_at, "riskTier": 3, "approvalState": "PENDING",
        "commands": [{"id": command_id, "operation": operation, "envelope": envelope}],
        "expectedChanges": [script["purpose"]], "deliverables": [
            "Approved plan with plan hash and batch hash",
            "Script execution receipt with the full generated code in the Run log",
        ],
    }


def build_parameter_plan(
    *,
    project_id: str,
    message: str,
    changes: list[dict[str, Any]],
    constraint_check: dict[str, Any],
    document: dict[str, Any],
    selected_node_id: str | None,
    requirements: list[dict[str, Any]],
    note: str = "",
) -> dict[str, Any]:
    """Single-operation plan that atomically updates named user parameters.

    The change executes through update_parameters_batch (all-or-none). The
    proposal carries previous values, dependency context and constraint-check
    findings; constraint violations force manual approval even in auto mode.
    """
    operation = {
        "operation": "update_parameters_batch", "version": "1.0",
        "target": document.get("name", "live session"),
        "parameters": {"changes": changes}, "targets": [],
    }
    validate_operation(operation["operation"], operation["version"], operation["parameters"], operation["targets"])
    command_id = f"cmd_{new_id('')}"
    envelope = {
        "schema_version": "1.0", "command_id": command_id, "batch_id": "", "idempotency_key": "",
        "project_id": project_id, "document_id": document.get("id", "doc_001"),
        "expected_revision": document.get("revision", "rev_000"),
        "operation": "update_parameters_batch", "operation_version": "1.0", "targets": [],
        "parameters": operation["parameters"], "plan_hash": "", "expires_at": "",
    }
    batch_hash = _hash([envelope])
    plan_hash = _hash({
        "project_id": project_id, "message": message, "changes": changes,
        "operations": [operation], "document": document, "selected_node_id": selected_node_id,
        "batch_hash": batch_hash,
    })
    envelope["batch_id"] = batch_hash
    envelope["idempotency_key"] = _hash(envelope)
    envelope["plan_hash"] = plan_hash
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
    envelope["expires_at"] = expires_at
    change_labels = ", ".join(f"{c['name']} → {c['value']} {c.get('unit', '')}".strip() for c in changes)
    blocked = bool(constraint_check.get("blocked"))
    findings = constraint_check.get("findings", [])
    dep_notes = "; ".join(
        f"{f['parameter']}: depends on {f.get('dependencies') or '—'}, drives {f.get('dependents') or '—'}"
        for f in findings if f.get("parameterId")
    ) or "dependency data not available for the named parameters"
    operation_row = {
        "id": command_id.replace("cmd_", "op_"), "operation": "update_parameters_batch", "version": "1.0",
        "target": operation["target"], "parameters": change_labels, "riskTier": 2,
    }
    return {
        "id": new_id("plan"),
        "goal": f"Update parameters: {change_labels}" + (f" ({note})" if note else ""),
        "target": document.get("name", "live session"),
        "understanding": (
            "AI-assisted parameter modification: the request maps to existing named user parameters. "
            f"Proposal: {change_labels}. Constraint linkage is heuristic and reported per parameter. "
            + ("CONSTRAINT VIOLATIONS DETECTED — manual approval required." if blocked else "No constraint violations found.")
        ),
        "requirements": requirements, "protectedRefs": [], "operations": [operation_row],
        "assumptions": [
            "Atomic batch update via update_parameters_batch (all-or-none; rollback on failure).",
            f"Dependency context: {dep_notes}.",
            "Values are written with explicit units; expressions are preserved and re-read after execution.",
        ] + [f"Constraint finding: {f['parameter']} → {f['status']}" +
             (f" ({len(f['violations'])} violation(s))" if f.get("violations") else "")
             for f in findings],
        "verificationSteps": [
            "Re-read the parameters from the live Fusion document after execution",
            "Record the execution receipt and parameter history",
            "Verify affected geometry/features in the Verification screen",
        ],
        "planHash": plan_hash, "batchHash": batch_hash, "expectedRevision": document.get("revision", "rev_000"),
        "expiresAt": expires_at, "riskTier": 2, "approvalState": "PENDING",
        "commands": [{"id": command_id, "operation": operation, "envelope": envelope}],
        "expectedChanges": [f"{c['name']} = {c['value']} {c.get('unit', '')}".strip() for c in changes],
        "deliverables": [
            "Updated parameter values in the live Fusion document",
            "Parameter history entries with execution receipt and post-execution verification",
        ],
        "requiresManualApproval": blocked,
    }


def build_plan(
    *,
    project_id: str,
    message: str,
    requirements: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    document: dict[str, Any],
    selected_node_id: str | None,
) -> dict[str, Any]:
    by_type = {item["type"]: item["value"] for item in requirements}
    target_label = selected_node_id or document.get("name", "new isolated part document")
    targets = [{"entity_ref_id": selected_node_id, "required_type": "occurrence"}] if selected_node_id else []

    operations: list[dict[str, Any]] = []
    if "length" in by_type or "width" in by_type:
        operations.append({
            "operation": "create_sketch", "version": "1.0", "target": "resolved XY plane",
            "parameters": {
                "width": _quantity(by_type.get("width", 120), "mm", "length"),
                "height": _quantity(by_type.get("length", 250), "mm", "length"),
                "plane": "XY",
            }, "targets": [],
        })
        operations.append({
            "operation": "create_extrusion", "version": "1.0", "target": "sketch_001",
            "parameters": {
                "distance": _quantity(by_type.get("thickness", 8), "mm", "length"),
                "operation_type": "join",
            }, "targets": [{"entity_ref_id": "sketch_001", "required_type": "profile"}],
        })
    if "hole_count" in by_type:
        operations.append({
            "operation": "create_hole_pattern", "version": "1.0", "target": "body_001",
            "parameters": {
                "hole_count": _quantity(by_type["hole_count"], "count", "count"),
                "hole_diameter": _quantity(by_type.get("hole_diameter", 10), "mm", "length"),
                "edge_offset": _quantity(by_type.get("edge_offset", 20), "mm", "length"),
            }, "targets": [{"entity_ref_id": "body_001", "required_type": "body"}],
        })
    if "fillet_radius" in by_type:
        operations.append({
            "operation": "create_fillet", "version": "1.0", "target": "edge_set_001",
            "parameters": {"radius": _quantity(by_type["fillet_radius"], "mm", "length")},
            "targets": [{"entity_ref_id": "edge_set_001", "required_type": "edge_set"}],
        })
    if not operations:
        operations.append({
            "operation": "inspect_geometry", "version": "1.0", "target": document.get("id", "doc_001"),
            "parameters": {}, "targets": [],
        })

    commands = []
    for index, operation in enumerate(operations, start=1):
        validate_operation(operation["operation"], operation["version"], operation["parameters"], operation["targets"])
        command_id = f"cmd_{new_id('')}"
        envelope = {
            "schema_version": "1.0",
            "command_id": command_id,
            "batch_id": "",
            "idempotency_key": "",
            "project_id": project_id,
            "document_id": document.get("id", "doc_001"),
            "expected_revision": document.get("revision", "rev_000"),
            "operation": operation["operation"],
            "operation_version": operation["version"],
            "targets": operation["targets"],
            "parameters": operation["parameters"],
            "plan_hash": "",
            "expires_at": "",
        }
        commands.append({"id": command_id, "operation": operation, "envelope": envelope})

    batch_hash = _hash([item["envelope"] for item in commands])
    plan_hash = _hash({
        "project_id": project_id, "message": message, "requirements": requirements,
        "operations": [item["operation"] for item in commands], "document": document,
        "selected_node_id": selected_node_id, "batch_hash": batch_hash,
    })
    for item in commands:
        item["envelope"]["batch_id"] = batch_hash
        item["envelope"]["idempotency_key"] = _hash(item["envelope"])
        item["envelope"]["plan_hash"] = plan_hash
        item["envelope"]["expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")

    expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
    risk_tier = max((OPERATIONS[item["operation"]["operation"]]["risk_tier"] for item in commands), default=0)
    operation_rows = [
        {
            "id": item["id"], "operation": item["operation"]["operation"], "version": item["operation"]["version"],
            "target": item["operation"]["target"],
            "parameters": ", ".join(f"{key}={_format_value(value)}" for key, value in item["operation"]["parameters"].items()),
            "riskTier": OPERATIONS[item["operation"]["operation"]]["risk_tier"],
        }
        for item in commands
    ]
    expected_changes = [
        f"Create a sketch {by_type.get('width', 120)} mm × {by_type.get('length', 250)} mm on the resolved XY plane" if "length" in by_type or "width" in by_type else None,
        f"Extrude {by_type.get('thickness', 8)} mm to form the base body" if "length" in by_type or "width" in by_type else None,
        f"Place {by_type['hole_count']} × ⌀{by_type.get('hole_diameter', 10)} mm holes at {by_type.get('edge_offset', 20)} mm edge offset" if "hole_count" in by_type else None,
        f"Apply a {by_type['fillet_radius']} mm fillet to resolved edges" if "fillet_radius" in by_type else None,
    ]
    expected_changes = [item for item in expected_changes if item]
    deliverables = [
        "Approved plan with plan hash, batch hash and expected revision",
        "Typed command receipts for every dispatched operation",
        "Verification check list with honest status vocabulary",
        "New revision entry with changed components and batch reference",
    ]
    assumptions = ["No native Fusion document was modified when this plan was created."]
    if "thickness" not in by_type:
        assumptions.append("Thickness was not stated; the planner uses an 8 mm placeholder only if dimensions are present.")
    verification_steps = [
        "Re-resolve target entities against the current document revision",
        "Check feature health after recompute",
        "Compare expected body count with the baseline",
        "Measure bounding box and hole count when a live connector is available",
        "CAE / engineering validation remains NOT_SUPPORTED without a solver",
    ]
    return {
        "id": new_id("plan"),
        "goal": message,
        "target": target_label,
        "understanding": (
            f"Bounded planning request for {document.get('name', 'a new document')}. "
            f"{len(evidence)} project evidence item(s) retrieved. Existing components are protected unless explicitly selected."
        ),
        "requirements": [f"{item['id']} {item['type']} = {item['value']} {item['unit'] or ''}".strip() for item in requirements],
        "structuredRequirements": requirements,
        "protectedRefs": ["rear_crossmember_1", "rear_crossmember_2", "mount_bracket_1"] if project_id == "proj_001" else [],
        "operations": operation_rows,
        "assumptions": assumptions,
        "verificationSteps": verification_steps,
        "expectedChanges": expected_changes,
        "deliverables": deliverables,
        "planHash": plan_hash,
        "batchHash": batch_hash,
        "expectedRevision": document.get("revision", "rev_000"),
        "expiresAt": expires_at,
        "riskTier": risk_tier,
        "approvalState": "PENDING",
        "commands": commands,
        "evidence": evidence,
    }


def _format_value(value: Any) -> str:
    if isinstance(value, dict) and {"value", "unit"} <= value.keys():
        return f"{value['value']} {value['unit']}"
    return str(value)
