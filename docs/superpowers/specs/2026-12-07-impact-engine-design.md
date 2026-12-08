# Forge CAD — Engineering Change Impact Engine (ECIE) Design

Date: 2026-12-07 · Builds on the parameter management system (same day).

## Intent
The agent must understand consequences of changing a parameter/feature/component:
mathematical dependencies, geometric propagation, engineering consequences — with
traceable evidence and honest uncertainty.

## Architecture decisions (builder's calls, per user workflow)
1. **Graph service** `app/services/impact.py`: typed nodes (parameter, sketch,
   sketch_dimension, feature, body, component, requirement, metric, verification)
   and typed edges (DRIVES/DEPENDS_ON/CONSUMED_BY/CREATES/CONTAINS/REFERENCES/
   CONSTRAINS/CONNECTS_TO/DERIVED_FROM/VERIFIED_BY/DOCUMENTED_BY). Every edge
   carries source, revision, verification status (VERIFIED=from Fusion API /
   HEURISTIC=linkage matcher / UNSUPPORTED=missing data) and provenance.
   Node identity: stable Forge-side IDs (parameter row id, native entity names
   qualified by component path) — parameter NAMES are never identities.
2. **Propagation**: full transitive DFS with cycle detection (visiting set) —
   not fixed depth. Cross-component via component-qualified name resolution.
   Geometric consequences beyond graph reachability are reported as UNKNOWN,
   never implied.
3. **Simulation**: capability-honest. Before-metrics are MEASURED via live
   bridge (mass/bbox/body count). The proposed-value simulation requires an
   isolated document copy which the current FusionMCP bridge cannot create —
   reported as NOT_RUN / UNSUPPORTED with reason. Original document is never
   modified during preview (simulation only reads).
4. **Engineering evaluation**: reuses check_constraints + verification checks;
   statuses PASS/FAIL/NEEDS_REVIEW/NOT_RUN/UNKNOWN. No structural/fatigue/
   thermal claims without a real analysis — those are NOT_RUN.
5. **Workflow**: impact-first stage events (RESOLVE_TARGET → BUILD_IMPACT_GRAPH →
   ANALYZE_DEPENDENCIES → VERIFY_REQUIREMENTS → GENERATE_IMPACT_REPORT →
   REQUEST_APPROVAL → EXECUTE_ON_ORIGINAL → RECOMPUTE → VERIFY_ACTUAL_RESULT →
   COMMIT_ENGINEERING_HISTORY) added to the agent's parameter-change path.
   Execution blocks on: unresolved target, revision mismatch, hard-requirement
   violation, unsafe execution. Non-critical unresolved findings require
   explicit engineer authorization (manual approval — never auto-allowlisted).
6. **Persistence**: `impact_analyses` table (project/session/model/revision,
   change_request_id, changes JSON, graph snapshot JSON, findings JSON, approval,
   receipt, actor, timestamp). Cross-revision comparison via listing by model.
7. **UI**: Impact section in the Parameters Workbench propose flow + agent
   conversation summary message.

## Non-goals / honest limits
No joint/BOM/drawing extraction exists → those node types are absent (not
fabricated). Simulated document-copy comparison is NOT_RUN until the bridge
supports it. LLM never invents dependencies.
