# NPCGE V2 — REAL_FUSION Evidence (2026-12-08)

Live Fusion 2706.1.17 · Plan: `docs/superpowers/plans/2026-12-08-npcge-v2.md` · Design: `2026-12-08-npcge-v2-research-design.md` · Suite: **267/267**

## Stage A — P0 hardening (all IMPLEMENTED + LIVE_FUSION_TESTED)

- **Opaque document handles (§4.1)**: handles stored as Fusion document attributes (`ForgeCAD.handle`), resolved by attribute walk; 14 generation ops are handle-first; ambiguous names refuse without the index hint; unresolvable/invalid handles STOP execution. LIVE: handle-verified cleanup closed only Forge-owned workspaces (13 across runs).
- **Unsafe fallback removed (§4.2)**: extrude's latest-sketch fallback → structured `REFERENCE_NOT_FOUND` with available-entity diagnostics.
- **Six-parameter mutation matrix (§4.3)**: all six LIVE VERIFIED via the rebuild loop — PlateLength 120→140 (length measured 140), PlateWidth 80→100 (100), PlateThickness 8→10 (10), HoleDiameter 9→11, HolePitchX 90→100, HolePitchY 50→60 — each edit: param re-read verified → geometry re-measured → state VERIFIED (cumulative: 140/100/10 after all six).
- **Parametric hole positioning (§4.4)**: planner emits `HoleOffsetX = (PlateLength - HolePitchX) / 2` params; circles positioned by parametric expressions with position dimensions bound — measured `holePositionCheck` PASS (pitch 90×50, diameters 9 mm) on the V1 plate path.
- **Geometric verification (§4.5)**: `document_inspect_sketch` measures real circle centres/diameters natively; pitch/centring verified from measurements (face counting demoted to supporting evidence).

## Generalized intelligence (Stage B) — IMPLEMENTED + MOCK_TESTED + LIVE on shaft

- One planner code path dispatches by strategy: PLATE_WITH_PATTERN, REVOLVED_SHAFT, CIRCULAR_FLANGE, EXTRUDED_BRACKET — all compose standard CAD-IR primitives; **no per-component generators** (pinned test: the shaft plan contains no plate primitives and validates).
- LLM structured intent extraction implemented (llmsettings-configured chat completion, schema-validated, one bounded correction round, deterministic parser fallback, requirement sources per §5).

## REAL_FUSION Demo B — stepped shaft (LIVE)

- REVOLVED_SHAFT strategy → polygon cross-section + native revolve 360°: **measured volume 51,541.754 mm³ vs analytical 51,541.754 mm³ — 0.0000 % deviation** (π·Σ r²·L exact).
- Diameter mutation Section2Diameter 20→24 mm: verified via plan-revision rebuild, volume exact.
- Live fixes: revolve axis reuse (a second axis line split the profile → invalid), collinear-line detection.
- Known verifier gap (honest): the generic bbox dimension checks don't apply to revolved geometry (overall length 125 measured, per-section checks need strategy-specific verification) — labeled UNKNOWN/deferred.

## REAL_FUSION Demo A — reinforced bracket (PARTIAL)

- Multi-feature pipeline executed LIVE: 2 construction planes (offset), support sketch on the offset plane, joined support, 2 triangular gusset polygons, gusset joins — all ops COMPLETED, state APPLIED_UNVERIFIED, 1.4-2.8 s.
- **Volume verification FAIL (measured 43,880 mm³ vs strategy model 57,920 mm³)** — the offset-plane coordinate-frame mapping (spec §9) is not yet verified; gusset/support placement needs the §9 coordinate normalization. HONEST: bracket geometry is NOT accepted; this is the top deferred item (requires offset-plane local-coordinate verification, live-iterating).

## Honestly DEFERRED / UNSUPPORTED (spec §26/§34)

- Full LangGraph chat-panel turn-flow integration (the API + UI-card path is verified; chat routing is the remaining Stage E step) — DEFERRED.
- Flange circular-pattern op (explicit parametric cos/sin circles implemented instead — capability gap documented), Demo C flange LIVE run, Demo D unseen-component run — DEFERRED.
- Self-correction live CONTROLLED_TEST: the workspace-rebuild correction is IMPLEMENTED + MOCK_TESTED (injected failure → reconcile → fresh revision → success); the live controlled demonstration is DEFERRED.
- Sketch-dimension native driving: **live API defect** — dimension expressions bind (isDriving=true, parameter non-null) but do not drive geometry in this Fusion build; parametric edits are realized by verified plan-revision rebuilds instead. Needs Autodesk investigation.
- Structural/thermal/etc.: NOT_RUN by design.
