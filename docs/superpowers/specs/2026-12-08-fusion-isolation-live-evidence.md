# Fusion Document Isolation — Real Fusion Test Evidence

**Date:** 2026-12-08 · Session: live Autodesk Fusion 2706.1.17 via FusionMCP bridge (TCP 9876, main-thread exec) · Plan: `docs/superpowers/plans/2026-12-08-fusion-document-isolation.md`

## Verdict

**ISOLATION_VERIFIED was achieved on a REAL Fusion session** — simulation `sim_e8bb3e75ff65` against the engineer's saved design `test` (version 5):

| Check | Result | Evidence |
|---|---|---|
| Capability probe | COPY_CAPABLE, sourceSafe=true | identity `test` / `urn:adsk.wipprod:fs.file:vf.E6-vOHhAQXisqyCn0zbf1g?version=5` |
| Archive export | F3D, 1,606,261 bytes (second run: 1,601,995) | `app/.fusion_sim_copies/SIM_sim_e8bb3e75ff65_source.f3d` |
| Copy creation | imported doc renamed **SIM_sim_e8bb3e75ff65** in `ForgeSimulationCopies` (project "2024 summer"), renamed=true | combined op receipt |
| Identity | PASS | copy name ≠ source, versionId differs |
| Structural | **PASS** — 15 components, 14 occurrences, 3 sketches, 7 features, 0 user params, 13 joints, 99 timeline items: **all preserved** by the F3D round-trip | source vs copy counts identical |
| Mutation isolation | **PASS** — `ForgeIsolationProbe` param created+changed in a disposable copy; source counts before == after (`unchanged: true`) | verification record |
| Source integrity | unchanged across the whole pipeline | STEP4 sourceIntegrity |
| Discard | copy closed **without saving**; "test" closed (read-only use); foreground restored to engineer's Untitled | STEP5/STEP6 receipts |

An earlier run (sim_ce616bef206f) honestly reported **ISOLATION_PARTIAL** — it exposed the name-collision bug below, which is exactly what the verification gate exists to catch.

## Tested REAL vs MOCKED (spec §18)

**REAL_FUSION (live session):** capability probe; unsaved-source refusal (the gate refused the session's unsaved "Untitled" with the honest reason); F3D archive export; `importToNewDocument`; in-session rename via combined import+save; structural comparison on the real assembly; mutation isolation test on a disposable copy; source-integrity before/after; discard/close without saving; foreground restoration.

**MOCKED (pytest, 37 isolation tests + 6 GCISE integration tests):** all service logic, lifecycle persistence, stale-source detection, dependency policy BLOCK/RESTRICTED, interrupted-copy cleanup, API endpoints, UI. Mocked tests never count as isolation proof.

## Real defects found and fixed during the live run

1. **`DataProject.dataFolders` does not exist in Fusion 2706** — must use `project.rootFolder.dataFolders`. Fixed in `document_inspect` + `document_save_as`.
2. **`adsk.fusion.UnitTypes` enum no longer exists** — `userParameters.add` takes a unit STRING ("mm"). Fixed in `document_set_parameter` + `update_parameter` (enum path kept as fallback).
3. **`Occurrence.isExternalReference` removed** — the property is `isReferencedComponent`. Detection fixed in `document_inspect` + `document_export_archive` (both names probed for cross-version safety).
4. **`Document.dataFile` throws "Failed to get temporary file"** while cloud processing is pending — all accesses are now defensive.
5. **Duplicate document names are unsafe to resolve by name** — imported docs are named "Untitled" and this session had three "Untitled" docs open; a name-resolved saveAs targeted the wrong document (the earlier ISOLATION_PARTIAL run). Fix: combined `document_import_archive_to_folder` op keeps the imported Document OBJECT from import to saveAs, plus a hard guard: if the copy cannot be uniquely renamed in-session, the pipeline REFUSES (test `test_pipeline_refuses_ambiguous_copy_identity`).

## Known limitations (honest)

- **Cloud persistence of new files is unreliable in this session**: `saveAs` returns True but the new cloud file did not appear in the data panel (also observed with a control file). The isolation pipeline therefore proves in-session isolation and does not require cloud identity; `copyDocument.saved/renamed` are reported per-run, and SIM_-named cloud files should be checked manually in `ForgeSimulationCopies` if storage matters.
- The demo source (`test`) has **0 user parameters**, so the live run could not demonstrate a *named production parameter* change (e.g. "reduce thickness 4→3 mm") on the copy; the mutation test proves the mechanism with a probe parameter. Run `POST /projects/{id}/simulations` on a source with user parameters for the full measured path.
- Interference/clearance remain NOT_COMPUTED (geometry-kernel pass deferred).
- Session artifacts from failed runs (2 blank "Untitled" docs created by crashed demo scripts, plus archived F3D files under `app/.fusion_sim_copies/`) are left in place — never deleting engineer data automatically (spec §10).
- The engineer's original document was never saved, renamed, or modified at any point (verified by integrity before/after on every run).
