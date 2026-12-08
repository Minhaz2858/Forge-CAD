# Parameter-to-Geometry Simulation Engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** One complete REAL_FUSION end-to-end simulation: resolve a real parameter, baseline it, isolate, change it on the copy, re-read + verify, extract real geometry/mass, compare, report A–G, prove the original untouched.

**Architecture:** Pure extension of the existing verified-isolation path in `geometry_simulation.run_simulation` + 3 new bridge ops. NO new services, NO new tables (report/baseline JSON extended; simulation_copies reused).

**Spec:** user spec "REAL PARAMETER-TO-GEOMETRY SIMULATION ENGINE" (2026-12-08). Reuses: isolation engine (`fusion_document_isolation.py`), `mass_properties_scoped` (already per-body volume/area/mass/CoG/bbox/material/nativeId), `parameters.py` (listing, `resolve_executability`, `dependency_closure`, `check_constraints`), `impact.analyze_impact`, Engineering Graph.

## Global Constraints

- Never modify the engineer's original document; every write targets the copy identity and re-verifies it.
- Never claim success from a write receipt alone: re-read the actual parameter; re-measure geometry/mass; label everything MEASURED/VERIFIED/NOT_COMPUTED/UNSUPPORTED.
- 4 mm→3 mm is conditional — if no matching parameter exists, use the best real editable thickness parameter and say so; never invent data or fixtures in the engineer's original.
- Reuse existing services only (spec §3).

## Review Focus

1. Post-write reread mismatch (receipt ok but actual value wrong) → simulation must report PARAMETER_WRITE_UNVERIFIED, not success. Pinned Task 4.
2. Wrong target document (write resolved to a non-copy doc) → blocked. Pinned Task 4 identity guard test.
3. Occurrence multiplicity (assembly mass must not double-count shared definitions) — mass_properties_scoped already scopes per occurrence; assembly total = sum over occurrence instances (by design). Pinned Task 5 test on labels.
4. Unchanged geometry despite changed parameter (param write "ok" but geometry identical) → geometryComparison must report UNCHANGED with evidence, not fake a delta. Pinned Task 5.
5. Source drift mid-simulation → final integrity gate fails the simulation. Pinned Task 6.

---

### Task 1: Bridge ops — bodies / features / parameters per document

**Files:** Modify `app/services/fusion.py` (`_operation_body`); Test `tests/test_document_isolation.py`.
- Produces:
  - `document_inspect_bodies` params `{document}` → `{bodies: [{name, nativeId, volume_cm3, area_cm2, bbox_mm, faceCount, edgeCount, isSolid, material}], counts}`
  - `document_inspect_features` params `{document}` → `{features: [{name, featureType, health, errors, warnings, timelineIndex}], healthCounts}`
  - `document_list_parameters` params `{document}` → `{parameters: [{name, expression, value_mm|null, unit, isUserParameter, editable}], count}`
  - All resolve doc by name from `app.documents` (identity-guarded).

- [ ] RED: snippet tests (ExportManager-style key assertions + faceCount/edgeCount/health/parameter fields present; doc resolution present).
- [ ] GREEN: implement three snippets. **Step: run full suite.**

### Task 2: Parameter resolution + precondition gate

**Files:** Modify `app/services/geometry_simulation.py`; Test `tests/test_simulation.py`.
- Produces: `resolve_change_target(project_id, changes) -> {"resolved": [...], "blocked": bool, "reasons": [...]}` — for each change: parameter exists in live listing (native identity via parameter id/row), unit match, current value equals expected `fromValue` when provided, capability editable (reuse `resolve_executability`), revision currency (sync revision matches baseline). Duplicate names → both resolved candidates reported, blocked unless `component` disambiguates. Missing param / wrong unit / not editable / stale → blocked with exact reason.

- [ ] RED: tests for found / missing / wrong unit / non-editable / duplicate-name ambiguity / stale.
- [ ] GREEN: implement. **Step: run suite.**

### Task 3: Baseline v2 — parameters snapshot + feature health + body detail on source

**Files:** Modify `app/services/geometry_simulation.py` (`capture_baseline`); Test `tests/test_simulation.py`.
- Produces: baseline gains `parameterSnapshot` (per change: expression/value/unit/raw/native id/component ownership), `featureHealth` (via `document_inspect_features` when live), `bodyGeometry` (faceCount/edgeCount/isSolid via `document_inspect_bodies` when live, joined onto scoped bodies by label). Persisted in baseline_json (existing column).

- [ ] RED: baseline includes the three sections when adapter provides them; degrades to NOT_COMPUTED when not live.
- [ ] GREEN: implement. **Step: run suite.**

### Task 4: Apply + verify + recompute on the copy (verified path upgrade)

**Files:** Modify `app/services/geometry_simulation.py`; Test `tests/test_simulation.py`.
- Produces: after ISOLATION_VERIFIED, for each applied change: re-read via `document_list_parameters` on the copy → `parameterVerification: {requested, actual, verified: bool}`; mismatch → change marked `PARAMETER_WRITE_UNVERIFIED` (blocked, not success). Feature health re-inspected on the copy → `simulatedFeatureHealth` (per-feature before/after health). Identity guard: every op names the SIM_ document (existing test continues).

- [ ] RED: verified-path test asserts parameterVerification.verified true (fake re-read returns requested value); reread-mismatch fake → change blocked + report says unverified; feature health before/after present.
- [ ] GREEN: implement. **Step: run suite.**

### Task 5: Simulated geometry extraction + before/after comparisons

**Files:** Modify `app/services/geometry_simulation.py`; Test `tests/test_simulation.py`.
- Produces: `_measure_on_copy` extended: also `document_inspect_bodies` on copy → simulated body detail. Comparisons: `bodyComparison` (join by label: volume/area/bbox/face/edge deltas; label UNCHANGED when all deltas zero), `assemblyComparison` (mass/volume/CoG displacement/bbox deltas; occurrence multiplicity respected by construction), `massComparison` gains CoG displacement. `geometryComparison.status` = MEASURED with per-body deltas or UNCHANGED evidence.

- [ ] RED: fake returns changed volume/area for copy → deltas present + positive; fake returns identical → UNCHANGED; CoG displacement computed.
- [ ] GREEN: implement. **Step: run suite.**

### Task 6: Impact subgraph + report A–G + final source integrity gate

**Files:** Modify `app/services/geometry_simulation.py`; Test `tests/test_simulation.py`.
- Produces: `report["impactSubgraph"]` — dependency closure + affected features/joints from the verified path receipts, labeled VERIFIED_NATIVE (graph VERIFIED edges) / HEURISTIC / NOT_RUN; `report["engineeringImpactReport"]` sections A–G (§13) with evidence provenance; final `sourceIntegrityVerification` via `fdi.check_source_integrity` — drift ⇒ state FAILED + integrity evidence; copy discarded only after report persisted.

- [ ] RED: report has sections A–G keys; impact subgraph labels present; drift (fake) ⇒ sim state FAILED + `sourceIntegrityVerification.status == SOURCE_REVISION_STALE`.
- [ ] GREEN: implement. **Step: run suite.**

### Task 7: UI before/after results view

**Files:** Modify `forge-cad-ui/src/components/workspace/ParametersWorkbench.tsx` (+ client.ts types); verify with live API.
- Produces: simulation results section bound to `GET /simulations/{id}` report: parameter comparison table (original vs simulated), geometry comparison (body deltas), mass deltas + CoG, feature health, evidence labels (MEASURED/VERIFIED/NOT_COMPUTED), actions (discard simulation, view in Fusion note). No approval action (per spec §16).

- [ ] Implement + `tsc --noEmit` clean + verify against live API response shape.

### Task 8: REAL_FUSION end-to-end evidence + docs + memory

- [ ] Run full suite; then LIVE run: resolve best real editable thickness parameter in the session's saved design (search "test"/"v1" etc.; report honestly if none — do not fabricate), baseline, isolate, apply, re-read verify, feature health, extract, compare, report, integrity gate, discard.
- [ ] Evidence doc `docs/superpowers/specs/2026-12-08-parameter-simulation-live-evidence.md`; memory log append.
