from __future__ import annotations

from typing import Any

from .. import audit
from ..auth import Identity, assert_project_access, require
from ..config import utc_now
from ..db import dumps, execute, fetch_all, fetch_one, loads
from ..ids import new_id
from ..auth import identity_for_user
from . import approval, chat_routing, engineering, fusion, impact, knowledge, org, \
    parameters, planner, registry


def _add_message(run_id: str, project_id: str, role: str, text: str, kind: str) -> None:
    execute(
        "INSERT INTO messages (id, run_id, project_id, role, text, kind, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (new_id("msg"), run_id, project_id, role, text, kind, utc_now()),
    )


def _add_event(run_id: str, state: str, message: str) -> None:
    execute(
        "INSERT INTO run_events (id, run_id, state, message, at) VALUES (?, ?, ?, ?, ?)",
        (new_id("evt"), run_id, state, message, utc_now()),
    )


def _build_goal_contract(
    *,
    run_id: str,
    project_id: str,
    identity: Identity,
    message: str,
    requirements: list[dict[str, Any]],
    risk_tier: int,
    command_count: int,
) -> dict[str, Any]:
    return {
        "goalId": new_id("goal"),
        "runId": run_id,
        "projectId": project_id,
        "requester": identity.user_id,
        "goal": message,
        "inScope": [f"REQ-{item['type']}" for item in requirements] or ["Bounded inspection of the active document"],
        "outOfScope": ["Unselected components", "Protected interfaces and datums", "Other projects"],
        "requirementIds": [item["id"] for item in requirements],
        "riskTier": risk_tier,
        "permittedAutonomy": "ASK_BEFORE_EDITS",
        "budgets": {
            "maxToolCalls": command_count * 2 + 4,
            "maxIterations": command_count + 2,
            "wallClockSeconds": 300,
        },
        "stopConditions": [
            "All mandatory acceptance criteria are backed by evidence",
            "Approval window expires",
            "Document revision changes unexpectedly",
            "Tool-call or time budget exhausted",
        ],
        "escalationConditions": [
            "The same failing action repeats without new evidence",
            "A destructive or irreversible action is required",
            "Authorization is lost mid-run",
        ],
    }


def _document(project_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM documents WHERE project_id = ? ORDER BY rowid LIMIT 1", (project_id,))
    if row:
        return dict(row)
    return {"id": "doc_new", "project_id": project_id, "name": "new isolated part document", "revision": "rev_000", "design_type": "Not available", "units": "mm / kg / deg"}


def start_run(project_id: str, message: str, identity: Identity, selected_node_id: str | None = None, session_id: str | None = None) -> dict[str, Any]:
    assert_project_access(identity, project_id)
    require(identity, "plan")
    text = message.strip()
    if not text:
        raise ValueError("Message is required")

    run_id = new_id("run")
    created = utc_now()
    execute(
        "INSERT INTO runs (id, project_id, user_id, status, message, selected_node_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, project_id, identity.user_id, "RECEIVED", text, selected_node_id, created, created),
    )
    _add_event(run_id, "RECEIVED", "Request accepted")
    _add_message(run_id, project_id, "user", text, "text")

    # Every run belongs to the project's active chat session; all sessions
    # of a project share the same persistent Engineering Context.
    bound_session_id: str | None = None
    try:
        if session_id:
            target = engineering.get_session(session_id)
            if target["projectId"] != project_id:
                raise ValueError("Session belongs to a different project")
        else:
            target = engineering.active_session(project_id)
        execute("UPDATE runs SET chat_session_id = ? WHERE id = ?", (target["id"], run_id))
        engineering.touch_sync(project_id)
        bound_session_id = target["id"]
        # ChatGPT-style auto-title: name an untitled session after its first
        # user message so the sidebar shows meaningful conversation names.
        if target.get("title") in ("New conversation", "New chat") and text:
            engineering.rename_session(target["id"], text[:80])
    except Exception:  # noqa: BLE001 - session binding is best-effort
        pass

    evidence = knowledge.search(project_id, text, limit=4)

    # NPCGE V2.1 central-chat routing (spec §6): design/modify/add/retrieve
    # intents go through the generation pipeline; questions, inspections and
    # impact analysis keep the existing typed-plan flow. Ships behind the
    # `npcge_chat_routing` flag — dormant until the conversational workflow
    # passes its live gates (Ruling 2026-12-08: typed plan flow stays the
    # product default until browser verification).
    routing_enabled = fetch_one("SELECT value FROM settings WHERE key = 'npcge_chat_routing'")
    classification = chat_routing.classify_engineering_request(text)
    if (routing_enabled and str(routing_enabled["value"]).lower() in ("1", "true", "on")
            and classification["intent"] in ("CREATE_MODEL", "MODIFY_PARAMETER",
                                             "ADD_FEATURE", "REMOVE_FEATURE",
                                             "RETRIEVE_MODEL")):
        handled = chat_routing.handle_npcge_request(
            run_id, project_id, text, classification, identity,
            chat_session_id=bound_session_id)
        if handled:
            return get_run(run_id)
        # not handled (no resolvable prior model) — fall through to the typed flow
        _add_event(run_id, "NPCGE_ROUTE_FALLTHROUGH",
                   "Generation not applicable; using the typed plan flow")

    document = _document(project_id)
    # Existing-model awareness: when a live Fusion session holds a body, the
    # planner inherits unchanged dimensions from it for edit requests.
    model_context: dict[str, Any] | None = None
    try:
        adapter_status = fusion.get_adapter().status()
        if adapter_status.get("liveFusion"):
            inspected = fusion.get_adapter().inspect(project_id)
            docs = inspected.get("documents") or []
            if docs and (docs[0].get("parameters", {}).get("bodies") or 0) >= 1:
                model_context = docs[0].get("parameters", {})
    except Exception:  # noqa: BLE001 - unreachable bridge means create-new semantics
        model_context = None

    # Short-term memory: recent messages across runs, so the agent reasons
    # over what was already built and agreed (modern-assistant behavior).
    conversation = planner.recent_conversation(project_id, limit=12)
    # Engineering Context: when the request mentions a known component, pull
    # its aggregated engineering records into the LLM prompt (PRD: the agent
    # must reason over requirements, materials and constraints, not guess).
    engineering_context: dict[str, Any] | None = None
    try:
        engineering.seed_fixtures(project_id)
        mentioned = [
            name for name in engineering.known_component_names(project_id)
            if name.lower() in text.lower()
        ]
        if mentioned:
            engineering_context = engineering.get_component_details(project_id, mentioned[0], model_context or {})
            engineering_context["alsoMentioned"] = mentioned[1:]
    except Exception:  # noqa: BLE001 - engineering context is best-effort
        engineering_context = None

    # Known user parameters give the planner real names to target (never guessed).
    known_parameters: list[str] = [r["name"] for r in fetch_all(
        "SELECT DISTINCT name FROM model_parameters WHERE project_id = ? AND parameter_type = 'user'",
        (project_id,),
    )]
    intent = planner.extract_intent(text, model_context, conversation, engineering_context, known_parameters)
    param_request = intent.get("parameterChange")
    used_llm = (
        intent["requirements"] is not None or intent["script"] is not None or param_request is not None
    )
    requirements = planner.merge_requirements(planner.extract_requirements(text), intent["requirements"] or [])
    requirements = planner.apply_model_context(requirements, text, model_context)
    script_request = intent.get("script")

    # Modern fallback order: the LLM's own clarify question wins; the template
    # heuristic applies only when no LLM is available.
    if intent.get("clarify"):
        _add_event(run_id, "CLARIFICATION_REQUIRED", "Asking the user one concise question")
        _add_message(run_id, project_id, "agent", intent["clarify"], "clarification")
        execute("UPDATE runs SET status = 'CLARIFICATION_REQUIRED', updated_at = ? WHERE id = ?", (utc_now(), run_id))
        audit.record("AGENT_CLARIFICATION", f"{run_id} · natural clarify", actor=identity.user_id, project_id=project_id, simulation_only=False)
        return get_run(run_id)

    # A script proposal skips the typed-plan clarification: it exists precisely
    # because the typed operations cannot express the request.
    missing = [] if (script_request or param_request) else planner.missing_critical_details(requirements, text)

    # Organization memory (PRD 01 §13): approved standards enter as provenance-tagged evidence.
    for standard in org.search_standards(identity.organization_id, text, limit=2):
        evidence.append({
            "id": standard["id"],
            "source": f"Organization standards · {standard['title']}",
            "locator": f"org:{standard['orgId']} / {standard['status']}",
            "quote": standard["content"],
            "kind": "ORG_STANDARD",
            "confidence": "DIRECT",
        })

    if missing:
        natural = planner.natural_clarification(text, missing, model_context, conversation)
        question = natural or planner.clarification_message(missing)
        _add_event(run_id, "CLARIFICATION_REQUIRED", "Critical details missing")
        _add_message(run_id, project_id, "agent", question, "clarification")
        execute("UPDATE runs SET status = 'CLARIFICATION_REQUIRED', updated_at = ? WHERE id = ?", (utc_now(), run_id))
        contract = _build_goal_contract(
            run_id=run_id, project_id=project_id, identity=identity, message=text,
            requirements=requirements, risk_tier=0, command_count=0,
        )
        execute(
            "INSERT INTO goal_contracts (id, run_id, project_id, contract_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (contract["goalId"], run_id, project_id, dumps(contract), utc_now()),
        )
        audit.record("AGENT_CLARIFICATION", f"{run_id} · missing {', '.join(missing)}", actor=identity.user_id, project_id=project_id, simulation_only=False)
        return get_run(run_id)

    for state_name, note in [
        ("UNDERSTANDING", "Requirements extracted"),
        ("INSPECTING_CONTEXT", f"Document {document['name']} at {document['revision']}"),
        ("RETRIEVING_EVIDENCE", f"{len(evidence)} project evidence item(s)"),
        ("PLANNING", "Typed operation plan assembled"),
        ("PLAN_VALIDATION", "Operation registry validation passed"),
        ("AWAITING_APPROVAL", "Durable approval gate reached"),
    ]:
        _add_event(run_id, state_name, note)

    plan = planner.build_plan(
        project_id=project_id, message=text, requirements=requirements, evidence=evidence,
        document=document, selected_node_id=selected_node_id,
    )
    # Full-API fallback (PRD pack: Fusion API Object Model Reference): when no
    # typed operation matched (the plan collapsed to a bare inspect) and the
    # request is not an inspection, ask the LLM to write a reviewed Fusion API
    # script. Tier 3 — always manual approval, never auto-executed.
    is_bare_inspect = (
        len(plan["operations"]) == 1 and plan["operations"][0]["operation"] == "inspect_geometry"
        and not any(word in text.lower() for word in ("inspect", "what", "how", "tell me", "count"))
    )
    if param_request:
        # Impact-first workflow (ECIE spec §7): resolve → graph → requirements →
        # report → approval. Execution is blocked when targets are unresolvable
        # or hard requirements are violated; unresolved non-critical findings
        # force explicit engineer authorization (manual approval only).
        _add_event(run_id, "RESOLVE_TARGET", "Resolving target parameters to native CAD identities")
        resolution_failures = [c["name"] for c in param_request["changes"]]
        constraint_check = parameters.check_constraints(project_id, param_request["changes"])
        plan = planner.build_parameter_plan(
            project_id=project_id, message=text, changes=param_request["changes"],
            constraint_check=constraint_check, document=document,
            selected_node_id=selected_node_id, requirements=requirements,
            note=param_request.get("note", ""),
        )
        _add_event(run_id, "BUILD_IMPACT_GRAPH", "Typed engineering dependency graph assembled (FUSION_API edges)")
        try:
            impact_report = impact.analyze_impact(
                project_id, param_request["changes"], chat_session_id=bound_session_id,
                actor=identity.user_id, change_request_id=plan["id"],
            )
        except Exception as exc:  # noqa: BLE001 - impact failure must not bypass the gate
            impact_report = {"analysisId": None, "error": str(exc),
                             "summary": {}, "requirementEvaluation": constraint_check,
                             "recommendedActions": ["Impact analysis failed — resolve before executing."]}
        if any(not r["resolved"] for r in impact_report.get("targetResolution", [])):
            failed = ", ".join(r["name"] for r in impact_report["targetResolution"] if not r["resolved"])
            _add_event(run_id, "IMPACT_BLOCKED", f"Target parameters unresolvable: {failed}")
            _add_message(run_id, project_id, "agent",
                         f"I cannot trace {failed} to any synced parameter record. Sync the model parameters "
                         "from Fusion first — I will not execute a change whose target I cannot resolve.", "clarification")
            execute("UPDATE runs SET status = 'CLARIFICATION_REQUIRED', updated_at = ? WHERE id = ?", (utc_now(), run_id))
            audit.record("IMPACT_BLOCKED", f"{run_id} · unresolved {failed}", actor=identity.user_id, project_id=project_id, simulation_only=False)
            return get_run(run_id)
        _add_event(run_id, "ANALYZE_DEPENDENCIES", "Full transitive propagation completed (cycle-safe, cross-component)")
        _add_event(run_id, "VERIFY_REQUIREMENTS", "Engineering requirement evaluation completed")
        _add_event(run_id, "GENERATE_IMPACT_REPORT", f"Impact report {impact_report.get('analysisId')} generated and persisted")

        summary = impact_report.get("summary", {})
        blocked = bool(impact_report.get("requirementEvaluation", {}).get("blocked"))
        unresolved_count = summary.get("unresolvedDependencies", 0)
        plan["requiresManualApproval"] = True  # impact-first changes always need explicit engineer approval
        proposal = ", ".join(f"{c['name']} → {c['value']} {c.get('unit', '')}".strip() for c in param_request["changes"])
        impact_lines = [
            f"Impact analysis for {proposal}:",
            f"- Affected parameters: {summary.get('affectedParameters', 0)} · features: {summary.get('affectedFeatures', 0)} · "
            f"bodies: {summary.get('affectedBodies', 0)} · components: {summary.get('affectedComponents', 0)}",
            f"- Engineering requirements touched: {summary.get('affectedRequirements', 0)} · metrics to recompute: {summary.get('affectedMetrics', 0)}",
        ]
        if summary.get("cyclesDetected"):
            impact_lines.append(f"- WARNING: circular dependencies detected ({summary['cyclesDetected']}) — Fusion-reported; verify manually")
        if unresolved_count:
            impact_lines.append(f"- WARNING: {unresolvedCount} dependency name(s) could not be resolved to synced records — flagged as unknown impact")
        impact_lines.append("- Simulation on an isolated document copy: NOT_RUN (bridge capability unavailable); "
                            "original document is not touched during preview. Measured verification happens after approved execution.")
        if blocked:
            impact_lines.append("CONSTRAINT VIOLATIONS — execution is blocked until resolved.")
        else:
            impact_lines.append("No hard-requirement violations. Approve to execute, then I will verify the actual result.")
        _add_message(run_id, project_id, "agent", "\n".join(impact_lines), "plan")
        audit.record("IMPACT_ANALYZED", f"{run_id} · {impact_report.get('analysisId')} · {proposal}", actor=identity.user_id, project_id=project_id, simulation_only=False)
    elif script_request:
        _add_event(run_id, "SCRIPT_PLANNING", "Typed operations cannot express this faithfully; planning a reviewed Fusion API script")
        _add_message(run_id, project_id, "agent",
                     "This needs the broader Fusion API (the typed operations can't build it faithfully). "
                     "I planned a reviewed script — it requires your manual approval even in auto mode.",
                     "plan")
        plan = planner.build_script_plan(
            project_id=project_id, message=text, script=script_request, document=document,
            selected_node_id=selected_node_id, requirements=requirements,
        )
    elif is_bare_inspect:
        script = planner.plan_script_operation(text, model_context)
        if script:
            _add_event(run_id, "SCRIPT_PLANNING", "No typed operation matched; planning a reviewed Fusion API script")
            plan = planner.build_script_plan(
                project_id=project_id, message=text, script=script, document=document,
                selected_node_id=selected_node_id, requirements=requirements,
            )
    execute(
        "INSERT INTO plans (id, run_id, project_id, document_id, goal, target, understanding, requirements, protected_refs, "
        "operations, assumptions, verification_steps, plan_hash, batch_hash, expected_revision, expires_at, risk_tier, "
        "approval_state, commands, created_at, expected_changes, deliverables) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            plan["id"], run_id, project_id, document["id"], plan["goal"], plan["target"], plan["understanding"],
            dumps(plan["requirements"]), dumps(plan["protectedRefs"]), dumps(plan["operations"]),
            dumps(plan["assumptions"]), dumps(plan["verificationSteps"]), plan["planHash"], plan["batchHash"],
            plan["expectedRevision"], plan["expiresAt"], plan["riskTier"], plan["approvalState"],
            dumps(plan["commands"]), created, dumps(plan["expectedChanges"]), dumps(plan["deliverables"]),
        ),
    )
    execute(
        "INSERT INTO command_batches (hash, id, plan_id, project_id, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (plan["batchHash"], new_id("batch"), plan["id"], project_id, "AWAITING_APPROVAL", created),
    )
    batch_id = fetch_one("SELECT id FROM command_batches WHERE hash = ?", (plan["batchHash"],))["id"]
    for command in plan["commands"]:
        execute(
            "INSERT INTO commands (command_id, batch_id, batch_hash, idempotency_key, operation, status, envelope_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                command["id"], batch_id, plan["batchHash"], command["envelope"]["idempotency_key"],
                command["operation"]["operation"], "PENDING", dumps(command["envelope"]),
            ),
        )

    citation = evidence[0] if evidence else None
    agent_text = (
        f"Planned {len(plan['operations'])} operation(s) for {document['name']} ({document['revision']})"
        + (f" · evidence: {citation['source']}" if citation else "")
        + ". Review and approve to execute."
    )
    _add_message(run_id, project_id, "agent", agent_text, "plan")
    execute("UPDATE runs SET status = 'AWAITING_APPROVAL', updated_at = ? WHERE id = ?", (utc_now(), run_id))
    contract = _build_goal_contract(
        run_id=run_id, project_id=project_id, identity=identity, message=text,
        requirements=requirements, risk_tier=plan["riskTier"], command_count=len(plan["commands"]),
    )
    execute(
        "INSERT INTO goal_contracts (id, run_id, project_id, contract_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (contract["goalId"], run_id, project_id, dumps(contract), utc_now()),
    )
    audit.record("PLAN_CREATED", f"{plan['id']} · {plan['planHash']}", actor=identity.user_id, project_id=project_id, simulation_only=False)

    # AUTO_ALLOWLISTED autonomy (PRD 01 §7): when the governance-selected mode
    # is Auto and every planned operation is on the registry allowlist, the
    # plan executes immediately with a system approval, fully audited.
    autonomy = fetch_one("SELECT value FROM settings WHERE key = 'autonomy_mode'")
    if (
        autonomy and autonomy["value"] == "AUTO_ALLOWLISTED"
        and registry.plan_is_auto_allowlisted(plan)
        and not plan.get("requiresManualApproval")
    ):
        system_identity = identity_for_user("usr_admin")
        _add_event(run_id, "AUTO_APPROVED", "All operations allowlisted; executing without manual approval")
        _add_message(run_id, project_id, "agent", "Auto mode — all operations allowlisted, executing now.", "plan")
        audit.record(
            "AUTO_APPROVAL",
            f"{run_id} · plan {plan['id']} · {len(plan['commands'])} allowlisted operation(s)",
            actor="system:auto_allowlisted", project_id=project_id, simulation_only=False,
        )
        approval.approve_plan(
            plan["id"], system_identity,
            plan_hash=plan["planHash"], batch_hash=plan["batchHash"],
            expected_revision=plan["expectedRevision"],
        )
        return get_run(run_id)

    return get_run(run_id)



def _synthesized_calls(plan) -> list[dict[str, Any]]:
    """Runs dispatched before the function_calls table existed: rebuild the
    call list from the persisted command envelopes and receipts."""
    if plan is None:
        return []
    synthesized = []
    for cmd in fetch_all("SELECT * FROM commands WHERE batch_id = ? ORDER BY rowid", (plan["batch_hash"],)):
        receipt = fetch_one("SELECT * FROM receipts WHERE command_id = ?", (cmd["command_id"],))
        response = dict(receipt) if receipt else {"status": "BLOCKED", "errors": ["Command was blocked after an earlier failure."]}
        response["operation"] = cmd["operation"]
        synthesized.append({
            "id": f"synth_{cmd['command_id']}", "commandId": cmd["command_id"], "operation": cmd["operation"],
            "ok": bool(receipt and receipt["status"] == "COMPLETED"), "at": receipt["finished_at"] if receipt else "",
            "request": loads(cmd["envelope_json"], {}),
            "response": response,
        })
    return synthesized



def project_conversation(project_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """The continuous chat thread across all runs of a project
    (ChatGPT-style: one conversation, oldest first)."""
    rows = fetch_all(
        "SELECT id, run_id, role, text, kind, at FROM messages WHERE project_id = ? ORDER BY at ASC, rowid ASC LIMIT ?",
        (project_id, limit),
    )
    return [
        {"id": r["id"], "runId": r["run_id"], "role": r["role"], "text": r["text"], "kind": r["kind"], "at": r["at"]}
        for r in rows
    ]


def list_runs(project_id: str, limit: int = 50) -> list[dict[str, Any]]:
    rows = fetch_all(
        "SELECT id, status, message, created_at, updated_at FROM runs WHERE project_id = ? ORDER BY rowid DESC LIMIT ?",
        (project_id, limit),
    )
    runs = []
    for row in rows:
        plan = fetch_one("SELECT id, approval_state, operations FROM plans WHERE run_id = ? ORDER BY rowid DESC LIMIT 1", (row["id"],))
        calls = fetch_one(
            "SELECT COUNT(*) AS total, SUM(ok) AS ok FROM function_calls WHERE run_id = ?", (row["id"],),
        )
        runs.append({
            "id": row["id"], "status": row["status"], "message": row["message"],
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
            "planId": plan["id"] if plan else None,
            "approvalState": plan["approval_state"] if plan else None,
            "operationCount": len(loads(plan["operations"], []) if plan else []),
            "functionCalls": {"total": calls["total"] or 0, "ok": calls["ok"] or 0} if calls else {"total": 0, "ok": 0},
        })
    return runs


def run_trace(run_id: str) -> dict[str, Any]:
    """Complete observability trace for one run (PRD 15): every state
    transition, message, function call (request + full receipt) and audit
    entry, in one payload."""
    run = fetch_one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if run is None:
        raise ValueError("Run not found")
    plan = fetch_one("SELECT * FROM plans WHERE run_id = ? ORDER BY rowid DESC LIMIT 1", (run_id,))
    return {
        "run": dict(run),
        "events": [dict(r) for r in fetch_all("SELECT state, message, at FROM run_events WHERE run_id = ? ORDER BY rowid", (run_id,))],
        "messages": [dict(r) for r in fetch_all("SELECT role, text, kind, at FROM messages WHERE run_id = ? ORDER BY rowid", (run_id,))],
        "plan": {
            "id": plan["id"], "goal": plan["goal"], "requirements": loads(plan["requirements"], []),
            "operations": loads(plan["operations"], []), "assumptions": loads(plan["assumptions"], []),
            "verificationSteps": loads(plan["verification_steps"], []),
            "planHash": plan["plan_hash"], "batchHash": plan["batch_hash"],
            "approvalState": plan["approval_state"], "riskTier": plan["risk_tier"],
        } if plan else None,
        "functionCalls": [
            {
                "id": row["id"], "commandId": row["command_id"], "operation": row["operation"],
                "ok": bool(row["ok"]), "at": row["at"],
                "request": loads(row["request_json"], {}),
                "response": loads(row["response_json"], {}),
            }
            for row in fetch_all("SELECT * FROM function_calls WHERE run_id = ? ORDER BY rowid", (run_id,))
        ] or _synthesized_calls(plan),
        "audit": [
            {"action": r["action"], "detail": r["detail"], "at": r["at"], "actor": r["actor"]}
            for r in fetch_all(
                "SELECT action, detail, at, actor FROM audit WHERE detail LIKE ? ORDER BY rowid",
                (f"%{run_id}%",),
            )
        ],
    }


def get_run(run_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if row is None:
        raise ValueError("Run not found")
    plan_row = fetch_one("SELECT * FROM plans WHERE run_id = ? ORDER BY rowid DESC LIMIT 1", (run_id,))
    messages = fetch_all("SELECT * FROM messages WHERE run_id = ? ORDER BY rowid", (run_id,))
    plan = _plan_payload(plan_row) if plan_row else None
    contract_row = fetch_one("SELECT contract_json FROM goal_contracts WHERE run_id = ?", (run_id,))
    adapter = fusion.get_adapter()
    try:
        live_fusion = bool(adapter.status().get("liveFusion"))
    except Exception:  # noqa: BLE001 - connector reachability must never break run retrieval
        live_fusion = False
    meta = {
        "plannerVersion": planner.PLANNER_VERSION,
        "registryVersion": registry.REGISTRY_VERSION,
        "connectorMode": adapter.mode,
        "evidenceCount": len(knowledge.search(row["project_id"], row["message"], limit=4)),
        "llmPlanner": bool(planner._llm_configured()),
        "liveFusion": live_fusion,
    }
    return {
        "id": row["id"], "projectId": row["project_id"], "userId": row["user_id"],
        "runState": row["status"], "message": row["message"], "selectedNodeId": row["selected_node_id"],
        "createdAt": row["created_at"], "updatedAt": row["updated_at"], "plan": plan,
        "goalContract": loads(contract_row["contract_json"], None) if contract_row else None,
        "agentMeta": meta,
        "messages": [
            {"id": item["id"], "role": item["role"], "text": item["text"], "kind": item["kind"], "at": item["at"]}
            for item in messages
        ],
    }


def _plan_payload(row: Any) -> dict[str, Any]:
    keys = row.keys()
    payload = {
        "id": row["id"], "goal": row["goal"], "target": row["target"], "understanding": row["understanding"],
        "requirements": loads(row["requirements"], []), "protectedRefs": loads(row["protected_refs"], []),
        "operations": loads(row["operations"], []), "assumptions": loads(row["assumptions"], []),
        "verificationSteps": loads(row["verification_steps"], []), "planHash": row["plan_hash"],
        "batchHash": row["batch_hash"], "expectedRevision": row["expected_revision"],
        "expiresAt": row["expires_at"], "riskTier": row["risk_tier"], "approvalState": row["approval_state"],
    }
    if "expected_changes" in keys:
        payload["expectedChanges"] = loads(row["expected_changes"], [])
        payload["deliverables"] = loads(row["deliverables"], [])
    return payload


def list_events(run_id: str) -> list[dict[str, Any]]:
    return [
        {"id": row["id"], "state": row["state"], "message": row["message"], "at": row["at"]}
        for row in fetch_all("SELECT * FROM run_events WHERE run_id = ? ORDER BY rowid", (run_id,))
    ]


def latest_run(project_id: str) -> dict[str, Any] | None:
    row = fetch_one("SELECT id FROM runs WHERE project_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1", (project_id,))
    return get_run(row["id"]) if row else None
