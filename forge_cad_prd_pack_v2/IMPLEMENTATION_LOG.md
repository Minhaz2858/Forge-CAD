# Implementation Log

Record each coding-agent iteration here with timestamp, task ID, goal, action, observation, adjustment, tests and evidence.

## 2026-12-04 22:54 GMT+8 — FCAD-UI-001

- **Goal:** Implement the complete UI-first shell from PRD 00 with no backend or Fusion work.
- **Action:** Scaffolded `forge-cad-ui/` (React 19, TypeScript, Vite), added typed demo data and a project-scoped store, built projects, resources, CAD workspace, design options, verification, version history and governance screens, and added a `/api` proxy seam for a future FastAPI backend.
- **Observation:** Initial build failed on an `options` type alias and tests found ambiguous text queries. Both were corrected; demo/live state is labeled throughout and approval/progress never claim a receipt.
- **Adjustment:** Replaced the invalid `ReturnType` alias with `DesignOption[]`; scoped test queries with `findAllByText`/`queryAllByText`; kept the approve button enabled in read-only mode so the policy note is visible.
- **Tests:** `npm run build` passed (tsc + vite, 2229 modules). `npm test -- --run` passed 4/4 (status vocabulary, project isolation, UI-only approval, read-only block).
- **Evidence:** `forge-cad-ui/src` and `forge-cad-ui/dist`; preview server reachable at `http://127.0.0.1:5173/`.
- **Limitations:** No backend, no Fusion connector, no CAD execution, no receipts and no verification results. All data is explicitly demo data.

## 2026-12-05 01:59 GMT+8 — FCAD-UI-002 / FCAD-BE-001/002/003 / FCAD-E2E-001

- **Goal:** Turn the UI-only build into a runnable end-to-end local stack while preserving all functionality and honest demo labeling.
- **Action:**
  - Premium UI redesign: "quiet engineering console" design system (near-black layered surfaces, hairline borders, single indigo signal color, Inter + JetBrains Mono, tabular numerals), persistent bottom status bar, value-led headings/copy.
  - Created `forge-cad-backend/` (FastAPI + SQLite + Pydantic) with `app/` (config, db, auth, audit, ids, seed, connector, routers/api.py, services/{registry,planner,knowledge,fusion,verification,execution,approval,agent,state}), tests, requirements.txt and pytest.ini.
  - Wired the React app to `GET /api/v1/state` and action endpoints via `src/api/client.ts`; kept a clearly labeled demo fallback when backend is unreachable; added `/api/v1` Vite proxy.
  - Started three services: UI `:5173`, backend `:8000`, reference loopback connector `:8787`.
- **Observation:** Backend tests initially failed on seed serialization, dimension inference, hash mismatch and command row shape — each fixed at root cause. UI upload response used raw snake_case `project_id`; normalized to camelCase `projectId` to match the contract. API tests, backend tests, UI build/lint/tests all pass.
- **Adjustment:** TDD across core/pipeline/API/connector; FastAPI telemetry disabled for clean test runs; approval is hash-bound and revision-freshness checked; all execution receipts explicitly `liveFusion:false`.
- **Tests:** Backend 16/16 pytest; UI 4/4 vitest; `npm run build` passed; `npm run lint` 0 errors (2 pre-existing Fast Refresh warnings).
- **Evidence:** HTTP flow exercised over running services: `state` (3 projects, 11 tools) → create project → upload evidence (`INDEXED`) → agent run (`AWAITING_APPROVAL`, 3 operations) → wrong-hash approval rejected HTTP 400 → correct-hash approval = `APPROVED` + `COMPLETED` + 3 simulated receipts (`SIMULATED_FUSION_ADAPTER`) → evidence search scoped to project → verification run created → governance identity/autonomy round-trip → cross-project access denied HTTP 403. All 4 endpoints HTTP 200.
- **Limitations:** No live Fusion desktop add-in; connector is a loopback reference. No real geometry/CAE verification. Header-based dev auth only. WebSocket run events and real verification adapter remain open.

## 2026-12-05 02:10 GMT+8 — AI agent setup completion (PRD 01 + PRD 10 audit)

- **Goal:** Verify the conversational agent against PRD 01 and PRD 10 and implement the missing agent-setup requirements.
- **Audit findings (9 gaps):** no LOOP-001 goal contract; EXECUTING/VERIFYING transitions not persisted; dependent commands kept executing after failure; no dispatch-time approval/revision revalidation; requirements lacked confirmation flag + material extraction; plan lacked expectedChanges/deliverables; run lacked traceability meta; no CAD-analysis tool group; APPROVED event overwrote AWAITING_APPROVAL.
- **Action (TDD, 9 new tests written first):** added `goal_contracts` table + additive column migrations (`db.py`); `REGISTRY_VERSION 1.1` with `mass_properties`/`measure_geometry` READ ops (`registry.py`); requirement `confirmation` field + material extraction + `PLANNER_VERSION 2.0` + expectedChanges/deliverables (`planner.py`); goal contract build/persist + agentMeta in `get_run` (`agent.py`); APPROVED as new event + batch marked APPROVED (`approval.py`); dispatch hooks (unapproved refused, stale revision refused, FAILED batch not re-replayed), stop-on-failure with BLOCKED commands, rootCause classification, EXECUTING/VERIFYING/terminal events (`execution.py`); plan fields exposed in `GET /plans/{id}` (`routers/api.py`).
- **Tests:** 25/25 backend pytest (16 prior + 9 new). UI 4/4 vitest, build passed. HTTP smoke: goal contract (7 requirement IDs, budgets, stop/escalation conditions), agentMeta (planner 2.0 / registry 1.1 / connector mode), expectedChanges + 4 deliverables, approval → 3 receipts COMPLETED, transitions `[RECEIVED…APPROVED, EXECUTING, VERIFYING, COMPLETED]` all persisted.
- **Note:** connector (:8787) and UI dev server (:5173) were restarted after session cleanup killed their background tasks; all three services + UI→backend proxy now 200.
- **Limitations:** LangGraph/LLM planner remains deterministic (PRD 01 §2 bounded-LLM decisions still pending); organization memory scope not implemented; no live Fusion connector.

## 2026-12-06 13:00 GMT+8 — End-to-end completion increment (PRD 01 §2/§13, PRD 07)

- **Trigger:** User screenshot of the CAD workspace; request to complete the project end to end.
- **UI bug fix:** The pending plan card pushed its Approve/Reject actions below the fold (decision point not visible). Restructured the card: header → tags → hashes → actions, with long sections collapsed into a `<details>` "Plan details" block. Also corrected stale copy: approval footnote now says approval is recorded by the backend (server-side), and composer note says "simulated execution, no live Fusion".
- **SSE run events (PRD 07):** new `GET /api/v1/agent-runs/{run_id}/stream` (StreamingResponse, snapshot + incremental run_events + terminal event, 60s cap). UI: `streamRunEvents` in the API client; AppContext `trackRun` opens the stream after startRun/approve, refreshes on each distinct state, closes on terminal. Verified live: full sequence snapshot→RECEIVED→…→APPROVED→EXECUTING→VERIFYING→COMPLETED streamed while approving over HTTP, including through the Vite proxy.
- **Organization memory (PRD 01 §13):** new `org_standards` table + `app/services/org.py` (org-scoped search, APPROVED-only), two seeded standards for org_forge, standards enter runs and the state payload as provenance-tagged `ORG_STANDARD` evidence; isolation test proves no cross-org leakage. Existing dev DB was patched with the standards (seed guard skips existing DBs).
- **Bounded LLM planner (PRD 01 §2):** `extract_requirements_llm` in planner.py — env-gated (FORGE_LLM_BASE_URL/API_KEY/MODEL), OpenAI-compatible chat call at temperature 0, output strictly validated against the registry type/unit vocabulary (unknown types and invalid units dropped), falls back to the deterministic planner on any failure; `agentMeta.llmPlanner` reports honestly (false until env keys are configured).
- **Tests:** backend 31/31 pytest (9 new in `tests/test_agent_completion.py`); UI build + lint clean, 4/4 vitest.
- **Limits remaining:** real Fusion desktop connector, production auth/SSO, and enabling an actual LLM endpoint (needs user-provided key).

## 2026-12-06 13:20 GMT+8 — LLM key setup UI + Fusion 360 live bridge + add-in

- **LLM settings (user request "one place to setup LLM api key"):** new `app/services/llmsettings.py` (settings-table storage, env fallback, masked key) + `GET/PUT/DELETE /api/v1/governance/llm` (manage permission for writes) + Governance page "Model intelligence (LLM planner)" card with save/clear and honest status. Planner prefers settings over env. Verified over HTTP: save → `apiKeyMasked: "sk-…1234"`, full key never returned; clear → env fallback.
- **Fusion live bridge:** connector v2.0.0 gains add-in endpoints (`/ipc/v1/addin/heartbeat|commands|results`); `/ipc/v1/commands` forwards to a heartbeating add-in (wait up to 15 s) and returns its real receipt as `FUSION_ADDIN_LIVE`; without an add-in it stays simulated; timeout = FAILED receipt with `recovery_required:true`, never success. Status `liveFusion` reflects actual heartbeat freshness.
- **Fusion 360 add-in:** `fusion360-addin/ForgeBridge/` (manifest + ForgeBridge.py, py_compile-verified). Heartbeat loop, claims pending envelopes, executes create_sketch / create_extrusion / create_hole_pattern / create_fillet / update_parameter / inspect / mass_properties / measure_geometry through the adsk API with mm→cm conversion, saves a checkpoint per write, returns honest receipts. Install guide in `fusion360-addin/README.md`; one-command launcher `start-stack.sh` (LIVE_FUSION=1 for live mode).
- **Bugs found by live-mode verification (fixed + regression-tested):**
  1. Partial adapter receipts crashed dispatch (`KeyError: receipt_id`) — `_normalize_receipt` now fills all required fields; connector stale-revision responses are complete receipts.
  2. Adapter-returned FAILED receipts did not stop the batch (status stayed COMPLETED) — dispatch now stops dependents on any FAILED receipt.
  3. `backend.liveFusion` reported configuration, not liveness — state now queries the actual adapter with a guard.
  4. Simulated connector rejected the backend's real revision as stale — simulated mode follows the plan as source of truth; staleness is checked by the live add-in.
- **Tests:** 42/42 backend pytest (6 new: LLM settings ×5, partial-receipt regression ×1); UI build/lint clean, 4/4 vitest. Live chain verified: approval → HttpFusionAdapter → connector → 3 receipts COMPLETED → run COMPLETED, `liveFusion:false` honestly until the add-in heartbeats.

## 2026-12-06 13:58 GMT+8 — Removed all fabricated content (user request)

- **Trigger:** User screenshot: fake seeded content still visible while the backend was connected (demo assembly tree, fake 3D viewport scene, fake evidence `Subframe_Requirements.pdf`).
- **Seed rewrite:** `seed.py` now contains configuration only — users, tool registry (13 entries), approved org standards, settings, connector device registration, and ONE empty "Sandbox" project container. Removed: fake projects, documents, assembly nodes (BracketBody/HolePattern4/mount brackets), resources + evidence chunks, design options, verification checks, revision history, audit entries, and the seeded agent run. Fresh DB verified: zero fabricated rows.
- **UI changes:** demo data (`demoData.ts`) is now an offline-only fallback applied exclusively when the backend fetch fails; a `stateResolved` gate shows a "Connecting to the Forge CAD backend…" shell so connected users never see a demo flash. Viewport: the fake 3D SVG scene renders ONLY in offline demo mode; connected mode shows an honest empty state ("Forge CAD does not display fabricated geometry — run the ForgeBridge add-in to stream your real model"). Assembly browser empty state points at the add-in; evidence empty copy explains the evidence-first rule; DEMO badge replaced by EMPTY/LIVE TREE.
- **Tests updated to be fixture-independent:** `test_core.test_project_state_is_isolated` and `test_agent_setup.test_dispatch_revalidates_document_revision_before_write` now create their own rows instead of relying on seeded fixtures; UI tests await the resolved state (`findByRole`).
- **DB reset:** previous dev DB backed up to `forge-cad-backend/data/backups/forge_cad_pre_reset_20261206_135632.db`, then wiped; fresh seed applied.
- **Verification:** 42/42 backend pytest, 4/4 UI vitest, build + lint clean, all services 200. Connected `/state` shows: 1 empty project, 0 resources/assembly/evidence/options/checks/revisions/audit, no document, honest `liveFusion:false`.

## 2026-12-06 16:20 GMT+8 — FusionMCP live adapter (user's Fusion 360 MCP bridge)

- **Discovery:** User screenshot shows Fusion 360 running with a FusionMCP add-in: "Fusion MCP bridge listening on 127.0.0.1:9876". Port 9876 is NOT reachable from this machine (Fusion closed, or runs on another computer).
- **Implementation:** New `McpFusionAdapter` in `app/services/fusion.py` — JSON-RPC over HTTP streamable MCP transport (initialize + Mcp-Session-Id, notifications without id, SSE or JSON responses), dynamic `tools/list` discovery (no hardcoded tool vocabulary), fuzzy operation→tool matching (sketch/extrude/hole/fillet/parameter/mass/measure families), typed quantities flattened for tool arguments, honest receipts (`FUSION_MCP_LIVE`, tool errors → FAILED + recovery_required, unknown operation → FAILED "no matching tool").
- **Adapter priority:** MCP bridge auto-probe (5 s TTL cache) → connector IPC (FORGE_FUSION_IPC_URL) → simulated. Config: FORGE_FUSION_MCP_URL overrides the default http://127.0.0.1:9876.
- **Tests:** 7 new in `tests/test_fusion_mcp.py` (status/tools inventory, operation mapping with quantity flattening, tool-failure honesty, unknown-operation failure, adapter priority, unreachable fallback, probe caching). 49/49 backend total.
- **Status:** bridge currently unreachable → stack honestly reports LOOPBACK_REFERENCE_CONNECTOR / liveFusion:false. When the FusionMCP bridge answers (same machine re-run, or FORGE_FUSION_MCP_URL=<host>:9876 for LAN), the stack flips live automatically on the next probe.

## 2026-12-06 16:35 GMT+8 — LIVE: real text-to-CAD into the user's Fusion 360 session

- **Discovery:** FusionMCP.py (on this Mac) is a raw-TCP Python-execution bridge: `{"id","code"}` JSON line in → code runs on Fusion's main thread with adsk in scope → `{"id","result":<stdout>,"error":<traceback>}` out. Not HTTP-MCP at all.
- **Adapter rewritten:** `FusionMcpBridgeAdapter` — socket transport, registry-validated snippets per typed operation (user text never reaches exec), mm→cm conversion, honest FAILED receipts for Fusion exceptions (`recovery_required:true`).
- **Live API bugs found by real execution (fixed):** `bodies` → `bRepBodies`; `xYPlane` → `xYConstructionPlane`; snippets never printed `_out` (added print epilogue); hole grid assumed dimensions — now derives positions from the body's actual bounding box.
- **Test isolation:** `fresh_db` pins MCP auto-detect to a dead port so a live bridge can't pollute tests; fallback test no longer assumes 9876 is down.
- **PROOF — full live cycle over HTTP:** "Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset" → plan (3 ops) → hash-bound approval → 3/3 receipts `COMPLETED` via `FUSION_MCP_LIVE` (Sketch4 → Extrude4 → Extrude5-8 hole cuts) → independent inspection: 1 body, 10 faces (plate + 4 through holes = exactly 10), bbox 120 × 250 × 8 mm.
- 49/49 backend tests. UI shows real document "Untitled / live / Live Fusion session" with `liveFusion:true`.

## 2026-12-06 16:45 GMT+8 — UI consistency and declutter pass (user: "UI too messy")

- **Contradiction fixes (critical):** after going live, several surfaces still claimed Fusion was disconnected. All status surfaces now derive from `backendInfo.liveFusion`: topbar chip ("Fusion: Live/Simulated/Offline"), bottom status bar (dot + label + right text), trust banner (green "LIVE FUSION" state with version + document), connection drawer (bridge details, dispatch path), sidebar card. Backend: `build_state` overrides project `fusionState` to CONNECTED when the adapter is live, and `backend` now carries `fusionVersion` + `fusionDocument`.
- **Copy overhaul:** viewport chip/bottom/empty state are live-aware (FUSION LIVE chip; positive connected message naming the real document); assembly browser and evidence empty copy corrected (FusionMCP, not ForgeBridge); agent composer foot dynamic ("Live Fusion session connected — approved plans execute real geometry").
- **Declutter:** viewport context card moved below the toolbar (was overlapping it); evidence cards collapsed by default; verification summary capped at 3 lines with "+N more in Verification"; removed the stale connection-state ladder.
- **Verification:** build clean, 4/4 UI tests, 0 lint errors, all services 200. State payload consistent: FUSION_MCP_LIVE / liveFusion:true / Fusion 2706.1.17 / document Untitled / project CONNECTED.

## 2026-12-07 00:20 GMT+8 — Clarification heuristic fix (user's nut test blocked)

- **Problem:** "Create a 30 mm by 30 mm nut blank, 12 mm thick, with one 16 mm hole in the center" → CLARIFICATION_REQUIRED demanding edge_offset — meaningless for a single centered hole.
- **Fix 1 — heuristic:** `missing_critical_details` now skips edge_offset for hole_count ≤ 1 or when the message says "center"; hole params are only critical when the message has hole/nut intent; "nut" added as trigger word.
- **Fix 2 — LLM variance hardening:** a qwen4-max extraction once dropped hole_count (reasoning-model variance). New `planner.merge_requirements`: union by type, deterministic parser backfills LLM gaps, LLM wins conflicts. agent.py always merges.
- **Tests:** +4 (centered-hole plans not clarifies; multi-hole without offset still clarifies; merge backfills gaps without duplicates; LLM wins conflicts). 53/53 total.
- **Verified:** nut prompt → AWAITING_APPROVAL with 3-op plan, 3/3 consecutive runs stable, llmPlanner:true. Backend restarted sandbox-free.

## 2026-12-07 10:35 GMT+8 — Run log / observability surface + nut hole fix

- **User asks:** collect all logs, agent work, every function call.
- **Nut failure diagnosed:** edge_offset (20 mm, from the LLM) pushed the ⌀16 circle outside the 30 mm blank → Fusion honestly refused ("No target body found to cut"). **Fix:** hole grid centers when the interior collapses (span == 0 → body center), clamps to body bounds, and honestly errors when the hole diameter exceeds body dimensions. Regression test added.
- **function_calls table:** every adapter invocation logged (run_id, command_id, operation, request envelope JSON, full receipt JSON incl. generated Fusion snippet, ok, at). Live adapter receipts now carry `functionCall: {transport, snippet}`. Pre-trace runs get synthesized calls from commands + receipts.
- **Trace API:** `GET /agent-runs/{id}/trace` (run, events, messages, plan, functionCalls, audit-matched-to-run) + `GET /projects/{id}/agent-runs` (list with per-run call counts).
- **Run log UI page** (`/runlog`, sidebar "Run log"): run list with status/call-failure counts; trace view with state transitions, plan chips, expandable function-call cards (request envelope + full receipt JSON), audit entries.
- **PROVEN:** fresh nut run → COMPLETED, 3/3 calls ok; hole call result `{'holes': ['Extrude3'], 'count': 1, 'grid_extent_cm': [1.0, 1.0, 4.0, 4.0]}` — hole centered in the 30 mm blank despite the 20 mm offset. Trace shows 11 events + 3 calls with snippets (863/1069/2488 bytes). 54/54 backend, 4/4 UI.

## 2026-12-07 10:55 GMT+8 — AUTO_ALLOWLISTED autonomy activated (user: "why every time need approve?")

- Approval gate is PRD-01 by design; the dormant AUTO_ALLOWLISTED governance mode is now real.
- **registry.py v1.2:** explicit `AUTO_ALLOWLIST` frozenset (reads, sketch, extrude, holes, fillet, parameters) + `plan_is_auto_allowlisted`. Future destructive ops are NOT auto-approved until deliberately added.
- **agent.start_run:** when autonomy mode is AUTO_ALLOWLISTED and all plan ops are allowlisted → system approval via `approval.approve_plan` with `usr_admin`, event AUTO_APPROVED, agent message explaining the execution, audit `AUTO_APPROVAL` (actor system:auto_allowlisted), immediate dispatch. Non-allowlisted ops or Ask/Read-only modes keep the manual gate.
- **UI:** Governance AUTO card now active with real scope description; plan card badge is live-aware (LIVE FUSION vs UI SIMULATION).
- **Tests:** +3 (auto executes w/ receipts+audit; non-allowlisted op still waits; Ask mode unchanged). 57/57 backend, 4/4 UI.
- **PROVEN live:** 40×40×14 nut blank w/ centered ⌀20 hole → COMPLETED with no approval click, engineer identity (no approve permission), hole centered, audit AUTO_APPROVAL. Mode left ON per user's request; selectable in Governance.

## 2026-12-07 11:20 GMT+8 — REAL Fusion prototype in the viewport (user ask)

- `GET /api/v1/fusion/screenshot`: adapter runs `app.activeViewport.fit(); saveAsImageFile("/tmp/forge_cad_viewport.png", 1200, 800)` through the FusionMCP bridge; backend streams the PNG (same machine). Honest errors when no live session / capture fails.
- Viewport live mode: shows the real Fusion prototype image, "Refresh capture" button, auto-capture after every executed plan and on connect. Stats card retained.
- Verified: PNG 1200x800 captured live showing the actual 40×40 nut blank with ⌀20 hole from the user's session; proxy path works. 57/57 backend, 4/4 UI.

## 2026-12-07 12:35 GMT+8 — Existing-model awareness (user: "agent not able to recognize the existing model")

- **Problem:** "Make the center hole larger: 30 mm diameter" on an existing nut → CLARIFICATION_REQUIRED demanding length/width/thickness — the agent treated edits as new-part requests and was blind to the live model.
- **Fix:** inspect snippet now returns `bbox_mm` + `holeDiameters_mm` (circular edges of the last body, deduped); agent.start_run builds `model_context` from the live bridge; planner `apply_model_context` inherits missing dims (length/width/thickness from bbox, hole diameter/count from circular edges) when edit-intent words are present; LLM prompt includes the model state so qwen4-max outputs the complete final requirement set.
- **PROVEN live:** "Make the center hole larger: 30 mm diameter" → COMPLETED, 3/3 calls (sketch → extrude union fills old hole → cut 30 mm) → real geometry: holeDiametersMm [30.0], bbox unchanged 50×50×15. Auto mode, no clicks.
- Tests: +2 (edit-intent inheritance, create-new still clarifies). 59/59 backend.
- Note: user's Fusion shows "Document limit has been reached — Read-Only" banner (Fusion personal document limit); unrelated to Forge but they should save/close old documents.

## 2026-12-07 12:55 GMT+8 — Full Fusion API capability (user: implement FUSION_API_OBJECT_MODEL_REFERENCE.md)

- **Two new registry operations (v1.3):** `fusion_api_probe` (tier 0, READ, allowlisted — dir() introspection of live objects: app/ui/design/root/body/sketch/extrudeFeatures) and `fusion_script` (tier 3, WRITE, NOT auto-allowlisted — reviewed Python against the full documented API on Fusion's main thread).
- **Script guardlist:** 8000-char cap + blocklist (os/sys/subprocess/socket/shutil/urllib/requests/importlib/__import__/open/eval/exec/__builtins__/globals/locals/compile/input) + compile() syntax check. Honest FAILED receipts on violations.
- **Intent-based planning:** `planner.extract_intent` — one LLM call returns EITHER typed requirements (faithfully expressible) OR a script proposal (polygons, revolve, sweep, loft, slots, text, threads…). Agent: script proposal short-circuits the typed clarification (fixes ordering bug), builds a tier-3 script plan → AWAITING_APPROVAL even in auto mode. Second-chance `plan_script_operation` for bare-inspect fallbacks. `fusion_api_probe` auto-allowlisted for live signature discovery.
- **Knowledge:** FUSION_API_OBJECT_MODEL_REFERENCE.md ingested into Sandbox (319 chunks) — the agent cites the object-model reference as evidence.
- **PROVEN live end-to-end:** "Create a hexagonal nut: 6-sided polygon 24 mm across flats, 12 mm thick, ⌀14 hole" → typed ops CANNOT express a hexagon → LLM wrote a 3372-byte polygon script → manual approval (tier 3 gate held) → executed → real geometry: hexagonal prism, 8 faces, bbox 27.7 × 24.0 × 12.0 mm (across-corners 27.7 = 24/cos30° ✓). 62/62 backend, 4/4 UI.

## 2026-12-07 14:10 GMT+8 — Modern-assistant interaction model (user: "like ChatGPT")

- **Conversation memory:** planner.recent_conversation (last 12 messages across runs) feeds extract_intent — the agent reasons over what was already built/agreed before interpreting a request.
- **LLM-decided clarification:** extract_intent option C returns a natural question when a value is genuinely unknown AFTER using model state + history. agent.start_run honors intent.clarify (no registry field names). natural_clarification() converts template-missing lists into one human question (LLM) with template fallback only when no LLM.
- **Persistent thread:** GET /projects/{id}/conversation (all messages across runs, chronological) + agent panel renders one continuous thread (ChatGPT-style) instead of per-run snapshots. History dropdown retained for per-run deep dives.
- **PROVEN live:** "Make it round instead" (no dimensions, references prior work) → agent used memory + model state → autonomous COMPLETED (2 receipts: circle sketch + extrude). Conversation endpoint: 100 messages chronological.
- Tests: +3 (clarify branch with mocked LLM, natural fallback without LLM, conversation endpoint merge+chronology). 65/65 backend, 4/4 UI.

## 2026-12-07 15:35 GMT+8 — Conversation redesign (Claude-style, user spec)

- **Turn grouping:** buildTurns() groups messages under the initiating engineer message (runId when present, sequential fallback). Engineer = compact right-aligned accent bubble ("You"); agent = open left markdown; timestamps secondary.
- **Markdown:** react-markdown for agent replies (lists, code, bold) with themed .message-md styles.
- **Status rows:** progress/verification/system events render as compact muted rows (icon + text); execution rows get a "Run log ↗" link; hashes stay behind Show hashes/Show more. Plan card unchanged (collapsible, PENDING opens).
- **Clarification prominence:** kind=clarification renders a prominent accent card "Forge needs your input" with an "Answer below" button focusing the composer.
- **Composer:** rounded single-row with inline "+" attach; removable target chip when an entity is selected (clears via selectNode(null)); IME-safe Enter (composition events respected); Shift+Enter newline preserved; auto-scroll only when near bottom (or on send).
- **Verified headlessly:** 32 turns, 32 user bubbles, 33 status rows, 40 markdown blocks, 5 clarify cards, zero page errors. Old threads render correctly (persisted verbose text preserved for old runs).
- Files: AgentPanel.tsx (conversation/composer rewrite), index.css (turn/bubble/status/clarify/chip/md styles), package.json (+react-markdown).
- Limitations: no token-level streaming (SSE events drive progress + status rows only); old runs keep their original verbose texts; attached images stored but not content-parsed.

## 2026-12-07 16:35 GMT+8 — Engineering Context System implemented (5 tabs)

- **Backend:** engineering.py service (typed records store, 10 DEMO-labelled fixtures mirroring real session history, agent service interfaces get_component_parameters/get_component_requirements/get_component_interfaces/get_material_properties/get_analysis_results/get_design_decisions/get_cad_operation_history/get_component_details), engineering_records table, endpoints GET /projects/{id}/engineering + /operations + /agent/component-context. Fusion inspect extended with live parameterRows (userParameters). Agent prompt gains engineering context when a known component is mentioned.
- **Frontend:** EngineeringContext.tsx — 5 tabs (Model preserves the live outline, Parameters searchable table, Operations chronological expandable history from real receipts, Intelligence category-filtered provenance-tagged records with DEMO tags, Knowledge pointer to resources). Floating slide-over + collapse preserved.
- **Verified:** 69/69 backend, 4/4 UI, headless: all 5 tabs render (29 ops, 10 records, 10 DEMO tags), live outline preserved, zero errors.

## 2026-12-07 16:40 GMT+8 — Project-scoped persistent Engineering Context architecture

- **One Project = One persistent Engineering Context = N Chat Sessions.** New tables: engineering_contexts (project UNIQUE, schema/context version, last_synced) + chat_sessions (references context). Migrations: projects.engineering_context_id/active_model_id, runs.chat_session_id/model_id, engineering_records.model_id/revision_id.
- engineering.py: ensure_context (idempotent), create/list/active_session, bump_context_version (structural record changes), touch_sync. add_record bulk-seeds without per-record bumps.
- agent.start_run binds every run to the project's active session; sessions share the context. Fixtures seed with one version bump.
- Endpoints: GET/POST /projects/{id}/chat-sessions; engineering payload carries context identity.
- All 9 acceptance scenarios tested (test_engineering_context_architecture.py): 1 context per project, shared across sessions, record sharing, ops history shared, project isolation, persistence, stale-revision detection, model scoping. 79/79 backend tests.
- UI: "EC · v{n}" identity chip in the panel header (tooltip = full id). Live-verified: new project → context → 2 sessions share it → run bound to session → same context.

## 2026-12-07 17:20 GMT+8 — Multi-session workspace implemented

- **Session APIs:** GET/POST /projects/{id}/chat-sessions, GET /chat-sessions/{id}/messages (session-isolated messages + plan via runs join), PATCH rename, DELETE (runs unfiled, context untouched). RunRequest.sessionId → start_run binds the run to the requested session (validates project match).
- **UI:** compact session selector bar at the top of the chat — current session title, dropdown with + New conversation, per-session open/delete (confirm), last activity + run counts. Sending from a selected session binds the run to it; new session = empty thread.
- **Verified live:** 2 sessions → same context; run bound explicitly to session 1 → s1 has 5 messages + plan, s2 has 0 (isolated); rename works; delete keeps the context + 10 records; session bar renders with menu.
- 82/82 backend tests (+3 session isolation/rename/delete/binding-rejection), 4/4 UI.
