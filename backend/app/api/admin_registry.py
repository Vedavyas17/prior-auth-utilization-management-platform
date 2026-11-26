"""Admin registry: register providers (facilities), add/link physicians and members for ANY facility, record Medicare
enrollment and coverage, see what still needs verification, and read the registry audit trail."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, or_, select

from app.api.deps import ClockDep, PageDep, SessionDep, TrackingIdDep, require
from app.errors import ErrorResponse
from app.models import CaseMetadata, Facility, Member, Physician, RegistryEvent, User
from app.schemas import registry as s
from app.schemas.common import PageOut
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services.registry import RegistryService

router = APIRouter(
    prefix="/v1/admin",
    tags=["Admin portal: registry"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
Admin = Annotated[Principal, Depends(require(Permission.ADMIN_REGISTRY))]
Conflict = {409: {"model": ErrorResponse, "description": "Already registered / details do not match."}}


@router.get("/reviewers", response_model=list[s.ReviewerOut], summary="All reviewers, with their open cases")
def list_reviewers(session: SessionDep, clock: ClockDep, _: Admin):
    return RegistryService(session, clock).list_reviewers()


@router.post(
    "/reviewers",
    response_model=s.ReviewerOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a reviewer",
    description="Creates a reviewer sign-in (name, username, optional email, password). The reviewer can sign in "
    "to the reviewer portal straight away, with the username or the email, and is offered when assigning cases. "
    "A username or email that is already used is 409. The change is recorded in the registry log.",
    responses={409: {"model": ErrorResponse, "description": "USERNAME_UNAVAILABLE or EMAIL_UNAVAILABLE"}},
)
def add_reviewer(
    payload: s.ReviewerIn, session: SessionDep, clock: ClockDep, tracking_id: TrackingIdDep, principal: Admin
):
    svc = RegistryService(session, clock)
    reviewer = svc.add_reviewer(principal, payload, tracking_id)
    return next(r for r in svc.list_reviewers() if r.id == reviewer.id)


@router.get("/facilities", response_model=PageOut[s.FacilityOut], summary="All providers (facilities)")
def list_facilities(session: SessionDep, clock: ClockDep, page: PageDep, _: Admin):
    svc, today = RegistryService(session, clock), clock.today_in("UTC")
    rows = session.scalars(select(Facility).order_by(Facility.name).limit(page.limit).offset(page.offset)).all()
    total = session.scalar(select(func.count()).select_from(Facility)) or 0
    return PageOut(items=[svc.facility_out(f, today) for f in rows], total=total, limit=page.limit, offset=page.offset)


@router.post(
    "/facilities",
    status_code=status.HTTP_201_CREATED,
    response_model=s.RegisteredFacilityOut,
    summary="Register a new provider (facility) with its first staff login",
    description="Creates the facility, a provider-office user for it (it appears in the dev sign-in list), an optional "
    "requester, and any VERIFIED Medicare Part A / B enrollments. Without an approved enrollment the facility cannot "
    "open cases yet.",
    responses=Conflict,
)
def register_facility(
    payload: s.FacilityIn, session: SessionDep, clock: ClockDep, tracking_id: TrackingIdDep, principal: Admin
):
    svc = RegistryService(session, clock)
    facility, staff = svc.register_facility(principal, payload, tracking_id)
    out = svc.facility_out(facility, clock.today_in(facility.timezone))
    return s.RegisteredFacilityOut(**out.model_dump(), staff_user_id=staff.id)


@router.get("/facilities/{facility_id}", response_model=s.FacilityDetailOut, summary="One facility with ALL its people")
def facility_detail(facility_id: uuid.UUID, session: SessionDep, clock: ClockDep, _: Admin):
    return RegistryService(session, clock).facility_detail(facility_id, clock.today_in("UTC"))


@router.get(
    "/facility-requests",
    response_model=list[s.FacilityRequestOut],
    summary="Requests to join as a facility (needs admin permission)",
)
def facility_requests(
    session: SessionDep,
    clock: ClockDep,
    _: Admin,
    status_: Annotated[
        str | None, Query(alias="status", pattern="^(awaiting_admin|approved|rejected)$")
    ] = "awaiting_admin",
):
    return RegistryService(session, clock).facility_requests(status_)


@router.post(
    "/facility-requests/{request_id}/approve",
    response_model=s.RegisteredFacilityOut,
    summary="Approve a facility request: creates the facility, its first staff login and its enrollments",
    responses={409: {"model": ErrorResponse, "description": "INVALID_APPROVAL_STATE / NPI_ALREADY_REGISTERED"}},
)
def approve_facility_request(
    request_id: uuid.UUID, session: SessionDep, clock: ClockDep, tracking_id: TrackingIdDep, principal: Admin
):
    svc = RegistryService(session, clock)
    _req, facility, staff = svc.decide_facility_request(principal, request_id, tracking_id, approve=True)
    out = svc.facility_out(facility, clock.today_in(facility.timezone))
    return s.RegisteredFacilityOut(**out.model_dump(), staff_user_id=staff.id)


@router.post(
    "/facility-requests/{request_id}/reject",
    response_model=s.FacilityRequestOut,
    summary="Reject a facility request (reason recorded)",
    responses={409: {"model": ErrorResponse, "description": "INVALID_APPROVAL_STATE"}},
)
def reject_facility_request(
    request_id: uuid.UUID,
    payload: s.RejectIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    req, _f, _u = svc.decide_facility_request(principal, request_id, tracking_id, approve=False, reason=payload.reason)
    return svc.request_out(req)


@router.get("/physicians", response_model=list[s.PhysicianOut], summary="Search all physicians")
def list_physicians(
    session: SessionDep,
    clock: ClockDep,
    _: Admin,
    q: str = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: int = 0,
):
    return RegistryService(session, clock).search_physicians(q, clock.today_in("UTC"), limit, offset)


@router.post(
    "/facilities/{facility_id}/physicians",
    status_code=status.HTTP_201_CREATED,
    response_model=s.PhysicianOut,
    summary="Add a NEW physician to any facility (optionally with verified enrollments)",
    responses=Conflict,
)
def add_physician(
    facility_id: uuid.UUID,
    payload: s.AdminPhysicianIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    p = svc.add_physician(principal, facility_id, payload, tracking_id, payload.enrollments)
    return svc.physician_out(p, clock.today_in("UTC"), admin=True)


@router.post(
    "/facilities/{facility_id}/physicians/link",
    response_model=s.PhysicianOut,
    summary="Add an EXISTING physician (by NPI) to another facility",
    description="A physician may practise at several facilities. Until linked, a facility cannot use them "
    "as rendering physician.",
)
def link_physician(
    facility_id: uuid.UUID,
    payload: s.LinkPhysicianIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    return svc.physician_out(
        svc.link_physician(principal, facility_id, payload.npi, tracking_id), clock.today_in("UTC"), admin=True
    )


@router.get(
    "/physician-approvals",
    response_model=list[s.PhysicianApprovalOut],
    summary="Physician requests waiting for admin approval",
    description="Requests a facility has already approved. Approving also approves the physician's pending Medicare "
    "enrollments, which is what makes them usable on a case.",
)
def physician_approvals(session: SessionDep, clock: ClockDep, _: Admin):
    return RegistryService(session, clock).physician_approvals(clock.today_in("UTC"))


@router.post(
    "/facilities/{facility_id}/physicians/{physician_id}/approve",
    response_model=s.PhysicianOut,
    summary="Approve a physician request (and their pending enrollments)",
    responses={409: {"model": ErrorResponse, "description": "INVALID_APPROVAL_STATE"}},
)
def approve_physician(
    facility_id: uuid.UUID,
    physician_id: uuid.UUID,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    svc.admin_decide_physician(principal, facility_id, physician_id, tracking_id, approve=True)
    return svc.physician_out(
        session.get(Physician, physician_id), clock.today_in("UTC"), admin=True, facility_id=facility_id
    )


@router.post(
    "/facilities/{facility_id}/physicians/{physician_id}/reject",
    response_model=s.PhysicianOut,
    summary="Reject a physician request (reason shown to the facility)",
    responses={409: {"model": ErrorResponse, "description": "INVALID_APPROVAL_STATE"}},
)
def reject_physician(
    facility_id: uuid.UUID,
    physician_id: uuid.UUID,
    payload: s.RejectIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    svc.admin_decide_physician(principal, facility_id, physician_id, tracking_id, approve=False, reason=payload.reason)
    return svc.physician_out(
        session.get(Physician, physician_id), clock.today_in("UTC"), admin=True, facility_id=facility_id
    )


@router.get("/members", response_model=list[s.MemberOut], summary="Search all members")
def list_members(
    session: SessionDep,
    clock: ClockDep,
    _: Admin,
    q: str = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: int = 0,
):
    return RegistryService(session, clock).search_members(q, clock.today_in("UTC"), limit, offset)


@router.get("/members/{member_id}", response_model=s.MemberDetailOut, summary="One member: coverage, facilities, cases")
def member_detail(member_id: uuid.UUID, session: SessionDep, clock: ClockDep, _: Admin):
    return RegistryService(session, clock).member_detail(member_id, clock.today_in("UTC"))


@router.post(
    "/facilities/{facility_id}/members",
    response_model=s.MemberOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a member to any facility (optionally with verified coverage), or link an existing one",
    description="201 when a new member is created. 200 when the member already existed and their name and "
    "date of birth "
    "matched, so they were linked to the facility. 409 if the number exists with different details.",
    responses=Conflict,
)
def add_member(
    facility_id: uuid.UUID,
    payload: s.AdminMemberIn,
    response: Response,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    member, created = svc.add_member(principal, facility_id, payload, tracking_id, payload.coverage)
    if not created:
        response.status_code = status.HTTP_200_OK
    return svc.member_out(member, clock.today_in("UTC"), admin=True)


@router.post(
    "/enrollments",
    status_code=status.HTTP_201_CREATED,
    response_model=s.EnrollmentOut,
    summary="Record a Medicare Part A / B enrollment for a facility or physician",
    description="This is what makes a provider eligible for a part. Staff cannot do this for themselves.",
)
def add_enrollment(
    payload: s.EnrollmentCreateIn, session: SessionDep, clock: ClockDep, tracking_id: TrackingIdDep, principal: Admin
):
    e = RegistryService(session, clock).add_enrollment(principal, payload, tracking_id)
    today = clock.today_in("UTC")
    return s.EnrollmentOut(
        id=e.id,
        part_type=e.part_type,
        status=e.status,
        mac_name=e.mac_name,
        medicare_id=e.medicare_id,
        ptan=e.ptan,
        effective_date=e.effective_date,
        end_date=e.end_date,
        in_force=e.status == "approved" and e.effective_date <= today and (e.end_date is None or e.end_date >= today),
    )


@router.post(
    "/members/{member_id}/coverages",
    status_code=status.HTTP_201_CREATED,
    response_model=s.MemberOut,
    summary="Record coverage for a member",
)
def add_coverage(
    member_id: uuid.UUID,
    payload: s.CoverageCreateIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Admin,
):
    svc = RegistryService(session, clock)
    svc.add_coverage(principal, member_id, payload, tracking_id)
    return svc.member_out(session.get(Member, member_id), clock.today_in("UTC"), admin=True)


@router.get(
    "/verification-queue",
    response_model=s.VerificationQueueOut,
    summary="What still needs verifying",
    description="Facilities and physicians with no approved enrollment in force, and members with no "
    "coverage in force.",
)
def verification_queue(session: SessionDep, clock: ClockDep, _: Admin):
    return RegistryService(session, clock).verification_queue(clock.today_in("UTC"))


@router.get("/registry-events", response_model=list[s.RegistryEventOut], summary="Who changed the registry, and when")
def registry_events(session: SessionDep, _: Admin, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    rows = session.execute(
        select(RegistryEvent, User.display_name, Facility.name)
        .outerjoin(User, User.id == RegistryEvent.actor_user_id)
        .outerjoin(Facility, Facility.id == RegistryEvent.facility_id)
        .where(
            or_(
                RegistryEvent.entity_type != "member",
                select(CaseMetadata.case_id).where(CaseMetadata.member_id == RegistryEvent.entity_id).exists(),
            )
        )
        .order_by(RegistryEvent.id.desc())
        .limit(limit)
    ).all()
    return [
        s.RegistryEventOut(
            id=e.id,
            occurred_at=e.occurred_at,
            actor_name=actor or "Applicant (public form)",
            actor_role=e.actor_role,
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
            facility_name=fname,
            details=e.details,
        )
        for e, actor, fname in rows
    ]
