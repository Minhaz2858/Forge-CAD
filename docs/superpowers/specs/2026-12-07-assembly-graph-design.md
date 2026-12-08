# Forge CAD — Assembly Intelligence Graph Design

Date: 2026-12-07 · Extends ECIE + parameter system. Reuses existing tables.

## Scope this pass (spec §15 Phases 1–6, 9)
- Graph storage: `engineering_graph_nodes` / `engineering_graph_edges` /
  `graph_sync_runs` tables (relational, indexed adjacency — no Neo4j).
- Node/edge model per spec §3/§4 with verification statuses VERIFIED_NATIVE /
  VERIFIED_COMPUTED / ENGINEER_CONFIRMED / HEURISTIC / UNKNOWN / INVALIDATED.
  Forge IDs are identity; Fusion tokens stored as native evidence only.
- Extraction: extend `inspect_parameters` with a companion `inspect_structure`
  operation — component definitions vs occurrences (explicit distinction),
  bodies, sketches (+ dimensions + fully-constrained status), features by type
  (unsupported types recorded UNSUPPORTED), joints (as-built + joint types) —
  all read-only, bounded.
- Graph service `app/services/graph.py`: build (fusing parameter rows +
  structure extraction + requirement records + metrics), persist with sync-run
  records, traversal (upstream/downstream full reachability, cycle detection,
  resource limits with explicit incomplete-traversal reporting), validation
  (orphans, duplicate native entities, unresolved edges, stale sync), snapshots.
- API: graph overview/health/nodes/edges/entity detail/dependencies/dependents/
  hierarchy/impact-subgraph/sync/validate + relationship confirm/reject.
- Relationship confirmation: engineer can confirm/reject HEURISTIC edges →
  ENGINEER_CONFIRMED / INVALIDATED.

## Deferred honestly (this pass)
UI Engineering Structure view (§13), incremental sync diffing beyond
full-resync + INVALIDATED marking, drawings/BOM/documents/TEST_REPORT nodes
(no extraction source — declared missing), impact subgraph UI.
