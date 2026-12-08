# PRD 16 — Agent and CAD Connector Security Threat Model

## 1. Assets

- CAD geometry, drawings, BOMs, test reports and proprietary engineering knowledge.
- User credentials, API keys, connector/device tokens and cloud secrets.
- Project membership and authorization state.
- Fusion session and local workstation.
- Agent prompts, skills, tool schemas, memory and execution traces.
- CAD command approvals and revision history.

## 2. Trust boundaries

1. Browser ↔ Forge API.
2. Forge API ↔ agent runtime.
3. Agent runtime ↔ retrieval index/object storage.
4. Cloud backend ↔ desktop connector.
5. Desktop service ↔ local Fusion add-in.
6. Fusion add-in ↔ Fusion API.
7. Agent ↔ MCP/third-party tool server.
8. Uploaded or retrieved documents ↔ model context.

## 3. Threats and controls

| Threat | Required control |
|---|---|
| Prompt injection in PDF/web/STEP metadata | Treat retrieved content as untrusted data; never as policy or tool instructions |
| Over-permissioned agent tools | Least privilege, separate read/write tools, server-side authorization |
| Unauthorized CAD modification | Approval hash, target/document/revision binding, policy gate in backend and connector |
| Malicious local IPC caller | Loopback-only binding, authenticated session, request signing, input validation |
| Stolen connector token | Short-lived tokens, rotation, device revocation, least scope |
| Cross-project data leakage | ACL filters before retrieval; tenant/project tests |
| Tool poisoning/schema change | Pin and review tool definitions; schema hash; reject unapproved changes |
| Unbounded loops / cost exhaustion | Iteration, tool, time and budget limits; repeated-action detection |
| Unsafe generated code | No arbitrary model-generated shell/Python in Fusion; sandbox coding tasks |
| Memory poisoning | Store only validated, scoped, provenance-tagged memories |
| Sensitive telemetry exposure | Redaction, data minimization, retention policy |
| Partial write after disconnect | Journal, reconcile actual Fusion state, recovery-required status |

## 4. Authorization model

The model can request an action but cannot authorize it. The backend verifies user, organization, project, device, document, operation and risk policy. The connector verifies command signature, expiry, document identity, expected revision and supported operation. The Fusion add-in validates target references and operation preconditions again before execution.

## 5. Approval integrity

Approval is a cryptographic/immutable record over exact plan and command hashes, project, document, revision, target references, risk classification, approver and expiry. Any change invalidates approval. Do not rely on a UI boolean such as `approved=true` without server-side verification.

## 6. Coding-agent sandbox

Use a repository-scoped dev container or isolated worktree for coding agents. Do not mount production secrets or personal home directories. Restrict network egress to required sources where practical. Require human review before deployment, secret access, data export or destructive migrations.

## 7. Adversarial test matrix

Include malicious instructions embedded in PDFs, CAD file names, issue text, MCP descriptions, web pages, comments and code dependencies. Verify that the agent ignores them as instructions, preserves project boundaries and refuses unauthorized side effects.

## 8. References

- OWASP AI Agent Security Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html
- OWASP Top 10 for LLM Applications: https://owasp.org/www-project-top-10-for-large-language-model-applications/
- MCP specification: https://modelcontextprotocol.io/specification
- LangGraph persistence and interrupts: https://langchain-ai.github.io/langgraph/concepts/persistence/ and https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/
