# Forge CAD Task Backlog

| ID | Task | Requirements / docs | Status |
|---|---|---|---|
| FCAD-000 | Inspect existing repository, runtime, dependencies and tests | README, AGENTS, 07, 08 | DONE |
| FCAD-UI-001 | Implement UI-only shell and all PRD 00 screens with demo data | 00, 01, 02, 05, 06, 07 | DONE |
| FCAD-UI-002 | Premium redesign (engineering-console design system) and value-led copy | 00, 13 | DONE |
| FCAD-BE-001 | FastAPI backend skeleton, SQLite persistence, auth/roles, audit, seed | 07, 08, 14 | DONE (local) |
| FCAD-BE-002 | Agent runs, planner, evidence retrieval, typed registry, approval gate, execution/receipts, verification | 01, 03, 04, 05, 10, 11, 14 | DONE (deterministic local pipeline) |
| FCAD-BE-003 | Knowledge upload/extract/chunk/search/retry + reference loopback connector | 02, 04, 12 | DONE (reference connector) |
| FCAD-E2E-001 | Wire UI to backend APIs with labeled demo fallback + HTTP flow verification | 07, 14 | DONE |
| FCAD-001 | Establish monorepo skeleton, config, CI and migrations | 07, 08, 14 | PARTIAL (local monorepo; CI pending) |
| FCAD-002 | Build read-only Fusion add-in and desktop service | 02, 12, Fusion read skill | OPEN — reference loopback in place, real add-in pending |
| FCAD-003 | Implement project and resource foundations | 00, 04, 07, 14 | DONE (local implementation) |
| FCAD-004 | Implement persistent LangGraph inspection workflow | 01, 10, 13, 17 | PARTIAL (deterministic pipeline; LLM/LangGraph pending) |
| FCAD-005 | Implement typed CAD command registry and approval gate | 03, 10, 11, 14, 16 | DONE (registry + hash-bound approval) |
| FCAD-006 | Implement first native text-to-CAD operation and verification | 03, 05, 11, 12, 15 | PARTIAL (simulated adapter only; native Fusion op pending) |
| FCAD-007 | Add benchmark, adversarial tests and release gates | 06, 15, 16 | OPEN |
| FCAD-008 | Production auth (SSO), WebSocket run events, real CAE/geometry verification adapter | 06, 07, 14, 16 | OPEN |
