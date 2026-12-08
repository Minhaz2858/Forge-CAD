# PRD 05 --- Design Options, Verification, Revisions and Recovery

## 1. Objective

Enable engineers to explore alternatives and compare them using grounded
geometry, requirements, measurements and clearly labelled estimates.
Provide evidence of what changed and what was checked.

## 2. Option workflow

1.  Capture objective and constraints.
2.  Inspect current CAD context.
3.  Retrieve relevant project evidence.
4.  Identify protected interfaces and requirements.
5.  Generate a bounded set of alternatives.
6.  Explain each approach.
7.  Identify required CAD operations.
8.  Record feasibility, assumptions and unknowns.
9.  Present alternatives.
10. Generate an execution plan only after engineer selection.

## 3. Option schema

Each option contains ID/name, description, target components, proposed
geometry changes, rationale, requirements addressed, assumptions, risks,
manufacturing implications, evidence, CAD feasibility, verification plan
and measured/estimated properties with provenance.

## 4. Comparison dimensions

Potential metrics: mass, volume, stiffness, strength/stress, deflection,
cost, material, manufacturing process, assembly complexity, packaging,
serviceability and interface preservation.

Never show a metric unless measured, sourced or labelled estimate.
Unknown is `NOT_ASSESSED`, not zero.

Weights for option scoring must be set or approved by the engineer.
Example weights are not universal automotive priorities.

## 5. Option UX

Side-by-side cards, 3D preview, change summary, measured/estimated
indicators, requirement coverage, unknowns, evidence,
select/revise/reject actions.

## 6. Verification categories

### Geometry

Body validity, solid/surface status, feature regeneration, timeline
health, expected features and unexpected body count changes.

### Assembly

Component/occurrence structure, joint health, interference, clearance
where supported, protected interface references and placement changes.

### Physical properties

Mass, volume, center of gravity, bounding box and material assignment
where available.

### CAE / engineering

Stress, deflection, fatigue, modal, thermal and other solver-dependent
checks. These require a real solver, materials, loads, boundary
conditions, mesh settings and acceptance criteria. Agent must not infer
structural validation from geometry checks.

### Manufacturing

Minimum wall thickness, tool access, draft, bend constraints,
machining/casting rules and joining constraints. Checks must be tied to
explicit rules and process assumptions.

## 7. Check status vocabulary

Use only: `PASSED`, `FAILED`, `WARNING`, `NOT_RUN`, `NOT_SUPPORTED`,
`BLOCKED`, `INCONCLUSIVE`.

Missing results never appear as passed.

## 8. Baseline and candidate

Before edits capture baseline document/revision, targets, available
mass/volume, relationships, protected interfaces and existing feature
health. After edits capture the same and calculate differences.

## 9. Revision lifecycle

`WORKING`, `PENDING_REVIEW`, `ACCEPTED`, `REJECTED`, `SUPERSEDED`,
`RESTORED`.

Every revision links to parent, command batch, agent run, approval,
execution receipt, verification report and changed entities.

## 10. Recovery

Before high-impact edits create checkpoint/recovery path. If execution
partially fails: stop, inspect actual Fusion state, compare execution
journal, determine completed operations, do not blindly replay, present
recovery options and require approval for recovery writes.

Do not assume multi-step CAD batches are atomic.

## 11. Acceptance criteria

-   At least two distinct conceptual options for supported tasks.
-   Assumptions and protected interfaces are explicit.
-   Comparison distinguishes measured, estimated and unavailable values.
-   Engineer selects option before execution plan.
-   No option executes without approval.
-   Every write has baseline and result record.
-   Geometry health is inspected after writes.
-   CAE is not implied without solver output.
-   Revision compare identifies changed components/features.
-   Recovery avoids duplicate operations.
