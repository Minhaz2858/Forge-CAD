# AGSIE — REAL_FUSION Evidence (2026-12-08)

**Live Fusion 2706.1.17 via FusionMCP bridge.** Research/design: `2026-12-08-agsie-research-design.md` · Plan: `docs/superpowers/plans/2026-12-08-agsie.md` · Raw evidence: `/tmp/agsie_evidence.json`

## Part A — Deterministic fixture proof (disposable two-occurrence document)

Two components (PartA 20×10×10 mm at origin; PartB 10×10×10 mm placed by occurrence transform2, baseline gap 5 mm). PartB translated to force a 2 mm overlap. **All 5 deterministic checks passed:**

| Check | Expected | Measured |
|---|---|---|
| Baseline interference | none | 0 pairs ✓ |
| Baseline clearance | 5.00 mm | **5.0 mm** at points (2.0,1.0,0)→(2.5,1.0,0) cm ✓ |
| Broad-phase after move | 1 POTENTIAL_INTERACTION pair | 1 pair, bbox_gap 0.0 ✓ |
| Simulated interference | NEW, volume = 2 mm × 10 × 10 mm | **NEW_INTERFERENCE, 0.2 cm³ (exact)** ✓ |
| Simulated clearance | 0 (contact) | 0.0 mm ✓ |

## Part B — Real assembly (`test` v5, d3 4→3 mm, `mainbody:1`)

Full pipeline: resolve (duplicate-name gate → component disambiguation) → baseline (assembly extraction + interference snapshot) → F3D isolation copy → ISOLATION_VERIFIED → write + re-read verified ("3 mm" = requested) → recompute + feature health → simulated assembly extraction → mapping → comparison → broad-phase → interference both states → report → integrity gate.

| Result | Value |
|---|---|
| Extraction coverage | **18 occurrences discovered, 15 bodies extracted (root-context proxies), 0 failures, complete: true** — replaces the root-only limitation |
| Source→copy mapping | **0 unmatched, 0 ambiguous — all EXACT_NATIVE** (entity tokens survived the F3D round-trip in this design) |
| Interference pairs | 20 classified; **NEW_INTERFERENCE: Component5 × covery, 0.024283 cm³** (real consequence of the change); EXISTING: Component5 × M2NUT 0.003759 cm³ (unchanged) |
| Broad-phase candidates | 43 baseline / 48 simulated POTENTIAL_INTERACTION pairs (pruned from ~105 pair combinations) |
| Mass | 0.043835865 → 0.043062117 kg (−1.7651 %), CoG displaced 0.0233 cm, 11 bodies both states, occurrence multiplicity respected |
| Write outcome | VERIFIED_CHANGE (re-read verified + geometry measured changed) |
| Source integrity | INTACT / unchanged: true · final state COMPLETED |
| Runtime | 44.3 s total including two full interference analyses of the assembly |

## Live API findings fixed during the run (Loop Engineering §36)

1. `Component.childOccurrences` does not exist — walks use `root.occurrences` (asOccurrences also absent in 2706).
2. `Occurrences.addNewComponent(matrix, name)` → 2-arg form; rename via `occurrence.component.name`.
3. `Occurrence.name` has no setter (component name is settable).
4. Occurrence names carry `:n` suffixes — entity resolution strips them for matching.
5. Unsaved fixture documents collide on the name "Untitled" — the four AGSIE ops now accept an absent `document` param meaning **active-document session handle** (spec §5).
6. `document_activate` NameError after the handle refactor — caught by the live mutation test, fixed, suite green.

## Honest NOT_RUN / NOT_COMPUTED

- Surface deviation & symmetric difference: NOT_RUN (no reliable parametric-design boolean-diff; `results.createBodies` is direct-modeling only — documented ADR).
- Motion envelopes / swept volume: NOT_RUN.
- Clearance on the real design: no protected interfaces were registered for `test` → clearanceResults honestly empty (the fixture proves the clearance pipeline).
- Interface verification: pipeline implemented; no engineer-confirmed interfaces exist for this design → NOT_COMPUTED per-pair rather than fabricated.
- Intended-contact classification: only via engineer-confirmed `protected_interfaces` records (Component5×M2NUT stays UNKNOWN_INTENT until an engineer confirms it).

## Test provenance

- MOCKED: 226/206→226 total suite — pure-core spatial logic (sweep-and-prune, mapping confidences incl. AMBIGUOUS refusal, pair classification, clearance classes, write-outcome table), GCISE integration, API, persistence.
- REAL_FUSION: everything in Parts A and B above, plus all live-found API defects fixed (suite stayed green throughout).
