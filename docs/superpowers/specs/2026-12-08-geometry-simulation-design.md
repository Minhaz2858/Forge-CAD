# Forge CAD — Geometric Change Impact Simulation Engine (GCISE) Design

Date: 2026-12-08 · Extends ECIE + reliability + assembly graph.

## Phase 1 finding — isolation capability (honest)
The FusionMCP bridge executes main-thread Python but has NO verified document-copy
capability. Per spec §4.2, without proven safe isolation the simulation MUST report
`ISOLATION_UNAVAILABLE` and never fall back to modifying the original document.

Therefore THIS PASS implements:
1. **Simulation session management** (`geometry_simulations` table + service):
   full state machine (CREATED → BASELINE_CAPTURED → … → COMPLETED / FAILED /
   ISOLATION_UNAVAILABLE / CANCELLED / DISCARDED), persisted transitions.
2. **Baseline capture** reusing existing services ONLY: assembly graph sync,
   scoped mass properties (mass_properties_scoped), parameter listing, structure
   extraction — stored as a revision-specific snapshot (integrity evidence:
   revision + body count + assembly mass checksum).
3. **Isolation gate**: every simulation attempt verifies a document-copy capability
   probe; without it the session enters ISOLATION_UNAVAILABLE and the report is
   generated from measured baseline + ESTIMATED consequences (labeled ESTIMATED),
   with a clear recommendation path: approve-and-execute uses the existing
   reconciliation/rollback safety net instead of preview-on-copy.
4. **Report scaffold** per spec §12 A–J with evidence and ESTIMATED/MEASURED/
   NOT_RUN labels for every finding.
5. API: POST/GET /simulations, GET /simulations/{id}, /{id}/status, /{id}/report,
   /{id}/baseline, POST /{id}/discard. approve-and-execute delegates to the
   existing apply endpoint (reconciliation + rollback safety net).

## Deferred pending bridge capability (honest)
Apply-changes-on-copy, recompute-on-copy, interference/clearance on the copy,
topology-diff — all NOT_RUN until `ISOLATION_AVAILABLE`. Interference/clearance
pair definitions accepted and stored but reported NOT_COMPUTED.
