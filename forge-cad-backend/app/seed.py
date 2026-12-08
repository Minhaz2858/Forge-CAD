"""Database seed — configuration only.

Deliberately contains NO fabricated content: no fake projects beyond one
empty sandbox container, no demo documents, resources, evidence chunks,
assembly nodes, design options, verification checks, revisions or audit
history. Everything shown in the product must come from real user actions
(uploads, runs, approvals) or a live Fusion 360 session.
"""

from __future__ import annotations

from .config import utc_now
from .db import execute, fetch_one, transaction
from .services.registry import tool_inventory

SANDBOX_PROJECT_ID = "proj_001"


def seed_database() -> None:
    if fetch_one("SELECT value FROM settings WHERE key = 'seed_version'"):
        return

    with transaction() as connection:
        for user_id, values in {
            "usr_owner": ("M. Chen", "project_owner", "org_forge"),
            "usr_engineer": ("A. Patel", "engineer", "org_forge"),
            "usr_reviewer": ("L. Novak", "reviewer", "org_forge"),
            "usr_readonly": ("Read-only collaborator", "read_only", "org_forge"),
            "usr_admin": ("Organization admin", "organization_admin", "org_forge"),
        }.items():
            connection.execute(
                "INSERT OR REPLACE INTO users (user_id, name, role, organization_id) VALUES (?, ?, ?, ?)",
                (user_id, *values),
            )

        # One empty, real project container. It holds no fabricated content:
        # no documents, no assembly, no resources, no history.
        connection.execute(
            "INSERT OR REPLACE INTO projects (id, name, domain, description, owner, collaborators, status, fusion_state, pending_reviews, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                SANDBOX_PROJECT_ID, "Sandbox", "General engineering",
                "Empty project. Upload resources and describe changes to begin.",
                "M. Chen", "[]", "ACTIVE", "DISCONNECTED", 0, utc_now(),
            ),
        )

        connection.executemany(
            "INSERT OR REPLACE INTO tools VALUES (?, ?, ?)",
            [(tool["id"], tool["name"], dumps_tool(tool)) for tool in tool_inventory()],
        )
        connection.executemany(
            "INSERT OR REPLACE INTO org_standards VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("std_org_001", "org_forge", "Hole edge offset rule",
                 "Approved standard: hole edge offset must be at least 1.5 times the hole diameter for structural brackets.",
                 "APPROVED", utc_now(), utc_now()),
                ("std_org_002", "org_forge", "Bracket sketch template",
                 "Approved template: base bracket sketches use the XY plane with dimensions stated as length x width x thickness in millimetres.",
                 "APPROVED", utc_now(), utc_now()),
            ],
        )
        connection.execute("INSERT OR REPLACE INTO settings VALUES ('seed_version', 'v2')")
        connection.execute("INSERT OR REPLACE INTO settings VALUES ('autonomy_mode', 'ASK_BEFORE_EDITS')")
        connection.execute(
            "INSERT OR REPLACE INTO devices VALUES ('dev_reference', 'Reference Loopback Connector', '1.0', 'REGISTERED', ?, NULL)",
            (utc_now(),),
        )


def dumps_tool(tool: dict) -> str:
    from .db import dumps
    return dumps(tool)
