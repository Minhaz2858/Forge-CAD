# PRD 03 --- CAD Execution Engine

## 1. Objective

Translate validated engineering plans into deterministic, typed, native
Fusion API operations that create or modify editable CAD geometry.

## 2. Non-negotiable rule

The LLM never executes arbitrary generated code against Fusion. It
selects and parameterizes registered operations; the CAD execution
engine validates and executes them.

## 3. Layers

1.  Natural-language intent.
2.  Structured engineering intent.
3.  CAD operation plan.
4.  Plan validator.
5.  Approval gate.
6.  Command registry.
7.  Fusion API adapter.
8.  Recompute and postcondition checks.
9.  Execution receipt.

## 4. Initial operation families

### Sketch

Create sketch on plane/face; line, circle, arc, rectangle; supported
dimensions and constraints; inspect sketch health.

### Solid features

Extrude, revolve, sweep, loft, join/cut/intersect where supported.

### Modification

Fillet, chamfer, shell, draft, split body where supported.

### Holes and patterns

Hole, thread where supported, counterbore/countersink, linear pattern,
circular pattern, mirror.

### Assembly

Create component, create occurrence, insert supported component, create
supported joint, update occurrence transform where permitted.

### Parameters and inspection

Read/create/update user parameters; inspect bodies/faces/edges; measure
distance/angle/radius; read volume/mass/bounding box; inspect feature
health.

## 5. Operation contract

Every operation defines: - Stable operation name and version. - Input
schema. - Target object types. - Required references. - Preconditions. -
Unit policy. - Permission level and risk tier. - Reversibility
classification. - Expected postconditions. - Timeout/cancellation
behavior. - Result schema and known limitations.

## 6. Entity targeting

Distinguish document, component definition, occurrence instance, body,
face, edge, sketch, feature, joint and parameter.

Never target by display name alone if duplicates are possible. Use
stable IDs and occurrence paths. For faces/edges, combine resolvable
Fusion references with geometric signatures and revalidation. If target
is ambiguous, stop and ask the engineer.

## 7. Parametric design intent

Prefer meaningful native parametric features and feature history.
Preserve named features, meaningful feature order, user parameters,
sketch constraints where practical, component boundaries and design
references.

For imported STEP/direct-modeling geometry, explain when parametric
history cannot be recovered and use supported direct modeling or add-on
features. Do not promise universal editability.

## 8. Command lifecycle

Before execution: validate schema, target, document, units, permissions,
approval, revision and prerequisites; create checkpoint when required.

During execution: run in Fusion context; record start/end; track
entities; inspect API results and feature health; stop on critical
failure.

After execution: recompute; inspect feature health/body validity;
confirm expected entities; capture updated context; return receipt.

## 9. Idempotency and recovery

Command fields: `command_id`, `idempotency_key`, `document_id`,
`expected_revision`, `target_entity_ids`, `operation_version`.

On retry, inspect whether intended effect already exists. Never blindly
repeat a create operation.

Batch statuses: `PENDING`, `VALIDATING`, `AWAITING_APPROVAL`, `RUNNING`,
`PARTIALLY_COMPLETED`, `COMPLETED`, `FAILED`, `CANCELLED`,
`RECOVERY_REQUIRED`.

## 10. Risk tiers

-   Tier 0: read-only inspection.
-   Tier 1: isolated reversible parameter/feature changes.
-   Tier 2: geometry creation/modification with dependencies.
-   Tier 3: assembly restructuring, deletion, broad replacement or
    uncertain downstream impact.

Tier is assigned by operation policy, not by LLM. Tier 0 needs no
approval; Tier 2 and Tier 3 require explicit approval; Tier 3 also
requires checkpoint and impact summary.

## 11. Acceptance criteria

-   Unknown operations rejected.
-   Invalid inputs rejected before Fusion.
-   Writes require approved plan and current document identity.
-   Every command returns structured receipt.
-   Recompute and feature health checked.
-   Partial failure explicit.
-   Duplicate retries do not duplicate geometry.
-   Existing-component edits preserve unrelated components in benchmark
    tests.
-   Operation library has unit and Fusion integration tests.
