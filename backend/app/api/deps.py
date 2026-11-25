import uuid
from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings, get_settings
from app.db import get_session
from app.errors import ForbiddenError, UnauthenticatedError
from app.models import Member, OfficeStaff, User
from app.models.enums import Role
from app.security.permissions import Permission
from app.security.principal import Principal
from app.security.tokens import verify_token
from app.services.delivery import FaxSender
from app.services.documents import DocumentStorage

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
_bearer = HTTPBearer(auto_error=False, description="Token from the identity service (claims: sub, role).")


def get_clock() -> Clock:
    return Clock()


def get_storage(request: Request) -> DocumentStorage:
    return request.app.state.storage


def get_fax_sender(request: Request) -> FaxSender:
    return request.app.state.fax_sender


ClockDep = Annotated[Clock, Depends(get_clock)]
StorageDep = Annotated[DocumentStorage, Depends(get_storage)]
FaxSenderDep = Annotated[FaxSender, Depends(get_fax_sender)]


def tracking_id(request: Request) -> uuid.UUID:
    return request.state.tracking_id


TrackingIdDep = Annotated[uuid.UUID, Depends(tracking_id)]


def get_principal(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    if credentials is None:
        raise UnauthenticatedError("Missing, invalid or expired token.")
    user_id, role_claim, version = verify_token(settings, credentials.credentials)

    user = session.get(User, user_id)
    # The token proves who they are; our own records decide whether they're still allowed and in what role.
    if user is None or not user.is_active or user.role != role_claim or user.token_version != version:
        raise UnauthenticatedError("Missing, invalid or expired token.")
    try:
        role = Role(user.role)
    except ValueError:
        raise ForbiddenError("This role has no access to this API.") from None

    facility_id = member_id = None
    if role is Role.PROVIDER_OFFICE:
        facility_id = session.scalar(select(OfficeStaff.facility_id).where(OfficeStaff.user_id == user.id))
    elif role is Role.MEMBER:
        member_id = session.scalar(select(Member.id).where(Member.user_id == user.id))

    principal = Principal(user.id, role, user.display_name, facility_id=facility_id, member_id=member_id)
    request.state.user_id = user.id  # for the access log
    return principal


def require(permission: Permission):
    """Route guard. Every route except /health must use this; tests enforce it."""

    def dependency(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.can(permission):
            raise ForbiddenError("Your role is not permitted to perform this action.")
        return principal

    dependency.required_permission = permission  # type: ignore[attr-defined]  # introspected by the route-guard test
    return dependency


class Page:
    """limit/offset query params shared by every list endpoint."""

    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=200, description="Page size (max 200).")] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        self.limit = limit
        self.offset = offset


PageDep = Annotated[Page, Depends()]
