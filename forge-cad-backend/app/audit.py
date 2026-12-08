from .config import utc_now
from .db import execute
from .ids import new_id


def record(action: str, detail: str, *, actor: str, project_id: str | None = None, simulation_only: bool = True) -> str:
    audit_id = new_id("aud")
    execute(
        "INSERT INTO audit (id, at, actor, action, detail, project_id, simulation_only) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (audit_id, utc_now(), actor, action, detail, project_id, int(simulation_only)),
    )
    return audit_id
