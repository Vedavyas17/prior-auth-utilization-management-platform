import uuid
from dataclasses import dataclass

from app.models.enums import Role
from app.security.permissions import ROLE_PERMISSIONS, Permission


@dataclass(frozen=True)
class Principal:
    """The authenticated caller, resolved from the token's user id and checked against our own records."""

    user_id: uuid.UUID
    role: Role
    display_name: str
    facility_id: uuid.UUID | None = None  # provider_office only
    member_id: uuid.UUID | None = None  # member only

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, frozenset())
