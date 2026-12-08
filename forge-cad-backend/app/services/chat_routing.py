"""NPCGE V2.1 — Central-chat engineering intent routing (spec §6).

Classifies a conversational request into the engineering intent vocabulary and
dispatches design work to the NPCGE generation pipeline through the existing
run/event orchestration (agent.py). QUESTION/INSPECT/ANALYZE intents keep the
existing typed-plan flow — mentioning "bracket" in a question never triggers
generation.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .. import audit
from ..auth import Identity
from ..config import utc_now
from ..db import execute, fetch_all, fetch_one
from ..ids import new_id
from . import cad_generation as npcge
from . import fusion

INTENTS = ("CREATE_MODEL", "MODIFY_PARAMETER", "ADD_FEATURE", "REMOVE_FEATURE",
           "INSPECT_GEOMETRY", "EXPLAIN_DESIGN", "ANALYZE_IMPACT",
           "SIMULATE_CHANGE", "RETRIEVE_MODEL", "QUESTION", "GENERAL")

_CREATE_RE = re.compile(
    r"\b(create|model|build|generate|make me|new\s+(part|model|component))\b"
    r"|(?<!the )(?<!current )(?<!this )(?<!existing )\bdesign\b", re.I)
_ADD_RE = re.compile(r"\b(add|include|insert|put)\b", re.I)
_REMOVE_RE = re.compile(r"\b(remove|delete|cut\s+away)\b", re.I)
_MODIFY_RE = re.compile(r"\b(make|change|update|increase|decrease|reduce|set|edit|thicken|resize|move)\b", re.I)
_RETRIEVE_RE = re.compile(r"\b(show|retrieve|find|open|recall)\b.*\b(earlier|previous|last|we\s+(made|created)|created)\b", re.I)
_QUESTION_RE = re.compile(r"^\s*(why|what|how|which|did|is|are|can you explain|explain)\b", re.I)
_PARAM_VALUE_RE = re.compile(r"\b(?:to|by)\s*(\d+(?:\.\d+)?)\s*mm\b", re.I)
_DELTA_RE = re.compile(r"\b(?:by)\s+(\d+(?:\.\d+)?)\s*mm\b", re.I)

_ADJECTIVE_PARAM = {
    "thicker": "PlateThickness", "thinner": "PlateThickness",
    "longer": "PlateLength", "shorter": "PlateLength",
    "wider": "PlateWidth", "narrower": "PlateWidth",
    "bigger": "HoleDiameter", "larger": "HoleDiameter",
    "smaller": "HoleDiameter",
}

_NPCGE_EVENTS = {
    "CREATE_MODEL": [
        ("UNDERSTANDING_CHAT_REQUEST", "Engineering request understood"),
        ("CLASSIFY_ENGINEERING_INTENT", "Intent: CREATE_MODEL"),
        ("RETRIEVE_ENGINEERING_CONTEXT", "Project engineering context consulted"),
        ("RESOLVE_TARGET_MODEL", "New disposable generation workspace"),
        ("IDENTIFY_REQUIREMENTS", "Requirements extracted"),
        ("DEVELOP_DESIGN_STRATEGY", "Modeling strategy selected"),
        ("GENERATE_CAD_IR", "CAD-IR plan composed"),
        ("VALIDATE_CAD_IR", "Deterministic CAD-IR validation"),
    ],
    "EXECUTE": [
        ("REGISTER_WORKSPACE", "Workspace identity registered"),
        ("VERIFY_DOCUMENT_IDENTITY", "Document identity verified"),
        ("EXECUTE_NEXT_OPERATION", "Executing native operations"),
        ("INSPECT_NATIVE_RESULT", "Native result inspected"),
        ("VERIFY_OPERATION", "Operations verified"),
    ],
}


def classify_engineering_request(text: str) -> dict[str, Any]:
    """Typed intent classification (spec §6.1). Signals are recorded for audit."""
    t = text or ""
    lowered = t.lower()
    create = bool(_CREATE_RE.search(t))
    add_feature = bool(_ADD_RE.search(t)) and not create
    remove_feature = bool(_REMOVE_RE.search(t)) and not create
    modify = bool(_MODIFY_RE.search(t)) and not create and not add_feature and not remove_feature
    retrieve = bool(_RETRIEVE_RE.search(t))
    question = bool(_QUESTION_RE.search(t)) and not (create or modify or add_feature)
    inspect = ("show me" in lowered or "what changed" in lowered) and not retrieve \
        and not (create or modify or add_feature)
    if create:
        intent = "CREATE_MODEL"
    elif add_feature:
        intent = "ADD_FEATURE"
    elif remove_feature:
        intent = "REMOVE_FEATURE"
    elif retrieve:
        intent = "RETRIEVE_MODEL"
    elif modify:
        intent = "MODIFY_PARAMETER"
    elif inspect:
        intent = "INSPECT_GEOMETRY"
    elif question:
        intent = "QUESTION"
    else:
        intent = "GENERAL"
    return {"intent": intent, "signals": {
        "create": create, "addFeature": add_feature, "removeFeature": remove_feature,
        "modify": modify, "retrieve": retrieve, "question": question}}


# ---------------------------------------------------------------- event helpers

def _event(run_id: str, state: str, message: str) -> None:
    execute("INSERT INTO run_events (id, run_id, state, message, at) VALUES (?, ?, ?, ?, ?)",
            (new_id("evt"), run_id, state, message, utc_now()))


def _message(run_id: str, project_id: str, text: str, kind: str) -> None:
    execute("INSERT INTO messages (id, run_id, project_id, role, text, kind, at)"
            " VALUES (?, ?, ?, 'agent', ?, ?, ?)",
            (new_id("msg"), run_id, project_id, text, kind, utc_now()))


def _set_run_status(run_id: str, status: str) -> None:
    execute("UPDATE runs SET status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now(), run_id))


# ---------------------------------------------------------------- main dispatch

def handle_npcge_request(run_id: str, project_id: str, text: str,
                         classification: dict[str, Any], identity: Identity, *,
                         chat_session_id: str | None = None) -> bool:
    """Route an engineering intent into the NPCGE pipeline (spec §6.2). Returns
    True when the request was fully handled (the caller returns the run as-is)."""
    intent = classification["intent"]
    _event(run_id, "UNDERSTANDING_CHAT_REQUEST", "Engineering request understood")
    _event(run_id, "CLASSIFY_ENGINEERING_INTENT",
           f"Intent: {intent} · signals: {json.dumps(classification['signals'])}")

    if intent == "CREATE_MODEL":
        return _handle_create_model(run_id, project_id, text, identity,
                                    chat_session_id=chat_session_id)
    if intent in ("MODIFY_PARAMETER", "ADD_FEATURE", "REMOVE_FEATURE"):
        return _handle_incremental_request(run_id, project_id, text, intent,
                                           chat_session_id=chat_session_id)
    if intent == "RETRIEVE_MODEL":
        return _handle_retrieve_model(run_id, project_id, text)
    return False


def _handle_create_model(run_id: str, project_id: str, text: str,
                         identity: Identity, *, chat_session_id: str | None) -> bool:
    for state, note in _NPCGE_EVENTS["CREATE_MODEL"]:
        _event(run_id, state, note)
    adapter = fusion.get_adapter()
    session = npcge.generate_from_request(project_id, text, chat_session_id=chat_session_id)
    session_id = session["sessionId"]
    report = npcge._load_session(session_id) or {}
    state = session.get("state") or "UNKNOWN"
    if state == "FAILED_NO_CHANGE":
        _event(run_id, "GENERATION_FAILED", "Generation failed before any CAD change")
        diagnostics = session.get("diagnostics") or []
        _message(run_id, project_id,
                 "I could not construct this design: "
                 + (json.dumps(diagnostics)[:400] if diagnostics
                    else (report.get("report") or {}).get("unsupportedReason", "unsupported request"))
                 + ". Nothing was executed.", "npcge_result")
        _set_run_status(run_id, "NPCGE_FAILED")
        audit.record("NPCGE_GENERATION_FAILED", f"{session_id}",
                     actor=identity.user_id, project_id=project_id, simulation_only=False)
        return True
    for state_name, note in _NPCGE_EVENTS["EXECUTE"]:
        _event(run_id, state_name, note)
    verification = npcge.verify_generation(session_id)
    session = npcge._load_session(session_id)
    session["sessionId"] = session_id
    final_state = session.get("state")
    _event(run_id, "SYNCHRONIZE_ENGINEERING_GRAPH" if final_state == "VERIFIED"
           else "VERIFICATION_ISSUES", f"Verification state: {final_state}")
    _event(run_id, "GENERATE_DESIGN_REPORT", "Design report prepared")
    _message(run_id, project_id, _result_summary(session, verification), "npcge_result")
    _set_run_status(run_id, "NPCGE_COMPLETED" if final_state == "VERIFIED" else "NPCGE_REVIEW_REQUIRED")
    audit.record("NPCGE_GENERATED",
                 f"{session['sessionId']} · {final_state}", actor=identity.user_id,
                 project_id=project_id, simulation_only=False)
    return True


def _result_summary(session: dict[str, Any], verification: dict[str, Any]) -> str:
    report = session.get("report") or {}
    plan = session.get("plan") or {}
    receipt_ops = [r.get("operation") for r in report.get("operationReceipts", [])]
    verification_summary = verification.get("volumeCheck") or {}
    lines = [
        f"Model generated: {session.get('documentName')} "
        f"(state {session.get('state')}, provenance {report.get('planningProvenance')})",
        f"Operations: {len(receipt_ops)} executed ({', '.join(dict.fromkeys(receipt_ops))})",
        f"Editable parameters: {sum(1 for p in plan.get('operations', []) if p.get('type') == 'CREATE_PARAMETER')}",
    ]
    if verification_summary.get("measured_mm3"):
        lines.append(f"Measured volume: {verification_summary['measured_mm3']} mm³ vs "
                     f"expected {verification_summary.get('expected_mm3')} mm³ "
                     f"({verification_summary.get('status')})")
    dims = verification.get("dimensionChecks") or {}
    dim_line = ", ".join(f"{k}={v.get('measured')}mm/{v.get('status')}"
                         for k, v in dims.items())
    if dim_line:
        lines.append(f"Dimensions: {dim_line}")
    if verification.get("holePositionCheck", {}).get("status") == "PASS":
        lines.append("Hole positions measured on the native sketch: PASS")
    assumptions = plan.get("assumptions") or []
    if assumptions:
        lines.append("Assumptions: " + "; ".join(assumptions[:3]))
    return "\n".join(lines)


def _handle_incremental_request(run_id: str, project_id: str, text: str,
                                intent: str, *, chat_session_id: str | None) -> bool:
    _event(run_id, "RETRIEVE_ENGINEERING_CONTEXT", "Resolving the existing design")
    target = npcge.resolve_generation_target(project_id, chat_session_id, text)
    if target.get("ambiguous"):
        candidates = ", ".join(c["requestText"][:60] for c in target["candidates"][:3])
        _event(run_id, "TARGET_AMBIGUOUS", "Multiple plausible models")
        _message(run_id, project_id,
                 "Which model do you mean? Recent designs: " + candidates, "clarification")
        _set_run_status(run_id, "CLARIFICATION_REQUIRED")
        return True
    if target.get("found") is False:
        return False  # no prior generated model — fall through to the existing flow
    session_id = target["sessionId"]
    _event(run_id, "RESOLVE_TARGET_MODEL", f"Target: generation session {session_id}")
    if intent == "MODIFY_PARAMETER":
        change = _parse_parameter_change(text, target)
        if change is None:
            _event(run_id, "REQUIREMENTS_MISSING", "Could not map the request to a parameter")
            _message(run_id, project_id,
                     "I could not map that to a parameter of the current model. Editable "
                     "parameters: " + ", ".join(target.get("parameters") or []) +
                     ". Which one should change, and to what value?", "clarification")
            _set_run_status(run_id, "CLARIFICATION_REQUIRED")
            return True
        _event(run_id, "IDENTIFY_REQUIREMENTS",
               f"{change['parameter']} → {change['value']} mm")
        result = npcge.apply_parametric_edit(session_id, change["parameter"], change["value"])
        npcge.record_revision(session_id, text,
                              change_kind="PARAMETER_EDIT",
                              changes={"parameter": change["parameter"],
                                       "value": change["value"]},
                              verification={"state": result.get("state"),
                                            "editMode": result.get("editMode"),
                                            "volume": (result.get("volumeCheck") or {})
                                            .get("measured_mm3")})
        _event(run_id, "VERIFY_OPERATION", f"Edit mode {result.get('editMode')}")
        _message(run_id, project_id, _edit_summary(change, result), "npcge_result")
        _set_run_status(run_id, "NPCGE_COMPLETED" if result.get("state") == "VERIFIED"
                        else "NPCGE_REVIEW_REQUIRED")
        return True
    # ADD_FEATURE / REMOVE_FEATURE — incremental CAD-IR onto the same workspace
    addition = npcge.incremental_feature_addition(session_id, text, run_id=run_id)
    if addition.get("status") == "UNSUPPORTED":
        _message(run_id, project_id,
                 "I can add that only via vocabulary I do not have yet: "
                 + str(addition.get("reason")), "clarification")
        _set_run_status(run_id, "CLARIFICATION_REQUIRED")
        return True
    npcge.record_revision(session_id, text, change_kind="FEATURE_ADDITION",
                          changes=addition.get("changes") or {},
                          verification={"state": addition.get("state")})
    _message(run_id, project_id, addition.get("summary") or "Feature added.", "npcge_result")
    _set_run_status(run_id, "NPCGE_COMPLETED" if addition.get("state") == "VERIFIED"
                    else "NPCGE_REVIEW_REQUIRED")
    return True


def _handle_retrieve_model(run_id: str, project_id: str, text: str) -> bool:
    sessions = npcge.list_generation_sessions(project_id, query=text)
    if not sessions:
        _message(run_id, project_id,
                 "I could not find a previously generated model matching that request "
                 "in this project's engineering records.", "clarification")
        _set_run_status(run_id, "CLARIFICATION_REQUIRED")
        return True
    top = sessions[0]
    doc_note = ("The native document is currently open/editable in Fusion."
                if top.get("documentOpen")
                else "Only the persisted engineering record is available — the native "
                     "Fusion document is not currently open (it may have been closed "
                     "or the session restarted).")
    lines = [
        f"Found {len(sessions)} generated design(s); closest match:",
        f"· {top['requestText'][:120]} — model {top.get('documentName')} "
        f"(state {top.get('state')}, provenance {top.get('planningProvenance')}, "
        f"{top.get('revisionCount', 0)} revision(s))",
        doc_note,
    ]
    if top.get("revisions"):
        lines.append("Revision history: " + "; ".join(
            f"r{r['revisionIndex']}: {r['requestText'][:60]}" for r in top["revisions"][:5]))
    _message(run_id, project_id, "\n".join(lines), "npcge_result")
    _set_run_status(run_id, "COMPLETED")
    return True


def _parse_parameter_change(text: str, target: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministic mapping of a conversational edit to (parameter, value)."""
    lowered = text.lower()
    known = set(target.get("parameters") or [])
    parameter = None
    for adjective, param in _ADJECTIVE_PARAM.items():
        if adjective in lowered and param in known:
            parameter = param
            break
    if parameter is None:
        for name in known:
            if name.lower() in lowered:
                parameter = name
                break
    if parameter is None:
        return None
    value_match = _PARAM_VALUE_RE.search(text)
    if value_match:
        return {"parameter": parameter, "value": float(value_match.group(1))}
    delta = _DELTA_RE.search(text)
    current = target.get("parameterValues") or {}
    if delta and parameter in current:
        sign = -1.0 if any(w in lowered for w in ("thinner", "shorter", "narrower", "smaller", "decrease", "reduce")) else 1.0
        return {"parameter": parameter,
                "value": float(current[parameter]) + sign * float(delta.group(1))}
    return None


def _edit_summary(change: dict[str, Any], result: dict[str, Any]) -> str:
    lines = [
        f"Applied {change['parameter']} → {change['value']} mm "
        f"(edit mode {result.get('editMode')}).",
    ]
    verification = result.get("parameterVerification") or {}
    lines.append(f"Parameter re-read: requested {verification.get('requested')}, "
                 f"actual {verification.get('actual')} "
                 f"(verified={verification.get('verified')})")
    volume = result.get("volumeCheck") or {}
    if volume.get("measured_mm3"):
        lines.append(f"Geometry re-measured: volume {volume['measured_mm3']} mm³ "
                     f"({volume.get('status')})")
    dims = result.get("dimensionChecks") or {}
    dim_line = ", ".join(f"{k}={v.get('measured')}mm/{v.get('status')}"
                         for k, v in dims.items())
    if dim_line:
        lines.append(f"Dimensions: {dim_line}")
    return "\n".join(lines)
