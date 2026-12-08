# PRD 10 — Loop Engineering and Agent Harness

**Version:** 2.0  
**Status:** Required architecture for coding-agent and CAD-agent loops  
**Primary research:** IBM, *What is Loop Engineering?* (17 July 2026) — https://www.ibm.com/think/topics/loop-engineering

## 1. Purpose

Forge CAD must implement bounded, persistent, verifiable agent loops rather than rely on repeated user prompting. This specification applies to two distinct loops:

1. **Software delivery loop:** WorkBuddy or another coding agent implements Forge CAD features, runs checks, diagnoses failures and iterates.
2. **CAD engineering loop:** Forge CAD interprets engineering intent, plans a model change, executes approved native Fusion operations, observes the resulting model and adjusts the design when appropriate.

The loops share goal/action/observation/adjustment principles, but their permissions, tools, verifiers and risk policies are different. A passing software test does not prove that a CAD design is mechanically safe.

## 2. Research basis

IBM describes the core cycle as **Goal → Action → Observation → Adjustment**. A useful loop needs specific goals and verifiable stopping criteria. IBM also identifies supporting components: scheduling/automation, hooks, context engineering, tool access, worktrees, skills, subagents and a persistent state or “spine”. IBM recommends maker/checker separation and stresses that human review remains necessary to prevent unverified code, comprehension debt and intent debt.

Source: https://www.ibm.com/think/topics/loop-engineering

## 3. Functional requirements

### LOOP-001 — Explicit goal contract
Every run must start with a machine-readable goal contract containing:
- `goal_id`, project/repository, requester and run ID.
- User-visible goal and scoped subtask.
- In-scope and out-of-scope files, components, tools and systems.
- Requirement IDs and acceptance criteria.
- Risk tier and permitted autonomy.
- Required evidence and verification methods.
- Iteration, time, token/cost and tool-call budgets.
- Stop conditions and escalation conditions.

### LOOP-002 — Action boundary
Each iteration performs one bounded action or a small dependency-cohesive action batch. Actions must use registered tools, validated code operations or typed CAD commands. No free-form model output is directly executed as shell, Python or Fusion API code.

### LOOP-003 — Independent observation
Observe the real effect of an action using an independent mechanism where practical: tests, static analysis, schema validation, diff inspection, Fusion document inspection, feature health, geometry checks, retrieval evaluation or human review. Do not treat the acting model's claim as proof.

### LOOP-004 — Classified adjustment
Classify observations as `PASS`, `FAIL`, `WARNING`, `BLOCKED`, `INCONCLUSIVE` or `NOT_RUN`. On failure, identify the failing requirement, root-cause category, safe next action and whether a retry is permitted.

### LOOP-005 — Bounded iteration
Every loop has maximum iterations, wall-clock time, model/tool budget, repeated-action detection and a no-progress threshold. Stop and escalate if a hard limit is reached. Never create an unbounded recursive agent loop.

### LOOP-006 — Persistent spine
Persist state across sessions and restarts. The minimum coding-agent spine is:
- `WORKSPACE_STATE.md`: current milestone, branch, environment, last verified state.
- `TASKS.md`: ordered tasks with requirement IDs and status.
- `DECISIONS.md`: accepted product/architecture decisions.
- `FAILED_APPROACHES.md`: failed attempts and evidence, to avoid repeating them.
- `IMPLEMENTATION_LOG.md`: iteration-level actions, observations and outcomes.
- `docs/adr/`: Architecture Decision Records.

The CAD-agent spine is stored in the application database and includes design intent, requirements, selected option, plan hash, command history, model revision, receipts and verification results.

### LOOP-007 — Context engineering
Build a small task-specific context bundle rather than loading every file on every turn. Include, in priority order:
1. Goal contract and current task.
2. Root `AGENTS.md` and relevant skill.
3. Relevant PRD sections and accepted ADRs.
4. Current code/API schemas and test results.
5. Relevant source references and exact evidence.
6. Compressed prior iteration summary and known failures.

Exclude unrelated projects, secrets, stale documents and unnecessary raw CAD payloads. Keep provenance for retrieved facts.

### LOOP-008 — Hooks and automated gates
Provide pre/post hooks for:
- Before tool invocation: permission, schema, scope and risk checks.
- Before file edits: repository scope and protected-file check.
- Before commit: formatting, lint, tests, secret scan and diff review.
- Before CAD write: current document/revision, target re-resolution, plan approval and command validation.
- After CAD write: receipt, recompute, feature health and postcondition checks.
- Before release: maker/checker review, regression suite and human approval.

Hooks enforce deterministic policy; do not delegate authorization to an LLM.

### LOOP-009 — Worktree isolation
Parallel coding tasks may use separate Git branches/worktrees only when tasks have disjoint ownership or stable interfaces. Each worker must declare files it owns, expected outputs and tests. Integration occurs only after tests and review. Never allow parallel agents to write to the same Fusion document in MVP.

### LOOP-010 — Skills
Store reusable workflow instructions as version-controlled skill folders. A skill must define its purpose, when to use it, required inputs, allowed tools, procedure, validation, failure behavior and output format. Skills are instructions, not trusted executable code. Review and pin third-party skills before enabling them.

### LOOP-011 — Maker/checker
The maker implements a change. The checker receives the requirement, diff/command receipt and verification evidence, but must not simply trust the maker's summary. Checker reports defects and evidence. A human remains responsible for acceptance of high-impact changes and production release.

### LOOP-012 — Human gates
Pause for approval before irreversible, high-risk or externally consequential actions. For CAD, approval binds to project, document, expected revision, selected targets, plan hash and command-batch hash. A modified plan requires new approval.

## 4. Software delivery loop algorithm

```text
load persistent spine
read goal contract
while not terminal:
    verify budget and iteration limits
    assemble scoped context
    select next smallest task whose dependencies are satisfied
    validate tool permissions and file scope
    perform one bounded implementation action
    run the task's deterministic checks
    collect diff, test output, errors and requirement coverage
    classify observation
    if all required acceptance criteria pass:
        request maker/checker review
        if review passes and human gate is satisfied:
            mark task complete; update spine; continue or finish
    else:
        classify root cause
        record failed approach and evidence
        choose a bounded correction or escalate
    detect repeated tool/action signatures and no-progress loops
    persist state before next iteration
stop only on verified completion, explicit cancellation, or safe escalation
```

## 5. CAD engineering loop algorithm

```text
capture user goal and active Fusion context
extract structured requirements and units
inspect target model and retrieve project evidence
ask for missing critical information
construct candidate design plan and dependency DAG
validate plan, target references, risk and preconditions
pause for approval when required
for each approved command in dependency order:
    revalidate document, revision and target
    dispatch typed operation to Fusion add-in
    observe actual command receipt and model state
    recompute and run operation postconditions
    if a failure occurs:
        stop dependent commands
        inspect partial model state
        determine safe recovery; never blindly replay
run independent geometry/assembly checks
compare candidate to baseline and requirements
if checks pass and no unresolved high-risk issue:
    present result for engineer acceptance
else:
    propose a bounded correction plan and request approval
```

## 6. Stop and escalation rules

Stop successfully only when every mandatory acceptance criterion is backed by evidence and all required reviewers have accepted. Stop unsuccessfully when the iteration/time/cost budget is reached, the same failing action repeats without new evidence, the target becomes ambiguous, the model revision changes unexpectedly, authorization is lost, a critical verification is unsupported, or the next action is destructive/irreversible without approval.

Never relabel `NOT_RUN`, `NOT_SUPPORTED` or `INCONCLUSIVE` as `PASSED`.

## 7. Acceptance criteria

- Every run has a goal contract, budget and stop conditions.
- Every iteration has action, observation and adjustment records.
- State survives process restart and can resume without duplicating side effects.
- Repeated failing actions are detected.
- Hooks block unauthorized writes independently of model output.
- Maker/checker review is recorded.
- Worktrees isolate parallel coding changes.
- CAD write loops stop on stale context and partial failure.
- A human can inspect the full run history and approve/reject high-impact work.

## 8. IBM source mapping

| IBM loop concept | Forge CAD implementation |
|---|---|
| Goal | Goal contract + acceptance criteria |
| Action | Registered coding tools / typed CAD operations |
| Observation | CI tests / Fusion inspection / geometry verification |
| Adjustment | Classified repair plan and bounded retry |
| Scheduling | CI triggers, scheduled maintenance jobs where appropriate |
| Hooks | Policy, lint, test, approval and postcondition hooks |
| Context engineering | Scoped task context bundle |
| Tool access | Allowlisted tools and APIs; optional MCP adapter |
| Worktrees | Isolated coding branches; no concurrent CAD writes |
| Skills | Versioned task-specific agent instructions |
| Subagents | Research, maker, checker and test specialists where useful |
| Spine | Persistent project state, decisions, tasks and run ledger |
