"""LOCAL-ONLY demo helper: lists the seeded sign-in accounts and their shared demo password.

Mounted only when PA_ENVIRONMENT=local (see main.create_app). Real sign-in is /v1/auth/login; nothing here can
mint a token.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import SessionDep
from app.constants import DEMO_PASSWORD, ROLE_PORTAL
from app.models import Facility, OfficeStaff, User

router = APIRouter(prefix="/dev", tags=["Local dev only"])


class DemoAccount(BaseModel):
    username: str
    email: str | None = None
    display_name: str
    portal: str
    facility_name: str | None = None


class DemoAccounts(BaseModel):
    password: str
    accounts: list[DemoAccount]


@router.get("/demo-accounts", response_model=DemoAccounts)
def demo_accounts(session: SessionDep):
    rows = session.execute(
        select(User, Facility)
        .outerjoin(OfficeStaff, OfficeStaff.user_id == User.id)
        .outerjoin(Facility, Facility.id == OfficeStaff.facility_id)
        .where(User.is_active, User.username.is_not(None))
        .order_by(User.role, Facility.name, User.username)
    ).all()
    return DemoAccounts(
        password=DEMO_PASSWORD,
        accounts=[
            DemoAccount(
                username=u.username,
                email=u.email,
                display_name=u.display_name,
                portal=ROLE_PORTAL[u.role],
                facility_name=f.name if f else None,
            )
            for u, f in rows
            if u.role in ROLE_PORTAL
        ],
    )
