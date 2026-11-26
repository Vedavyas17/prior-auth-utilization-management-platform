import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.deps import ClockDep, PageDep, SessionDep, TrackingIdDep, require
from app.errors import ErrorResponse
from app.models import Case, CaseMetadata, Facility, Physician
from app.models.enums import CaseStatus
from app.schemas.common import PageOut
from app.schemas.reviewer import DecisionIn, ReviewerCaseOut
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services import queries
from app.services.review import ReviewService
from app.services.visibility import reviewer_queue_filter, visible_to

router = APIRouter(
    prefix="/v1/reviewer",
    tags=["Reviewer portal"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)

Reader = Annotated[Principal, Depends(require(Permission.REVIEW_READ))]


@router.get(
    "/queue",
    response_model=PageOut[ReviewerCaseOut],
    summary="Unassigned cases you may pick up (oldest first)",
    description="Every unassigned, undecided case. Claim one to make it yours.",
)
def queue(
    session: SessionDep,
    page: PageDep,
    principal: Reader,
    physician_id: uuid.UUID | None = None,
    facility_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
):
    rows, total = queries.list_visible(
        session,
        principal,
        limit=page.limit,
        offset=page.offset,
        extra_filters=(
            reviewer_queue_filter(),
            *queries.case_filters(physician_id=physician_id, facility_id=facility_id, q=q),
        ),
        oldest_first=True,
    )
    return PageOut(
        items=[ReviewerCaseOut.from_model(c) for c in rows], total=total, limit=page.limit, offset=page.offset
    )


@router.get(
    "/cases",
    response_model=PageOut[ReviewerCaseOut],
    summary="Cases assigned to you, or (scope=all) every case",
    description="`scope=mine` (default) lists the cases assigned to you. `scope=all` lists every case read-only: "
    "any reviewer can view any case, but only the reviewer it is assigned to can decide it.",
)
def my_cases(
    session: SessionDep,
    page: PageDep,
    principal: Reader,
    physician_id: uuid.UUID | None = None,
    facility_id: uuid.UUID | None = None,
    status: CaseStatus | None = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
    scope: Literal["mine", "all"] = "mine",
):
    rows, total = queries.list_visible(
        session,
        principal,
        limit=page.limit,
        offset=page.offset,
        extra_filters=(
            *((CaseMetadata.assigned_reviewer_id == principal.user_id,) if scope == "mine" else ()),
            *queries.case_filters(physician_id=physician_id, facility_id=facility_id, status=status, q=q),
        ),
    )
    return PageOut(
        items=[ReviewerCaseOut.from_model(c) for c in rows], total=total, limit=page.limit, offset=page.offset
    )


@router.get(
    "/filters",
    summary="Physicians and facilities that appear on cases (for the list filters)",
)
def filters(session: SessionDep, principal: Reader):
    where = visible_to(principal)
    physicians = session.execute(
        select(Physician.id, Physician.first_name, Physician.last_name)
        .join(CaseMetadata, CaseMetadata.physician_id == Physician.id)
        .join(Case, Case.id == CaseMetadata.case_id)
        .where(where)
        .distinct()
        .order_by(Physician.last_name)
    ).all()
    facilities = session.execute(
        select(Facility.id, Facility.name)
        .join(CaseMetadata, CaseMetadata.facility_id == Facility.id)
        .join(Case, Case.id == CaseMetadata.case_id)
        .where(where)
        .distinct()
        .order_by(Facility.name)
    ).all()
    return {
        "physicians": [{"id": str(i), "name": f"Dr. {f} {last}"} for i, f, last in physicians],
        "facilities": [{"id": str(i), "name": n} for i, n in facilities],
    }


@router.get("/cases/{case_id}", response_model=ReviewerCaseOut, summary="Get a case you may review")
def get_case(case_id: uuid.UUID, session: SessionDep, principal: Reader):
    case = queries.get_visible(session, principal, case_id)
    return ReviewerCaseOut.from_model(case, queries.eligibility_evidence(session, case))


@router.post(
    "/cases/{case_id}/claim",
    response_model=ReviewerCaseOut,
    summary="Pick a case up from the queue",
    description="Atomic: exactly one reviewer wins. Repeating your own successful claim is a no-op.",
    responses={409: {"model": ErrorResponse, "description": "Someone else already has it."}},
)
def claim(
    case_id: uuid.UUID,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REVIEW_CLAIM))],
):
    return ReviewerCaseOut.from_model(ReviewService(session, clock).claim(principal, case_id, tracking_id))


@router.post(
    "/cases/{case_id}/decision",
    response_model=ReviewerCaseOut,
    summary="Finalise the case: affirm, non_affirm or dismissal",
    description=(
        "**affirm**: no other fields. **non_affirm**: `lines`, one per procedure, at least one non-affirmed, "
        "each with a `reason`. **dismissal**: `dismissal_reason_code` + `reason`.\n\n"
        "Affirm and non-affirm issue a UTN; dismissal does not. Letters to the provider and the member are "
        "generated in the same transaction but held: an admin must approve sending them. "
        "**Final**: a decided case can never be changed."
    ),
    responses={
        403: {
            "model": ErrorResponse,
            "description": "CASE_ASSIGNED_TO_ANOTHER_REVIEWER: only the assigned reviewer decides.",
        },
        409: {"model": ErrorResponse, "description": "Not assigned to anyone yet, or already decided."},
        422: {"model": ErrorResponse, "description": "Incomplete or invalid decision. `details[]` lists everything."},
    },
)
def decide(
    case_id: uuid.UUID,
    payload: DecisionIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REVIEW_DECIDE))],
):
    case = ReviewService(session, clock).decide(principal, case_id, payload, tracking_id)
    return ReviewerCaseOut.from_model(case, queries.eligibility_evidence(session, case))
