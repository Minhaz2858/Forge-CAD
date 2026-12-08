# PRD 15 — Test Strategy, CAD Benchmark and Release Gates

## 1. Testing pyramid

### Unit tests
- Pydantic/schema validation.
- Unit parsing and conversion.
- Requirement extraction normalization.
- DAG validation and topological sort.
- Risk policy and permission decisions.
- Idempotency key generation.
- Revision fingerprint comparison.
- Retrieval filters and citation mapping.

### Contract tests
- Backend ↔ desktop event payloads.
- Backend ↔ Fusion add-in command/result schemas.
- MCP adapter schemas if enabled.
- API compatibility and schema-version negotiation.

### Integration tests
- Backend database, queue and agent graph.
- Local service ↔ add-in IPC.
- Fusion read-only inspection.
- Fusion operation execution and receipt.
- Approval pause/resume and restart recovery.

### End-to-end tests
- Create project → upload evidence → connect Fusion → inspect assembly → request design → approve → execute → verify → review revision.

## 2. CAD fixture library

Maintain versioned Fusion fixture documents with known expected results:
- Simple plate with dimensions.
- Bracket with hole pattern.
- Extruded rib example.
- Multi-body part.
- Assembly with repeated component occurrences.
- Hybrid, Part and Assembly design types.
- Imported STEP body with no native parametric history.
- Model with an unhealthy feature or intentionally ambiguous face reference.
- Assembly with intended contact and known interference cases.

Fixtures must have expected geometry metadata and be revalidated when Fusion versions change.

## 3. Required negative tests

- No active document.
- Unsupported design type.
- Stale document revision.
- Deleted or split face token resolving to multiple entities.
- Duplicate occurrence names.
- Wrong units / dimension mismatch.
- Invalid sketch profile.
- Feature API returns null/false.
- Fusion disconnects during command.
- Command accepted but result receipt lost.
- Duplicate dispatch with same idempotency key.
- User rejects approval.
- Plan changes after approval.
- Cross-project resource retrieval attempt.
- Prompt injection inside uploaded PDF or web content.
- Tool server changes schema unexpectedly.
- Loop reaches iteration, cost or time limit.

## 4. Agent benchmark

Each benchmark case includes user request, initial Fusion fixture, relevant project resources, target entity, expected requirements, allowed tool sequence, expected CAD result, verification checks and prohibited side effects.

Metrics:
- Requirement extraction accuracy.
- Clarification precision/recall.
- Target resolution accuracy.
- Plan acceptance rate.
- Tool-call accuracy.
- Command schema validity.
- Operation success rate.
- Geometry validity rate.
- Unintended modification rate.
- Recovery correctness.
- Evidence citation precision.
- Engineer acceptance and rework.
- Cost, latency and loop iterations.

## 5. Release gates

A release is blocked if any critical security test fails, any unauthorized write succeeds, any write bypasses approval, any stale target is modified, duplicate dispatch creates duplicate geometry, verification reports a false pass, or the supported CAD fixture regression suite fails.

Set numerical thresholds only after baseline data is collected. Do not invent target percentages before the first benchmark run.

## 6. Evidence and reports

Store exact test command, environment, Fusion version, fixture ID, test output, model revision, screenshots/logs where useful, and evaluator version. A test result without environment/version is not a reproducible result.

## 7. RAG and agent evaluation

Use labelled question/context sets to measure context precision, context recall, faithfulness, answer correctness, tool-call accuracy and goal accuracy. LLM-as-judge scores must be calibrated against human review and must not be used as the only release gate for geometry or security.

References:
- https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/
- https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/context_precision/
