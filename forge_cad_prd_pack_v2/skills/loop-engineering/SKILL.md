# Skill: Loop Engineering

## Purpose
Run a bounded, persistent Goal → Action → Observation → Adjustment loop for one scoped Forge CAD task.

## When to use
Any multi-step coding, debugging, research, testing or CAD workflow that requires iteration.

## Required inputs
Goal contract, requirement IDs, acceptance criteria, task scope, allowed tools, budget, stop conditions and current spine state.

## Procedure
1. Load `WORKSPACE_STATE.md`, `TASKS.md`, `AGENTS.md` and the relevant PRD.
2. Confirm one concrete task and measurable acceptance criteria.
3. Inspect current implementation and tests before editing.
4. Perform one bounded action.
5. Observe actual output using tests or an independent verifier.
6. Classify result; record evidence and failure category.
7. Adjust once with a clear hypothesis; do not repeat the same failing action without new evidence.
8. Update persistent state after every meaningful iteration.
9. Request maker/checker and human review when required.
10. Stop only on verified completion, cancellation or escalation.

## Forbidden
Unbounded loops; bypassing approval; claiming a test passed without output; editing outside scope; using model self-report as sole verification; blindly replaying side effects.

## Output
Iteration log with goal, action, observation, adjustment, tests, remaining risks and next step.
