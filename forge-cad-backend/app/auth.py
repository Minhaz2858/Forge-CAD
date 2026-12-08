from dataclasses import dataclass

from . import db

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "project_owner": {"read", "plan", "approve", "write", "restore", "manage"},
    "engineer": {"read", "plan", "write"},
    "reviewer": {"read", "approve"},
    "read_only": {"read"},
    "organization_admin": {"read", "plan", "approve", "write", "restore", "manage"},
}

USERS: dict[str, dict[str, str]] = {
    "usr_owner": {"name": "M. Chen", "role": "project_owner", "organization_id": "org_forge"},
    "usr_engineer": {"name": "A. Patel", "role": "engineer", "organization_id": "org_forge"},
    "usr_reviewer": {"name": "L. Novak", "role": "reviewer", "organization_id": "org_forge"},
    "usr_readonly": {"name": "Read-only collaborator", "role": "read_only", "organization_id": "org_forge"},
    "usr_admin": {"name": "Organization admin", "role": "organization_admin", "organization_id": "org_forge"},
}


@dataclass(frozen=True)
class Identity:
    user_id: str
    name: str
    role: str
    organization_id: str

    @property
    def permissions(self) -> set[str]:
        return ROLE_PERMISSIONS.get(self.role, set())


def identity_for_user(user_id: str | None) -> Identity:
    record = USERS.get(user_id or "usr_owner", USERS["usr_owner"])
    return Identity(user_id=user_id or "usr_owner", **record)


def require(identity: Identity, permission: str) -> None:
    if permission not in identity.permissions:
        raise PermissionError(f"{identity.role} is not permitted to {permission}")


def assert_project_access(identity: Identity, project_id: str) -> None:
    require(identity, "read")
    project = db.fetch_one("SELECT id FROM projects WHERE id = ?", (project_id,))
    if project is None:
        raise PermissionError(f"Project {project_id} is not accessible")
