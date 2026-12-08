# WorkBuddy / Coding-Agent Knowledge Pack Guide

## 1. Purpose

This folder is written to be portable across WorkBuddy, Cursor, Claude Code, Codex and other repository-aware coding assistants. It does not assume a specific WorkBuddy product API or claim a live WorkBuddy connection. The repository files are the source of truth; attach/index this folder in whichever knowledge or workspace feature the selected assistant supports.

## 2. First files to load

Load in this order:
1. `WORKBUDDY.md` — short bootstrap and routing instructions.
2. `AGENTS.md` — repository-wide implementation rules.
3. `README.md` — product truth and document map.
4. `WORKSPACE_STATE.md` and `TASKS.md` — current progress and next task.
5. Only the PRDs and skills relevant to the current task.

Do not load the entire research library for every task. Search `docs/research/RESEARCH_INDEX.md` and open only the relevant source notes.

## 3. Skill format

Each skill folder must contain a `SKILL.md` with:
- Name and purpose.
- When to use it.
- Required inputs and prerequisites.
- Allowed tools and forbidden actions.
- Step-by-step procedure.
- Validation and acceptance criteria.
- Failure and escalation behavior.
- Output/report format.
- Source references and version.

Skills are guidance only. They cannot grant permissions or override `AGENTS.md`, approval policy or server-side authorization.

## 4. Recommended skills

- `skills/forge-cad-implementation/SKILL.md`: implement a vertical slice from PRD to tests.
- `skills/fusion-api-read/SKILL.md`: implement/read-only Fusion API inspection.
- `skills/fusion-api-write/SKILL.md`: implement typed, approved CAD operations.
- `skills/cad-verification/SKILL.md`: validate actual Fusion results and report limits.
- `skills/research-and-rag/SKILL.md`: retrieve project evidence with citations and provenance.
- `skills/loop-engineering/SKILL.md`: operate the goal/action/observation/adjustment loop.

## 5. WorkBuddy task prompt template

```text
Read WORKBUDDY.md, AGENTS.md, WORKSPACE_STATE.md and TASKS.md.
Select only the next unblocked task in TASKS.md.
Read the relevant PRD sections and skill before changing code.
Before coding, report: task ID, requirement IDs, acceptance criteria,
files likely to change, risks, and tests to add/run.
Implement one vertical slice. Do not broaden scope.
Run all required checks and inspect the actual output.
If a check fails, diagnose and perform a bounded correction loop.
Do not claim success without evidence.
Update WORKSPACE_STATE.md, TASKS.md and IMPLEMENTATION_LOG.md.
Report changed files, tests/results, limitations and manual validation steps.
Stop and ask for approval before destructive, external or CAD write actions.
```

## 6. Knowledge indexing

If the assistant supports repository indexing, index the entire PRD folder and `skills/`. If it supports only a limited knowledge upload, prioritize `WORKBUDDY.md`, `AGENTS.md`, `README.md`, `10_LOOP_ENGINEERING_AND_AGENT_HARNESS.md`, `12_FUSION_API_IMPLEMENTATION_GUIDE.md`, `14_API_CONTRACTS_AND_SCHEMAS.md` and the active milestone docs.

Keep source URLs in `docs/research/RESEARCH_INDEX.md`; do not copy large vendor documentation pages into the repository. Use concise notes and links to official documentation so the coding agent can verify current API details.
