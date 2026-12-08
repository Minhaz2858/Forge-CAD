# Workspace State

**Project:** Forge CAD  
**PRD pack:** v2.0  
**Status:** End-to-end local stack implemented and verified: React/TypeScript UI (`forge-cad-ui/`) wired to a FastAPI backend (`forge-cad-backend/`) with SQLite persistence, an agent/approval/execution pipeline, project knowledge ingestion, and a reference loopback Fusion connector. No live Autodesk Fusion desktop session is present — all CAD execution is honestly labeled simulated.

## Current milestone
Milestone 1 — End-to-end local stack (see `08_IMPLEMENTATION_PLAN.md`). Milestone 0 foundation complete.

## Verified implementation
- PRD pack and coding-agent knowledge files created; external reference library curated and linked.
- UI: six screens plus governance/connection surfaces — projects, resources, CAD workspace, design options, verification, version history, governance — with a premium engineering-console design system and project-scoped state.
- Backend: FastAPI app on `:8000` (`/api/v1`) — SQLite persistence, Pydantic contracts, identity/roles/permissions, project isolation, audit trail, seed data.
- Agent pipeline: persisted runs, deterministic requirements/planner, evidence retrieval, typed operation registry, durable approval gate with plan/batch hash binding and revision freshness checks, command dispatch, receipts, verification statuses.
- Agent setup completion (PRD 01 + PRD 10): per-run machine-readable goal contracts (LOOP-001) with budgets and stop/escalation conditions; every run-state transition persisted including EXECUTING/VERIFYING and terminal states; failure isolation stops dependent commands (BLOCKED) with rootCause classification; dispatch-time approval + revision revalidation hooks (LOOP-008); requirement schema with confirmation flags and material extraction; plan expectedChanges/deliverables; agentMeta traceability (planner/registry/connector versions); CAD-analysis tool group (mass_properties, measure_geometry).
- Completion increment (PRD 01 §2/§13, PRD 07): SSE run-event streaming (`/agent-runs/{id}/stream`, wired into the UI agent panel via EventSource); organization memory (`org_standards` with org-scoped isolation and ORG_STANDARD provenance-tagged evidence); bounded LLM planner hook (env-gated OpenAI-compatible endpoint, strict registry-vocabulary validation, deterministic fallback, honest `agentMeta.llmPlanner` flag); pending plan card restructured so hashes + approval actions are always above the fold with details collapsed.
- Knowledge: file upload with checksum + storage, text/CSV chunk extraction with source locators, project-scoped search, retry.
- Connector: reference loopback Fusion adapter on `:8787` (`/ipc/v1`), plus in-process simulated adapter fallback; both report `liveFusion:false`.
- UI wired to backend via `/api/v1` proxy with a labeled demo fallback when backend is unavailable; UI loads canonical state from `GET /state`.

## Verification evidence
- Backend: 31 pytest tests pass (core, pipeline, API, connector, agent setup, completion increment).
- UI: `npm run build` passed; `npm test -- --run` passed 4/4; `npm run lint` 0 errors (2 pre-existing Fast Refresh warnings).
- HTTP flow exercised: state → create project → upload evidence → agent run with goal contract (7 requirement IDs, budgets, stop/escalation conditions) → wrong-hash approval rejected 400 → correct-hash approval = APPROVED + COMPLETED + 3 simulated receipts → all transitions persisted (`RECEIVED…APPROVED, EXECUTING, VERIFYING, COMPLETED`) → SSE stream delivered the same transitions live during approval → org standards appear as ORG_STANDARD evidence with provenance → evidence search → verification run → governance round-trip → cross-project access denied 403.
- All four endpoints return HTTP 200: UI `:5173`, UI proxy `/api/v1`, backend `:8000`, connector `:8787`.

## Not yet verified / honest limits
- The Fusion 360 add-in code ships and the connector bridge is fully tested, but the add-in has not been executed inside a real Fusion session on this machine — real geometry execution is pending the user's Fusion 360 install step (`fusion360-addin/README.md`).
- LLM planner hook is implemented and configurable from the Governance UI, but no real endpoint has been configured yet (deterministic planner in use until then).
- No engineering/CAE validation was executed; verification statuses remain honest (`NOT_ASSESSED` / `NOT_SUPPORTED` where applicable).
- Authentication is header-based (`X-Forge-User`) for local development, not production-grade SSO.

## Next action
Replace the loopback connector with a real Fusion desktop add-in over IPC for Milestone 2; add production auth, WebSocket run events, and a real CAE/geometry verification adapter. All UI and API seams are in place.
