# PRD 17 — Research Library and Architecture Decision Register

**Research snapshot:** 4 December 2026. Check vendor documentation again before implementation because API and protocol pages can change.

## 1. Loop engineering and agent harness

### IBM — Loop Engineering
https://www.ibm.com/think/topics/loop-engineering

Key concepts: Goal → Action → Observation → Adjustment; explicit measurable stopping criteria; hooks; context engineering; tool access; worktrees; skills; subagents; persistent spine; maker/checker; human review. Forge application is specified in `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md`.

### LangGraph — Persistence
https://langchain-ai.github.io/langgraph/cloud/concepts/threads/

Checkpointers preserve thread-scoped graph state for conversation continuity, interruption, recovery and time travel. Stores support longer-lived application-defined memory. Forge should use persistent graph checkpoints for run recovery and a separately permissioned project knowledge store for durable engineering decisions.

### LangGraph — Interrupts / human-in-the-loop
https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/

Interrupts pause graph execution and wait for external input; a checkpointer and stable thread ID allow the same run to resume. Forge can use this for approval pauses, but the approval authorization itself must still be enforced by Forge backend policy.

### OpenAI Agents SDK — Guardrails and human review (alternative reference)
https://developers.openai.com/api/docs/guides/agents/guardrails-approvals

Shows input/output/tool guardrails and pausing runs for human review. This is a useful implementation pattern, not a decision to replace the selected LangGraph orchestrator.

### OpenAI Agents SDK — Tracing (alternative reference)
https://developers.openai.com/api/docs/guides/agents/integrations-observability

Shows structured traces for model calls, tool calls, handoffs, guardrails and custom spans. Forge should trace the complete request-to-verification workflow regardless of chosen SDK.

## 2. Autodesk Fusion API — primary engineering authority

### User Manual index
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/UserManualIndex_UM.htm

Includes API basics, scripts/add-ins, units, document/assembly structure, solids/surfaces, design intent, commands, events, selection filters and separate-thread guidance.

### Python Add-in Template
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/PythonTemplate_UM.htm

Use the current add-in template and lifecycle/event-handler patterns rather than inventing an add-in structure.

### Working in a Separate Thread
https://autodeskfusion360.github.io/FusionAPIReference/Fusion_API_Documentation/files/Threading_UM.htm

Fusion API work belongs in the main Fusion thread. Worker threads should perform non-Fusion work and communicate back through custom events.

### Application custom event
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/core_Application_fireCustomEvent.htm

Custom events are queued and handled in the main thread when Fusion is idle.

### Design intent and design types
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/DesignIntent_UM.htm

Hybrid, Part and Assembly designs have different modeling and assembly capabilities. Capability detection is mandatory before operations.

### Component, occurrence, proxy model
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ComponentsProxies_UM.htm

Understand document/component/occurrence/proxy relationships. Do not confuse a shared component definition with an individual occurrence instance.

### Units
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm

Design API internal units are centimetres, radians and kilograms. Use `UnitsManager` for parsing/formatting.

### Entity tokens
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Design_findEntityByToken.htm
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_findEntityByToken.htm

Tokens can change as strings over time and may resolve to multiple entities after topology changes. Resolve and revalidate; do not compare raw token strings as identities.

### Feature health and timeline
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Feature_healthState.htm
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_TimelineObject.htm

Inspect feature health and timeline state after modifications.

### Physical properties and interference
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_PhysicalProperties.htm
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_createInterferenceInput.htm

Use actual Fusion API measurements and supported interference checks. These do not constitute CAE validation.

## 3. Agent security and tool protocols

### OWASP AI Agent Security Cheat Sheet
https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html

Key controls: least-privilege tools; input validation and prompt-injection defenses; isolated memory; human-in-the-loop; output validation; monitoring; secure multi-agent communication; data protection; adversarial testing; third-party skill review.

### OWASP Top 10 for LLM Applications
https://owasp.org/www-project-top-10-for-large-language-model-applications/

Use as a security taxonomy for prompt injection, insecure output handling, excessive agency, sensitive information disclosure and related risks.

### Model Context Protocol
https://modelcontextprotocol.io/specification

MCP standardizes tool/context interfaces. Use only as an optional adapter for tool discovery and invocation. It is not a substitute for Forge authorization, CAD command validation, workflow state or human approval.

## 4. Retrieval and evaluation

### Ragas metrics
https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/

Useful metrics include context precision/recall, faithfulness, response relevance, tool-call accuracy and agent goal accuracy. Use them as diagnostic metrics with labelled datasets and human calibration.

## 5. Geometry kernel reference

### Open CASCADE BRepCheck_Analyzer
https://github.com/Open-Cascade-SAS/OCCT/blob/master/src/ModelingAlgorithms/TKTopAlgo/BRepCheck/BRepCheck_Analyzer.hxx

Provides a reference for B-rep topology and edge parameterization validity checks. It does not mean Forge should embed Open CASCADE into Fusion; Autodesk Fusion remains the execution/geometry authority for this product unless an ADR approves another kernel.

## 6. Architecture decisions

| ID | Decision | Reason | Status |
|---|---|---|---|
| ADR-001 | One LangGraph orchestrator with specialist nodes/tools | Durable state, deterministic control and fewer coordination failures | Proposed baseline |
| ADR-002 | Fusion Desktop is first CAD execution target | Native editable geometry and live document context | Product decision |
| ADR-003 | LLM cannot execute arbitrary Fusion code | Typed operations, policy validation and deterministic receipts | Mandatory |
| ADR-004 | Ask-before-edits default | Engineering write operations require human control | Mandatory |
| ADR-005 | MCP is optional adapter only | Protocol is not workflow or authorization engine | Proposed |
| ADR-006 | A2A and free-form multi-agent swarm deferred | No demonstrated MVP need; avoid agent sprawl | Deferred |
| ADR-007 | RL/Agent Lightning deferred | Need reliable verifiers and labelled outcome data first | Deferred |
| ADR-008 | Use Autodesk Fusion API as CAD source of truth | Avoid duplicate kernel semantics and unverified translation | Product decision |
| ADR-009 | WorkBuddy compatibility through portable docs/skills | Avoid dependence on one assistant's proprietary format | Proposed |

## 7. Source quality note

Autodesk official API documentation is the implementation authority for Fusion. IBM/OWASP/LangGraph/MCP/Ragas pages inform agent architecture, safety and evaluation. Open CASCADE is a conceptual geometry-validation reference only. Framework tutorials are examples, not mandatory dependencies. Verify current versions and API availability at implementation time.
