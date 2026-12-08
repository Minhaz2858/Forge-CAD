# PRD 12 — Autodesk Fusion API Implementation Guide

**Primary references:** Autodesk Fusion API User's Manual and API Reference.  
https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/UserManualIndex_UM.htm

## 1. Implementation authority

The Autodesk Fusion API Reference is the authority for supported classes, methods, properties, events and version availability. Use the current installed Fusion API reference and official code samples when implementing. Do not invent API names from memory or copy unverified snippets from forums.

## 2. Fusion add-in lifecycle

Start from Autodesk's current Python Add-in Template. Maintain `run(context)` and `stop(context)` lifecycle entry points. Register commands and event handlers at startup; remove handlers and unregister custom events on shutdown. Use a modular command folder structure. Keep a clear debug mode and structured logs.

Official guide: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/PythonTemplate_UM.htm

## 3. Threading and event handoff

Fusion API operations must run in the Fusion application/main-thread context. A worker thread may perform network I/O, queue polling or other non-Fusion work, but it must not access Fusion API objects. Use a registered Fusion custom event to signal the add-in; the event handler performs the Fusion API work when Fusion processes the event. Clean up the custom event and handlers on shutdown.

The official `Application.fireCustomEvent` description says the event is queued and handled in the main thread when Fusion is idle: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/core_Application_fireCustomEvent.htm

Threading guide: https://autodeskfusion360.github.io/FusionAPIReference/Fusion_API_Documentation/files/Threading_UM.htm

## 4. Design types and capability checks

Fusion documents may be Hybrid, Part or Assembly designs. API operations available in one design type may fail in another. In particular, modeling operations are not supported in Assembly design mode, and creating components is not supported in Part design mode. The connector must inspect design intent and operation capability before offering or dispatching commands.

Reference: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/DesignIntent_UM.htm

## 5. Object model: document, component, occurrence and proxy

The connector must distinguish:
- Document: file-level object.
- Product: a data product contained in a document.
- Component: reusable component definition and its geometry/features.
- Occurrence: an instance of a component in an assembly, with its own transform/context.
- Proxy: context-specific representation of geometry through an occurrence.

Never conflate component definition with occurrence instance. A command targeted at one occurrence must not unintentionally modify all instances that share a component definition. Determine whether the user intends a shared definition edit or an instance-specific operation.

Reference: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ComponentsProxies_UM.htm

## 6. Units and parameters

For Design API, Autodesk documents internal units as centimetres for length, radians for angles and kilograms for mass. Use `UnitsManager` for validating/evaluating user expressions and formatting display values. Use `ValueInput` according to whether the value is an internal real value or an expression string. Do not store unitless floating-point numbers in service contracts.

Reference: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm

## 7. Entity references and topology changes

Persist Fusion entity tokens only as one part of the entity-reference strategy. Resolve them through the relevant `findEntityByToken` API. Autodesk documents that token strings may differ over time and that one token may resolve to multiple entities after topology changes. Always check the returned collection, revalidate entity type/context/signature and stop if ambiguous.

References:
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Design_findEntityByToken.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_findEntityByToken.htm

## 8. Read-only inspection implementation order

1. `Application.get()` and session state.
2. Active document and product/design.
3. Design type and units.
4. Root component.
5. Occurrence tree with paths and transforms.
6. Component/body metadata.
7. Feature/timeline metadata and health states.
8. Parameters and user parameters.
9. Joints and joint origins.
10. Physical properties and bounding boxes.
11. Current user selection.

Return DTOs with stable IDs, display labels, entity tokens where supported, occurrence paths, units, source document/revision and timestamps. Never serialize Fusion API object instances.

## 9. Write operation implementation order

Begin with isolated, deterministic operations in a new part design:
1. Create sketch on a known plane.
2. Create constrained sketch geometry.
3. Create extrude.
4. Add a hole or circular pattern.
5. Add fillet/chamfer only after validating target edges.
6. Update a named user parameter.

Do not begin with broad assembly restructuring or arbitrary imported-body edits. Add each operation only after a runnable API sample, schema, unit tests and Fusion integration test exist.

## 10. Post-operation inspection

After every write batch:
- Confirm command completion and API result validity.
- Recompute/update the model as required.
- Inspect feature `healthState` and `errorOrWarningMessage`.
- Inspect actual bodies/features and target component.
- Re-measure expected properties.
- Capture a fresh revision/context fingerprint.
- Return structured receipt and warnings.

References:
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Feature_healthState.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_TimelineObject.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_PhysicalProperties.htm

## 11. Assembly interference

For supported contexts, use the Fusion WorkingModel interference input/analyze APIs with root-context bodies or occurrences. Record exact inputs and settings. An interference result is not automatically a defect: intended contact, fasteners, press fits and clearance policies require engineering interpretation.

Reference: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_createInterferenceInput.htm

## 12. Compatibility matrix

Maintain a tested matrix containing Fusion build/version, API version, OS, Python runtime provided by Fusion, add-in version and supported operation set. Detect unsupported versions at startup and fail closed for writes. The current PRD does not yet select a minimum Fusion build or supported OS matrix; those are release-blocking open decisions.
