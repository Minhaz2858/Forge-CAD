# NPCGE V2 — Gap Analysis, API Research & Architecture

**Date:** 2026-12-08 · Feeds plan: `docs/superpowers/plans/2026-12-08-npcge-v2.md`

## 1. Gap analysis (V1 → V2)

| Area | V1 state | V2 requirement | Gap |
|---|---|---|---|
| Document identity | name + documentIndex hint (ambiguous-name gate) | connector-managed opaque handle, verified before every write | **P0** — Fusion `Document.attributes` (group/name/value) verified live: survives tab switches, no index dependency |
| Reference safety | extrude has latest-sketch fallback | structured errors, no silent fallback | **P0** — remove fallbacks |
| Parametric hole positions | circles drawn at evaluated static centers; diameter dims bound | hole centers must MOVE with params | **P0** — add HoleOffset params + point-to-point distance dims bound to them |
| Geometry verification | bbox + faceCount-derived hole count + volume | hole diameter/centre/pitch/axis measured natively | **P0** — `document_inspect_sketch` (circle centers/diameters) + verification against measured circles |
| Intent understanding | deterministic Level-1 parser | LLM structured intent with sources + bounded correction; deterministic parser retained as fallback | Stage B — reuse existing `llmsettings`/planner.py chat-completions pattern |
| Planner | plate-only strategy composer | capability-aware generalized planner composing shared primitives via strategy patterns (NOT per-component generators) | Stage B |
| Modeling vocabulary | rectangle/circle/extrude/cut | polygon/line sketches, XZ/YZ planes (already supported), revolve, fillet, patterns | Stage C |
| Self-correction | bounded retries only | structured taxonomy + reconcile + workspace rebuild policy | Stage D |
| Chat/LangGraph | API-only | central-chat workflow | Stage E |

## 2. API research (official + LIVE-VERIFIED on 2706.1.17)

- **Document attributes**: `doc.attributes.add(group, name, value)`; `doc.attributes.itemByName(group, name).value` — ✓ round-trip verified live (`byGroup` absent in this build — use itemByName/enumeration). Attributes persist with the document and survive tab switches → **opaque handle storage**.
- **DimensionOrientations** (live `dir()`): members are `AlignedDimensionOrientation`, `HorizontalDimensionOrientation`, `VerticalDimensionOrientation` — int() cast verified pattern.
- **Revolve**: `revolveFeatures.createInput(profile, axisSketchLine, FeatureOperations)` + `setAngleExtent(False, ValueInput.createByString("360 deg"))` — standard API; with the axis line inside the profile the sketch splits into 2 profiles → deterministic profile selection required (largest-area = MAIN_PROFILE semantic selector).
- Existing verified: rectangle/circle/extrude/cut/extentOne.distance binding/params/attributes (V1 evidence).

## 3. Architecture

- **Opaque handles**: `cad_document_handles` side — handle = `hdl_<uuid>` stored as a document attribute (`ForgeCAD.handle`) + mirrored in `cad_generation_sessions`. New ops: `document_register_handle` {document?, documentIndex?} → {handle, document, documentIndex}; `document_resolve_handle` {handle} → walks documents, reads attributes, returns {found, document, documentIndex, valid}. ALL generation ops accept `handle` (preferred) with name+index demoted to verification hints; every write op verifies the attribute handle first.
- **Generalized planner**: capability registry (from cad_ir.SUPPORTED_OPERATIONS + arg schemas) exposed to the LLM; intent extraction = one structured-output LLM call (schema-validated, one bounded correction round, deterministic fallback); strategy library = parameterized design patterns (PLATE_WITH_PATTERN, REVOLVED_SHAFT, CIRCULAR_FLANGE, EXTRUDED_BRACKET) composed of shared CAD-IR primitives — patterns choose primitive sequences, never bypass CAD-IR.
- **CAD-IR v2**: adds SKETCH_POLYGON, SKETCH_LINE, CREATE_REVOLVE, CREATE_FILLET, CREATE_CIRCULAR_PATTERN (staged), semantic profile selector (MAIN_PROFILE = largest area), verification checkpoints (VERIFY_VOLUME, VERIFY_SKETCH_GEOMETRY).
- **Correction loop**: failure taxonomy (reuse V1 executor failures) + reconcile: on unrecoverable op failure → close workspace → regenerate fresh plan revision (policy per spec §12.3) → bounded.

## 4. Honest scope for this milestone

Stage A complete; Stage B complete (LLM with deterministic fallback); Stage C: polygon/line/multi-plane/revolve (+fillet/pattern if time); Demos A (bracket) + B (shaft) live; flange + unseen-component + full chat-flow integration labeled honestly if not completed. Self-correction: CONTROLLED_TEST demonstration via injected failure if time permits; otherwise labeled DEFERRED with the bounded-retry + rebuild policy implemented.
