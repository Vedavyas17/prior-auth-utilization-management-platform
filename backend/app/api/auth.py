"""Sign in, who am I, sign out.

Not part of ROUTERS (every route there declares a permission): sign-in cannot require being signed in, and the other two
need only "a valid session". They have their own tests. Wrong username, wrong password, wrong portal and wrong facility
all return the SAME 401, and five failures lock the account for 15 minutes.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import func, select

from app.api.deps import ClockDep, SessionDep, SettingsDep, get_principal
from app.constants import INVALID_CREDENTIALS_MESSAGE, LOGIN_LOCK_FOR, LOGIN_MAX_FAILURES, PORTAL_ROLE
from app.errors import ErrorCode, ErrorResponse, TooManyAttemptsError, UnauthenticatedError
from app.models import Facility, OfficeStaff, User
from app.models.enums import Role
from app.schemas.auth import LoginIn, LoginOut, SessionUserOut
from app.security.passwords import verify_password
from app.security.principal import Principal
from app.security.tokens import issue_token

router = APIRouter(prefix="/v1/auth", tags=["Sign in"])


def _session_user(session, user: User) -> SessionUserOut:
    facility = None
    staff = session.scalar(select(OfficeStaff).where(OfficeStaff.user_id == user.id))
    if staff:
        facility = session.get(Facility, staff.facility_id)
    return SessionUserOut(
        id=user.id,
        username=user.username or "",
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        facility_id=facility.id if facility else None,
        facility_name=facility.name if facility else None,
    )


@router.post(
    "/login",
    response_model=LoginOut,
    summary="Sign in to one portal",
    responses={401: {"model": ErrorResponse, "description": "INVALID_CREDENTIALS"}, 429: {"model": ErrorResponse}},
)
def login(payload: LoginIn, session: SessionDep, settings: SettingsDep, clock: ClockDep):
    now = clock.now()
    who = payload.username.strip().lower()  # the username, or the email address (a username never contains "@")
    column = func.lower(User.email) if "@" in who else User.username
    user = session.scalar(select(User).where(column == who, User.is_active))
    if user and user.locked_until and user.locked_until > now:
        minutes = int((user.locked_until - now).total_seconds() // 60) + 1
        raise TooManyAttemptsError(f"Too many failed attempts. Try again in about {minutes} minutes.")
    ok = verify_password(payload.password, user.password_hash if user else None)
    if ok and user:
        ok = user.role == PORTAL_ROLE[payload.portal]
        if ok and payload.portal == "provider":
            staff = session.scalar(select(OfficeStaff).where(OfficeStaff.user_id == user.id))
            ok = staff is not None and (payload.facility_id is None or staff.facility_id == payload.facility_id)
    if not ok or user is None:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= LOGIN_MAX_FAILURES:
                user.locked_until, user.failed_logins = now + LOGIN_LOCK_FOR, 0
            session.commit()  # the failure must persist even though we are about to raise
        raise UnauthenticatedError(INVALID_CREDENTIALS_MESSAGE, code=ErrorCode.INVALID_CREDENTIALS)
    user.failed_logins, user.locked_until = 0, None
    token = issue_token(settings, user.id, Role(user.role), version=user.token_version)
    return LoginOut(token=token, user=_session_user(session, user))


@router.get("/me", response_model=SessionUserOut, summary="Who is signed in (used to restore a session after a reload)")
def me(session: SessionDep, principal: Annotated[Principal, Depends(get_principal)]):
    return _session_user(session, session.get(User, principal.user_id))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out everywhere: every token issued so far stops working",
)
def logout(session: SessionDep, principal: Annotated[Principal, Depends(get_principal)]):
    session.get(User, principal.user_id).token_version += 1
    return Response(status_code=status.HTTP_204_NO_CONTENT)
