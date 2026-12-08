# Skill: Fusion API Read-Only Inspection

## Purpose
Implement and use safe read-only Fusion inspection.

## Procedure
1. Confirm Fusion session and active document.
2. Identify design type and units.
3. Read root component, occurrences, component definitions, bodies, features, parameters and selected entities as required.
4. Preserve occurrence paths and component/occurrence distinction.
5. Resolve entity tokens with Fusion APIs; handle zero/multiple matches.
6. Return bounded DTOs with document/revision provenance and units.
7. Do not modify the document.

## Validation
Test no active document, hybrid/part/assembly design types, repeated component occurrences, invalid references and stale context.
