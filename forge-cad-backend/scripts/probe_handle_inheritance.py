"""NPCGE V2.1 Task 2 — LIVE_FUSION probe: does the ForgeCAD.handle attribute
survive F3D / F3Z export-import round-trips? (spec §4.3)

Creates a disposable workspace, registers a session-bound handle, exports and
re-imports the archive, then probes the imported document's ForgeCAD attributes.
Closes only Forge-owned workspaces (verified handles)."""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("FORGE_DB_PATH", tempfile.mktemp(prefix="forge_probe_"))
os.environ.pop("FORGE_FUSION_MCP_URL", None)

from app import db as _db  # noqa: E402
_db.initialize()
from app.services import fusion  # noqa: E402
from app.services.fusion_document_isolation import (  # noqa: E402
    _execute_op, register_workspace_identity, safe_archive_path)

adapter = fusion.get_adapter()
status = adapter.status()
print("liveFusion:", status.get("liveFusion"), status.get("fusionVersion", ""))
assert status.get("liveFusion"), "live Fusion required for this probe"

findings: list[str] = []
handles: list[str] = []

try:
    ws = _execute_op(adapter, "document_create_design", {"name": "NPCGE_IDPROBE_F3D"})
    doc_name, doc_index = ws["document"], ws.get("documentIndex")
    identity = register_workspace_identity(
        adapter, handle=_execute_op(adapter, "document_register_handle",
                                    {"document": doc_name, "documentIndex": doc_index})["handle"],
        document=doc_name, project_id="probe", session_id="idprobe_f3d",
        document_index=doc_index, connector_mode=adapter.mode)
    handles.append(identity["handle"])
    probe0 = _execute_op(adapter, "document_probe_identity", {"handle": identity["handle"]})
    print("source attributes:", probe0["attributes"])

    # ---- F3D round-trip (import-to-folder renames: the live import lands as
    # "Untitled", which is itself ambiguous when other untitled docs are open)
    f3d_path = safe_archive_path("NPCGE_IDPROBE_F3D", "f3d")
    _execute_op(adapter, "document_export_archive",
                {"archive_path": f3d_path, "document": doc_name, "documentIndex": doc_index})
    imported = _execute_op(adapter, "document_import_archive_to_folder",
                           {"archive_path": f3d_path, "save_name": "NPCGE_IDPROBE_COPY_F3D",
                            "folder_name": "ForgeSimulationCopies"})
    imported_name = imported.get("document") or imported.get("openName")
    print("imported:", imported_name)
    probe1 = _execute_op(adapter, "document_probe_identity", {"document": imported_name})
    attrs1 = {a["name"]: a.get("value") for a in probe1["attributes"]}
    survived_handle = "handle" in attrs1
    survived_session = "session" in attrs1
    findings.append(f"F3D import inherits handle attribute: {survived_handle} "
                    f"(value={attrs1.get('handle')!r}); inherits session attribute: {survived_session}")

    # If the copy carries the SAME handle -> duplicate-handle hazard proven live.
    if survived_handle and attrs1.get("handle") == identity["handle"]:
        resolve_dup = _execute_op(adapter, "document_resolve_handle",
                                  {"handle": identity["handle"]})
        findings.append(
            f"AMBIGUOUS RISK CONFIRMED: resolve of the original handle now reports "
            f"matches={resolve_dup.get('matches')} ambiguous={resolve_dup.get('ambiguous')}")
        # close the copy (Forge-owned: created by our import, never saved)
        _execute_op(adapter, "document_close", {"document": imported_name})
    elif survived_handle:
        _execute_op(adapter, "document_close", {"document": imported_name})

    # ---- F3Z round-trip (best-effort: F3Z import can fail on plain designs)
    try:
        ws2 = _execute_op(adapter, "document_create_design", {"name": "NPCGE_IDPROBE_F3Z"})
        doc2, idx2 = ws2["document"], ws2.get("documentIndex")
        identity2 = register_workspace_identity(
            adapter, handle=_execute_op(adapter, "document_register_handle",
                                        {"document": doc2, "documentIndex": idx2})["handle"],
            document=doc2, project_id="probe", session_id="idprobe_f3z",
            document_index=idx2, connector_mode=adapter.mode)
        handles.append(identity2["handle"])
        f3z_path = safe_archive_path("NPCGE_IDPROBE_F3Z", "f3z")
        _execute_op(adapter, "document_export_archive",
                    {"archive_path": f3z_path, "document": doc2, "documentIndex": idx2})
        imported2 = _execute_op(adapter, "document_import_archive_to_folder",
                                {"archive_path": f3z_path, "save_name": "NPCGE_IDPROBE_COPY_F3Z",
                                 "folder_name": "ForgeSimulationCopies"})
        imported2_name = imported2.get("document") or imported2.get("openName")
        probe2 = _execute_op(adapter, "document_probe_identity", {"document": imported2_name})
        attrs2 = {a["name"]: a.get("value") for a in probe2["attributes"]}
        findings.append(f"F3Z import inherits handle attribute: {'handle' in attrs2} "
                        f"(value={attrs2.get('handle')!r})")
        if "handle" in attrs2:
            _execute_op(adapter, "document_close", {"document": imported2_name})

    except Exception as exc:  # noqa: BLE001
        findings.append(f"F3Z import failed on this design: {exc}")

    # cleanup Forge-owned workspaces (identity-verified)
    for h in handles:
        try:
            _execute_op(adapter, "document_close", {"handle": h})
        except Exception as exc:  # noqa: BLE001
            print("close failed:", exc)
finally:
    for h in handles:
        try:
            _execute_op(adapter, "document_close", {"handle": h})
        except Exception:
            pass

print("\n=== FINDINGS ===")
for f in findings:
    print("-", f)
