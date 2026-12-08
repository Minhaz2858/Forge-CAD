# PRD 06 --- Agent Governance, Security, Observability and Evaluation

## 1. Objective

Make Forge CAD agent behavior controllable, traceable, testable and
suitable for engineering organizations.

## 2. Governance record

Each agent run records user, organization/project, agent version,
model/provider/version, prompt/config version, tool registry version,
permissions, autonomy mode, input references, outputs, approvals,
execution receipts and verification report.

## 3. Roles

-   Project Owner.
-   Engineer.
-   Reviewer / Team Lead.
-   Read-only Collaborator.
-   Organization Admin.

Permission scopes: - Read project metadata/resources/CAD context. -
Create plans. - Approve plans. - Execute CAD writes. - Save/restore
revisions. - Manage members/devices. - Manage organization policy.

The LLM cannot grant itself permissions. Backend and connector enforce
authorization.

## 4. Autonomy policy

Modes: Read-only; Ask before edits (default); approved safe-operation
automation (future, narrowly configured).

High-impact operations require explicit approval. Deletion, broad
replacement and assembly restructuring are high-risk.

## 5. Approval integrity

Approval binds to plan hash, command batch hash, project, user,
document, expected revision, target entities and expiry. Any material
change invalidates approval.

## 6. Security requirements

-   Tenant and project isolation.
-   Encryption in transit and at rest.
-   Secure secrets management.
-   Device registration/revocation.
-   Short-lived tokens.
-   Least-privilege tool access.
-   Loopback-only local IPC.
-   Signed/validated command envelopes.
-   No arbitrary shell or code execution.
-   File scanning and prompt-injection-aware document ingestion.
-   Audit for every write.
-   Configurable data residency and AI-provider policy.
-   Retention/deletion controls.
-   Enterprise deployment option for evaluation.

## 7. Observability

Capture graph node transitions, model calls/latency, tool calls/latency,
retrieval query/source IDs, approval wait, connector state, Fusion
command status, errors/retries, token/cost usage and verification
outcomes.

Do not copy sensitive CAD geometry or full document contents into
telemetry by default. Prefer IDs, metadata and redacted payloads.

## 8. Evaluation

Build benchmark from representative Fusion documents and
natural-language tasks.

Evaluate: 1. Intent extraction. 2. Requirement extraction. 3. Component
targeting. 4. Evidence retrieval and citation correctness. 5. Plan
quality. 6. Tool selection. 7. Command schema validity. 8. CAD operation
success. 9. Geometry validity. 10. Feature history quality. 11.
Unintended modification rate. 12. Verification accuracy. 13. Recovery
correctness. 14. Engineer acceptance.

Use deterministic tests for CAD geometry and schemas; rubric evaluations
for plans and language. Run regression after model, prompt, tool or
schema changes.

## 9. Learning roadmap

MVP: collect explicit feedback, store failure categories, turn failures
into regression tests, improve prompts/tools/validators and version
changes.

Later: supervised fine-tuning or preference optimization with
high-quality labels; RL with verifiable rewards only when trustworthy
CAD/engineering verifiers exist. Agent Lightning/RLVR is research-stage,
not an MVP dependency.

## 10. Agent inventory

Maintain agent/tool registry with name, owner, purpose, version, model,
permissions, project scope, status, deployment, evaluation and review
date. This prevents sprawl as specialists are introduced.

## 11. Acceptance criteria

-   Every write attributable to user, run and approval.
-   Unauthorized tool calls blocked server-side.
-   Cross-project retrieval blocked by default.
-   Every command has audit receipt.
-   Prompt/tool versions traceable.
-   Benchmark repeatable.
-   Regression can block releases.
-   Telemetry redaction and retention configurable.
-   Agent/tool inventory visible to administrators.
