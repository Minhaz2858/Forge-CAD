# PRD 02 --- Fusion Desktop Connector and Add-in

## 1. Objective

Create a reliable local bridge between Forge CAD backend and the
engineer's running Autodesk Fusion 360 Desktop session. Fusion is the
source of truth for native geometry.

## 2. Components

### Forge Desktop Service

A local background process responsible for: - Device registration and
authentication. - Outbound secure connection to Forge backend. -
Heartbeats and connection status. - Receiving and validating command
envelopes. - Persistent local queue and execution journal. - Forwarding
commands to the Fusion add-in. - Returning progress and results. - Local
diagnostics.

### Forge Fusion Add-in

A persistent Fusion add-in responsible for: - Loading with Fusion. -
Detecting active document and workspace context. - Reading model data. -
Handling Fusion UI and custom events. - Executing native API operations
in the correct Fusion application context. - Reporting model changes and
execution results. - Optional small connection/status UI inside Fusion.

### Shared CAD contract package

Contains versioned command/result schemas, entity references, validation
rules, operation identifiers and error codes.

## 3. Communication

Recommended: - Desktop service ↔ backend: authenticated outbound
WebSocket. - Desktop service ↔ add-in: loopback-only HTTP IPC or named
pipe. - Add-in ↔ Fusion: native Fusion API and custom events.

Do not expose an unauthenticated local service to the LAN or public
internet. Bind IPC to loopback, use device/session credentials, validate
requests and reject untrusted callers where practical.

## 4. Fusion threading

Fusion API calls must execute in the appropriate Fusion application
context. Background service/worker threads must not directly manipulate
Fusion API objects. Use a custom event/queue so the add-in receives work
and performs API calls in Fusion's supported context.

Never serialize live Fusion API objects across process/network
boundaries. Return DTOs containing identifiers, tokens, measurements and
metadata.

## 5. Session lifecycle

States: `NOT_INSTALLED`, `INSTALLED`, `STARTING`, `DISCONNECTED`,
`AUTHENTICATING`, `CONNECTED`, `FUSION_NOT_RUNNING`,
`NO_ACTIVE_DOCUMENT`, `DOCUMENT_UNSUPPORTED`, `BUSY`, `EXECUTING`,
`ERROR`.

The UI must distinguish backend connection from Fusion session
connection.

## 6. Document identity and stale-context protection

Capture document identity/data-file ID where available, document name,
project reference, active component, revision/version metadata, unit
settings, design type and session ID.

Before each write batch: - Verify same document and project. - Verify
expected revision/context fingerprint. - Re-resolve target entities. -
Verify no conflicting command is running. - Reject stale context and
require refreshed inspection/plan.

## 7. Read-only inspection MVP

Initial tools: - `get_fusion_status` - `get_active_document` -
`get_document_metadata` - `get_root_component` - `get_assembly_tree` -
`get_occurrences` - `get_component_bodies` -
`get_component_parameters` - `get_feature_history` - `get_joints` -
`get_selected_entities` - `get_mass_properties` - `get_bounding_box`

Return bounded DTOs, not raw object dumps.

## 8. Execution behavior

-   One active write batch per Fusion document in MVP.
-   Every command has a unique ID and idempotency key.
-   Long-running commands emit progress.
-   Every operation returns status, warnings/errors and created/modified
    references.
-   Partial completion is explicit.
-   Do not automatically replay an uncertain write after disconnect.
-   Reconcile execution journal with actual Fusion document before
    recovery.

## 9. Installer and updates

Provide Fusion add-in install instructions, desktop service installer,
startup configuration, version compatibility checks, signed updates for
production, diagnostics export, uninstall and credential revocation.

Windows-first is a proposed MVP assumption; confirm OS support and
deployment needs before production.

## 10. Security

Device registration/revocation, short-lived credentials, encrypted
transport, project authorization, command authorization, no remote
shell, no arbitrary Python execution, local audit logs and explicit
read/write scopes.

## 11. Acceptance criteria

-   Add-in loads and reports Fusion status.
-   Connector establishes authenticated outbound connection.
-   Active document identity is returned.
-   Assembly tree is read without modification.
-   Command is routed through local queue to add-in.
-   Fusion API executes in supported context.
-   Actual result/error is reported.
-   Disconnect does not duplicate geometry on reconnect.
-   Stale document blocks writes.
-   Logs diagnose connection, command and API failures.
