# Autodesk Fusion Document Copy — API Capability Research

**Date:** 2026-12-08 · **Phase 1 deliverable** (spec §2) · Feeds the architecture decision in the isolation implementation plan.

## Question

Which officially supported mechanisms can create a genuinely independent copy of a Fusion design (preserving parametric timeline, user parameters, joints, assembly structure), without touching the original, and what are each mechanism's exact limitations?

## Candidate comparison

| Criterion | `Document.saveAs` (desktop API) | `DataFile.copy` / cloud copy | `CopyDesignFileInput` (May 2024) | **F3D/F3Z archive export → `importToNewDocument`** | STEP export/import |
|---|---|---|---|---|---|
| Officially supported | Yes | Yes | **No — PREVIEW API** ("never deliver programs using preview capabilities") | Yes | Yes |
| Works from desktop API | Yes (`Document.saveAs(name, folder, description, tag)`) | Yes (`DataFile.copy(folder)`, `copyWithInput`) | Yes | Yes (`ExportManager` + `ImportManager.importToNewDocument`) | Yes |
| Independent document identity | Yes (new cloud design) — **but invoked ON the original, changing its identity** | Yes | Yes | **Yes** (new doc, original untouched) | Yes |
| Parametric timeline | Preserved | Preserved | Preserved | **Preserved (native format)** | **LOST** — imports open in direct modeling |
| User parameters | Preserved | Preserved | Preserved | **Preserved** | **LOST** |
| Joints | Preserved | Preserved | Preserved | **Preserved** | **LOST** |
| Assembly structure / occurrences | Preserved | Preserved | Preserved | **Preserved** | Partial (often flattened to multi-body part) |
| External references | **Still point at the ORIGINAL** ("a copy of the parent is created, but the components it contains are not copied") | **Still point at the ORIGINAL**; opaque — no control over sub-component copying | Optional copy of referenced components — but preview | **F3Z: each linked sub-component gets a NEW copy relinked to the new assembly** ("subcomponent files will not link to the original design, but will link to the new copy") | Lost entirely |
| Project boundary | Design with references can only be saved within the **same project** | Same project only (APS `copyFrom` restricted further) | Same | Same project (saveAs of the imported doc) | n/a |
| Risk to original | **High** — saveAs renames/re-targets the ACTIVE document | Low | Low | **Low** — original is only read (export) | Low |

## Key official findings

1. **F3Z is Autodesk's documented "independent assembly backup" mechanism.** Export of a distributed design (with external references) automatically produces `.f3z` (ZIP of F3D files + manifest); on re-import every linked sub-component becomes a new copy linked to the new assembly — the correct isolation semantics for assemblies. Sources: Autodesk KB "How to export an assembly file with new copies of any linked inserted components" (autodesk.com/support/technical/article/caas/sfdcarticles/.../How-to-export-an-assembly-file-...html), "How to make a local archive (back up) file in Fusion" (knowledge.autodesk.com).
2. **Desktop round-trip is API-complete.** `ExportManager.createFusionArchiveExportOptions(path, [component])` → `execute()` writes F3D/F3Z to a local path; `ImportManager.createFusionArchiveImportOptions(path)` → `importToNewDocument(options)` returns a new unsaved `Document`; then `newDoc.saveAs(name, dataFolder, description, tag)` lands it in the data panel as an independent design. Community-verified pattern on the official Autodesk forum (forums.autodesk.com topic "导入的STEP格式装配体…" shows exactly this pipeline with `new_doc.saveAs(comp_name, target_folder, "", "")` then `new_doc.close(False)`).
3. **STEP is disqualified for isolation** (fine for geometry hand-off): it carries no timeline, parameters, or joints; imported designs open in direct-modeling mode (Autodesk KB "Imported files do not contain timeline features in Fusion 360"; "What data exports on STEP Export from Fusion 360").
4. **`saveAs` on the original is disqualified as the copy mechanism**: it retargets the active document, and its copy still references the original's components ("Save a design as a new design", help.autodesk.com `ASM-SAVE-AS-DESIGN`). Same-project restriction when references exist (KB "Save As and Save Copy As commands do not allow to change the destination project").
5. **`CopyDesignFileInput` is a preview API** (May 2024) with an explicit warning never to deliver products using it — rejected per spec §2 (officially supported only). `DataFile.download` explicitly **fails for F3D** (raw-byte copy impossible; API reference, `DataFile` object).
6. **APS Data Management API copy is not viable as primary**: `POST items?copyFrom=` is documented "only relevant for copying files to BIM 360 Docs", same-project only, opaque w.r.t. referenced components (aps.autodesk.com `projects/:project_id/items-POST`). Cloud copying also conflicts with spec §14 unless separately authorized.

## Decision (spec §3)

**Strategy C — F3D/F3Z archive round-trip via the desktop API**, executed entirely through the existing FusionMCP bridge:

```
Original doc (identity captured)
→ ExportManager.createFusionArchiveExportOptions(safe_local_path)   # read-only on original
→ ImportManager.createFusionArchiveImportOptions(path)
→ importToNewDocument()            # new independent Document
→ newDoc.saveAs("SIM_<sim_id>", simulationFolder, ...)              # dedicated folder, same project
→ structural verification + mutation isolation test (disposable copy)
→ register → ISOLATION_VERIFIED
```

**Fallback ladder** (each only if the previous is unsupported, capability-probed, never assumed):
1. `DataFile.copy(folder)` — acceptable only for SELF_CONTAINED single-file designs, external refs classified first (§7).
2. Report `ISOLATION_UNAVAILABLE` — no unsafe workaround.

**Accepted limitations (honest):** assembly-context re-binding is broken by design copies (documented by Autodesk for "Copy Design" semantics); version history starts at V1 for the copy; drawings are not carried; mutation-test evidence is required before any ISOLATION_VERIFIED claim. STEP is never used for isolation.
