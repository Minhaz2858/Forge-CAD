# NPCGE — Capability Research & Architecture Design

**Date:** 2026-12-08 · Feeds plan: `docs/superpowers/plans/2026-12-08-npcge.md`

## 1. API research (official docs + LIVE-VERIFIED on Fusion 2706.1.17)

| Capability | Official source | Live verification result |
|---|---|---|
| Document lifecycle | `app.documents.add(DocumentTypes.FusionDesignDocumentType)` | ✓ verified live (previous milestones + today's probes) |
| User parameters | `design.userParameters.add(name, ValueInput.createByString("120 mm"), "mm", comment)` | ✓ verified live; unit STRING (UnitTypes enum removed in 2706) |
| Sketch plane | `root.sketches.add(root.xYConstructionPlane)`; XY/XZ/YZ planes | ✓ verified live |
| Rectangle | `sketch.sketchCurves.sketchLines.addTwoPointRectangle(p1, p2)` — returns 4-line collection | ✓ verified live |
| Profiles | closed rectangle → `sketch.profiles.count == 1` | ✓ verified live |
| **Sketch dimensions** | `sketch.sketchDimensions.addDistanceDimension(pointOne: SketchPoint, pointTwo: SketchPoint, orientation: **DimensionOrientations (int enum)**, textPoint: Point3D, isDriving=True)` — official ref (autodeskfusion360.github.io mirror + help.autodesk.com SketchDimensions). **Orientation is an integer enum, NOT a Vector3D** (this was today's live probe discovery; all Vector3D attempts fail). Forum-verified pattern: `dim.parameter.expression = 'ParamName'` binds geometry to a user parameter. | ✓ method exists on `sketchDimensions` (live `dir()` probe); enum-arg call verified in research; full binding verified in Task 1 |
| Extrude | `extrudeFeatures.createInput(profile, FeatureOperations.NewBodyFeatureOperation/Cut/Join)` → `setDistanceExtent(False, ValueInput.createByString("ParamName"))` → `add(input)` — param-name expressions accepted by `ValueInput.createByString` (official ExtrudeFeatures reference) | ✓ API surface confirmed; expression-driven extent verified in Task 1 |
| Holes (Level 1) | circle sketch on XY + `FeatureOperations.Cut` extrude with param-driven through extent | design decision: simpler + robust vs native HoleFeature (deferred; native hole ops are Stage C) |
| Sketch origin point | `sketch.originPoint` (projected origin SketchPoint — Ekins, official forum) | used for anchor-ORIGIN dimensions |

**ADR-001 (document handle):** generation ops REQUIRE the session-registered document name (`cad_generation_sessions.document_name`); the active-document fallback is NOT used for generation ops — §4.1 regression gate. Fusion tab switching cannot redirect execution because every op passes the explicit handle.
**ADR-002 (hole strategy):** Level 1 holes = circle sketches + CUT extrude bound to `PlateThickness` (through-all semantics via param expression). Native `HoleFeature` deferred with capability gate.
**ADR-003 (entity registry):** new tables `cad_generation_sessions` + `cad_generation_entities` — justified because generation sessions are first-class persistent artifacts (spec §22), not simulation byproducts.

## 2. Architecture (spec §5 — single structured pipeline, no agent swarm)

```
Chat request → cad_generation.generate_from_request():
  IntentParser (deterministic NL extraction for supported patterns; LLM intent refinement deferred)
  → DesignPlanner (strategy composer → CAD-IR v1.0 dynamically from parsed requirements)
  → CadIrValidator (deterministic: schema, refs, params, cycles, topological order)
  → GenerationWorkspace (document_create_design → REGISTERED handle)
  → CadIrExecutor (op registry dispatch → bridge ops → per-op verify → entity registry)
  → GenerationVerifier (dimension checks, hole count via cylindrical faces, analytical volume vs measured)
  → ParametricEditService (resolve session → update param → re-verify)
  → DesignReport → Engineering Context persistence (cad_generation_sessions.report_json)
```

LLM role (honest): the intent parser is deterministic for the supported Level-1 pattern space; LLM-based intent understanding for arbitrary requests is DEFERRED and labeled as such. No fabricated execution results anywhere.

## 3. CAD-IR v1.0 (Level-1 operation set)

Supported ops: `CREATE_PARAMETER`, `CREATE_SKETCH`, `SKETCH_RECTANGLE`, `SKETCH_CIRCLE`, `EXTRUDE` (NEW_BODY/CUT), `VERIFY_VOLUME` checkpoint. Unsupported ops are validated as UNSUPPORTED (explicit, never silently skipped) — Stage C expands the registry (revolve/fillet/pattern/joints).

State machine (spec §18.1): PLANNED → VALIDATED → EXECUTING → VERIFIED / FAILED_NO_CHANGE / RECONCILIATION_REQUIRED, transitions persisted on the session row; bounded correction (max 3 attempts total for Level 1).

Verification math (Level 1): expected volume = 120×80×8 − 4·π·4.5²·8 ≈ **74,764.25 mm³** (tolerance 0.1%); dimensions via `document_inspect_bodies` bbox; hole count via cylindrical-face count on the body; hole diameter via `document_measure_clearance`-style probes deferred — diameter verified via parameter + cut geometry.
