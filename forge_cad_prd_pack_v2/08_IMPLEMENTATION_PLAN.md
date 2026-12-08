# Implementation Plan --- Vibe-Coding Sequence

## 1. Strategy

Build vertical slices that prove the real workflow. Do not build all
screens, agents and CAD operations in parallel.

For each milestone require scope, PRD references, demo scenario,
automated tests, acceptance checklist, known limitations and ADRs for
material changes.

## 2. Milestone 0 --- Repository foundation

-   Monorepo and frontend/backend skeleton.
-   Environment configuration.
-   Database migrations.
-   Auth stub for local development.
-   Logging/error conventions.
-   CI test commands.
-   PRD docs under `/docs/prd`.

## 3. Milestone 1 --- Read-only Fusion connection

Relevant: connector, execution, architecture PRDs. - Persistent Fusion
Python add-in. - Local desktop service. - Authenticated outbound
WebSocket. - Local IPC. - Fusion status and active document detection. -
Read-only assembly inspection. - Component/occurrence DTOs. -
Feature/parameter metadata where available. - Web connection status.

Demo: open representative EV rear subframe in Fusion, connect Forge, ask
"Explain this assembly", show actual component tree and metadata.

Acceptance: no model writes. Every CAD fact comes from connected
document or is labelled unavailable.

## 4. Milestone 2 --- Project and resource foundation

-   Multiple projects and membership.
-   Upload and store files.
-   PDF/spreadsheet extraction.
-   Project-scoped search.
-   Citations with page/sheet references.

Demo: upload report and BOM to project A and prove project B cannot
retrieve them.

## 5. Milestone 3 --- Conversational inspection agent

-   LangGraph workflow.
-   Intent parsing.
-   CAD inspection tools.
-   Project retrieval.
-   Clarification.
-   Evidence-backed responses.
-   Run persistence and traces.

Demo: ask what would be affected by modifying rear crossmember; agent
inspects assembly graph and cites requirements.

## 6. Milestone 4 --- First text-to-CAD generation

Start with bounded parts: plate, hole pattern, extruded bracket,
fillet/chamfer, simple rib, parameter update.

Deliver operation registry, schemas, plan card, approval, command queue,
native Fusion execution, receipt and basic geometry validation.

Demo: "Create a 250 by 120 mm plate, 8 mm thick, with four holes." Agent
asks for missing hole details, presents plan, waits for approval and
creates native parametric model.

## 7. Milestone 5 --- Existing model modification

Deliver target resolution, occurrence/component distinction, reference
re-resolution, revision fingerprint, checkpoint/recovery, supported
feature modification and STEP limitation handling.

Demo: select one crossmember occurrence, request two ribs, verify
unrelated assembly components remain unchanged.

## 8. Milestone 6 --- Design options and engineering review

Deliver alternatives, side-by-side comparison, measured/estimated
labels, protected interface tracking, mass/geometry comparison and
accept/reject flow.

## 9. Milestone 7 --- Verification and enterprise hardening

Deliver geometry verification, interference/clearance where supported,
revision comparison, audit export, device management, security review
and benchmark dashboard.

CAE integration is separate and requires a defined solver and validated
analysis setup.

## 10. Coding-agent workflow

1.  Read relevant PRD and architecture docs.
2.  List requirement IDs and acceptance criteria.
3.  Inspect repository before editing.
4.  Propose a small plan.
5.  Implement smallest vertical slice.
6.  Add tests.
7.  Run tests and report exact results.
8.  Update docs/contracts if changed.
9.  Do not invent Autodesk API methods; consult current Autodesk
    documentation.
10. Do not silently replace framework or contracts.
11. Never execute arbitrary LLM-generated code in Fusion.
12. Never report mocked behavior as live integration.

## 11. Definition of done

Acceptance criteria pass; tests exist; errors/empty states handled;
permissions enforced; logs/traces added; docs updated; demo data
labelled; no unsupported capability represented as implemented.


## 12. Mandatory loop-engineering delivery process

For every milestone, the coding agent must create a goal contract with scope, requirement IDs, acceptance tests, budget and stop conditions. Work in bounded Goal → Action → Observation → Adjustment iterations. Persist the run in `WORKSPACE_STATE.md`, `TASKS.md`, `IMPLEMENTATION_LOG.md` and `FAILED_APPROACHES.md`. Use independent test output as evidence and a maker/checker review before merge. Stop on repeated failure, stale context, exhausted budget or a human approval boundary.

## 13. Additional implementation gates

- Before Fusion write operations, validate design type, units, document/revision, target resolution and approval.
- Implement entity token re-resolution and multiple-match handling before editing selected faces/edges.
- Add explicit API schema versions and command receipts before expanding the operation library.
- Build the CAD fixture library and negative tests before claiming supported text-to-CAD completion.
- Add security tests for document prompt injection, MCP/tool poisoning, project isolation and unbounded loops.
- Do not start reinforcement learning until labelled run data and reliable verifiers exist.
