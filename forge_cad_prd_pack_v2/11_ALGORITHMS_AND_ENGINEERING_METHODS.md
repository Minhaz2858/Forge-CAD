# PRD 11 — Algorithms and Engineering Methods

**Purpose:** Give coding agents implementable algorithms and clear boundaries. These are proposed Forge methods grounded in official API documentation and engineering practice; they are not claims that every algorithm is already implemented in Fusion.

## 1. Natural-language request to engineering specification

### Inputs
User message, conversation context, project resources, selected Fusion entity, active document metadata and unit system.

### Output schema
```json
{
  "task_id": "task_123",
  "objective": "Add two stiffening ribs to the selected bracket",
  "targets": [{"entity_ref": "entity_ref_1", "entity_type": "occurrence"}],
  "requirements": [
    {"id": "REQ-001", "kind": "geometry", "name": "rib_count", "value": 2, "unit": "count", "source": "user", "mandatory": true},
    {"id": "REQ-002", "kind": "dimension", "name": "rib_thickness", "value": null, "unit": "mm", "source": "unknown", "mandatory": true}
  ],
  "protected_interfaces": [],
  "assumptions": [],
  "unknowns": ["rib thickness"],
  "acceptance_criteria": [],
  "status": "CLARIFICATION_REQUIRED"
}
```

### Algorithm
1. Extract objective, entities, dimensions, units, materials, processes, tolerances, loads, interfaces and exclusions.
2. Attach provenance to each field: user, CAD, resource/page/sheet, derived or unknown.
3. Parse quantities with an explicit dimensional type; reject dimensionally invalid expressions.
4. Detect contradictions between user instructions, approved requirements and current model.
5. Separate hard constraints from preferences and assumptions.
6. Ask a concise clarification for any missing field that materially changes geometry, safety, fit or verification.
7. Freeze a versioned requirements snapshot before planning.

Never infer a value from a typical design rule unless the engineer explicitly authorizes that assumption and it is labelled as such.

## 2. Unit normalization

Fusion Design API internal units documented by Autodesk are:
- Length: centimetres.
- Angle: radians.
- Mass: kilograms.

Use Fusion `UnitsManager` methods such as `isValidExpression`, `evaluateExpression` and `formatInternalValue` for user-entered expressions and display. Do not apply a generic `mm → cm` conversion to all quantities or assume the active display unit is the API unit. Carry `{value, unit, dimension}` in backend contracts; convert at the Fusion adapter boundary and test round trips.

Reference: https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm

## 3. CAD target resolution algorithm

### Resolution priority
1. Explicit selected-entity reference from the current Fusion selection.
2. Stored Fusion entity token, resolved through `Design.findEntityByToken` / supported working-model equivalent.
3. Persistent component identity plus occurrence path.
4. Geometric signature and contextual constraints as a recovery hint only.

### Geometric signature fields (when needed)
Entity type; parent component and occurrence path; surface/curve type; area/length; centroid; normal or axis; radius; bounding box; adjacency/connected topology; local transform; tolerance used; capture revision.

### Resolution procedure
```text
resolve(ref, current_document):
    assert document_id and expected_revision match
    if explicit current selection exists:
        validate type, component path and current validity
        return exact selection if unique
    if entity token exists:
        matches = Fusion.findEntityByToken(token)
        if exactly one match: validate geometric/context signature; return
        if multiple matches: score matches using signature + adjacency + occurrence path
        if top two scores are within ambiguity threshold: request human selection
    try persistent component/occurrence path and stable component identity
    if a unique match remains: return
    otherwise stop; never fall back to display-name-only targeting
```

Important Fusion behavior: an entity token string can vary over time and must not be compared as a literal identity. `findEntityByToken` can return multiple entities when topology changes, such as a face splitting. Tokens are resolution aids, not a promise that topology is unchanged. Revalidate the result against the current document and geometric/context signature.

References:
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Design_findEntityByToken.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_findEntityByToken.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Component.htm

## 4. Feature planning and dependency DAG

Represent each CAD operation as a node with inputs, outputs, target references, preconditions, postconditions, risk and dependencies. Build a directed acyclic graph (DAG), validate it, then topologically sort it. If a cycle exists, the plan is invalid and must be revised.

### Feature-selection heuristics (proposal)
- Prismatic volume from a planar profile: sketch + extrude.
- Axisymmetric volume: sketch profile + revolve.
- Constant cross-section along a path: sweep.
- Transition between sections: loft.
- Repeated equally spaced geometry: pattern.
- Symmetric geometry: mirror when design intent supports it.
- Edge treatment: fillet/chamfer after upstream geometry is stable.

These are planning hints, not guaranteed API support. The operation registry is authoritative. Prefer stable datums and named parameters over fragile face references where possible. Create fillets/chamfers late because upstream topology changes can invalidate their edge references.

### DAG validation
- Every required input exists and has correct entity type.
- Every node's preconditions can be met by earlier nodes.
- No protected interface is modified unless explicitly approved.
- Units and operation enums validate.
- Dependency order is deterministic.
- Expected postconditions are measurable.
- Risk tier is assigned by server policy.

## 5. CAD execution and idempotency

Every command includes `command_id`, `batch_id`, `idempotency_key`, `operation_name`, `operation_version`, `document_id`, `expected_revision`, `target_refs`, typed parameters, `approval_id`, expiry and correlation ID.

Before execution: validate authorization, approval hash, current document, revision fingerprint, target uniqueness, operation schema, parameter units and operation preconditions.

After execution: recompute, capture created/modified entity references, feature health, warnings, error messages and actual document revision/fingerprint. Persist the receipt before acknowledging success.

On timeout/disconnect, command status becomes `RECOVERY_REQUIRED`. Reconcile the actual model and command journal before deciding whether to retry. A create operation must never be blindly replayed.

## 6. Geometry and assembly verification algorithm

Verification is layered; no single check establishes engineering safety.

### Layer A — feature/timeline health
- Inspect feature health state and error/warning messages.
- Check expected features exist.
- Check expected timeline entries are present.
- Confirm no unexpected feature failures.

### Layer B — body/topology health
- Confirm expected body count and solid/surface status.
- Run available Fusion body validity/health checks.
- For a third-party B-rep kernel, a checker such as Open CASCADE `BRepCheck_Analyzer` illustrates topology and curve/surface parameterization validity checks; do not introduce another kernel into Fusion without an ADR.

### Layer C — geometric postconditions
- Compare expected and actual bounding boxes.
- Measure specified distances, angles, radii and clearances.
- Compare mass, volume and centre of mass where available.
- Use tolerances defined per requirement; do not use one universal tolerance.

### Layer D — assembly checks
- Inspect occurrence paths, joints and transforms.
- Run interference analysis for selected bodies/occurrences when supported.
- Distinguish geometric overlap from required clearance and from intended contact.

### Layer E — engineering/CAE checks
Stress, fatigue, buckling, thermal, modal and durability checks require a validated solver setup, material models, loads, boundary conditions, mesh controls and acceptance criteria. If not connected to a real solver, report `NOT_SUPPORTED` or `NOT_RUN`.

References:
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_Feature_healthState.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_PhysicalProperties.htm
- https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/fusion_WorkingModel_createInterferenceInput.htm
- https://github.com/Open-Cascade-SAS/OCCT/blob/master/src/ModelingAlgorithms/TKTopAlgo/BRepCheck/BRepCheck_Analyzer.hxx

## 7. Baseline/candidate comparison

Capture before and after snapshots with document identity, revision, component/occurrence structure, body counts, feature states, relevant dimensions, bounding boxes, mass properties and protected interfaces. Compute deltas only for like-for-like units and comparable entity scopes. Mark values unavailable if the model does not provide them. A changed topology may require remapping entities; never assume old face/edge references remain valid.

## 8. Project RAG retrieval algorithm

1. Authenticate and authorize user.
2. Apply organization/project/resource ACL filters before retrieval.
3. Search exact identifiers with lexical search (part numbers, standards, drawing IDs).
4. Search semantically with embeddings.
5. Merge and deduplicate candidate chunks.
6. Rerank using query relevance, revision status, authority and recency.
7. Return source metadata and page/sheet/section spans.
8. Require claim-to-evidence mapping for material engineering facts.
9. Flag conflicting or insufficient evidence; ask or state unknown.

Evaluate retrieval with context precision/recall and response faithfulness; evaluate tool use with tool-call accuracy and agent goal accuracy. Use human-labelled benchmark questions. Ragas provides metric definitions and example evaluators, but scores are diagnostic and not engineering certification.

Reference: https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/

## 9. Algorithm release rules

Every algorithm implementation must have: typed input/output schema; preconditions; deterministic unit tests; negative/ambiguous cases; Fusion integration test if it touches Fusion; telemetry; version; known limitations; rollback/recovery behavior; benchmark examples. LLM-based evaluations supplement but never replace deterministic CAD checks.
