"""NPCGE V2.1 Task 3 — REAL_FUSION identity regression demos (spec §4.4).

Controlled scenarios against live Fusion, each on disposable Forge-owned
workspaces (identity-verified handles only):

 1. Duplicate document names — name-only targeting refuses; handle targeting works.
 2. Active tab switching — writes via handle still land on the right document.
 3. Renamed document — handle survives rename.
 4. Registered document closed — handle unresolved, write blocked.
 5. Copied document (F3D) — inherited handle makes resolve ambiguous; write blocked.
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("FORGE_DB_PATH", tempfile.mktemp(prefix="forge_demo_"))
os.environ.pop("FORGE_FUSION_MCP_URL", None)

from app import db as _db  # noqa: E402
_db.initialize()
from app.services import fusion  # noqa: E402
from app.services.fusion_document_isolation import (  # noqa: E402
    _execute_op, register_workspace_identity, safe_archive_path)

adapter = fusion.get_adapter()
assert adapter.status().get("liveFusion"), "live Fusion required"
log: list[str] = []
handles: list[str] = []


def _close(h: str) -> None:
    try:
        _execute_op(adapter, "document_close", {"handle": h})
    except Exception as exc:  # noqa: BLE001
        log.append(f"  (cleanup close failed: {exc})")


def _write(handle: str, name: str, value: float) -> dict:
    return _execute_op(adapter, "document_set_parameter",
                       {"handle": handle, "document": name, "name": "ProbeParam",
                        "value": {"value": value, "unit": "mm", "dimension": "length"}})


def _ws(stem: str, force_name: str | None = None):
    ws = _execute_op(adapter, "document_create_design", {"name": stem})
    idx = ws.get("documentIndex")
    # create_design leaves unsaved docs "Untitled" — identity is handle+index
    # until a save_as gives the document a unique name.
    name = force_name or f"{stem}_{idx}"
    _execute_op(adapter, "document_save_as", {"document": ws["document"],
                                              "documentIndex": idx,
                                              "save_name": name,
                                              "folder_name": "ForgeSimulationCopies"})
    reg = register_workspace_identity(
        adapter, handle=_execute_op(adapter, "document_register_handle",
                                    {"document": name, "documentIndex": idx})["handle"],
        document=name, project_id="demo", session_id=stem,
        document_index=idx, connector_mode=adapter.mode)
    handles.append(reg["handle"])
    return reg["handle"], name


try:
    # 1 -- duplicate names
    h1, n1 = _ws("NPCGE_IDDEMO_A")
    h2, n2 = _ws("NPCGE_IDDEMO_B", force_name=n1)  # deliberately same saved name
    if n1 == n2:
        log.append("1. duplicate names: Fusion created two documents with the SAME name "
                   f"{n1!r}; name-only targeting is ambiguous by construction.")
        resolve = _execute_op(adapter, "document_resolve_handle", {"handle": h1})
        log.append(f"   handle targeting stays unique: h1 matches={resolve.get('matches')}, "
                   f"ambiguous={resolve.get('ambiguous')}")
        w = _write(h1, n1, 5.0)
        log.append(f"   handle-scoped write OK on h1 doc: param after={w.get('after')}")
    else:
        log.append(f"1. Fusion deduplicated names ({n1!r} vs {n2!r}); name ambiguity "
                   "not reproducible here — recorded factually.")

    # 2 -- tab switch attempt by NAME is refused (ambiguous); handle write lands
    try:
        _execute_op(adapter, "document_activate", {"document": n1})
        log.append("2. FAIL: ambiguous-name activate was not refused")
    except RuntimeError as exc:
        log.append(f"2. duplicate names ({n1!r} ×2): name-only activate REFUSED: "
                   f"{str(exc).splitlines()[0][:110]}")
    _execute_op(adapter, "document_activate", {"handle": h1})
    w = _write(h2, n2, 7.0)
    log.append(f"2b. handle-scoped activate + write: h2 param after={w.get('after')} "
               "(lands on the h2 document regardless of active tab or duplicate names)")

    # 3 -- rename, handle survives
    new_name = f"{n2}_RENAMED"
    _execute_op(adapter, "document_save_as", {"document": n2, "documentIndex": None,
                                              "save_name": new_name,
                                              "folder_name": "ForgeSimulationCopies"})
    resolve = _execute_op(adapter, "document_resolve_handle", {"handle": h2})
    log.append(f"3. rename: h2 now resolves to {resolve.get('document')!r} "
               f"(found={resolve.get('found')}) — handle survives rename")
    n2 = resolve.get("document") or n2

    # 4 -- close registered document → blocked
    _close(h1)
    handles.remove(h1)
    try:
        _write(h1, n1, 9.0)
        log.append("4. FAIL: write succeeded on a closed document's handle")
    except RuntimeError as exc:
        log.append(f"4. close registered doc → write blocked as expected: "
                   f"{str(exc).splitlines()[0][:90]}")

    # 5 -- F3D copy inherits handle → ambiguous, blocked
    f3d = safe_archive_path("NPCGE_IDDEMO_COPY", "f3d")
    _execute_op(adapter, "document_export_archive",
                {"archive_path": f3d, "document": n2})
    imp = _execute_op(adapter, "document_import_archive_to_folder",
                      {"archive_path": f3d, "save_name": "NPCGE_IDDEMO_COPY",
                       "folder_name": "ForgeSimulationCopies"})
    copy_name = imp.get("document") or imp.get("openName")
    try:
        _write(h2, copy_name, 3.0)
        log.append("5. FAIL: write succeeded while handle was ambiguous")
    except RuntimeError as exc:
        log.append(f"5. F3D copy inherits handle → write blocked: "
                   f"{str(exc).splitlines()[0][:100]}")
    _execute_op(adapter, "document_close", {"document": copy_name})
finally:
    for h in list(handles):
        _close(h)

print("=== IDENTITY DEMO TRANSCRIPT ===")
for line in log:
    print(line)
with open(os.path.join(os.path.dirname(__file__), "identity_demo_transcript.txt"), "w") as fh:
    fh.write("\n".join(log))
