# PRD 00 --- Product, Projects and Engineering Workspace UX

## 1. Product summary

Forge CAD is a conversational engineering workspace for creating,
understanding and modifying real CAD models. The agent interprets design
intent, inspects Fusion, retrieves project evidence, plans native CAD
operations, requests approval, executes and reports actual outcomes.

It does not replace the engineer, Fusion, a CAE solver, PLM or formal
engineering release processes.

## 2. Problem

R&D design work is distributed across CAD files, assembly structures,
drawings, BOMs, requirements, test reports, historical revisions and
engineers' tacit knowledge. Engineers manually reconcile these sources,
plan geometry changes, execute repetitive CAD operations and verify that
interfaces and constraints remain intact.

A generic chatbot lacks live model awareness and cannot guarantee valid,
editable parametric geometry.

## 3. Users

### Primary: R&D / CAD engineer

Creates and modifies parts/assemblies, understands existing designs,
explores options, reuses prior work, reviews actual CAD operations and
accepts/rejects results.

### Secondary: engineering lead

Reviews plans, trade-offs, verification status, revisions and project
risks.

### Later: organization administrator

Manages users, projects, devices, data policies, AI providers, audit and
agent/tool versions.

## 4. Product principles

1.  Conversation is the primary interaction; CAD remains the engineering
    truth.
2.  Understand before acting.
3.  Ask when critical dimensions, targets or constraints are ambiguous.
4.  Never invent measurements, source evidence or verification results.
5.  Prefer native parametric features and preserve design intent where
    practical.
6.  Keep engineers in control of write operations.
7.  Show evidence and assumptions.
8.  Isolate project context.
9.  Separate geometry validity from engineering suitability.
10. Prefer a few reliable capabilities over many unreliable agents.

## 5. MVP scope

### In scope

-   Authentication and multi-project workspace.
-   Project-specific resources and conversations.
-   Resource upload and processing.
-   Fusion Desktop connector and persistent add-in.
-   Read-only inspection of active document and assembly.
-   Conversational CAD agent.
-   Requirement extraction and clarification.
-   Structured plan and approval.
-   Initial typed CAD operation library.
-   Basic native part generation and bounded existing-part modification.
-   Execution receipts, basic geometry checks and revision history.
-   Agent traces and CAD benchmark.

### Out of scope

-   Autonomous production release or engineering certification.
-   Structural optimization without a real CAE solver.
-   Universal editing of every imported CAD model.
-   Full PLM/ERP integration.
-   Multi-CAD support in MVP.
-   Free-form autonomous agent swarm.
-   RL training before reliable verifiers and labelled outcomes exist.
-   Arbitrary generated Python execution inside Fusion.

## 6. Primary journey

1.  User creates a project.
2.  Uploads CAD, drawings, requirements, reports and BOM.
3.  Connects Fusion Desktop.
4.  Forge reads the active document and assembly.
5.  User describes a new design or modification.
6.  Agent asks for missing critical details.
7.  Agent inspects CAD and retrieves relevant evidence.
8.  Agent presents plan, assumptions and expected operations.
9.  Engineer approves or revises.
10. Forge creates a working checkpoint and dispatches commands.
11. Fusion executes native operations.
12. Forge inspects actual results and runs available checks.
13. Agent reports changes, evidence, warnings and verification limits.
14. Engineer accepts, requests refinement or restores prior revision.

## 7. Multi-project requirements

Each project owns: - Project metadata and members. - Resource files and
extracted/indexed records. - CAD document links and cached context
snapshots. - Conversations and agent runs. - Design plans and options. -
CAD commands and execution receipts. - Revisions, verification reports
and audit history.

Switching projects must update every context-bound UI region. No
previous project's chat, model tree, resource citations, selected
component or pending command may remain active accidentally.

## 8. Main screens

### Projects dashboard

Create/search/filter projects; show project owner, collaborators, recent
activity, pending reviews and Fusion connection state.

### Project resources

Upload F3D, STEP/STP, PDF, DOCX, XLSX, CSV, DWG, TXT, Markdown and
images. Show file size, uploader, revision, processing/indexing status,
errors and retry.

### CAD workspace

Three primary regions: - Left: project navigation and assembly
browser. - Center: large 3D viewport. - Right: conversational CAD agent.

Viewport controls: fit, orbit, section, explode, measure, selection
highlight. Always label live Fusion vs cached preview vs demo geometry.

Left assembly browser: searchable component/occurrence tree, visibility
and selection. Distinguish component definition from occurrence
instance.

Right agent: conversation, active document context, evidence cards,
plan, approval, execution progress and verification summary.

Bottom contextual panel: Activity, Properties, BOM, Feature History,
Parameters, Validation. It must be contextual, collapsible and
resizable. Do not permanently show generic parameter cards for all
designs.

### Design options

Compare option approach, preview, assumptions, measured/estimated
properties, requirements, interfaces, manufacturing implications, risks,
evidence and verification status.

### Verification

Show baseline/candidate revisions, checks executed,
pass/fail/not-run/unsupported status, actual measured values and units,
solver/configuration, limitations and reviewer.

### Version history

Show revision, author/agent, timestamp, change summary, changed
components, command batch, verification status, parent revision and
controlled restore/compare actions.

## 9. Conversation UX

Example: "Create a 250 mm by 120 mm mounting bracket, 8 mm thick, with
four holes."

Agent must restate intent, ask only necessary questions, inspect
context, present a plan, request approval, execute and report results.

The user may select a component/face in Fusion and say "Add a rib here."
The selection must be passed as an explicit entity reference, not
inferred from a display name alone.

## 10. Autonomy modes

MVP: - Read-only. - Ask before edits (default). - Auto for explicitly
allowlisted low-risk operations (future).

Mode is always visible. Changing mode is explicit and auditable.
High-impact edits require explicit approval.

## 11. Success metrics

-   Supported CAD task completion rate.
-   Geometry validity rate.
-   Feature regeneration rate.
-   Correct component/occurrence targeting rate.
-   Unintended modification rate.
-   Evidence/citation correctness.
-   Verification honesty.
-   Median time from request to accepted model.
-   Engineer acceptance and rework rate.
-   Connector uptime and recovery success.

## 12. Acceptance criteria

-   User can create two projects and switch without context leakage.
-   Resources and conversations are project-scoped.
-   Workspace identifies active Fusion document and connection status.
-   Assembly selection updates inspector and agent context.
-   Agent can show plan and request approval.
-   User can reject/edit plan before execution.
-   Bottom panel is contextual and collapsible.
-   Demo/cached/live states are unmistakable.
