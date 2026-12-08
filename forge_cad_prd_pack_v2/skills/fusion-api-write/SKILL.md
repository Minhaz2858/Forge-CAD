# Skill: Fusion API Write Operation

## Purpose
Implement one registered, typed, approved native Fusion operation.

## Preconditions
Authorized user/project/device; current document and revision; unique target; supported design type; validated parameters/units; approved plan and command-batch hash; available recovery path.

## Procedure
1. Read official Autodesk API reference for exact classes/methods/version.
2. Add versioned operation schema and registry metadata.
3. Implement operation in Fusion main-thread event handler.
4. Validate all preconditions again in the add-in.
5. Execute only the registered operation; do not eval/exec model output.
6. Recompute and inspect feature health and expected entities.
7. Persist execution receipt before reporting success.
8. On uncertain result, reconcile model and journal before retry.

## Forbidden
Arbitrary Python/shell, name-only target resolution, stale writes, blind retries, unsupported design-type operations, unapproved destructive edits.
