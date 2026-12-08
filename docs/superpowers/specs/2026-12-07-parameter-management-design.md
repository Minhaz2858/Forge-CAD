# Forge CAD — Advanced Parameter Management System (Design)

Date: 2026-12-07 · Status: approved via user brief (spec is the design source)

## Intent
Forge CAD must understand which parameters control geometry, why they exist, what
depends on them, and what engineering consequences follow when they change — for
complex mechanical/automotive assemblies, not toy shapes.

## Goals
1. Extract ALL parameter categories from Fusion (user, model, sketch dimensions,
   feature parameters) across all components, with ownership and real dependency
   data from the Fusion API (`dependencyParameters`/`dependentParameters`).
2. Persist parameters, calculated metrics and parameter history in the project's
   Engineering Context (source of truth, per model/revision, never mixed).
3. Parameters workbench UI: searchable/filterable server-paginated table,
   grouping, detail panel with dependency graph and history.
4. AI-assisted modification: identify → dependency/constraint check → proposal →
   approval per policy → atomic Fusion execution → recompute → verify → receipt.
5. Honest sync states (8-state model); disconnected Fusion never shows stale as live.

## Non-goals
- CAD kernel math in Forge (Fusion computes).
- Replacing the existing UI shell or operations pipeline.
- Real CAE solve (displacement/safety factors are recorded from external sources
  or marked UNSUPPORTED — never faked as live).

## Constraints & decisions
- SQLite extension of existing schema; unique key (project, model, component_path, name, type).
- Fusion entity tokens are NOT identities — Forge-side stable IDs only.
- Batch writes use `WorkingModel.modifyParameters` when the API version supports it
  (capability-detected at runtime), otherwise sequential expression updates with
  rollback on failure. All-or-none semantics preserved either way.
- `update_parameters_batch` added to AUTO_ALLOWLIST (same policy as update_parameter).
- Bounded extraction (≤600 rows) to respect the 30s bridge timeout; larger
  assemblies paginate server-side.
- Implemented vs mocked: demo fixtures and unsupported metrics are explicitly
  labelled DEMO/UNSUPPORTED in data and UI.

## Builder discretion
- Exact SQL column types, snippet structure, UI layout details, heuristic
  constraint linkage (name/component matching against requirement records).
