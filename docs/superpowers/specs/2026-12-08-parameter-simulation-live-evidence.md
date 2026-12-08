# Real Parameter-to-Geometry Simulation — REAL_FUSION Evidence

**Date:** 2026-12-08 · Live Autodesk Fusion 2706.1.17 via FusionMCP bridge · Plan: `docs/superpowers/plans/2026-12-08-parameter-simulation.md`

## The demonstrated scenario (spec §2)

> "Reduce the rear crossmember thickness from 4 mm to 3 mm. Show me how this affects the geometry and mass... Do not modify my original design."

The engineer's session does not contain a `RearCrossmemberThickness` parameter. Per the spec's fallback rule, the resolver selected **the best real equivalent**: parameter **`d3`, expression `4 mm`, unit mm, owned by component `mainbody:1`** of the saved design `test` (v5) — a real, live-verified, parametric sketch-dimension model parameter at exactly 4 mm. **Nothing was invented.**

## End-to-end result (simulation `sim_ff6d52444a68`, final state COMPLETED)

| Step | Result | Evidence |
|---|---|---|
| 1. Parameter resolution | d3 = 4 mm in `mainbody:1`, native entity token resolved; duplicate-name gate fired (d3 exists in 2 components) and was disambiguated by component ownership | resolution record |
| 2. Baseline | 221 real synced parameters; per-body scoped mass, CoG, material; feature health; source integrity checksum | baseline_json |
| 3. Isolated copy | F3D round-trip → `SIM_sim_ff6d52444a68`, ISOLATION_VERIFIED (identity/structural/mutation all PASS) | isolation pipeline |
| 4. Parameter change on copy | `d3` → **"3 mm"**; write receipt alone NOT trusted — re-read via `document_list_parameters` on the copy returned **actual "3 mm" = requested "3 mm", verified: true** | verification record |
| 5. Recompute + feature health | Copy feature chain inspected after recompute; no failed features | simulatedFeatureHealth |
| 6. Measured consequences | **Assembly mass 0.043835865 kg → 0.043062117 kg (Δ −0.000773748 kg, −1.7651 %)**; 11 bodies before and after; **CoG displaced 0.023336 cm** (−0.15, 1.387, −0.662 → −0.153, 1.407, −0.674) | mass_properties_scoped re-measured on the copy |
| 7. Source integrity gate | **INTACT / unchanged: true** — the original `test` document is identical after the whole simulation | final gate |
| 8. Persistence + cleanup | Report + evidence persisted in `geometry_simulations`; copy closed after evidence persisted; foreground restored to engineer's Untitled | DB + receipts |

The −1.77 % mass change and CoG displacement are **Fusion's actual measured results** — not proportional estimates. (A naive 25 % thickness cut would never have predicted this; the real geometry answered.)

## Honest NOT_COMPUTED items

- **Body-level geometry detail comparison: NOT_COMPUTED** for this assembly — root has 0 `bRepBodies`; bodies live inside occurrence components, and the body-detail extraction is root-scoped in this milestone. The measured mass/CoG evidence (occurrence-scoped) carries the geometry consequence. Occurrence-scoped body extraction is deferred.
- Interference / clearance: NOT_COMPUTED (geometry-kernel pass deferred).
- Surface-deviation analysis: NOT_RUN (no geometric comparison kernel executed — never claimed).
- Feature-level causal linkage in the impact subgraph: NOT_RUN (parameter-level graph edges are VERIFIED_NATIVE/HEURISTIC; feature causality is not established by the current graph).

## Policy change (deliberate, tested)

Model parameters (sketch dimensions) are `READ_ONLY` for **production execution on the original document** — that gate is unchanged. Because Fusion reports them parametric (`isParametric: true`), the **simulation resolver** now allows them with `simulationOnly: true, productionCapability: READ_ONLY` (`test_resolve_change_target_allows_live_model_parameter_for_simulation`).

## Tested REAL vs MOCKED

**REAL_FUSION:** parameter sync (221 params), resolution, isolation copy, param write + re-read verification, recompute feature health, occurrence-scoped mass/CoG re-measurement, before/after assembly deltas, source integrity gate, discard/restore.
**MOCKED (pytest, 206/206):** all service logic — resolution gate (missing/unit/value/duplicate/stale), reread-mismatch → PARAMETER_WRITE_UNVERIFIED, feature health, body comparisons (changed/unchanged/missing/unexpected), CoG displacement, occurrence multiplicity, report sections A–G, drift → FAILED gate, API endpoints, UI.

## Artifacts

- Backend: `geometry_simulation.py` (resolve_change_target, baseline v2, verified-path verification + comparisons + report A–G + final gate), `fusion.py` (document_inspect_bodies / document_inspect_features / document_list_parameters + model-parameter write + angle-unit fix), `simulation_copies` lifecycle unchanged.
- UI: Before/after results view in ParametersWorkbench (parameter table, mass deltas, body deltas, feature health, evidence labels, discard action; no approval action per spec §16).
- Evidence JSON: `/tmp/param_sim_evidence.json`.
