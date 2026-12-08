# Forge CAD — PRD & Vibe-Coding Pack

**Version:** 2.0  
**Status:** Expanded product, implementation, algorithm and agent-harness specification  
**Primary CAD target:** Autodesk Fusion 360 Desktop

## Purpose

Forge CAD is a conversational engineering workspace for inspecting, creating and modifying native CAD models through a controlled Fusion Desktop integration. The agent grounds work in live CAD context and project evidence, plans typed operations, requests approval, executes through the Fusion API and reports independently checked outcomes.

This pack is designed for repository-aware coding agents including WorkBuddy, Cursor, Claude Code and Codex. It is portable Markdown, JSON, and skill documentation; it does not assume a proprietary WorkBuddy connector.

## Start here

1. `WORKBUDDY.md` — bootstrap instructions for WorkBuddy and similar coding agents.
2. `AGENTS.md` — mandatory repository-wide rules.
3. `WORKSPACE_STATE.md` and `TASKS.md` — persistent project spine.
4. `README.md` — product truth and document map.
5. `08_IMPLEMENTATION_PLAN.md` — milestone sequence.
6. Load only the PRDs and skills relevant to the selected task.

## PRD map

| File | Purpose |
|---|---|
| `00_PRODUCT_AND_UX_PRD.md` | Product, projects, workspace and UX |
| `01_CONVERSATIONAL_AGENT_PRD.md` | Agent workflow, memory, planning and approvals |
| `02_FUSION_DESKTOP_CONNECTOR_PRD.md` | Desktop service, add-in, events and communication |
| `03_CAD_EXECUTION_ENGINE_PRD.md` | Typed operations and native CAD execution |
| `04_PROJECT_KNOWLEDGE_RAG_PRD.md` | Resource ingestion, retrieval and citations |
| `05_DESIGN_OPTIONS_AND_VERIFICATION_PRD.md` | Options, checks, revisions and recovery |
| `06_GOVERNANCE_EVALUATION_AND_SECURITY_PRD.md` | Governance, security, observability and evaluation |
| `07_TECHNICAL_ARCHITECTURE_AND_API.md` | Architecture, data model and API outline |
| `08_IMPLEMENTATION_PLAN.md` | Milestones and coding workflow |
| `09_RESEARCH_SOURCE_ANALYSIS.md` | Analysis of the original supplied agent research |
| `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md` | IBM Loop Engineering translated into implementation requirements |
| `11_ALGORITHMS_AND_ENGINEERING_METHODS.md` | Requirement extraction, entity resolution, planning, RAG and verification algorithms |
| `12_FUSION_API_IMPLEMENTATION_GUIDE.md` | Autodesk API implementation rules and references |
| `13_WORKBUDDY_AND_AGENT_SKILLS_GUIDE.md` | WorkBuddy portability and skill loading |
| `14_API_CONTRACTS_AND_SCHEMAS.md` | Command, entity, receipt, approval and event contracts |
| `15_TEST_STRATEGY_AND_BENCHMARK.md` | Unit/contract/integration/E2E tests and CAD benchmark |
| `16_SECURITY_THREAT_MODEL.md` | Trust boundaries, threats and controls |
| `17_RESEARCH_LIBRARY_AND_DECISIONS.md` | Curated external references and architecture decisions |

## Skills

- `skills/loop-engineering/SKILL.md`
- `skills/forge-cad-implementation/SKILL.md`
- `skills/fusion-api-read/SKILL.md`
- `skills/fusion-api-write/SKILL.md`
- `skills/cad-verification/SKILL.md`
- `skills/research-and-rag/SKILL.md`

## Product decisions

- Fusion is the source of truth for native geometry.
- The default autonomy mode is Ask before edits.
- LLMs select and parameterize registered tools; they do not execute arbitrary code in Fusion.
- CAD writes require current document/revision, resolved targets, typed command validation and approval.
- Geometry validity is distinct from structural/CAE validation.
- Start with one stateful orchestrator and specialist nodes/tools; add subagents only when a measured need exists.
- WorkBuddy and other coding agents must work in small, testable vertical slices.

## Evidence labels

- **[SOURCE]** directly supported by a cited external source.
- **[PRODUCT DECISION]** established product constraint.
- **[RECOMMENDATION]** proposed implementation requirement.
- **[OPEN DECISION]** requires confirmation before production.

## Vibe-coding operating rules

1. Read the root instructions and current spine.
2. Select one unblocked task only.
3. State requirement IDs and acceptance criteria before coding.
4. Inspect existing repository and tests before edits.
5. Implement the smallest vertical slice.
6. Run actual tests and preserve output/evidence.
7. Update the spine and implementation log after each meaningful loop.
8. Use a maker/checker review before merge for material changes.
9. Use an ADR for architecture changes.
10. Never claim mocked behavior is live Fusion integration.

## Scope and limitations

This pack is an implementation specification, not proof of a working application. Autodesk API support varies by Fusion build and design type. Validate every method against the current Autodesk API reference and installed Fusion version. The pack does not certify a design as safe or production-ready.
