# PRD 14 — API Contracts, Event Schemas and Command Registry

## 1. Contract principles

- Version every external schema.
- Use strict JSON Schema / Pydantic validation; reject unknown fields for write commands.
- Engineering quantities carry value, unit and dimension.
- All identifiers are opaque strings; never trust model-supplied identifiers without server resolution.
- Every write has a command ID, idempotency key, approval reference and expected revision.
- Result schemas distinguish success, warning, failure and recovery required.

## 2. Engineering quantity

```json
{
  "value": 8.0,
  "unit": "mm",
  "dimension": "length"
}
```

Allowed dimensions should be an enum: `length`, `angle`, `mass`, `area`, `volume`, `force`, `pressure`, `temperature`, `time`, `count`, `dimensionless`. Conversion is performed by a unit library or Fusion UnitsManager, never ad hoc string parsing.

## 3. Entity reference

```json
{
  "document_id": "doc_001",
  "document_revision": "rev_017",
  "entity_type": "face",
  "fusion_entity_token": "opaque-token",
  "component_id": "component_12",
  "occurrence_path": ["root", "front_module", "bracket_2"],
  "geometric_signature": {
    "surface_type": "plane",
    "area_cm2": 18.5,
    "centroid_cm": [2.0, 3.0, 4.0],
    "normal": [0.0, 0.0, 1.0],
    "capture_tolerance_cm": 0.001
  }
}
```

Geometric signature is a disambiguation hint, not a stable identity. Do not persist raw transient API objects.

## 4. CAD command envelope

```json
{
  "schema_version": "1.0",
  "command_id": "cmd_001",
  "batch_id": "batch_001",
  "idempotency_key": "sha256:...",
  "project_id": "project_001",
  "device_id": "device_001",
  "fusion_session_id": "session_001",
  "document_id": "doc_001",
  "expected_revision": "rev_017",
  "operation": "create_extrusion",
  "operation_version": "1.0",
  "targets": [{"entity_ref_id": "entity_001", "required_type": "profile"}],
  "parameters": {
    "distance": {"value": 6.0, "unit": "mm", "dimension": "length"},
    "operation_type": "join",
    "direction": "positive"
  },
  "approval_id": "approval_001",
  "plan_hash": "sha256:...",
  "expires_at": "2026-12-04T12:00:00Z"
}
```

## 5. Command result / execution receipt

```json
{
  "schema_version": "1.0",
  "command_id": "cmd_001",
  "status": "COMPLETED",
  "started_at": "2026-12-04T11:58:00Z",
  "finished_at": "2026-12-04T11:58:02Z",
  "document_revision_before": "rev_017",
  "document_revision_after": "rev_018",
  "created_entities": [{"entity_ref_id": "body_003", "entity_type": "body"}],
  "modified_entities": [],
  "feature_health": [{"feature_ref": "feature_001", "state": "healthy", "message": ""}],
  "warnings": [],
  "errors": [],
  "recovery_required": false
}
```

## 6. Verification result

```json
{
  "check_id": "check_001",
  "check_type": "feature_health",
  "status": "PASSED",
  "scope": ["feature_001"],
  "measured_value": null,
  "unit": null,
  "tolerance": null,
  "method": "Fusion Feature.healthState",
  "evidence_refs": ["receipt_001"],
  "limitations": []
}
```

Allowed statuses: `PASSED`, `FAILED`, `WARNING`, `NOT_RUN`, `NOT_SUPPORTED`, `BLOCKED`, `INCONCLUSIVE`.

## 7. Approval record

Approval must bind to `project_id`, `document_id`, `expected_revision`, `target_entity_refs`, `plan_hash`, `command_batch_hash`, approver, decision, timestamp and expiry. Approval of one plan does not authorize a modified plan or later revision.

## 8. Event names

Desktop to backend:
- `connector.heartbeat`
- `fusion.session.status`
- `fusion.document.changed`
- `cad.command.accepted`
- `cad.command.progress`
- `cad.command.completed`
- `cad.command.failed`
- `cad.inspection.completed`
- `cad.recovery.required`

Backend to desktop:
- `connector.ping`
- `cad.inspection.request`
- `cad.command.dispatch`
- `cad.command.cancel`

All events include `event_id`, `schema_version`, `occurred_at`, `correlation_id`, `device_id` and the payload appropriate to the event.

## 9. Registry metadata

Every operation registry entry includes name/version, description, JSON schema, target entity types, design types supported, preconditions, postconditions, risk tier, approval requirement, idempotency behavior, timeout, cancellation behavior, Fusion API version range, test coverage and known limitations.

## 10. MCP adapter (optional)

MCP may expose approved Forge tools to external coding assistants or agent runtimes. It is an adapter, not the internal authorization system, CAD execution engine or workflow state store. Use read-only and write tool namespaces separately. Write tools require server-side authorization and explicit human approval. Tool metadata from untrusted servers is untrusted input.

Official specification: https://modelcontextprotocol.io/specification
