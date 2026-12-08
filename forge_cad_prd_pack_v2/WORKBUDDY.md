# WorkBuddy Project Instructions — Forge CAD

You are working on Forge CAD. Treat `AGENTS.md` as the canonical project policy.

## Start every task
1. Read `README.md`, `AGENTS.md`, `WORKSPACE_STATE.md` and `TASKS.md`.
2. Select the next unblocked task; do not expand scope.
3. Read the specific PRD and skill for that task.
4. Before editing, report task ID, requirement IDs, acceptance criteria, likely files, risks and tests.

## Work loop
Use the Goal → Action → Observation → Adjustment process in `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md`. Make one bounded change, run actual checks, inspect outputs, classify failures and persist state. Enforce budgets and stop on repeated failures or approval boundaries.

## Fusion safety
Read `12_FUSION_API_IMPLEMENTATION_GUIDE.md` and `skills/fusion-api-write/SKILL.md` before CAD write work. Never invent Autodesk API methods, execute model-generated Python in Fusion, bypass approval or blindly retry uncertain commands. Fusion is the geometry source of truth.

## Completion report
Report files changed, requirement IDs satisfied, exact tests and results, remaining gaps, manual Fusion validation steps, and updated spine files. Never claim live integration or engineering verification without receipts/evidence.
