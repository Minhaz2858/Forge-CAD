# NPCGE V2.1 Gap-Closure Matrix (2026-12-08)

Audit basis: direct source inspection of `forge-cad-backend` (cad_ir.py, cad_intent.py,
cad_design_planner.py, cad_generation.py, cad_strategy.py, fusion.py, agent.py, graph.py,
routers/api.py, tests/, docs/superpowers evidence) + live probe
(`GET /api/v1/fusion/live-model` → connected, Fusion 2706.1.17) + suite 267/267.
Prior evidence: `2026-12-08-npcge-v2-live-evidence.md`.

**Audit correction to the spec:** the repo contains **no LangGraph dependency** — the
existing orchestrator is the run/event state machine in `agent.py` (runs, run_events,
plans, command batches, approval gates, project conversation). Per the spec's own
"Do not introduce another major infrastructure layer / do not rebuild existing working
functionality", the central-chat integration target is this pipeline.

## Matrix

| # | Requirement (spec §) | Current implementation | Existing evidence | Missing evidence | Required changes | Status |
|---|---|---|---|---|---|---|
| 1 | Opaque document handles (§4 baseline) | `document_register_handle` / `document_resolve_handle` via `ForgeCAD.handle` attributes; 14 gen ops handle-first | V2 evidence §Stage A; live cleanups | — | — | LIVE_FUSION_TESTED |
| 2 | Duplicate-handle detection (§4.2) | resolve loop `break`s at FIRST matching document | none | AMBIGUOUS_DOCUMENT_HANDLE never raised | scan-all + count matches; block writes on >1 | NOT_IMPLEMENTED |
| 3 | Session-bound identity (§4.1) | handle only; no fusion-session/project/ownership record | none | ownership not provable | generation session binds connector session + project; resolve validates | NOT_IMPLEMENTED |
| 4 | Copy/import handle inheritance probe (§4.3) | export/import ops exist; attribute inheritance behavior unprobed | fusion-copy-research doc (isolation) | handle inheritance on F3D/F3Z round-trip | live probe + registration policy | PARTIALLY_IMPLEMENTED |
| 5 | Identity regression REAL_FUSION demos (§4.4) | partial: stale handle raises; ambiguous names raise | V2 evidence | duplicate names / tab switch / duplicate handles / closed registered doc demos | add-in resolve rewrite + demo script | PARTIALLY_IMPLEMENTED |
| 6 | Six-parameter mutation matrix (§7) | rebuild-loop mutation verified for all six | V2 evidence §Stage A | independent re-run on fresh workspace incl. hole-centre movement proof | regression demo | LIVE_FUSION_TESTED |
| 7 | Strategy library dispatch (§5 Path A) | 4 strategies compose CAD-IR primitives | shaft 0.0000% live; plate live | — | keep as pattern library | LIVE_FUSION_TESTED |
| 8 | LLM intent extraction | `extract_intent_llm` implemented | MOCK_TESTED | never invoked in pipeline | wire into pipeline with provenance | IMPLEMENTED (unwired) |
| 9 | Capability manifest (§5.2) | `SUPPORTED_OPERATIONS` is a bare required-args dict | none | planner has no typed manifest | `cad_capabilities.py` manifest | NOT_IMPLEMENTED |
| 10 | Direct generalized CAD-IR composition (§5.1 Path B) | strategy dispatch only; unknown request → PLATE_WITH_PATTERN or nothing | none | no unseen-component capability | LLM composes CAD-IR JSON from manifest; validate; bounded correction | NOT_IMPLEMENTED |
| 11 | Planning provenance (§5.4) | none (parser label only) | none | provenance not recorded | `planningProvenance` on session + reports | NOT_IMPLEMENTED |
| 12 | Structured LLM planning sections (§5.3) | partial (intent JSON) | mock | full section schema unvalidated | typed planning output + validation | PARTIALLY_IMPLEMENTED |
| 13 | Semantic profile selectors (§8.1) | `MAIN_PROFILE` (largest area) only | shaft live | ambiguity outcomes, expected-area/centroid selectors | selector DSL + resolution outcomes | PARTIALLY_IMPLEMENTED |
| 14 | Face/edge selectors (§8.2/8.3) | none | none | — | probe + implement | NOT_IMPLEMENTED |
| 15 | Offset-plane bracket demo (§10) | pipeline executed live, volume FAIL (43,880 vs 57,920 mm³) | V2 evidence Demo A PARTIAL | correct coordinate mapping | offset-plane sketch-local coordinate verification + fix | PARTIALLY_IMPLEMENTED |
| 16 | Stepped shaft demo (§11) | live, volume exact 0.0000% | V2 evidence Demo B | per-section dimension checks | strategy-specific section verification | PARTIALLY_IMPLEMENTED |
| 17 | Circular flange demo (§12) | strategy code exists (cos/sin circles, no native pattern op) | none live | full live run + PCD mutation moving hole centres | live run + pattern verification | DEFERRED |
| 18 | Native circular pattern / fillet ops (§9) | add-in typed ops `create_hole_pattern`/`create_fillet` exist; NOT in CAD-IR registry | none | — | bridge ops + CAD-IR registry entries | PARTIALLY_IMPLEMENTED |
| 19 | Feature connectivity verification (§9.2) | body count/health only | none | joined-body single-solid proof | connectivity check in verifier | NOT_IMPLEMENTED |
| 20 | Structured failure diagnostics (§15.1) | exception strings in receipts | none | — | typed failure objects | NOT_IMPLEMENTED |
| 21 | Correction planner (§15.2) | bounded retry + workspace rebuild only | MOCK_TESTED | meaningful validated plan adjustment | LLM/deterministic correction planner | PARTIALLY_IMPLEMENTED |
| 22 | Self-correction live demos (§16) | rebuild path mock-tested | none live | 2 controlled REAL_FUSION demos | demo scripts | DEFERRED |
| 23 | Central-chat generation routing (§6) | separate `/cad-generate` endpoint + workbench card; `agent.start_run` has no NPCGE route | V2 evidence (deferred) | chat turn creating a model | intent routing into generation pipeline + run events | NOT_IMPLEMENTED |
| 24 | Conversational continuity (§17) | `chat_session_id` column exists; no follow-up resolution | none | "make it thicker" flow | target resolution + incremental planning + revisions | NOT_IMPLEMENTED |
| 25 | Revision tracking (§17.3) | report_json revision counter only | none | design history | revisions table | NOT_IMPLEMENTED |
| 26 | Cross-conversation retrieval (§19) | none | none | — | session search + model summary retrieval | NOT_IMPLEMENTED |
| 27 | Acceptance gate statuses (§21) | VERIFIED / CORRECTION_REQUIRED only | none | gate separation | status vocabulary + blocking rules | PARTIALLY_IMPLEMENTED |
| 28 | Generation UI in chat (§22) | ParametersWorkbench NPCGE card | API+card verified | chat progress/result/expandable evidence | chat event rendering + result card | PARTIALLY_IMPLEMENTED |
| 29 | Browser verification (§23) | none | none | REAL_BROWSER evidence | playwright run | DEFERRED |
| 30 | Generalization benchmark harness (§13) | none | none | — | harness + benchmark records | NOT_IMPLEMENTED |
| 31 | Unseen component acceptance (§14) | none | none | — | freeze + frozen-planner run | DEFERRED |
| 32 | Verification stack integration (§20) | verify_generation measures params/dims/volume/holes/features; graph.py build_and_sync exists | shaft/plate live | spatial + material + requirement wiring after generation | post-generation stack call | PARTIALLY_IMPLEMENTED |
| 33 | Performance measurement (§25) | none | none | — | stage timings recorded | NOT_IMPLEMENTED |

Legend: statuses per spec §3. P0 = items 2,3,9,10,11,20,21,23,24.
