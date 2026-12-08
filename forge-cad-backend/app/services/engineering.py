"""Engineering Context service (PRD pack: Engineering Context System).

Source-of-truth rules:
- Fusion is the source of truth for geometry, native features and native
  parameters (read live through the bridge; never duplicated here).
- Forge CAD is the source of truth for engineering context: requirements,
  constraints, interfaces, materials, analyses, decisions and risks.
- Demo records are explicitly labelled (demo=True) and never presented as
  live Fusion data.
"""
from __future__ import annotations

from typing import Any

from ..db import execute, fetch_all, fetch_one
from ..ids import new_id
from ..config import utc_now

ENGINEERING_CATEGORIES = (
    "requirement", "constraint", "interface", "material", "analysis", "decision", "risk",
)

CATEGORY_LABELS = {
    "requirement": "Requirements",
    "constraint": "Design constraints",
    "interface": "Interfaces",
    "material": "Materials",
    "analysis": "Engineering analysis",
    "decision": "Design decisions",
    "risk": "Risks",
}

# ---------------------------------------------------------------------------
# Demo fixtures — explicitly labelled, seeded once per project when empty.
# They mirror the real session history (HexNut, Bracket, Rear Crossmember).
# ---------------------------------------------------------------------------

DEMO_RECORDS: list[dict[str, Any]] = [
    {
        "category": "requirement",
        "title": "Rear crossmember wall thickness",
        "detail": "Rear crossmember wall thickness may not go below 3 mm (stamping formability limit). "
                  "Suspension mounting interface dimensions are protected when thickness changes.",
        "refs": ["Rear Crossmember", "Crossmember", "thickness"],
        "provenance": "Body structures design guideline (demo fixture)",
    },
    {
        "category": "requirement",
        "title": "Rear crossmember stiffness target",
        "detail": "Vertical bending stiffness of the rear crossmember assembly must stay above 4,500 N/mm under a 2 kN centric load. Weight target: below 6.5 kg per side.",
        "refs": ["Rear Crossmember", "LH Rail", "Crossmember"],
        "provenance": "Vehicle packaging specification (demo fixture)",
    },
    {
        "category": "requirement",
        "title": "Hex nut load capacity",
        "detail": "Hex nut must carry a 12 kN axial clamp load without thread strip. Bore must stay within H7 tolerance class after any geometry change.",
        "refs": ["HexNut"],
        "provenance": "Fastener sizing handbook, M16 class 8.8 (demo fixture)",
    },
    {
        "category": "constraint",
        "title": "Bracket bolt pattern",
        "detail": "Four M10 bolt holes on a rectangular corner grid, inset 20 mm from each edge. Edge distance may not go below 15 mm (manufacturing limit).",
        "refs": ["Bracket", "BracketHoleCenters"],
        "provenance": "Subframe mounting interface definition (demo fixture)",
    },
    {
        "category": "constraint",
        "title": "Hex nut across-flats envelope",
        "detail": "Across-flats width may not exceed 30 mm — must fit the existing test fixture. Bore centered on the polygon centroid.",
        "refs": ["HexNut", "Body1"],
        "provenance": "Test fixture drawing Rev C (demo fixture)",
    },
    {
        "category": "interface",
        "title": "Bracket body mounting interface",
        "detail": "4 × M10 through holes, rectangular grid, 20 mm edge offset. Mating surface: flat bottom face of the extruded plate.",
        "refs": ["Bracket", "Extrude2"],
        "provenance": "Interface control document (demo fixture)",
    },
    {
        "category": "material",
        "title": "Steel S355MC — bracket and nut stock",
        "detail": "Yield strength 355 MPa, density 7,850 kg/m³, Young's modulus 210 GPa. Cold-formed structural grade, suitable for the bracket plate and nut blank.",
        "refs": ["Bracket", "HexNut", "Body1"],
        "provenance": "Material datasheet S355MC (demo fixture)",
    },
    {
        "category": "analysis",
        "title": "Static load analysis — NOT RUN",
        "detail": "Static stress and deformation checks are registered but have not been executed. No verification result may be claimed until Fusion simulation or the verification harness produces real numbers.",
        "refs": ["Bracket", "HexNut"],
        "provenance": "Forge verification harness status (real system state)",
    },
    {
        "category": "decision",
        "title": "Hex nut modeled via Fusion API script",
        "detail": "The typed operations only support rectangular sketches, so a hexagonal profile was built with a reviewed Fusion API polygon script (plan tier 3, manually approved). Alternative considered: 24x24 square approximation — rejected as not faithful to the geometry.",
        "refs": ["HexNut", "NutHexProfile"],
        "provenance": "Run history: hex nut script plan, approved by M. Chen (real session record)",
    },
    {
        "category": "decision",
        "title": "Hole enlargement by re-cut",
        "detail": "Enlarging an existing hole is implemented as a new cut through the old bore (union fills the old hole, larger circle re-cuts it). Chosen over direct feature editing because the typed command set is additive-only.",
        "refs": ["HexNut", "Body1"],
        "provenance": "Agent architecture decision, 2026-12-07 (real session record)",
    },
    {
        "category": "risk",
        "title": "Fusion document limit reached",
        "detail": "The live Fusion session reported the personal-tier document limit; the document is read-only until older documents are saved or closed. Geometry writes may fail to persist until resolved.",
        "refs": [],
        "provenance": "Fusion session banner, 2026-12-07 (real system state)",
    },
]


# ---------------------------------------------------------------------------
# Project-scoped persistent Engineering Context (one per project) and the
# chat sessions that share it. Project 1→1 Context; Project 1→N Sessions.
# ---------------------------------------------------------------------------

def ensure_context(project_id: str) -> dict[str, Any]:
    """Return the project's single persistent Engineering Context, creating
    it exactly once. Never creates a second context for the same project."""
    row = fetch_one("SELECT * FROM engineering_contexts WHERE project_id = ?", (project_id,))
    if row:
        return _context_row(row)
    context_id = f"ec_{new_id('')}"
    now = utc_now()
    execute(
        "INSERT INTO engineering_contexts (id, project_id, schema_version, context_version, created_at, updated_at) "
        "VALUES (?, ?, '1.0', 1, ?, ?)",
        (context_id, project_id, now, now),
    )
    execute(
        "UPDATE projects SET engineering_context_id = ? WHERE id = ?",
        (context_id, project_id),
    )
    row = fetch_one("SELECT * FROM engineering_contexts WHERE project_id = ?", (project_id,))
    return _context_row(row)


def _context_row(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"], "projectId": row["project_id"], "schemaVersion": row["schema_version"],
        "contextVersion": row["context_version"], "createdAt": row["created_at"],
        "updatedAt": row["updated_at"], "lastSyncedAt": row["last_synced_at"],
    }


def bump_context_version(project_id: str) -> int:
    """Structural engineering records changed → context version advances."""
    ensure_context(project_id)
    execute(
        "UPDATE engineering_contexts SET context_version = context_version + 1, updated_at = ? WHERE project_id = ?",
        (utc_now(), project_id),
    )
    row = fetch_one("SELECT context_version FROM engineering_contexts WHERE project_id = ?", (project_id,))
    return row["context_version"]


def touch_sync(project_id: str) -> None:
    ensure_context(project_id)
    execute("UPDATE engineering_contexts SET last_synced_at = ? WHERE project_id = ?", (utc_now(), project_id))


def create_session(project_id: str, title: str) -> dict[str, Any]:
    context = ensure_context(project_id)
    session_id = f"chat_{new_id('')}"
    now = utc_now()
    execute(
        "INSERT INTO chat_sessions (id, project_id, engineering_context_id, title, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, project_id, context["id"], title, now, now),
    )
    return get_session(session_id)


def get_session(session_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM chat_sessions WHERE id = ?", (session_id,))
    if row is None:
        raise ValueError("Chat session not found")
    return {
        "id": row["id"], "projectId": row["project_id"], "engineeringContextId": row["engineering_context_id"],
        "title": row["title"], "activeModelId": row["active_model_id"],
        "pinned": bool(row["pinned"]) if "pinned" in row.keys() else False,
        "createdAt": row["created_at"], "updatedAt": row["updated_at"],
    }


def session_messages(session_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """Messages of ONE chat session (via its runs) — never mixes sessions."""
    rows = fetch_all(
        "SELECT m.id, m.run_id, m.role, m.text, m.kind, m.at FROM messages m "
        "JOIN runs r ON m.run_id = r.id WHERE r.chat_session_id = ? ORDER BY m.at ASC, m.rowid ASC LIMIT ?",
        (session_id, limit),
    )
    return [
        {"id": r["id"], "runId": r["run_id"], "role": r["role"], "text": r["text"], "kind": r["kind"], "at": r["at"]}
        for r in rows
    ]


def session_plan(session_id: str) -> dict[str, Any] | None:
    row = fetch_one(
        "SELECT p.* FROM plans p JOIN runs r ON p.run_id = r.id "
        "WHERE r.chat_session_id = ? ORDER BY p.created_at DESC LIMIT 1",
        (session_id,),
    )
    if row is None:
        return None
    import json

    return {
        "id": row["id"], "goal": row["goal"], "approvalState": row["approval_state"],
        "requirements": json.loads(row["requirements"] or "[]"), "operations": json.loads(row["operations"] or "[]"),
        "assumptions": json.loads(row["assumptions"] or "[]"), "verificationSteps": json.loads(row["verification_steps"] or "[]"),
        "planHash": row["plan_hash"], "batchHash": row["batch_hash"], "expectedRevision": row["expected_revision"],
        "riskTier": row["risk_tier"], "expiresAt": row["expires_at"],
    }


def rename_session(session_id: str, title: str) -> dict[str, Any]:
    execute("UPDATE chat_sessions SET title = ?, updated_at = ? WHERE id = ?", (title[:120], utc_now(), session_id))
    return get_session(session_id)


def set_session_pinned(session_id: str, pinned: bool) -> dict[str, Any]:
    execute("UPDATE chat_sessions SET pinned = ? WHERE id = ?", (1 if pinned else 0, session_id))
    return get_session(session_id)


def delete_session(session_id: str) -> None:
    """Remove the session; its runs become unfiled and the shared
    Engineering Context is untouched."""
    execute("UPDATE runs SET chat_session_id = NULL WHERE chat_session_id = ?", (session_id,))
    execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))


def list_sessions(project_id: str) -> list[dict[str, Any]]:
    rows = fetch_all("SELECT id FROM chat_sessions WHERE project_id = ? ORDER BY created_at DESC", (project_id,))
    sessions = [get_session(r["id"]) for r in rows]
    for session in sessions:
        last = fetch_one(
            "SELECT m.at FROM messages m JOIN runs r ON m.run_id = r.id "
            "WHERE r.chat_session_id = ? ORDER BY m.at DESC LIMIT 1",
            (session["id"],),
        )
        run_count = fetch_one("SELECT COUNT(*) AS n FROM runs WHERE chat_session_id = ?", (session["id"],))
        session["lastActivityAt"] = last["at"] if last else session["createdAt"]
        session["runCount"] = run_count["n"] if run_count else 0
    # Stable two-pass sort: recency first, then pinned sessions float to the top.
    sessions.sort(key=lambda s: s["lastActivityAt"], reverse=True)
    sessions.sort(key=lambda s: not s.get("pinned", False))
    return sessions


def active_session(project_id: str) -> dict[str, Any]:
    """The most recent session of the project; one is created lazily so runs
    always have a session to belong to."""
    row = fetch_one("SELECT id FROM chat_sessions WHERE project_id = ? ORDER BY created_at DESC LIMIT 1", (project_id,))
    if row:
        return get_session(row["id"])
    return create_session(project_id, "Conversation")


def seed_fixtures(project_id: str) -> int:
    existing = fetch_one("SELECT COUNT(*) AS n FROM engineering_records WHERE project_id = ? AND demo = 1", (project_id,))
    if existing and existing["n"] > 0:
        return 0
    added = 0
    for record in DEMO_RECORDS:
        add_record(
            project_id, record["category"], record["title"], record["detail"],
            refs=record["refs"], provenance=record["provenance"], demo=True, bump_version=False,
        )
        added += 1
    if added:
        bump_context_version(project_id)
    return added


def add_record(
    project_id: str, category: str, title: str, detail: str,
    *, refs: list[str] | None = None, provenance: str = "user", demo: bool = False,
    model_scope: str | None = None, bump_version: bool = True,
) -> dict[str, Any]:
    if category not in ENGINEERING_CATEGORIES:
        raise ValueError(f"Unknown engineering category: {category}")
    record_id = new_id("eng")
    now = utc_now()
    execute(
        "INSERT INTO engineering_records (id, project_id, category, title, detail, refs_json, source, provenance, "
        "demo, model_scope, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record_id, project_id, category, title, detail,
            (refs or []) and __import__("json").dumps(refs) or "[]",
            "demo-fixture" if demo else "forge-agent",
            provenance, int(demo), model_scope, now, now,
        ),
    )
    if bump_version:
        bump_context_version(project_id)
    return get_record(record_id)


def get_record(record_id: str) -> dict[str, Any]:
    row = fetch_one("SELECT * FROM engineering_records WHERE id = ?", (record_id,))
    if row is None:
        raise ValueError("Engineering record not found")
    return _row_to_record(row)


def _row_to_record(row: Any) -> dict[str, Any]:
    import json
    return {
        "id": row["id"], "projectId": row["project_id"], "category": row["category"],
        "title": row["title"], "detail": row["detail"], "refs": json.loads(row["refs_json"] or "[]"),
        "source": row["source"], "provenance": row["provenance"], "demo": bool(row["demo"]),
        "modelScope": row["model_scope"], "createdAt": row["created_at"], "updatedAt": row["updated_at"],
    }


def list_records(project_id: str, category: str | None = None, component: str | None = None) -> list[dict[str, Any]]:
    if category:
        rows = fetch_all("SELECT * FROM engineering_records WHERE project_id = ? AND category = ? ORDER BY created_at DESC", (project_id, category))
    else:
        rows = fetch_all("SELECT * FROM engineering_records WHERE project_id = ? ORDER BY created_at DESC", (project_id,))
    records = [_row_to_record(r) for r in rows]
    if component:
        needle = component.lower()
        records = [r for r in records if any(needle in ref.lower() for ref in r["refs"])]
    return records


# ---------------------------------------------------------------------------
# Operations history: the full chronological record of what the AI did.
# Joined from function_calls + receipts + plans + runs (Forge is the audit
# source of truth for agent operations).
# ---------------------------------------------------------------------------

def operations_history(project_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        SELECT fc.id, fc.run_id, fc.command_id, fc.operation, fc.request_json, fc.response_json,
               fc.ok, fc.at, ru.message AS user_request, pl.goal AS plan_goal, pl.approval_state,
               r.status AS receipt_status, r.errors AS receipt_errors, r.finished_at
        FROM function_calls fc
        LEFT JOIN runs ru ON fc.run_id = ru.id
        LEFT JOIN plans pl ON pl.run_id = fc.run_id
        LEFT JOIN receipts r ON r.command_id = fc.command_id
        WHERE ru.project_id = ?
        ORDER BY fc.at DESC LIMIT ?
        """,
        (project_id, limit),
    )
    import json
    operations = []
    for row in rows:
        request = json.loads(row["request_json"] or "{}")
        response = json.loads(row["response_json"] or "{}")
        operations.append({
            "id": row["id"], "runId": row["run_id"], "commandId": row["command_id"],
            "operation": row["operation"], "userRequest": row["user_request"],
            "planGoal": row["plan_goal"], "approvalState": row["approval_state"],
            "parameters": request.get("parameters", {}),
            "targets": request.get("targets", []),
            "status": "COMPLETED" if row["ok"] else "FAILED",
            "receiptStatus": row["receipt_status"],
            "errors": json.loads(row["receipt_errors"] or "[]") if row["receipt_errors"] else [],
            "result": response.get("result"),
            "snippet": (response.get("functionCall") or {}).get("snippet"),
            "revisionAfter": response.get("document_revision_after"),
            "at": row["at"],
        })
    return operations


# ---------------------------------------------------------------------------
# Agent service interfaces (PRD: structured tools for the conversational agent).
# Each returns typed, provenance-tagged context the agent can rely on.
# ---------------------------------------------------------------------------

def get_component_parameters(project_id: str, component: str, live_parameters: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Live Fusion parameters first; demo fixtures only as labelled context."""
    rows = []
    for param in live_parameters or []:
        rows.append({**param, "source": "Fusion", "demo": False})
    for record in list_records(project_id, category="material", component=component):
        rows.append({"name": f"[{record['title']}]", "value": None, "unit": None,
                     "scope": component, "source": record["provenance"], "demo": record["demo"]})
    return rows


def get_component_requirements(project_id: str, component: str) -> list[dict[str, Any]]:
    return list_records(project_id, category="requirement", component=component)


def get_component_interfaces(project_id: str, component: str) -> list[dict[str, Any]]:
    return list_records(project_id, category="interface", component=component)


def get_material_properties(project_id: str, component: str) -> list[dict[str, Any]]:
    return list_records(project_id, category="material", component=component)


def get_analysis_results(project_id: str, component: str) -> list[dict[str, Any]]:
    return list_records(project_id, category="analysis", component=component)


def get_design_decisions(project_id: str, component: str | None = None) -> list[dict[str, Any]]:
    return list_records(project_id, category="decision", component=component)


def get_cad_operation_history(project_id: str, component: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    operations = operations_history(project_id, limit=limit)
    if not component:
        return operations
    needle = component.lower()
    return [
        op for op in operations
        if needle in json_dumps_refs(op.get("parameters")) or needle in (op.get("planGoal") or "").lower()
    ]


def get_component_details(project_id: str, component: str, live_parameters: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Aggregated engineering context for one component — the connective
    tissue between Model, Parameters, Operations, Intelligence and Knowledge."""
    return {
        "component": component,
        "parameters": get_component_parameters(project_id, component, live_parameters),
        "requirements": get_component_requirements(project_id, component),
        "constraints": list_records(project_id, category="constraint", component=component),
        "interfaces": get_component_interfaces(project_id, component),
        "materials": get_material_properties(project_id, component),
        "analyses": get_analysis_results(project_id, component),
        "decisions": get_design_decisions(project_id, component),
        "risks": list_records(project_id, category="risk"),
        "operations": get_cad_operation_history(project_id, component, limit=15),
    }


def known_component_names(project_id: str) -> list[str]:
    names: set[str] = set()
    for row in fetch_all("SELECT refs_json, title FROM engineering_records WHERE project_id = ?", (project_id,)):
        import json
        for ref in json.loads(row["refs_json"] or "[]"):
            names.add(ref)
        # multi-word titles contribute their distinctive nouns
        for word in row["title"].split():
            if len(word) > 4 and word[0].isupper() and word.lower() not in ("steel", "fusion", "forge"):
                names.add(word)
    return sorted(names)


def json_dumps_refs(value: Any) -> str:
    import json
    try:
        return json.dumps(value)
    except Exception:
        return ""
