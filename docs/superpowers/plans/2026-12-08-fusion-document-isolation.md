# Fusion Document Isolation & Copy Engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Forge CAD creates an independent Fusion design copy (F3D/F3Z archive round-trip), verifies isolation with a real mutation test, and runs GCISE simulations against the copy while the original stays untouched.

**Architecture:** New bridge operations in `FusionMcpBridgeAdapter` (document-targeted snippets) → new `fusion_document_isolation.py` service (capability probes, copy pipeline, structural + mutation verification, lifecycle) → GCISE `run_simulation` integration (isolation gate becomes ISOLATION_VERIFIED when the pipeline passes) → API endpoints + UI status section. Research + decision: `docs/superpowers/specs/2026-12-08-fusion-copy-research.md`.

**Tech Stack:** FastAPI backend (SQLite via `app/db.py`), Fusion desktop API via TCP bridge (port 9876, JSON-line snippets), pytest, React/Vite UI.

**Spec:** user spec "FORGE CAD — FUSION DESKTOP DOCUMENT ISOLATION & COPY ENGINE" (this conversation, 2026-12-08) + research doc above.

## Global Constraints

- The original Fusion document must NEVER be saved, renamed, moved, or overwritten by copy operations (spec §5). Only read-only export.
- Never report ISOLATION_VERIFIED unless identity, structural, and mutation checks actually passed (spec §8). Mocked tests never count as proof (spec §15).
- All copy state scoped Project → Engineering Context → Model → Revision → Simulation; cross-project use forbidden (spec §9).
- Every write during simulation resolves its target document by explicit identity and verifies it before executing (spec §11). Never act on "active document".
- No hardcoded document names; no use of preview APIs (`CopyDesignFileInput`); no STEP-based isolation (research doc).
- Unsaved source document → refuse copy creation with an explicit reason; never silently save (spec §5).
- Copy files stay under one approved local directory; paths generated backend-side, no path traversal accepted (spec §14).
- Bridge snippets stay generated-from-registry (no user free text reaching exec).

## Review Focus

1. **Unsaved/externally-mutated source mid-pipeline** — if the original's revision/integrity changes between baseline and verification, the copy must be marked SOURCE_REVISION_STALE, not verified. Pinned by Task 6 test `test_stale_source_fails_verification`.
2. **External/linked references in the source** — copy must classify dependencies before creation and refuse write operations on components still linked to the original (SHARED_READ_ONLY/EXTERNAL_REFERENCE policy). Pinned by Task 7 test `test_linked_reference_policy`.
3. **Copy close/discard without deleting engineer data** — discard closes without save and only deletes the copy's own data file with an explicit receipt; original never deleted. Pinned by Task 8 test `test_discard_never_touches_source`.
4. **Bridge failure mid-copy** (Fusion closes, timeout) — pipeline transitions to COPY_CREATION_FAILED and cleanup removes the temp archive; no half-registered copies accepted. Pinned by Task 8 test `test_interrupted_copy_cleanup`.
5. **Simulation writes targeting the wrong document** — every document-scoped write verifies identity first; mismatch → FAILED receipt, original untouched. Pinned by Task 9 test `test_write_identity_guard`.

---

### Task 1: Bridge capability probe + document operations (FusionMCP snippets)

**Files:**
- Modify: `forge-cad-backend/app/services/fusion.py` (add snippet ops next to `_operation_body`, ~line 599 pattern)
- Test: `forge-cad-backend/tests/test_document_isolation.py` (new)

**Interfaces:**
- Produces (bridge operations, via `adapter.execute(envelope)`):
  - `document_inspect` → `{"document": name, "identity": {"name", "versionId", "isSaved"}, "isSaved": bool, "counts": {"components","occurrences","bodies","sketches","features","userParameters","joints","timelineItems"}, "externalReferences": [{"occurrence","isExternal","sourceDocument"}], "dataFolders": [{"name","projectId"}]}`
  - `document_export_archive` params `{"archive_path": "<abs path>"}` → `{"archive_path", "format": "F3D"|"F3Z", "bytes": <size>}`
  - `document_import_archive` params `{"archive_path"}` → `{"document": name, "isSaved": false}`
  - `document_save_as` params `{"document": name, "folder_name": str, "save_name": str}` → `{"document", "versionId", "dataFile": name}`
  - `document_activate` params `{"document": name}` → `{"activated": name}`
  - `document_set_parameter` params `{"document": name, "name", "value", "unit"}` → `{"parameter", "before", "after"}` (identity-guarded)
  - `document_close` params `{"document": name}` → `{"closed": name}` (never saves)
- Snippets must resolve the target document from `app.documents` by name and verify identity inside the snippet before acting.

- [ ] **Step 1: Write failing tests** — `document_inspect` snippet includes identity/counts/externalReferences keys; `document_export_archive` uses `ExportManager.createFusionArchiveExportOptions`; `document_import_archive` uses `ImportManager.importToNewDocument`; `document_set_parameter` raises when `document` does not match the resolved doc; `document_close` calls `close(False)` (no save). Use `FusionMcpBridgeAdapter._operation_body(params_json, op)` string assertions (same pattern as `tests/test_fusion_mcp.py`).
- [ ] **Step 2: Run** `pytest tests/test_document_isolation.py -k snippet -v` → FAIL (ops unsupported).
- [ ] **Step 3: Implement** the seven snippet bodies in `_operation_body`; register nothing extra — dispatch is generic in `execute()`. Identity guard: snippet resolves `_target = next(d for d in app.documents if d.name == _params["document"])`; mismatch → `RuntimeError("Target document not found: ...")`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: document-targeted bridge operations for isolation engine`.

### Task 2: FusionDocumentIsolationAdapter wrapper + capability inspection

**Files:**
- Create: `forge-cad-backend/app/services/fusion_document_isolation.py`
- Test: `forge-cad-backend/tests/test_document_isolation.py`

**Interfaces:**
- Consumes: `fusion.get_adapter()`, Task 1 ops.
- Produces:
  - `COPY_DIR = os.path.join(os.path.dirname(app.db file dir), ".fusion_sim_copies")` — approved dir; `safe_archive_path(stem) -> str` validates it stays inside.
  - `inspect_copy_capabilities(project_id) -> dict` → `{"live": bool, "operations": {op: bool}, "exportFormats": [...], "verdict": "COPY_CAPABLE"|"COPY_UNAVAILABLE", "reason"}`
  - `inspect_source_document(project_id) -> dict` (document_inspect receipt result + dependency classification §7: SELF_CONTAINED / COPIED / SHARED_READ_ONLY / EXTERNAL_REFERENCE / UNRESOLVED / UNSUPPORTED)
- Mock adapter fixture `FakeIsolationAdapter` (records envelopes, returns canned receipts) — tests MOCKED.

- [ ] **Step 1: Failing tests** — capabilities verdict COPY_CAPABLE when live + ops supported; COPY_UNAVAILABLE when adapter not live; dependency classification maps `isExternal: true` occurrences to EXTERNAL_REFERENCE and refuses-copy policy note.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Commit** `feat: isolation capability probes`.

### Task 3: Copy pipeline (create_isolated_copy)

**Files:**
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Produces: `create_isolated_copy(sim_id, project_id) -> dict` with lifecycle `CREATED → COPYING → COPY_CREATED → STRUCTURE_VERIFICATION` and result keys `copyDocument`, `archivePath`, `strategy: "F3D_ARCHIVE_ROUNDTRIP"|"F3Z_ARCHIVE_ROUNDTRIP"|"DATAFILE_COPY"`, `structural` (§6.2 comparison), `verificationReport` (§8 skeleton). Failure states: `COPY_CREATION_FAILED`, `ISOLATION_UNAVAILABLE` (unsaved source, no capabilities, external-ref policy block).
- Pipeline: source inspect (unsaved → refuse) → export archive (format from source refs: refs present ⇒ F3Z expected) → import to new doc → `document_save_as("SIM_<sim_id>", "ForgeSimulationCopies")` → structural comparison counts (exact-match fields per §6.2) → re-activate source via `document_activate`.

- [ ] **Step 1: Failing tests** (MOCKED): happy path produces lifecycle history and structural comparison; unsaved source → COPY_CREATION_FAILED with reason, zero write envelopes sent; bridge timeout mid-import → COPY_CREATION_FAILED and `document_activate` for source still sent in cleanup. **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: isolated copy pipeline`.

### Task 4: Mutation isolation verification

**Files:**
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Produces: `verify_isolation(sim_id, project_id) -> dict` → `{"identity": PASS/FAIL, "structural": PASS/FAIL, "mutationTest": PASS/FAIL, "sourceIntegrity": {"before", "after", "unchanged": bool}, "status": "ISOLATION_VERIFIED"|"ISOLATION_PARTIAL"|"ISOLATION_VERIFICATION_FAILED", "report": <§8 report>}`
- Mutation test (§6.3): disposable second copy → pick a harmless user parameter (or create `ForgeIsolationProbe` param) → record original's param value via `document_inspect` → `document_set_parameter` on COPY → `document_inspect` COPY (changed) + ORIGINAL (unchanged) → `document_close` copy → `document_activate` original. Any original delta → `ISOLATION_VERIFICATION_FAILED`.

- [ ] **Step 1: Failing tests** (MOCKED): verified path passes with all three checks; original param mutated in fake adapter → ISOLATION_VERIFICATION_FAILED; structural mismatch → ISOLATION_PARTIAL. **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: mutation isolation verification`.

### Task 5: DB persistence — simulation_copies table + lifecycle

**Files:**
- Modify: `forge-cad-backend/app/db.py` (add `CREATE TABLE IF NOT EXISTS simulation_copies` after `geometry_simulations`, ~line where `idx_sim_project` is)
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Table columns (spec §9): `id TEXT PRIMARY KEY, simulation_id TEXT NOT NULL, project_id TEXT NOT NULL, engineering_context_id TEXT, source_document_id TEXT, source_revision_id TEXT, simulation_document_id TEXT, copy_strategy TEXT, copy_status TEXT, isolation_status TEXT, structural_verification_status TEXT, mutation_test_status TEXT, external_reference_status TEXT, copy_location TEXT, copy_created_at TEXT, copy_closed_at TEXT, source_integrity_before TEXT, source_integrity_after TEXT, verification_report_json TEXT, UNIQUE(simulation_id)`. Index on `project_id`.
- Produces: `register_copy(sim_id, ...)-> row`, `get_copy(sim_id)`, `close_copy(sim_id)` → CLOSED, `discard_isolated_copy(sim_id)` → closes doc (no save), best-effort delete of the copy's own data file via receipt, never source files, `cleanup_abandoned_copies(project_id, ttl_minutes)` → EXPIRED/DISCARDED rows with receipts. Duplicate-copy prevention: second create for same simulation reuses existing COPY_CREATED row.

- [ ] **Step 1: Failing tests** — register/persist/close lifecycle; duplicate create returns same copy id; discard marks DISCARDED and never emits a write envelope targeting the source identity (spec: never delete source). **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: simulation copy persistence and lifecycle`.

### Task 6: Source integrity guard + stale detection

**Files:**
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Produces: `check_source_integrity(sim_id, project_id) -> {"status": "INTACT"|"SOURCE_REVISION_STALE", "before", "after"}` — compares document identity + body/parameter counts + scoped mass checksum against `geometry_simulations.baseline_json.integrity`; stale ⇒ verification aborts with SOURCE_REVISION_STALE.

- [ ] **Step 1: Failing test** `test_stale_source_fails_verification` (Review Focus 1): mutate fake adapter's body count after copy creation → status SOURCE_REVISION_STALE. **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: source integrity guard`.

### Task 7: External dependency policy enforcement

**Files:**
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Produces: `dependency_report(source_inspect) -> {"classification": [...], "policy": "ALLOW"|"RESTRICTED"|"BLOCK"}` — SHARED_READ_ONLY/EXTERNAL_REFERENCE components are write-blocked in the simulation copy (they live as F3Z-internal copies only when strategy is F3Z_ARCHIVE_ROUNDTRIP); BLOCK when UNRESOLVED references exist. `write_allowed(component) -> bool` used by simulation writes.

- [ ] **Step 1: Failing test** `test_linked_reference_policy` (Review Focus 2): EXTERNAL_REFERENCE occurrence → RESTRICTED; UNRESOLVED → BLOCK; simulation write against restricted component raises `IsolationPolicyError`. **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: dependency classification policy`.

### Task 8: Interrupted-copy recovery + duplicate prevention hardening

**Files:**
- Modify: `app/services/fusion_document_isolation.py`
- Test: `tests/test_document_isolation.py`

**Interfaces:**
- Produces: recovery pass in `create_isolated_copy`: temp archive deleted on any exception (`finally`), orphaned COPY_CREATED rows with no verification_report older than TTL flagged in `cleanup_abandoned_copies` (Review Focus 3/4: `test_discard_never_touches_source`, `test_interrupted_copy_cleanup`).

- [ ] **Step 1: Failing tests. Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: copy recovery and cleanup`.

### Task 9: GCISE integration — isolation gate becomes live

**Files:**
- Modify: `forge-cad-backend/app/services/geometry_simulation.py` (replace the hardcoded `ISOLATION_UNAVAILABLE` block in `run_simulation`, lines ~103-110)
- Test: `tests/test_simulation.py`

**Interfaces:**
- Consumes: Tasks 2–8 service functions.
- Produces: `run_simulation` flow: baseline → `inspect_copy_capabilities` → capabilities OK ⇒ `create_isolated_copy` → `verify_isolation` → register → `ISOLATION_VERIFIED` → apply `changes` via `document_set_parameter` on the copy identity (write identity guard: resolve target doc, verify before write — Review Focus 5 test) → recompute scoped mass on the copy (`document_activate` copy → `mass_properties_scoped` → `document_activate` original) → geometryComparison/massComparison MEASURED; policy BLOCK/RESTRICTED or any verification failure ⇒ ISOLATION_PARTIAL (blocked) or ISOLATION_UNAVAILABLE fallback exactly as today. Write guard test: envelope targeting copy identity while fake adapter reports different active doc still passes (identity from envelope, not active doc) — `test_write_identity_guard`.

- [ ] **Step 1: Failing tests** in `tests/test_simulation.py`: verified-isolation simulation produces MEASURED geometryComparison + massComparison; capability-unavailable path unchanged (existing tests keep passing); partial isolation blocks writes. **Step 2: FAIL. Step 3: implement. Step 4: PASS (full suite). Step 5: Commit** `feat: GCISE runs against verified isolated copies`.

### Task 10: API endpoints

**Files:**
- Modify: `forge-cad-backend/app/routers/api.py` (next to existing simulation routes)
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `GET /api/v1/projects/{id}/simulations/{sim_id}/isolation` → verification report; `POST /api/v1/projects/{id}/simulations/{sim_id}/isolate` → runs pipeline + verification; `POST /api/v1/projects/{id}/simulations/{sim_id}/discard-copy` → discard; `GET /api/v1/projects/{id}/isolation/capabilities` → capability report. All project-scoped; 404 unknown sim.

- [ ] **Step 1: Failing API tests** (httpx/fake adapter pattern from existing tests). **Step 2: FAIL. Step 3: implement. Step 4: PASS. Step 5: Commit** `feat: isolation API endpoints`.

### Task 11: UI isolation status section

**Files:**
- Modify: existing simulation view component in `forge-cad-ui/src` (locate via `grep -r "simulation" src/pages src/components`; extend, do not redesign)
- Test: manual verification via running UI + API response shape from Task 10.

**Interfaces:**
- Consumes: isolation report + capabilities endpoints.
- Produces: status section showing original document, source revision, simulation document, copy strategy, structural preservation, external dependency status, isolation verification badge (success ISOLATION VERIFIED / warning PARTIALLY ISOLATED / danger ISOLATION FAILED); actions: create copy, inspect, retry, close, discard; clear blocked-simulation explanation; no estimated impact presented as measured.

- [ ] **Step 1: implement section + actions. Step 2: verify against live API (`/isolation` response). Step 3: Commit** `feat: isolation status UI`.

### Task 12: REAL_FUSION end-to-end evidence + docs

**Files:**
- Create: `docs/superpowers/specs/2026-12-08-fusion-isolation-live-evidence.md`
- Test: live run against real Fusion session (bridge on 9876 live).

**Interfaces:**
- Consumes: everything.

- [ ] **Step 1: Restart backend; run capabilities probe + full isolate pipeline against the live document (REAL_FUSION, read-only on original).** Record: capability verdict, archive format, copy identity, structural comparison, mutation test evidence (copy changed / original unchanged), integrity before/after, discard receipt.
- [ ] **Step 2: Run full test suite** `pytest -q` → all green; label provenance: MOCKED tests vs REAL_FUSION evidence.
- [ ] **Step 3: Write evidence doc** (exactly which capabilities tested real vs mocked, known limitations per spec §18). Commit `docs: real Fusion isolation evidence`.
- [ ] **Step 4: Memory log** append to `.workbuddy/memory/2026-12-08.md`.
