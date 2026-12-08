# AGSIE — Technical Research & Architecture Design

**Date:** 2026-12-08 · Feeds plan: `docs/superpowers/plans/2026-12-08-agsie.md`

## 1. Autodesk API research (official sources)

**Native interference** (AnalyzeInterferenceSample, help.autodesk.com):
- `Design.createInterferenceInput(occurrences: ObjectCollection) -> InterferenceInput`; the collection holds **Occurrence** objects (not bodies).
- `InterferenceInput.areCoincidentFacesIncluded = False` (samples set it explicitly).
- `Design.analyzeInterference(input) -> InterferenceResults` (`.count/.item(i)`); empty results iterate safely (no documented throw).
- Each `InterferenceResult`: `entityOne`/`entityTwo` (cast to BRepBody; `parentComponent.name` gives ownership) and `interferenceBody.volume` (cm³).
- `results.createBodies()` requires direct modeling — NOT used (we never mutate the copy beyond the parameter change).

**Native minimum distance** (MeasureSample + MeasureManager reference):
- `app.measureManager.measureMinimumDistance(entityOne, entityTwo) -> MeasureResults` — accepts bodies, faces, edges, transient Point3D.
- `MeasureResults.value` = distance in **internal units (cm)**; `.positionOne`/`.positionTwo` Point3D.
- Error behavior for unsupported pairs: raises → we catch and report UNSUPPORTED per pair.

**Occurrence transforms** (`fusion_Occurrence_transform2`): `Occurrence.transform2 -> Matrix3D` gives the assembly-context placement; `Occurrence.bRepBodies` returns **proxy bodies already expressed in root assembly context** — geometry extracted from proxies must NOT be transformed a second time (spec §7 warning). Local-definition geometry (via `occurrence.component.bRepBodies`) would require `transform2` composition.

**preciseBoundingBox** (`fusion_BRepBody_preciseBoundingBox`): tight-fitting oriented box — used when available, plain `boundingBox` as fallback; both recorded.

## 2. Architecture (per spec §4 — no new agent, no new kernel)

```
Agent (LangGraph) → Engineering Intelligence Graph (logical edges, existing)
                  → Spatial Intelligence Service (NEW, deterministic, pure-Python core)
                  → GCISE simulation service (existing verified-isolation pipeline)
                  → FusionMCP bridge ops (NEW: document_inspect_assembly_bodies,
                     document_analyze_interference, document_measure_clearance,
                     document_inspect_occurrence_transforms)
                  → Fusion geometry kernel → structured measurements → impact report
```

New module `app/services/spatial_intelligence.py` holds the **deterministic, pure-Python core** (broad-phase sweep-and-prune, pair classification, source→copy mapping, write-outcome classification) — fully unit-testable without Fusion. Bridge ops supply measurements; GCISE orchestrates.

## 3. Key design decisions

1. **Body identity**: `body_id = (occurrence_path + "/" + body.name + "#" + body.entityToken)`; definition vs occurrence distinguished explicitly; entityToken recorded but NEVER assumed stable (mapping uses occurrencePath+name first, geometry signature second).
2. **Coordinate normalization**: proxies give root-frame geometry directly (no re-transform); `transform2` matrices recorded per occurrence for evidence + interface verification. Pure-python AABB sweep-and-prune (sweep X, sort+prune) for broad phase — simplest algorithm satisfying the requirement (ADR in code docstring; no BVH until benchmarks justify).
3. **Comparison semantics**: `NO_DETECTED_METRIC_CHANGE` (never "identical geometry"); mapping confidences EXACT_NATIVE → UNMATCHED; uncertain parameter writes → `APPLIED_UNVERIFIED`/`RECONCILIATION_REQUIRED` (fixes the previous UNCHANGED mislabel).
4. **Interference scope**: baseline + simulated runs over the same occurrence scope; changed bodies' occurrences ∪ neighbors (broad-phase) form the reevaluation set; pairs classified NEW/EXISTING/REMOVED/INCREASED/REDUCED/NO_INTERFERENCE_DETECTED/NOT_ANALYZED. Intended contact comes from engineer-confirmed `protected_interfaces` records only — never name heuristics.
5. **Clearance**: `measureManager` real distances for protected pairs (both states); broad-phase bbox distance labeled a BOUND, never a clearance result. Zero distance ≠ interference distinction documented (interference analysis answers overlap).
6. **Persistence**: spatial results live in `geometry_simulations.report_json` (project-scoped, revision-scoped); new `protected_interfaces` table for engineer-confirmed interfaces/clearance requirements. No duplicate simulation tables.
7. **Fixtures**: disposable two-box document created via bridge (never inside the engineer's model) gives deterministic interference/clearance proof; the real demo reuses `test` v5 / d3 4→3 mm with revalidated identities.

## 4. Honest boundaries

- Surface deviation / symmetric difference: NOT_RUN (no reliable parametric-design boolean-diff path; `createBodies` is direct-modeling only). Documented, never claimed.
- Motion envelopes / swept volume: NOT_RUN.
- Geometry signature = hash over (volume, area, faceCount, edgeCount, bbox) — a metric fingerprint, NOT a proof of shape identity; labeled accordingly.
- Entity tokens across archive round-trips: treated as evidence, not identity anchors.
