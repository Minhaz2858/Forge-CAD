# PRD 01 --- Conversational CAD Agent

## 1. Objective

Translate natural-language engineering requests into grounded,
structured, executable CAD plans.

## 2. Architecture decision

**MVP: one LangGraph orchestrator with deterministic nodes, bounded LLM
decisions and specialist tools.** Do not implement a free-form
multi-agent swarm initially. Specialist capabilities can be graph nodes
or services: intent interpreter, CAD analyst, knowledge retriever,
design planner, command planner, verification planner and report
generator.

## 3. Inputs

-   User message and conversation history.
-   Project ID and permissions.
-   Active Fusion session/document identity.
-   Selected component/occurrence/face reference.
-   CAD context snapshot.
-   Retrieved project resources.
-   Autonomy mode.
-   Current plan and revision state.

## 4. Outputs

-   Conversational response or clarification question.
-   Structured requirements.
-   CAD inspection request.
-   Evidence list with source/page/sheet/section.
-   Design plan and command plan.
-   Approval request.
-   Command batch.
-   Execution summary and verification summary.
-   Explicit limitations.

## 5. Run states

`RECEIVED`, `UNDERSTANDING`, `INSPECTING_CONTEXT`,
`RETRIEVING_EVIDENCE`, `CLARIFICATION_REQUIRED`, `PLANNING`,
`PLAN_VALIDATION`, `AWAITING_APPROVAL`, `APPROVED`, `EXECUTING`,
`EXECUTION_FAILED`, `VERIFYING`, `REVIEW_REQUIRED`, `COMPLETED`,
`CANCELLED`.

Persist every transition.

## 6. Requirements extraction

Extract: - Target part/component/assembly. - Objective. - Required
geometry. - Dimensions and units. - Material. - Manufacturing process if
specified. - Protected interfaces/datums. - Constraints/tolerances. -
Performance targets. - Exclusions. - Evidence references. - Unknowns and
assumptions.

Each requirement has ID, type, value/unit where structured, source,
status, mandatory flag and confirmation requirement.

Do not convert ambiguous language into fabricated dimensions.

## 7. Clarification

Ask when missing information materially affects geometry, target
selection, units, interfaces, feasibility or performance constraints. Do
not ask for information already available in CAD or project documents.
Keep questions focused.

## 8. Planning

Before every write, create a plan containing: - Goal and target
entities. - Current model understanding. - Requirements and protected
references. - Proposed operations and dependencies. - Expected
changes. - Risks and assumptions. - Verification steps. - Required
approvals. - Deliverables.

The plan must be understandable to a mechanical design engineer.

## 9. Reasoning pattern

Use bounded inspect → decide → tool → observe loops (ReAct-style). Use
plan-first/ReWOO-like scheduling selectively for predictable read-only
tasks. Never use a precomputed plan to bypass post-operation inspection.
Cap tool calls and loops. Present concise rationale, evidence and
actions, not private reasoning traces.

## 10. Tool groups

-   Project: metadata and resource listing.
-   Knowledge: search requirements, reports, drawings and BOM.
-   CAD read: inspect document, components, feature history, parameters,
    joints.
-   CAD analysis: measure, mass properties, interference.
-   CAD write: create sketch/features, modify supported geometry.
-   Workflow: approval, dispatch, verification.
-   Revision: checkpoint, save, compare.

Agent can only call registered tools with typed schemas.

## 11. Write preconditions

A write tool may be dispatched only when: - User and project are
authorized. - Target is resolved. - Preconditions pass. - Plan is
approved. - Command is valid for current revision. - Desktop connector
is connected and ready.

## 12. Approval integrity

Approval must bind to exact plan hash, command batch hash, project,
document, expected revision and target entities. Any material change
invalidates approval.

## 13. Memory scopes

-   Conversation memory: current task.
-   Project memory: approved design decisions and project-specific
    context.
-   Organization memory: approved shared standards/templates.
-   Execution history: actual tool actions/outcomes.

Do not store every message as durable memory. Preserve provenance and
permissions. Never leak memory between projects.

## 14. Failure behavior

On tool failure: - Preserve command ID and receipt. - Never claim
success. - Determine whether model may have partially changed. - Inspect
actual state before retry. - Retry only when safe and idempotent. - Ask
engineer if recovery is ambiguous. - Report the error and recovery plan.

## 15. Acceptance criteria

-   Supported text-to-CAD request becomes structured requirements.
-   Agent asks for missing critical details.
-   Agent inspects Fusion before editing an existing component.
-   Plan identifies target, operations, assumptions and checks.
-   Ask-before-edits blocks writes until approval.
-   Stale document/revision invalidates plan.
-   Agent reports actual results only.
-   Checks are labelled passed, failed, not-run, unsupported or
    inconclusive.
-   Run is traceable to model version, tools and evidence.
