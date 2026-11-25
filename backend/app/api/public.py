"""The one endpoint that needs no sign-in: ask to join as a facility.

It only ever creates a REQUEST. No facility, login or enrollment exists until an admin approves it (admin portal).
Deliberately not part of ROUTERS (every route there must declare a permission, and a test enforces that): this module
is mounted separately and has its own test. A real deployment would put a CAPTCHA / rate limit in front of it.
"""

from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import ClockDep, SessionDep, TrackingIdDep
from app.errors import ErrorResponse
from app.models import Facility
from app.schemas import registry as reg
from app.schemas.auth import FacilityChoiceOut
from app.services.registry import RegistryService

router = APIRouter(prefix="/v1/public", tags=["Public: join as a facility"])


@router.post(
    "/facility-requests",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=reg.FacilityRequestReceivedOut,
    summary="Ask to join as a facility (an admin must approve)",
    responses={409: {"model": ErrorResponse, "description": "FACILITY_REQUEST_EXISTS"}},
)
def request_facility(payload: reg.FacilityRequestIn, session: SessionDep, clock: ClockDep, tracking_id: TrackingIdDep):
    req = RegistryService(session, clock).submit_facility_request(payload, tracking_id)
    return reg.FacilityRequestReceivedOut(
        id=req.id,
        status=req.status,
        message="Request received. The plan's operations team will review it; you can sign in once it is approved.",
    )


@router.get(
    "/facilities",
    response_model=list[FacilityChoiceOut],
    summary="Approved facilities (name and state only), for the provider sign-in picker",
)
def facilities(session: SessionDep):
    rows = session.scalars(select(Facility).order_by(Facility.name))
    return [FacilityChoiceOut(id=f.id, name=f.name, state=f.state) for f in rows]
