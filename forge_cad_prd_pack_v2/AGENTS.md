# Instructions for AI Coding Agents --- Forge CAD

You are implementing Forge CAD, a conversational engineering workspace
connected to Autodesk Fusion 360 Desktop.

## Read first

Read `README.md`, the relevant PRDs,
`07_TECHNICAL_ARCHITECTURE_AND_API.md` and `08_IMPLEMENTATION_PLAN.md`.

## Product truth

Forge CAD is text-to-CAD and conversational CAD for complex R&D design
work. It must create and modify actual native CAD models through a
controlled Fusion Desktop integration. A web mock is not live CAD
execution.

## Non-negotiable rules

1.  Fusion is the source of truth for native geometry.
2.  Never claim an operation occurred without a Fusion execution
    receipt.
3.  Never claim verification passed unless the check actually ran and
    returned pass.
4.  Never execute arbitrary LLM-generated Python or shell commands
    inside Fusion.
5.  All CAD writes use versioned typed operations from an allowlisted
    registry.
6.  Validate project, user, device, document, revision, target and
    approval before writes.
7.  Fusion API work runs in the correct Fusion application context; use
    safe event/queue handoff from background work.
8.  Never serialize live Fusion API objects; use DTOs and references.
9.  Do not blindly retry uncertain write operations.
10. Preserve command IDs, idempotency keys, receipts and audit records.
11. Keep project resources, conversations and memory isolated by
    permissions.
12. Every engineering quantity includes units.
13. Distinguish component definitions from occurrence instances.
14. Do not assume imported STEP files have native parametric history.
15. Separate geometry checks from CAE/engineering validation.
16. Ask when target references or critical dimensions are ambiguous.
17. Do not create multi-agent swarm unless PRD change is approved.
18. Do not add Temporal, A2A, Agent Lightning or another CAD kernel
    without an ADR and accepted use case.

## Coding workflow

For each task: - Identify requirement IDs and acceptance criteria. -
Inspect current code. - Propose smallest implementation plan. -
Implement one vertical slice. - Add unit/integration tests. - Run tests
and report exact results. - Update contracts/docs if changed. - List
limitations and manual Fusion test steps. - Do not silently change
architecture decisions.

## Quality

Use Python type hints, Pydantic contracts, strict TypeScript types,
explicit error codes, structured logging, tests for permission
failures/stale revisions/duplicate commands, no hardcoded credentials,
no secrets in frontend, no fabricated demo metrics.

## Completion report

Report: changes, requirements satisfied, files changed, tests/results,
remaining gaps, and manual Fusion validation steps.


## Loop engineering requirements

Follow `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md` and `skills/loop-engineering/SKILL.md` for every multi-step task.

- Every task starts with a goal contract and testable acceptance criteria.
- Work in bounded Goal → Action → Observation → Adjustment iterations.
- Observe actual test/tool/Fusion output; model self-report is not evidence.
- Enforce iteration, time, cost and tool-call budgets.
- Detect repeated failing actions and stop/escalate rather than loop forever.
- Persist progress in `WORKSPACE_STATE.md`, `TASKS.md`, `IMPLEMENTATION_LOG.md` and `FAILED_APPROACHES.md`.
- Use hooks for permission, schema, test, pre-commit and CAD postcondition gates.
- Use isolated worktrees for parallel code tasks; do not run concurrent writes against one Fusion document.
- Use a maker/checker review. Humans remain accountable for high-impact and release decisions.

## Fusion-specific implementation requirements

Follow `12_FUSION_API_IMPLEMENTATION_GUIDE.md`, `11_ALGORITHMS_AND_ENGINEERING_METHODS.md` and `14_API_CONTRACTS_AND_SCHEMAS.md`.

- Verify Fusion API calls against Autodesk's current official reference; never invent method names.
- Detect Hybrid / Part / Assembly design intent before offering or executing an operation.
- Normalize units using Fusion UnitsManager; Design API internal units are cm, rad and kg.
- Treat entity tokens as resolution hints; resolve with `findEntityByToken`, handle multiple matches and revalidate after topology changes.
- Keep Fusion API calls on the Fusion main thread; use custom-event handoff from worker threads.
- Keep component definitions and occurrence instances distinct.
- Persist command receipt and inspect actual model state before reporting success.
- Never blindly replay a write after timeout or disconnect.
- Run geometry checks and report CAE as NOT_RUN / NOT_SUPPORTED unless a real solver ran.

## WorkBuddy compatibility

`WORKBUDDY.md` is the portable bootstrap file. Load it with this file, README, current spine files and the relevant skill. If WorkBuddy uses a different project instruction filename, copy the short bootstrap content into its project-level instruction setting; do not assume an undocumented integration exists.
