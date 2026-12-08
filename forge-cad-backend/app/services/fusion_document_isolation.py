"""Fusion Document Isolation & Copy Engine (spec 2026-12-08).

Creates an independent copy of the live Fusion design via the F3D/F3Z
archive round-trip (ExportManager -> ImportManager.importToNewDocument ->
saveAs), verifies structural preservation and mutation isolation, and
manages copy lifecycle. The original document is only ever READ (export);
it is never saved, renamed, moved or overwritten here.

Research + strategy decision: docs/superpowers/specs/2026-12-08-fusion-copy-research.md
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from ..config import utc_now
from ..ids import new_id
from . import fusion
from .. import db

COPY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        ".fusion_sim_copies")

COPY_STRATEGY_ARCHIVE = "F3D_ARCHIVE_ROUNDTRIP"
COPY_STRATEGY_ARCHIVE_Z = "F3Z_ARCHIVE_ROUNDTRIP"

LIFECYCLE = (
    "CREATED", "COPYING", "COPY_CREATED", "STRUCTURE_VERIFICATION",
    "ISOLATION_VERIFICATION", "ISOLATION_VERIFIED",
    "AVAILABLE_FOR_SIMULATION", "CLOSED", "DISCARDED", "EXPIRED",
    "COPY_CREATION_FAILED", "ISOLATION_PARTIAL", "ISOLATION_VERIFICATION_FAILED",
    "ISOLATION_UNAVAILABLE", "SOURCE_REVISION_STALE",
)

_DOCUMENT_OPS = (
    "document_inspect", "document_export_archive", "document_import_archive",
    "document_save_as", "document_activate", "document_set_parameter",
    "document_close",
)


def _adapter():
    return fusion.get_adapter()


_IDENTITY_OPS = ("document_resolve_handle", "document_register_handle")


def _verify_handle_identity(adapter: Any, operation: str,
                            parameters: dict[str, Any]) -> None:
    """NPCGE V2.1 spec §4.2: every operation targeting a registered handle first
    proves the handle resolves to EXACTLY ONE open document. Duplicate carriers
    block execution (AMBIGUOUS_DOCUMENT_HANDLE); zero carriers block execution
    (HANDLE_UNRESOLVED). No first-match selection, no fallback targeting."""
    handle = parameters.get("handle")
    if not handle or operation in _IDENTITY_OPS:
        return
    receipt = adapter.execute({
        "command_id": new_id("cmd"), "operation": "document_resolve_handle",
        "expected_revision": "rev_000",
        "parameters": {"handle": handle},
    })
    result = (receipt.get("result") or {}) if receipt.get("status") == "COMPLETED" else {}
    if result.get("ambiguous"):
        raise RuntimeError(
            f"AMBIGUOUS_DOCUMENT_HANDLE: {result.get('matches')} open documents carry "
            f"handle {handle!r} — all writes blocked until resolved (spec §4.2)")
    if not result.get("found"):
        raise RuntimeError(
            f"HANDLE_UNRESOLVED: no open document carries handle {handle!r} "
            f"({result.get('reason') or 'document closed or session restarted'})")


def _execute_op(adapter: Any, operation: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Run one bridge operation; raise on failure with the receipt errors.
    Handle-targeting operations pass the §4.2 identity gate first."""
    _verify_handle_identity(adapter, operation, parameters)
    receipt = adapter.execute({
        "command_id": new_id("cmd"),
        "operation": operation,
        "expected_revision": "rev_000",
        "parameters": parameters,
    })
    if receipt.get("status") != "COMPLETED":
        raise RuntimeError(
            f"{operation} failed: {receipt.get('errors') or ['unknown error']}")
    return receipt.get("result") or {}


def register_workspace_identity(adapter: Any, *, handle: str, document: str,
                                project_id: str, session_id: str,
                                document_index: int | None = None,
                                connector_mode: str | None = None,
                                allow_rebind: bool = False) -> dict[str, Any]:
    """NPCGE V2.1 spec §4.1: bind a Fusion workspace to its owning session.

    The document attribute is supporting evidence, never the sole identity
    authority. A session-stamped document from ANOTHER session is refused
    (IDENTITY_OWNERSHIP_UNPROVEN); a proven Forge-owned disposable workspace may
    be re-bound (new handle), which never mutates any other document."""
    token = f"{project_id}:{session_id}"
    resolve = _execute_op(adapter, "document_resolve_handle", {"handle": handle})
    if not resolve.get("found") or resolve.get("ambiguous"):
        raise RuntimeError(
            f"AMBIGUOUS_DOCUMENT_HANDLE or unresolved handle {handle!r} — "
            "identity registration refused")
    probe = _execute_op(adapter, "document_probe_identity",
                        {"handle": handle, "document": document,
                         "documentIndex": document_index})
    attributes = {a.get("name"): a.get("value")
                  for a in (probe.get("attributes") or [])}
    session_attr = attributes.get("session")
    rebind_of = None
    if session_attr is not None and session_attr != token:
        if not allow_rebind:
            raise RuntimeError(
                f"IDENTITY_OWNERSHIP_UNPROVEN: document {document!r} is stamped for "
                f"session {session_attr!r}, not {token!r} — writes blocked (spec §4.1)")
        rebind_of = handle
        registered = _execute_op(adapter, "document_register_handle",
                                 {"document": document, "documentIndex": document_index,
                                  "sessionToken": token, "force_new": True})
        handle = registered["handle"]
    else:
        _execute_op(adapter, "document_register_handle",
                    {"document": document, "documentIndex": document_index,
                     "sessionToken": token})
    now = utc_now()
    db.execute("INSERT INTO workspace_identities (id, handle, document, project_id,"
            " generation_session_id, fusion_session_token, connector_mode,"
            " ownership_verified, rebind_of, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (new_id("wsid"), handle, document, project_id, session_id, token,
             connector_mode, rebind_of, now))
    return {"handle": handle, "document": document, "sessionToken": token,
            "ownershipVerified": True, "rebindOf": rebind_of}


def safe_archive_path(stem: str, extension: str = "f3d") -> str:
    """Archive paths stay inside the approved copy directory (spec §14)."""
    os.makedirs(COPY_DIR, exist_ok=True)
    clean = re.sub(r"[^A-Za-z0-9_.-]", "_", str(stem)).strip("._")
    clean = clean.replace("..", "_")
    if not clean:
        clean = "copy"
    return os.path.join(COPY_DIR, f"{clean}.{extension}")


# ------------------------------------------------- capability + source inspection

def inspect_copy_capabilities(project_id: str) -> dict[str, Any]:
    """Probe the live session for document-copy support (spec §4.1)."""
    try:
        adapter = _adapter()
        status = adapter.status()
    except Exception as exc:  # noqa: BLE001 - honest unavailability
        return {"verdict": "COPY_UNAVAILABLE", "live": False,
                "reason": f"No live Fusion adapter: {exc}",
                "operations": {op: False for op in _DOCUMENT_OPS}}
    if not status.get("liveFusion"):
        return {"verdict": "COPY_UNAVAILABLE", "live": False,
                "reason": "No live Autodesk Fusion session is connected.",
                "operations": {op: False for op in _DOCUMENT_OPS}}
    try:
        document = _execute_op(adapter, "document_inspect", {})
    except Exception as exc:  # noqa: BLE001
        return {"verdict": "COPY_UNAVAILABLE", "live": True,
                "reason": f"Document inspection failed: {exc}",
                "operations": {op: False for op in _DOCUMENT_OPS}}
    source_safe = bool(document.get("isSaved"))
    return {
        "verdict": "COPY_CAPABLE",
        "live": True,
        "document": document.get("identity") or {"name": document.get("document")},
        "isSaved": source_safe,
        "sourceSafe": source_safe,
        "reason": ("Source document has unsaved changes — the engineer must save it "
                   "first; a copy would not capture the current state."
                   if not source_safe else "Live session supports document operations."),
        "operations": {op: True for op in _DOCUMENT_OPS},
        "checkedAt": utc_now(),
    }


def classify_dependencies(document_result: dict[str, Any]) -> dict[str, Any]:
    """External dependency classification + conservative policy (spec §7)."""
    refs = document_result.get("externalReferences") or []
    if refs:
        resolved, unresolved = [], []
        for ref in refs:
            (resolved if ref.get("sourceDocument") else unresolved).append(ref)
        classification = []
        if resolved:
            classification.append("EXTERNAL_REFERENCE")
        if unresolved:
            classification.append("UNRESOLVED")
        if unresolved:
            return {
                "classification": classification, "references": refs,
                "policy": "BLOCK",
                "note": ("Unresolved external references detected; the copy cannot be "
                         "guaranteed independent. Copy creation is refused until the "
                         "references resolve or the engineer breaks the links."),
            }
        return {
            "classification": classification, "references": refs,
            "policy": "RESTRICTED",
            "note": ("Linked components are copied internally by the F3Z archive; "
                     "writes against components still linked to the original are "
                     "blocked. Recursive dependency copies are used where supported."),
        }
    return {"classification": ["SELF_CONTAINED"], "references": [],
            "policy": "ALLOW",
            "note": "No external references detected; the copy is fully independent."}


class IsolationPolicyError(RuntimeError):
    """Raised when a write targets a component the isolation policy blocks."""


def write_allowed(component: str, dependencies: dict[str, Any]) -> bool:
    """Conservative write gate (spec §7): components still linked to the
    original — or any component when the policy is BLOCK — are write-protected."""
    if not dependencies:
        return True
    policy = dependencies.get("policy", "BLOCK" if dependencies.get("references") else "ALLOW")
    if policy == "BLOCK":
        return False
    if policy != "RESTRICTED":
        return True
    label = str(component).split("/")[0] if "/" in str(component) else str(component)
    for ref in dependencies.get("references") or []:
        occurrence = str(ref.get("occurrence") or "")
        if occurrence and (label == occurrence or label.startswith(occurrence + "/")):
            return False
    return True


def assert_write_allowed(component: str, dependencies: dict[str, Any]) -> None:
    if not write_allowed(component, dependencies):
        raise IsolationPolicyError(
            f"Isolation policy blocks writes against '{component}': the component is "
            "still linked to the original design (spec §7).")


def inspect_source_document(project_id: str) -> dict[str, Any]:
    """Structural snapshot + dependency classification before copy creation."""
    adapter = _adapter()
    document = _execute_op(adapter, "document_inspect", {})
    return {
        "document": document.get("document"),
        "identity": document.get("identity"),
        "isSaved": document.get("isSaved"),
        "counts": document.get("counts") or {},
        "externalReferences": document.get("externalReferences") or [],
        "dataFolders": document.get("dataFolders") or [],
        "warnings": document.get("warnings") or [],
        "dependencies": classify_dependencies(document),
        "dependencyPolicy": classify_dependencies(document)["policy"],
        "inspectedAt": utc_now(),
    }


# ------------------------------------------------------------ copy pipeline

SIMULATION_FOLDER_NAME = "ForgeSimulationCopies"


def _structural_comparison(source_counts: dict[str, Any],
                           copy_counts: dict[str, Any]) -> dict[str, Any]:
    """§6.2 — exact-match fields vs legitimately-different fields."""
    exact_keys = ("occurrences", "bodies", "sketches", "features",
                  "userParameters", "joints", "components")
    mismatches = {k: {"source": source_counts.get(k), "copy": copy_counts.get(k)}
                  for k in exact_keys if source_counts.get(k) != copy_counts.get(k)}
    return {
        "status": "PASS" if not mismatches else "FAIL",
        "sourceCounts": source_counts, "copyCounts": copy_counts,
        "mismatches": mismatches,
        "note": ("Timeline items may legitimately differ after an archive "
                 "round-trip; exact-match fields are occurrence/body/sketch/"
                 "feature/parameter/joint/component counts."),
    }


def create_isolated_copy(sim_id: str, project_id: str) -> dict[str, Any]:
    """Create and verify the structure of an isolated simulation copy.

    Pipeline (spec §16 Phases 3-5): source safety -> export F3D/F3Z ->
    importToNewDocument -> saveAs into ForgeSimulationCopies -> structural
    verification -> re-activate the source. The original document is only
    ever read; every failure path restores its active state first.
    """
    lifecycle: list[dict[str, Any]] = []

    def _step(state: str, note: str = "") -> None:
        lifecycle.append({"state": state, "note": note, "at": utc_now()})

    result: dict[str, Any] = {"simulationId": sim_id, "projectId": project_id,
                              "lifecycle": lifecycle}
    adapter = _adapter()
    try:
        live = bool(adapter.status().get("liveFusion"))
    except Exception as exc:  # noqa: BLE001
        _step("ISOLATION_UNAVAILABLE", f"adapter unreachable: {exc}")
        result.update(status="ISOLATION_UNAVAILABLE", reason=f"adapter unreachable: {exc}")
        return result
    if not live:
        _step("ISOLATION_UNAVAILABLE", "no live Fusion session")
        result.update(status="ISOLATION_UNAVAILABLE",
                      reason="No live Autodesk Fusion session is connected.")
        return result

    _step("CREATED", "capability + source safety inspection")
    try:
        source = _execute_op(adapter, "document_inspect", {})
    except Exception as exc:  # noqa: BLE001
        _step("COPY_CREATION_FAILED", f"document_inspect failed: {exc}")
        result.update(status="COPY_CREATION_FAILED", reason=f"document inspection failed: {exc}")
        return result

    source_name = source.get("document") or ""
    refs = source.get("externalReferences") or []
    if not source.get("isSaved"):
        reason = ("Source document has unsaved changes. Save the original first; "
                  "a copy must capture a consistent saved state (spec §5).")
        _step("COPY_CREATION_FAILED", reason)
        result.update(status="COPY_CREATION_FAILED", reason=reason,
                      sourceDocument=source_name)
        return result
    if not source_name:
        reason = "Source document identity could not be resolved."
        _step("COPY_CREATION_FAILED", reason)
        result.update(status="COPY_CREATION_FAILED", reason=reason)
        return result

    dependencies = classify_dependencies(source)
    result["dependencies"] = dependencies
    if dependencies["policy"] == "BLOCK":
        reason = ("Copy creation refused: unresolved external references "
                  f"({', '.join(r.get('occurrence') or '?' for r in dependencies['references'])}). "
                  "The copy cannot be guaranteed independent (spec §7).")
        _step("COPY_CREATION_FAILED", reason)
        result.update(status="COPY_CREATION_FAILED", reason=reason,
                      sourceDocument=source_name)
        return result

    extension = "f3z" if refs else "f3d"
    strategy = COPY_STRATEGY_ARCHIVE_Z if refs else COPY_STRATEGY_ARCHIVE
    archive_path = safe_archive_path(f"SIM_{sim_id}_source", extension)
    result["archivePath"] = archive_path
    result["strategy"] = strategy
    result["sourceDocument"] = {"name": source_name,
                                "identity": source.get("identity"),
                                "counts": source.get("counts") or {}}

    try:
        _step("COPYING", f"exporting {strategy} to {archive_path}")
        export = _execute_op(adapter, "document_export_archive",
                             {"archive_path": archive_path})
        result["archive"] = export

        _step("COPYING", "importing archive to a new independent document")
        # Combined op keeps the imported Document OBJECT from import to saveAs:
        # imported docs are usually named 'Untitled' and duplicate names are
        # common among open documents — name resolution is unsafe (live finding).
        saved = _execute_op(adapter, "document_import_archive_to_folder",
                            {"archive_path": archive_path,
                             "folder_name": SIMULATION_FOLDER_NAME,
                             "save_name": f"SIM_{sim_id}"})
        copy_name = saved.get("document") or f"SIM_{sim_id}"
        if not saved.get("renamed"):
            # Ambiguous identity: the imported doc kept a name shared by other
            # open documents. Refuse rather than resolve by name (safety).
            raise RuntimeError(
                "The simulation copy could not be uniquely renamed in-session "
                f"(name='{copy_name}'); resolving it by name is unsafe while "
                "duplicate document names are open. Copy creation aborted.")
        if saved.get("warning"):
            result.setdefault("warnings", []).append(str(saved["warning"]))
        result["copyDocument"] = {"name": copy_name,
                                  "openName": saved.get("openName"),
                                  "renamed": saved.get("renamed"),
                                  "saved": saved.get("saved"),
                                  "versionId": saved.get("versionId"),
                                  "folder": saved.get("folder") or SIMULATION_FOLDER_NAME,
                                  "project": saved.get("project")}
        _step("COPY_CREATED", f"imported; renamed={saved.get('renamed')} saved={saved.get('saved')}")

        _step("STRUCTURE_VERIFICATION", "comparing source vs copy structure")
        copy_inspect = _execute_op(adapter, "document_inspect",
                                   {"document": copy_name})
        structural = _structural_comparison(source.get("counts") or {},
                                            copy_inspect.get("counts") or {})
        result["structural"] = structural
        result["status"] = "COPY_CREATED"
        _step("COPY_CREATED" if structural["status"] == "PASS" else "ISOLATION_PARTIAL",
              f"structural verification {structural['status']}")
    except Exception as exc:  # noqa: BLE001 - cleanup first, honest failure second
        _step("COPY_CREATION_FAILED", str(exc))
        try:
            _execute_op(adapter, "document_activate", {"document": source_name})
        except Exception:  # noqa: BLE001 - best effort restore
            pass
        try:
            if os.path.exists(archive_path):
                os.remove(archive_path)
        except Exception:  # noqa: BLE001
            pass
        result.update(status="COPY_CREATION_FAILED", reason=str(exc))
        return result

    # Success path: give the source document the foreground back (spec §5).
    try:
        _execute_op(adapter, "document_activate", {"document": source_name})
    except Exception as exc:  # noqa: BLE001
        result.setdefault("warnings", []).append(
            f"Could not re-activate the source document: {exc}")
    if not os.path.exists(archive_path):
        result.setdefault("warnings", []).append(
            "Archive export file was not found on disk after copy; receipt size only.")
    return result


# ------------------------------------------------- isolation verification

MUTATION_PROBE_PARAMETER = "ForgeIsolationProbe"


def verify_isolation(sim_id: str, project_id: str, copy: dict[str, Any]) -> dict[str, Any]:
    """Identity + structural + mutation isolation verification (spec §6).

    The mutation test runs on a DISPOSABLE second copy: the probe parameter is
    changed there, the test copy is closed without saving, and the original is
    re-inspected before and after to prove it never changed.
    """
    adapter = _adapter()
    copy_name = (copy.get("copyDocument") or {}).get("name")
    if not copy_name:
        return {"simulationId": sim_id, "status": "ISOLATION_UNAVAILABLE",
                "verification": {"identity": "FAIL", "structural": "NOT_RUN",
                                 "mutationTest": "NOT_RUN"},
                "reason": "No registered copy document to verify."}

    # Stale-source guard: if the original drifted after the copy was captured,
    # verification aborts before any further checks (spec §8 SOURCE_REVISION_STALE).
    integrity = check_source_integrity(sim_id)
    if integrity.get("status") == "SOURCE_REVISION_STALE":
        return {"simulationId": sim_id, "status": "SOURCE_REVISION_STALE",
                "verification": {"identity": "NOT_RUN", "structural": "NOT_RUN",
                                 "mutationTest": "NOT_RUN"},
                "sourceIntegrity": integrity,
                "reason": "The source document changed after the copy was captured; "
                          "the copy no longer represents the current revision."}

    source_before = _execute_op(adapter, "document_inspect", {})
    copy_now = _execute_op(adapter, "document_inspect", {"document": copy_name})
    source_name = source_before.get("document") or ""
    source_identity = source_before.get("identity") or {}
    copy_identity = (copy.get("copyDocument") or {})
    identity_ok = (
        bool(source_name) and bool(copy_name)
        and copy_name != source_name
        and copy_identity.get("name") == copy_name
    )

    structural = _structural_comparison(source_before.get("counts") or {},
                                        copy_now.get("counts") or {})

    mutation_status = "NOT_RUN"
    original_unchanged = None
    muttest_name = None
    source_after: dict[str, Any] | None = None
    try:
        # Disposable test copy: fresh archive -> import -> saveAs -> mutate -> close
        _step_note = "mutation isolation test on a disposable copy"
        ext = "f3z" if (source_before.get("externalReferences")) else "f3d"
        muttest_archive = safe_archive_path(f"SIM_{sim_id}_mutationtest", ext)
        _execute_op(adapter, "document_export_archive", {"archive_path": muttest_archive})
        saved = _execute_op(adapter, "document_import_archive_to_folder",
                            {"archive_path": muttest_archive,
                             "folder_name": SIMULATION_FOLDER_NAME,
                             "save_name": f"SIM_{sim_id}_MUTTEST"})
        if not saved.get("renamed"):
            raise RuntimeError("mutation-test copy could not be uniquely renamed; "
                               "name resolution unsafe — verification aborted")
        muttest_name = saved.get("document") or f"SIM_{sim_id}_MUTTEST"
        probe = _execute_op(adapter, "document_set_parameter",
                            {"document": muttest_name, "name": MUTATION_PROBE_PARAMETER,
                             "value": {"value": 1, "unit": "mm", "dimension": "length"}})
        copy_parameter_changed = bool(probe.get("after")) and probe.get("after") != probe.get("before")
        _execute_op(adapter, "document_close", {"document": muttest_name})
        _execute_op(adapter, "document_activate", {"document": source_name})
        source_after = _execute_op(adapter, "document_inspect", {})
        original_unchanged = ((source_before.get("counts") or {})
                              == (source_after.get("counts") or {}))
        mutation_status = ("PASS" if copy_parameter_changed and original_unchanged
                           else "FAIL")
        try:
            if os.path.exists(muttest_archive):
                os.remove(muttest_archive)
        except Exception:  # noqa: BLE001
            pass
    except Exception as exc:  # noqa: BLE001 - test copy failure is a verification failure
        mutation_status = "FAIL"
        try:
            _execute_op(adapter, "document_activate", {"document": source_name})
        except Exception:  # noqa: BLE001
            pass
        result = {"simulationId": sim_id,
                  "verification": {"identity": "PASS" if identity_ok else "FAIL",
                                   "structural": structural["status"],
                                   "mutationTest": mutation_status,
                                   "error": str(exc)}}
        result["status"] = "ISOLATION_VERIFICATION_FAILED"
        result["report"] = _quality_report(sim_id, copy, source_before, structural,
                                           mutation_status, original_unchanged)
        return result

    verification = {
        "identity": "PASS" if identity_ok else "FAIL",
        "structural": structural["status"],
        "mutationTest": mutation_status,
        "sourceIntegrity": {"before": source_before.get("counts"),
                            "after": (source_after or {}).get("counts"),
                            "unchanged": bool(original_unchanged)},
    }
    if verification["identity"] == "FAIL" or mutation_status == "FAIL":
        status = "ISOLATION_VERIFICATION_FAILED"
    elif structural["status"] != "PASS":
        status = "ISOLATION_PARTIAL"
    else:
        status = "ISOLATION_VERIFIED"
    report = _quality_report(sim_id, copy, source_before, structural,
                             mutation_status, original_unchanged)
    report["finalStatus"] = status
    report["copyInformation"]["isolationStatus"] = status
    return {
        "simulationId": sim_id,
        "status": status,
        "verification": verification,
        "report": report,
    }


def _quality_report(sim_id: str, copy: dict[str, Any], source: dict[str, Any],
                    structural: dict[str, Any], mutation_status: str,
                    original_unchanged: bool | None) -> dict[str, Any]:
    """Copy quality report per spec §8."""
    return {
        "sourceDocument": {
            "identity": source.get("identity"), "name": source.get("document"),
            "counts": source.get("counts"), "isSaved": source.get("isSaved"),
        },
        "copyInformation": {
            "copyDocument": copy.get("copyDocument"),
            "strategy": copy.get("strategy"),
            "archive": copy.get("archive"),
            "createdAt": utc_now(),
            "isolationStatus": None,  # filled by the caller's finalStatus
        },
        "structuralPreservation": structural,
        "externalReferences": copy.get("sourceDocument", {}).get("counts") or {},
        "verification": {
            "identityCheck": "PASS" if copy.get("copyDocument") else "FAIL",
            "structuralComparison": structural["status"],
            "mutationIsolationTest": mutation_status,
            "originalIntegrityCheck": ("UNCHANGED" if original_unchanged
                                       else "CHANGED" if original_unchanged is False
                                       else "UNKNOWN"),
            "simId": sim_id,
        },
        "finalStatus": None,  # filled by caller
    }


# ------------------------------------------------------ persistence + lifecycle

_ACTIVE_COPY_STATES = ("COPY_CREATED", "ISOLATION_VERIFIED", "AVAILABLE_FOR_SIMULATION")


def register_copy(sim_id: str, project_id: str, pipeline: dict[str, Any], *,
                  isolation_status: str | None = None,
                  verification_report: dict[str, Any] | None = None) -> dict[str, Any]:
    """Persist a copy row; duplicate-copy prevention reuses an active row (§10)."""
    existing = db.fetch_one("SELECT * FROM simulation_copies WHERE simulation_id = ?", (sim_id,))
    if existing is not None and existing["copy_status"] in _ACTIVE_COPY_STATES:
        return {"copyId": existing["id"], "reused": True,
                "copyStatus": existing["copy_status"], "copy": get_copy(sim_id)}
    copy_doc = pipeline.get("copyDocument") or {}
    copy_id = existing["id"] if existing is not None else new_id("simcopy")
    now = utc_now()
    context_id = None
    sim_row = db.fetch_one("SELECT engineering_context_id, source_revision FROM geometry_simulations WHERE id = ?", (sim_id,))
    if sim_row is not None:
        context_id = sim_row["engineering_context_id"]
    db.execute(
        "INSERT INTO simulation_copies (id, simulation_id, project_id, engineering_context_id,"
        " source_document_id, source_revision_id, simulation_document_id, copy_strategy,"
        " copy_status, isolation_status, structural_verification_status, mutation_test_status,"
        " external_reference_status, copy_location, copy_created_at, source_integrity_before,"
        " source_integrity_after, verification_report_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(simulation_id) DO UPDATE SET"
        " simulation_document_id=excluded.simulation_document_id,"
        " copy_strategy=excluded.copy_strategy, copy_status=excluded.copy_status,"
        " isolation_status=excluded.isolation_status, copy_location=excluded.copy_location,"
        " verification_report_json=excluded.verification_report_json",
        (copy_id, sim_id, project_id, context_id,
         (pipeline.get("sourceDocument") or {}).get("name"),
         pipeline.get("baselineRevision"),
         copy_doc.get("name"), pipeline.get("strategy"),
         pipeline.get("status"), isolation_status,
         (pipeline.get("structural") or {}).get("status"),
         None, "CLASSIFIED" if (pipeline.get("sourceDocument") or {}).get("counts") else "UNKNOWN",
         pipeline.get("archivePath"), now,
         db.dumps({"identity": (pipeline.get("sourceDocument") or {}).get("identity"),
                   "counts": (pipeline.get("sourceDocument") or {}).get("counts")}),
         None,
         db.dumps(verification_report) if verification_report else None),
    )
    return {"copyId": copy_id, "reused": False, "copyStatus": pipeline.get("status"),
            "copy": get_copy(sim_id)}


def get_copy(sim_id: str) -> dict[str, Any] | None:
    row = db.fetch_one("SELECT * FROM simulation_copies WHERE simulation_id = ?", (sim_id,))
    if row is None:
        return None
    return {
        "copyId": row["id"], "simulationId": row["simulation_id"],
        "projectId": row["project_id"], "engineeringContextId": row["engineering_context_id"],
        "sourceDocumentId": row["source_document_id"],
        "sourceRevisionId": row["source_revision_id"],
        "simulationDocumentId": row["simulation_document_id"],
        "copyStrategy": row["copy_strategy"], "copyStatus": row["copy_status"],
        "isolationStatus": row["isolation_status"],
        "structuralVerificationStatus": row["structural_verification_status"],
        "mutationTestStatus": row["mutation_test_status"],
        "externalReferenceStatus": row["external_reference_status"],
        "copyLocation": row["copy_location"],
        "copyCreatedAt": row["copy_created_at"], "copyClosedAt": row["copy_closed_at"],
        "sourceIntegrityBefore": db.loads(row["source_integrity_before"]),
        "sourceIntegrityAfter": db.loads(row["source_integrity_after"]),
        "verificationReport": db.loads(row["verification_report_json"]),
    }


def _set_copy_status(sim_id: str, copy_status: str, *, report: dict[str, Any] | None = None) -> None:
    sets = "copy_status = ?, copy_closed_at = ?"
    closed_at = utc_now() if copy_status in ("CLOSED", "DISCARDED", "EXPIRED") else None
    params: list[Any] = [copy_status, closed_at]
    if report is not None:
        sets += ", verification_report_json = ?"
        params.append(db.dumps(report))
    params.append(sim_id)
    db.execute(f"UPDATE simulation_copies SET {sets} WHERE simulation_id = ?", tuple(params))


def set_copy_isolation(sim_id: str, isolation_status: str,
                       verification_report: dict[str, Any] | None = None,
                       structural_status: str | None = None,
                       mutation_status: str | None = None) -> None:
    """Persist the verification outcome on the copy row (spec §9 fields)."""
    sets = "isolation_status = ?"
    params: list[Any] = [isolation_status]
    if structural_status is not None:
        sets += ", structural_verification_status = ?"
        params.append(structural_status)
    if mutation_status is not None:
        sets += ", mutation_test_status = ?"
        params.append(mutation_status)
    if verification_report is not None:
        sets += ", verification_report_json = ?"
        params.append(db.dumps(verification_report))
    if isolation_status == "ISOLATION_VERIFIED":
        sets += ", copy_status = ?"
        params.append("AVAILABLE_FOR_SIMULATION")
    params.append(sim_id)
    db.execute(f"UPDATE simulation_copies SET {sets} WHERE simulation_id = ?", tuple(params))


def close_copy(sim_id: str) -> dict[str, Any]:
    copy = get_copy(sim_id)
    if copy is None:
        return {"status": "NOT_FOUND", "reason": "no registered copy for this simulation"}
    adapter = _adapter()
    try:
        _execute_op(adapter, "document_close",
                    {"document": copy["simulationDocumentId"]})
    except Exception as exc:  # noqa: BLE001 - close is best-effort; lifecycle proceeds
        note = f"document close failed: {exc}"
    else:
        note = "closed without saving"
    _set_copy_status(sim_id, "CLOSED")
    return {"status": "CLOSED", "simulationDocumentId": copy["simulationDocumentId"],
            "note": note}


def discard_isolated_copy(sim_id: str) -> dict[str, Any]:
    """Close the copy WITHOUT saving and mark it discarded (spec §10).

    The source document is never targeted and never deleted: only the
    Forge-generated simulation document is closed here; deleting the copy's
    cloud data file is left to an explicit engineer action, never automatic.
    """
    copy = get_copy(sim_id)
    if copy is None:
        return {"status": "NOT_FOUND", "reason": "no registered copy for this simulation"}
    sim_doc = copy["simulationDocumentId"] or ""
    source_doc = copy["sourceDocumentId"] or ""
    if sim_doc and source_doc and sim_doc == source_doc:
        return {"status": "REFUSED",
                "reason": "Refusing to discard: the registered simulation document "
                          "identity matches the source document identity."}
    notes: list[str] = []
    try:
        _execute_op(_adapter(), "document_close", {"document": sim_doc})
        notes.append("copy closed without saving")
    except Exception as exc:  # noqa: BLE001
        notes.append(f"document close failed: {exc}")
    _set_copy_status(sim_id, "DISCARDED")
    return {"status": "DISCARDED", "simulationDocumentId": sim_doc,
            "note": "; ".join(notes) + ". The copy's cloud data file is not deleted "
                    "automatically; remove 'SIM_' prefixed files from "
                    f"'{SIMULATION_FOLDER_NAME}' manually if storage matters."}


def cleanup_abandoned_copies(project_id: str, ttl_minutes: int = 120) -> list[dict[str, Any]]:
    """Flag expired, never-verified copies (§10 abandoned-copy detection)."""
    cutoff = utc_now()
    rows = db.fetch_all(
        "SELECT id, simulation_id, copy_created_at FROM simulation_copies"
        " WHERE project_id = ? AND copy_status IN ('COPY_CREATED','ISOLATION_PARTIAL')"
        " AND (verification_report_json IS NULL OR verification_report_json = 'null')",
        (project_id,))
    cleaned: list[dict[str, Any]] = []
    for row in rows:
        created = row["copy_created_at"] or ""
        if created >= cutoff:
            continue
        # copy_created_at is ISO with Z suffix; simple string TTL check
        if _minutes_between(created, cutoff) < ttl_minutes:
            continue
        _set_copy_status(row["simulation_id"], "EXPIRED")
        cleaned.append({"copyId": row["id"], "simulationId": row["simulation_id"],
                        "status": "EXPIRED"})
    return cleaned


def _minutes_between(start_iso: str, end_iso: str) -> float:
    from datetime import datetime
    try:
        start = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        end = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return float("inf")  # unparseable timestamps count as abandoned
    return (end - start).total_seconds() / 60.0


# ------------------------------------------------------ source integrity guard

def check_source_integrity(sim_id: str) -> dict[str, Any]:
    """Compare the live source document against the copy-time evidence.

    Any structural drift (identity, counts) after the copy was captured makes
    the copy stale: verification aborts with SOURCE_REVISION_STALE (spec §6.3
    step 9 / §8 SOURCE_REVISION_STALE).
    """
    copy = _get_copy_or_none(sim_id)
    if copy is None:
        return {"status": "UNKNOWN", "unchanged": None,
                "reason": "no registered copy; nothing to compare against"}
    adapter = _adapter()
    current = _execute_op(adapter, "document_inspect", {})
    before = copy.get("sourceIntegrityBefore") or {}
    after = {"identity": current.get("identity"), "counts": current.get("counts")}
    unchanged = (before.get("counts") == after.get("counts")
                 and (before.get("identity") or {}).get("name")
                 == (after.get("identity") or {}).get("name"))
    status = "INTACT" if unchanged else "SOURCE_REVISION_STALE"
    try:
        db.execute("UPDATE simulation_copies SET source_integrity_after = ? WHERE simulation_id = ?",
                   (db.dumps(after), sim_id))
    except Exception:  # noqa: BLE001 - persistence is best-effort outside a registered copy
        pass
    return {"status": status, "unchanged": unchanged,
            "before": before, "after": after, "checkedAt": utc_now()}


def _get_copy_or_none(sim_id: str) -> dict[str, Any] | None:
    try:
        return get_copy(sim_id)
    except Exception:  # noqa: BLE001 - no DB / no table: integrity evidence unavailable
        return None
