# Forge CAD — Whole-Assembly Impact Intelligence & Execution Reliability

Date: 2026-12-07 · Builds on the parameter system + ECIE (same day).

## Phase plan (spec §14) and this implementation's scope
- Phase 2 (P0, THIS PASS): execution state machine (PLANNED → APPROVED → EXECUTING →
  APPLIED_UNVERIFIED → VERIFIED / FAILED_NO_CHANGE / PARTIALLY_APPLIED /
  RECONCILIATION_REQUIRED / ROLLED_BACK), persisted transitions, post-write
  reconciliation (never assume nothing changed), idempotency (existing batch guard +
  reconcile-before-retry), parameter rollback with verified restore.
- Phase 3 (P0, THIS PASS): scoped mass properties — per body / component occurrence /
  assembly via a new `mass_properties_scoped` Fusion operation walking occurrences
  (multiplicity correct, not summed definitions); CoG + bbox + volume + area;
  project/EC/model/revision/scope identity on every metric; before/after comparison.
- Phase 6 partial (P1, THIS PASS): metric recomputation pipeline — after VERIFIED
  execution, affected metrics are recomputed (not just invalidated); CAE stays NOT_RUN.
- Phases 4/5/7/8 (P1/P2): assembly-graph expansion, isolated-copy simulation,
  full LangGraph node schemas, expanded UI — deferred to the next pass; simulation
  and joints/drawings/BOM remain honestly NOT_RUN/UNSUPPORTED.

## Key decisions
- New `execution_states` table persists every transition (execution_id, batch_id,
  from, to, note, at).
- New `reconciliation.py` service: classify execution outcomes by comparing
  intended vs actual (re-read) vs before-state; reconcile-before-retry is
  enforced by dispatch (a batch in RECONCILIATION_REQUIRED/APPLIED_UNVERIFIED
  cannot re-dispatch without explicit reconciliation).
- Rollback: reverse parameter writes from the recorded before-values, recompute,
  re-read, verify; failures land in RECONCILIATION_REQUIRED.
- Mass comparison lives in the impact engine: measuredBefore (scoped) → after
  verified execution → measuredAfter + deltas (mass diff, %, CoG displacement).
- All new tests labeled MOCKED vs REAL_FUSION.
