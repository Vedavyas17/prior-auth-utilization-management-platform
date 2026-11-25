import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.clock import Clock
from app.models import AuditEvent
from app.models.enums import AuditAction
from app.security.principal import Principal


def record(
    session: Session,
    *,
    clock: Clock,
    case_id: uuid.UUID,
    actor: Principal,
    action: AuditAction,
    from_status: str | None,
    to_status: str,
    tracking_id: uuid.UUID | None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction: the state change and its audit record commit or fail together."""
    session.add(
        AuditEvent(
            case_id=case_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role.value,
            action=action.value,
            from_status=from_status,
            to_status=to_status,
            details=details or {},
            tracking_id=tracking_id,
            occurred_at=clock.now(),
        )
    )
