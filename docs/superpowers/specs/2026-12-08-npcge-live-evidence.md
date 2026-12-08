# NPCGE — REAL_FUSION Level 1 Evidence (2026-12-08)

**Live Fusion 2706.1.17.** Research/design: `2026-12-08-npcge-research-design.md` · Plan: `docs/superpowers/plans/2026-12-08-npcge.md` · Raw: `/tmp/npcge_evidence.json` · Suite: **252/252**

## The demonstration (spec §33 DoD)

Natural-language request (verbatim from spec §25) → **dynamically generated CAD-IR** (deterministic intent parser + strategy composer — no hardcoded plan JSON; different dimensions produce different plans, verified by test) → deterministic validation (schema/refs/params/cycles/topological order) → **registered generation workspace** (new parametric Fusion document with session-local handle: name + documentIndex) → 18 native operations executed → measured verification → conversational parametric edit.

## Results

| Check | Required | Measured (Fusion) | Status |
|---|---|---|---|
| PlateLength / Width / Thickness | 120 / 80 / 8 mm | 120 / 80 / 8 mm | PASS |
| Hole count (cylindrical faces) | 4 | 4 | PASS |
| Hole diameter | 9 mm (param-bound) | 9 mm | PASS |
| Editable parameters | 6 | 6, all verified against requirements | PASS |
| Feature health | healthy timeline | all PASSED | PASS |
| **Volume** | **74,764.248 mm³ (analytical)** | **74,764.248 mm³ — deviation 0.0000 %** | PASS |
| Parametric edit 8→10 mm | re-read "10.0 mm" + re-measure | thickness 10.0 mm; volume 93,455.31 mm³ vs analytical — **0.0000 %**; holes survived | VERIFIED |

Runtime: 1.1 s for the full pipeline (parse → plan → validate → execute 18 ops → verify). The generated model is native and parametric: sketch dimensions are bound to user parameters, extrude extent is bound to `PlateThickness` (verified by the 8→10 mm edit re-measuring exactly the analytical volume).

## Live defects found and fixed during the demonstration (Loop Engineering)

1. `Sketch.addDistanceDimension` doesn't exist in 2706 → `sketch.sketchDimensions.addDistanceDimension(pointOne, pointTwo, orientation: **DimensionOrientations int enum**, textPoint, isDriving)` (official reference + live probe).
2. `SketchDiameterDimension` has no `.expression` → bind via `.parameter.expression`.
3. `ExtrudeFeature` has no `.parameters` → parametric extent binding via `feature.extentOne.distance.expression`.
4. `ValueInput.createByString(<paramName>)` fails with "invalid expression" once sketch-dimension auto-parameters exist → two-step: create with evaluated value, then bind `extentOne.distance.expression` to the user parameter (extent survives as a parametric reference — verified by the edit).
5. `unitsManager.evaluateExpression(<paramName>)` returns **internal cm** (not the requested unit) → parameter references resolved natively via `userParameters.itemByName(...).value`.
6. Unsaved documents all share the name "Untitled" → **ambiguity-safe resolution**: multiple name matches require the session-local `documentIndex` handle (spec §5); SWIG proxy identity makes `is` comparisons unreliable → index captured as `count-1` after creation.
7. `document_create_design` on a non-parametric product → designType forced to ParametricDesignType and verified.

## Status classification (spec §34)

- **Implemented + mock-tested:** intent parser (Level-1 pattern space), planner, CAD-IR validator, executor, entity registry, verification, parametric edit, API endpoints, UI card.
- **Live-Fusion tested:** all of the above against real Fusion (this document).
- **Verified through the conversational workflow:** API path verified end-to-end (mock + live); the chat panel wiring into the existing agent turn flow is the remaining product-integration step (deferred with the LangGraph full integration).
- **Deferred:** LLM intent understanding for arbitrary requests; Level 2 bracket (Stage C); Level 3 assembly (Stage D); native HoleFeature/FilletFeature/PatternFeature ops; sketch constraint validation beyond dimension binding; structural/thermal validation (permanently NOT_RUN until real analysis exists).

## Known limitations

- Level-1 holes are circle-sketch + parametric CUT extrudes (not native HoleFeatures — counterbore/countersink unsupported until Stage C).
- The intent parser supports rectangular plates with rectangular hole patterns; other requests produce explicit missing-information reports rather than guesses.
- Unsaved workspaces share the "Untitled" name; the documentIndex handle disambiguates within a session but the engineer's own unsaved documents must not be closed by automated cleanup (cleanup only closes workspaces containing NPCGE-named sketches).
