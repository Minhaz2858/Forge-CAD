"""Organization memory scope (PRD 01 §13).

Organization memory holds approved shared standards and templates. It is
isolated per organization: entries are never returned across org boundary,
and every item carries explicit provenance when used as agent evidence.
"""

from __future__ import annotations

from ..config import utc_now
from ..db import execute, fetch_all
from ..ids import new_id


def add_standard(org_id: str, title: str, content: str, *, approved: bool = True) -> dict:
    standard_id = new_id("std")
    execute(
        "INSERT INTO org_standards (id, org_id, title, content, status, approved_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (standard_id, org_id, title, content, "APPROVED" if approved else "DRAFT", utc_now() if approved else None, utc_now()),
    )
    return get_standard(standard_id)  # type: ignore[return-value]


def get_standard(standard_id: str) -> dict | None:
    row = fetch_all("SELECT * FROM org_standards WHERE id = ?", (standard_id,))
    return _to_payload(row[0]) if row else None


def list_standards(org_id: str) -> list[dict]:
    return [
        _to_payload(row)
        for row in fetch_all("SELECT * FROM org_standards WHERE org_id = ? ORDER BY created_at", (org_id,))
    ]


def search_standards(org_id: str, query: str, limit: int = 3) -> list[dict]:
    terms = [term.lower() for term in query.replace(",", " ").split() if len(term) > 2]
    if not terms:
        return []
    matches = []
    for row in fetch_all("SELECT * FROM org_standards WHERE org_id = ? AND status = 'APPROVED'", (org_id,)):
        haystack = f"{row['title']} {row['content']}".lower()
        score = sum(1 for term in terms if term in haystack)
        if score:
            payload = _to_payload(row)
            payload["score"] = score
            matches.append(payload)
    matches.sort(key=lambda item: item["score"], reverse=True)
    for item in matches:
        item.pop("score", None)
    return matches[:limit]


def _to_payload(row) -> dict:
    return {
        "id": row["id"], "orgId": row["org_id"], "title": row["title"],
        "content": row["content"], "status": row["status"],
        "approvedAt": row["approved_at"], "createdAt": row["created_at"],
    }
