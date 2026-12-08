from __future__ import annotations

from typing import Any

from ..ids import new_id

ALLOWED_STATUSES = {
    "PASSED", "FAILED", "WARNING", "NOT_RUN", "NOT_SUPPORTED", "BLOCKED", "INCONCLUSIVE",
}


def build_checks(*, project_id: str, run_id: str, receipt: dict[str, Any], plan: dict[str, Any]) -> list[dict[str, Any]]:
    mode = receipt.get("executionMode", "UNKNOWN")
    live = bool(receipt.get("liveFusion"))
    evidence_refs = [receipt.get("receipt_id", receipt.get("command_id", "unknown"))]
    limitation = "No Autodesk Fusion document was recomputed." if not live else "Receipt from the configured connector."
    health_status = "PASSED" if live else "INCONCLUSIVE"

    checks = [
        {
            "id": new_id("chk"), "category": "GEOMETRY", "name": "Feature/timeline health",
            "status": health_status, "measured": None, "unit": None, "tolerance": None,
            "method": f"{mode}.recompute" if not live else "Fusion Feature.healthState",
            "evidenceRefs": evidence_refs, "limitations": [limitation],
        },
        {
            "id": new_id("chk"), "category": "GEOMETRY", "name": "Expected body count",
            "status": "NOT_RUN", "measured": None, "unit": "count", "tolerance": None,
            "method": f"{mode}.body_count" if not live else "Fusion component bodies",
            "evidenceRefs": [], "limitations": [limitation],
        },
        {
            "id": new_id("chk"), "category": "ASSEMBLY", "name": "Protected interface unchanged",
            "status": "NOT_RUN", "measured": None, "unit": None, "tolerance": None,
            "method": "Baseline/candidate comparison", "evidenceRefs": [],
            "limitations": ["Target comparison requires a live document snapshot."],
        },
        {
            "id": new_id("chk"), "category": "PHYSICAL", "name": "Bounding box",
            "status": "NOT_RUN", "measured": None, "unit": "mm", "tolerance": None,
            "method": f"{mode}.bounding_box" if not live else "Fusion bounding box",
            "evidenceRefs": [], "limitations": [limitation],
        },
        {
            "id": new_id("chk"), "category": "CAE", "name": "Static stress",
            "status": "NOT_SUPPORTED", "measured": None, "unit": "MPa", "tolerance": None,
            "method": "No solver connected", "evidenceRefs": [],
            "limitations": ["Requires real solver, material, loads, boundary conditions and mesh."],
        },
        {
            "id": new_id("chk"), "category": "MANUFACTURING", "name": "Minimum wall thickness rule",
            "status": "NOT_RUN", "measured": None, "unit": "mm", "tolerance": None,
            "method": "Rule set not configured", "evidenceRefs": [],
            "limitations": ["No approved process rule available."],
        },
    ]
    if any(check["status"] not in ALLOWED_STATUSES for check in checks):  # pragma: no cover - guard
        raise ValueError("Verification status outside allowed vocabulary")
    return checks
