# NPCGE V2.1 — Document Identity Safety Evidence (2026-12-08)

Live Fusion 2706.1.17 · Plan: `docs/superpowers/plans/2026-12-08-npcge-v21.md` (Tasks 1–3)
· Probe script: `forge-cad-backend/scripts/probe_handle_inheritance.py`

## Task 1 — Duplicate-handle detection (AMBIGUOUS_DOCUMENT_HANDLE)

- `document_resolve_handle` now scans **ALL** open documents (no first-match `break`);
  result carries `matches` + `ambiguous`.
- `fdi._execute_op` runs a §4.2 identity gate before ANY operation carrying a `handle`:
  `matches > 1` → `AMBIGUOUS_DOCUMENT_HANDLE` (blocked); `matches == 0` →
  `HANDLE_UNRESOLVED` (blocked). All 7 generation op dispatches now pass the opaque handle.
- Tests (MOCKED): duplicate handle blocks write (2 matches), blocks inspection-path read
  (3 matches), unresolved blocks write, unique handle proceeds + resolve receipt recorded.
  Suite: 273/273 after Task 1.

## Task 2 — Session-bound identity + copy inheritance (REAL_FUSION probe)

- New op `document_probe_identity`: returns every `ForgeCAD.*` attribute of a document.
- `document_register_handle` stamps `ForgeCAD.session = "<projectId>:<sessionId>"`;
  supports `force_new` re-binding.
- `fdi.register_workspace_identity(...)`: resolves handle (exactly-one), probes
  attributes, refuses a document stamped for another session
  (`IDENTITY_OWNERSHIP_UNPROVEN`), proven re-bind issues a NEW handle (`rebindOf`),
  persists `workspace_identities` row. Wired into both generation pipelines.
- Tests (MOCKED): fresh bind verified; foreign session stamp blocked; allow_rebind
  re-issues handle. Suite: 278/278.

### LIVE probe findings (REAL_FUSION, 2026-12-08)

| Probe | Result |
|---|---|
| Source workspace attributes | `ForgeCAD.handle=hdl_41f6f1653599`, `ForgeCAD.session=probe:idprobe_f3d` |
| F3D export → import-to-folder copy | copy name `NPCGE_IDPROBE_COPY_F3D`; **inherits BOTH `handle` AND `session` attributes verbatim** |
| Resolve original handle after copy | **matches=2, ambiguous=True** → duplicate-handle hazard CONFIRMED live; gate blocks writes |
| F3Z export → import | `document_import_archive_to_folder` fails on a plain single-body design (`InternalValidationError : bRet`) — capability limitation, recorded |
| Cleanup | only Forge-owned, handle-verified workspaces closed |

**Policy conclusion (spec §4.3):** an imported/copied document is never trusted with an
inherited identity. `register_workspace_identity` refuses inherited foreign stamps;
re-binding a copy requires `allow_rebind` and issues a fresh handle. Live evidence shows
the attribute-inheritance assumption the spec warned about is factually true on this build.

## Task 3 — Identity regression demos (REAL_FUSION)

Script: `forge-cad-backend/scripts/identity_regression_demo.py` — see the run transcript
appended to this file.
1. duplicate names: Fusion created two documents with the SAME name 'NPCGE_IDDEMO_A_45'; name-only targeting is ambiguous by construction.
   handle targeting stays unique: h1 matches=1, ambiguous=False
   handle-scoped write OK on h1 doc: param after=5.0 mm
2. duplicate names ('NPCGE_IDDEMO_A_45' ×2): name-only activate REFUSED: document_activate failed: ["Fusion reported: RuntimeError: Document name 'NPCGE_IDDEMO_A_45' is ambiguous (5 o
2b. handle-scoped activate + write: h2 param after=7.0 mm (lands on the h2 document regardless of active tab or duplicate names)
3. rename: h2 now resolves to 'Untitled' (found=True) — handle survives rename
4. close registered doc → write blocked as expected: HANDLE_UNRESOLVED: no open document carries handle 'hdl_078c50b248fc' (no open document ca
5. F3D copy inherits handle → write blocked: AMBIGUOUS_DOCUMENT_HANDLE: 2 open documents carry handle 'hdl_72d06bfd9b54' — all writes blocked unt
Live defect found + fixed during demo 2: document_activate in handle-mode compared the active document name against a None target (always raised). Verification now applies only when a name target was supplied.
