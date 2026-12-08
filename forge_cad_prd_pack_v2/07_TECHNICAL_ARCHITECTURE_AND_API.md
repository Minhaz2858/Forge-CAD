# Technical Architecture, Data Model and API Contracts

## 1. Architecture decision

Use a cloud-capable web/backend architecture with local Fusion
execution. Cloud owns identity, projects, LangGraph, LLM, retrieval,
planning, approval and reporting. Local service/add-in owns Fusion
session inspection, native CAD operations, recompute and local recovery.
Fusion is source of truth for geometry.

## 2. Proposed stack

-   Frontend: Next.js / React / TypeScript.
-   3D preview: Three.js or supported Autodesk viewer approach, subject
    to licensing/format validation.
-   API: Python + FastAPI.
-   Agent: LangGraph.
-   Model: provider abstraction with structured tool calling.
-   CAD: Fusion Desktop Python add-in.
-   Local service: Python background process initially.
-   Cloud connection: authenticated outbound WebSocket.
-   Local IPC: loopback-only HTTP or named pipe.
-   Database: PostgreSQL.
-   Retrieval: pgvector + keyword search.
-   Files: S3-compatible object storage.
-   Queue/cache: Redis if needed.
-   Observability: Langfuse or equivalent.
-   Schemas: Pydantic.

These are recommendations, not claims that dependencies are already
installed.

## 3. Boundaries

-   Web frontend: interaction only; no direct CAD execution.
-   API: auth, authorization, projects, resources, runs, devices.
-   LangGraph: workflow state, planning, retrieval decisions, approval
    pause/resume.
-   CAD command service: operation registry, schema/policy validation
    and dispatch.
-   Desktop service: authenticated connection, local queue and delivery.
-   Fusion add-in: Fusion API context, native reads/writes and receipts.
-   Knowledge service: ingestion, parsing, indexing, retrieval and
    provenance.
-   Verification: independent checks; CAE via external solver
    integration.

## 4. Execution flow

User request → LangGraph understanding/inspection → evidence retrieval →
plan → policy validation → engineer approval → approved command batch →
outbound WebSocket to desktop → local IPC to add-in → validate
document/revision/target → native Fusion operation → receipt →
verification → UI report.

## 5. Concurrency and recovery

MVP: one write batch per Fusion document at a time. Detect manual Fusion
edits through revision/context fingerprint. Stale plans stop. On
disconnect, uncertain writes become `RECOVERY_REQUIRED`; never silently
replay.

## 6. Core data entities

-   `Organization`: id, name, policy_config.
-   `User`: id, organization_id, email, display_name, status.
-   `Project`: id, organization_id, name, domain, owner_id, status.
-   `ProjectMember`: project_id, user_id, role.
-   `DesktopDevice`: id, organization_id, user_id, connector_version,
    status, last_seen_at, revoked_at.
-   `FusionSession`: id, device_id, fusion_version, status,
    active_document_id.
-   `FusionDocument`: id, project_id, Fusion file ID where available,
    display_name, type, revision, context_fingerprint.
-   `ProjectResource`: id, project_id, filename, mime_type, storage_key,
    checksum, revision, processing_status, uploaded_by.
-   `AgentRun`: id, project_id, conversation_id, user_id,
    graph_thread_id, status, agent/model versions.
-   `DesignPlan`: id, agent_run_id, document_id, plan_json, plan_hash,
    status.
-   `CADCommand`: id, batch_id, operation, schema_version, target_ref,
    parameters, idempotency_key, expected_revision, status.
-   `Approval`: id, plan_id, command_batch_id, approver_id, hashes,
    document_id, expected_revision, decision, expiry.
-   `ExecutionReceipt`: id, command_id, device/session, status,
    created/modified refs, warnings/errors, timestamps.
-   `VerificationRun`: id, project_id, baseline_revision_id,
    candidate_revision_id, status.
-   `VerificationResult`: id, run_id, check_type, status,
    measured_value, unit, configuration, evidence, limitations.

## 7. REST API outline

Projects: - `POST /api/v1/projects` - `GET /api/v1/projects` -
`GET /api/v1/projects/{project_id}` -
`PATCH /api/v1/projects/{project_id}` -
`POST /api/v1/projects/{project_id}/archive`

Resources: - `POST /api/v1/projects/{project_id}/resources` -
`GET /api/v1/projects/{project_id}/resources` -
`GET /api/v1/resources/{resource_id}` -
`POST /api/v1/resources/{resource_id}/retry-processing`

Agent: - `POST /api/v1/projects/{project_id}/agent-runs` -
`GET /api/v1/agent-runs/{run_id}` -
`GET /api/v1/agent-runs/{run_id}/events` -
`POST /api/v1/agent-runs/{run_id}/cancel` -
`POST /api/v1/agent-runs/{run_id}/approval`

Desktop: - `POST /api/v1/devices/register` -
`POST /api/v1/devices/{device_id}/revoke` - `GET /api/v1/devices` -
`GET /api/v1/fusion-sessions`

Plans/revisions/verification: - `GET /api/v1/plans/{plan_id}` -
`POST /api/v1/plans/{plan_id}/approve` -
`POST /api/v1/plans/{plan_id}/reject` -
`GET /api/v1/projects/{project_id}/revisions` -
`GET /api/v1/revisions/{revision_id}/compare` -
`POST /api/v1/revisions/{revision_id}/verification-runs` -
`GET /api/v1/verification-runs/{run_id}`

## 8. WebSocket events

Backend → desktop: `connector.ping`, `cad.command.dispatch`,
`cad.command.cancel`, `cad.inspection.request`.

Desktop → backend: `connector.heartbeat`, `fusion.session.status`,
`fusion.document.changed`, `cad.command.accepted`,
`cad.command.progress`, `cad.command.completed`, `cad.command.failed`,
`cad.inspection.completed`, `cad.recovery.required`.

Backend → frontend: `agent.run.status`, `agent.message.delta`,
`agent.plan.created`, `agent.approval.required`,
`agent.execution.progress`, `agent.verification.updated`,
`agent.run.completed`.

## 9. Command envelope

``` json
{
  "message_type": "cad.command.dispatch",
  "schema_version": "1.0",
  "command_id": "cmd_123",
  "command_batch_id": "batch_123",
  "idempotency_key": "project-document-revision-operation-hash",
  "project_id": "proj_123",
  "device_id": "device_456",
  "fusion_session_id": "session_789",
  "document_id": "doc_001",
  "expected_revision": "rev_A02",
  "operation": "create_extrusion",
  "target_entity_ref": {
    "entity_type": "sketch",
    "entity_id": "sketch_123",
    "occurrence_path": ["root", "rear_crossmember"]
  },
  "parameters": {
    "distance": 6,
    "unit": "mm",
    "operation_type": "join"
  },
  "approval_id": "approval_321",
  "expires_at": "2026-12-04T12:00:00Z"
}
```

## 10. API rules

All APIs authenticate and authorize server-side. Validate versioned
schemas. Use idempotency keys. Store timestamps in UTC. Include units
for engineering values. Never trust LLM-supplied IDs without resolution
and permission checks. Do not expose local connector secrets to browser.
Every write creates an audit record.


## 11. Agent loop harness

Implement a persistent loop harness around the LangGraph workflow. It owns the goal contract, scoped context assembly, iteration budgets, tool-call policy, observation classification, repeated-action detection, stop conditions and persistent spine. Graph nodes may use LLMs for interpretation/planning, but authorization, schema validation, idempotency, revision checks and acceptance gates are deterministic services.

The harness must persist state before side effects and after each completed action. A side-effecting node must use an idempotency key and reconcile its receipt before resume. Human approval is a durable interrupt, not a transient UI boolean.

## 12. Optional MCP adapter

Expose selected project knowledge and CAD inspection tools through an MCP server only if an external agent integration is required. Separate read-only tools from write tools. MCP tool schemas must be pinned/versioned; write tools still call Forge's authorization and approval services. MCP does not replace LangGraph state, policy enforcement or the Fusion add-in.

## 13. WorkBuddy / coding-agent support

Use `WORKBUDDY.md` as a portable bootstrap. Keep `AGENTS.md` as the canonical repository-wide policy, plus skills under `/skills`. WorkBuddy must read the current spine and relevant skill, not the entire research library on every task.
