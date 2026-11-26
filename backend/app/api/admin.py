import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from sqlalchemy import exists, func, select

from app.api.deps import ClockDep, FaxSenderDep, PageDep, SessionDep, SettingsDep, TrackingIdDep, require
from app.api.responses import letter_pdf_response
from app.constants import CASE_FOLDERS
from app.errors import ErrorResponse, NotFoundError
from app.models import (
    AuditEvent,
    Case,
    CaseMetadata,
    CaseProcedure,
    EligibilityCheck,
    LetterDelivery,
    LetterRelease,
    ProcedureCode,
    SubmissionAttempt,
    User,
)
from app.models.enums import CaseStatus, Role
from app.schemas.admin import (
    AdminCaseOut,
    AssignIn,
    AuditEventOut,
    DeliveryRowOut,
    DispatchOut,
    EligibilityCheckOut,
    ReleaseIn,
    ReviewerWorkloadOut,
    SubmissionAttemptOut,
    WorkloadOut,
)
from app.schemas.common import PageOut
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services import queries
from app.services.delivery import LetterDispatcher, dispatch_in_background
from app.services.release import LetterReleaseService
from app.services.review import ReviewService

router = APIRouter(
    prefix="/v1/admin",
    tags=["Admin portal"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)


def _admin_filters(
    *, status, reviewer_id, facility_id, physician_id, unassigned, letters_pending, q, procedure_code, bucket
):
    filters = []
    if status:
        filters.append(Case.status == status)
    if reviewer_id:
        filters.append(CaseMetadata.assigned_reviewer_id == reviewer_id)
    if facility_id:
        filters.append(CaseMetadata.facility_id == facility_id)
    if physician_id:
        filters.append(CaseMetadata.physician_id == physician_id)
    if unassigned is True:
        filters.append(CaseMetadata.assigned_reviewer_id.is_(None))
    if letters_pending is True:
        sent = exists().where(LetterRelease.case_id == Case.id)
        filters.append((Case.status != CaseStatus.READY_FOR_REVIEW) & ~sent)
    if procedure_code and procedure_code.strip():
        filters.append(queries.has_procedure(procedure_code))
    filters.extend(queries.case_filters(q=q))
    filters.extend(queries.bucket_filter(bucket))
    return filters


Bucket = Annotated[
    str | None,
    Query(pattern="^(unassigned|open|affirm|non_affirm|dismissal|all)$", description="The folder the case is in."),
]


@router.get("/cases", response_model=PageOut[AdminCaseOut], summary="All cases, with UTN and who submitted them")
def list_cases(
    session: SessionDep,
    page: PageDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_READ_ALL))],
    bucket: Bucket = None,
    status: CaseStatus | None = None,
    reviewer_id: uuid.UUID | None = None,
    facility_id: uuid.UUID | None = None,
    physician_id: uuid.UUID | None = None,
    unassigned: bool | None = None,
    letters_pending: Annotated[bool | None, Query(description="Decided, letters not yet sent.")] = None,
    q: Annotated[
        str | None,
        Query(max_length=60, description="Case ID (PA-1004, or just 1004), submission id, case name or UTN."),
    ] = None,
    procedure_code: Annotated[str | None, Query(max_length=16, description="Any line with this CPT / HCPCS.")] = None,
):
    filters = _admin_filters(
        status=status,
        reviewer_id=reviewer_id,
        facility_id=facility_id,
        physician_id=physician_id,
        unassigned=unassigned,
        letters_pending=letters_pending,
        q=q,
        procedure_code=procedure_code,
        bucket=bucket,
    )
    rows, total = queries.list_visible(session, principal, limit=page.limit, offset=page.offset, extra_filters=filters)
    return PageOut(items=[AdminCaseOut.from_model(c) for c in rows], total=total, limit=page.limit, offset=page.offset)


@router.get(
    "/cases/summary",
    summary="How many cases are in each folder, and which CPT codes appear (for the case folders and the CPT filter)",
    description="Counts respect the same search / CPT / facility / physician filters as the list, so the tab numbers "
    "always match what you would see.",
)
def case_summary(
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_READ_ALL))],
    facility_id: uuid.UUID | None = None,
    physician_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
    procedure_code: Annotated[str | None, Query(max_length=16)] = None,
):
    base = _admin_filters(
        status=None,
        reviewer_id=None,
        facility_id=facility_id,
        physician_id=physician_id,
        unassigned=None,
        letters_pending=None,
        q=q,
        procedure_code=procedure_code,
        bucket=None,
    )
    counts = {}
    for name in CASE_FOLDERS:
        where = (*base, *queries.bucket_filter(name))
        counts[name] = (
            session.scalar(
                select(func.count()).select_from(Case).join(CaseMetadata, CaseMetadata.case_id == Case.id).where(*where)
            )
            or 0
        )
    codes = session.execute(
        select(CaseProcedure.code, ProcedureCode.short_description, func.count(func.distinct(CaseProcedure.case_id)))
        .join(ProcedureCode, ProcedureCode.code == CaseProcedure.code)
        .group_by(CaseProcedure.code, ProcedureCode.short_description)
        .order_by(CaseProcedure.code)
    ).all()
    return {
        "counts": counts,
        "procedure_codes": [{"code": c, "description": d, "cases": n} for c, d, n in codes],
    }


@router.get("/cases/{case_id}", response_model=AdminCaseOut, summary="One case, in full, with eligibility evidence")
def get_case(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_READ_ALL))],
):
    case = queries.get_visible(session, principal, case_id)
    return AdminCaseOut.from_model(case, queries.eligibility_evidence(session, case))


@router.get(
    "/cases/{case_id}/audit-trail",
    response_model=list[AuditEventOut],
    summary="Every step on a case: who did what, and when",
)
def audit_trail(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_READ_AUDIT))],
):
    queries.get_visible(session, principal, case_id)  # 404 if it doesn't exist
    rows = session.execute(
        select(AuditEvent, User.display_name)
        .join(User, User.id == AuditEvent.actor_user_id)
        .where(AuditEvent.case_id == case_id)
        .order_by(AuditEvent.id)
    ).all()
    return [AuditEventOut.from_model(e, name) for e, name in rows]


@router.post(
    "/cases/{case_id}/assign",
    response_model=AdminCaseOut,
    summary="Assign a case to a reviewer (or hand it to a different one)",
    responses={
        409: {"model": ErrorResponse, "description": "Already decided, or already assigned to that reviewer."},
        422: {"model": ErrorResponse, "description": "Unknown reviewer, or reviewer treats the patient."},
    },
)
def assign(
    case_id: uuid.UUID,
    payload: AssignIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_ASSIGN))],
):
    case = ReviewService(session, clock).assign(principal, case_id, payload.reviewer_id, payload.reason, tracking_id)
    return AdminCaseOut.from_model(case)


@router.get(
    "/submission-attempts",
    response_model=PageOut[SubmissionAttemptOut],
    summary="Support lookup: 'my submission didn't go through'",
    description=(
        "Every case-creation attempt, accepted or rejected, with the exact errors the provider received. Look up by "
        "the `tracking_id` the provider was given (response header/body), or list a facility's recent attempts."
    ),
)
def submission_attempts(
    session: SessionDep,
    page: PageDep,
    _: Annotated[Principal, Depends(require(Permission.ADMIN_READ_SUPPORT))],
    tracking_id: uuid.UUID | None = None,
    facility_id: uuid.UUID | None = None,
    outcome: Annotated[str | None, Query(pattern="^(accepted|rejected)$")] = None,
):
    filters = []
    if tracking_id:
        filters.append(SubmissionAttempt.tracking_id == tracking_id)
    if facility_id:
        filters.append(SubmissionAttempt.facility_id == facility_id)
    if outcome:
        filters.append(SubmissionAttempt.outcome == outcome)
    total = session.scalar(select(func.count()).select_from(SubmissionAttempt).where(*filters)) or 0
    rows = session.scalars(
        select(SubmissionAttempt)
        .where(*filters)
        .order_by(SubmissionAttempt.created_at.desc())
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    return PageOut(
        items=[SubmissionAttemptOut.from_model(a) for a in rows], total=total, limit=page.limit, offset=page.offset
    )


@router.get(
    "/eligibility-checks",
    response_model=PageOut[EligibilityCheckOut],
    summary="Support lookup: what did the provider see in wizard steps 1 and 2?",
)
def eligibility_checks(
    session: SessionDep,
    page: PageDep,
    _: Annotated[Principal, Depends(require(Permission.ADMIN_READ_SUPPORT))],
    facility_id: uuid.UUID | None = None,
    eligible: bool | None = None,
):
    filters = []
    if facility_id:
        filters.append(EligibilityCheck.facility_id == facility_id)
    if eligible is not None:
        filters.append(EligibilityCheck.eligible == eligible)
    total = session.scalar(select(func.count()).select_from(EligibilityCheck).where(*filters)) or 0
    rows = session.scalars(
        select(EligibilityCheck)
        .where(*filters)
        .order_by(EligibilityCheck.created_at.desc())
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    # members who have no case yet are not shown to admins: their name and number are dropped from the result
    with_case = set(
        session.scalars(
            select(CaseMetadata.member_id).where(CaseMetadata.member_id.in_({c.member_id for c in rows if c.member_id}))
        )
    )
    return PageOut(
        items=[
            EligibilityCheckOut.from_model(c, member_has_case=c.member_id in with_case or not c.member_id) for c in rows
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/reviewers/workload", response_model=WorkloadOut, summary="Open cases per reviewer")
def workload(session: SessionDep, _: Annotated[Principal, Depends(require(Permission.ADMIN_READ_SUPPORT))]):
    open_count = func.count(CaseMetadata.case_id)
    rows = session.execute(
        select(User.id, User.display_name, open_count)
        .outerjoin(
            CaseMetadata,
            (CaseMetadata.assigned_reviewer_id == User.id) & (CaseMetadata.decision.is_(None)),
        )
        .where(User.role == Role.REVIEWER, User.is_active)
        .group_by(User.id, User.display_name)
        .order_by(open_count.desc(), User.display_name)
    ).all()
    queued = session.scalar(
        select(func.count())
        .select_from(CaseMetadata)
        .where(CaseMetadata.assigned_reviewer_id.is_(None), CaseMetadata.decision.is_(None))
    )
    awaiting = session.scalar(
        select(func.count())
        .select_from(Case)
        .where(Case.status != CaseStatus.READY_FOR_REVIEW, ~exists().where(LetterRelease.case_id == Case.id))
    )
    return WorkloadOut(
        unassigned_in_queue=queued or 0,
        letters_awaiting_release=awaiting or 0,
        reviewers=[ReviewerWorkloadOut(reviewer_id=i, name=n, open_cases=c) for i, n, c in rows],
    )


@router.get(
    "/cases/{case_id}/letters/{recipient}/download",
    summary="Download either decision letter (PDF)",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_letter(
    case_id: uuid.UUID,
    recipient: str,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_READ_ALL))],
):
    if recipient not in ("provider", "member"):
        raise NotFoundError("No such letter.")
    _, letter = queries.get_letter(session, principal, case_id, recipient)
    return letter_pdf_response(letter)


@router.get(
    "/deliveries",
    response_model=PageOut[DeliveryRowOut],
    summary="Letter deliveries (fax): what was sent to which physician, and what failed",
)
def deliveries(
    session: SessionDep,
    page: PageDep,
    _: Annotated[Principal, Depends(require(Permission.ADMIN_DELIVERY))],
    status: Annotated[str | None, Query(pattern="^(queued|sent|failed)$")] = None,
):
    filters = [LetterDelivery.status == status] if status else []
    total = session.scalar(select(func.count()).select_from(LetterDelivery).where(*filters)) or 0
    rows = session.scalars(
        select(LetterDelivery)
        .where(*filters)
        .order_by(LetterDelivery.created_at.desc())
        .limit(page.limit)
        .offset(page.offset)
    ).all()
    items = []
    for d in rows:
        case = session.get(Case, d.letter.case_id)
        items.append(
            DeliveryRowOut(
                letter_tracking_id=d.letter.tracking_id,
                case_id=case.id,
                case_number=case.case_number,
                channel=d.channel,
                status=d.status,
                recipient_name=case.meta.physician.full_name,
                recipient_npi=d.recipient_npi,
                destination=d.destination,
                attempts=d.attempts,
                last_error=d.last_error,
                created_at=d.created_at,
                last_attempt_at=d.last_attempt_at,
                sent_at=d.sent_at,
            )
        )
    return PageOut(items=items, total=total, limit=page.limit, offset=page.offset)


@router.post(
    "/deliveries/dispatch",
    response_model=DispatchOut,
    summary="Send queued faxes and retry failed ones now",
    description="Safe to call repeatedly or from several places at once: a delivery is never sent twice.",
)
def dispatch(
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    sender: FaxSenderDep,
    _: Annotated[Principal, Depends(require(Permission.ADMIN_DELIVERY))],
):
    result = LetterDispatcher(session, settings, clock, sender).dispatch_pending()
    return DispatchOut(attempted=result.attempted, sent=result.sent, failed=result.failed)


@router.post(
    "/cases/{case_id}/letters/release",
    response_model=AdminCaseOut,
    summary="Approve and send the decision letters",
    description=(
        "Letters are held after a decision. This approves them: the provider letter is queued for fax to the "
        "requesting physician (NPI + fax number), and the provider and member can see their letter and the outcome. "
        "Recorded in the audit trail with who and when. Reviewers cannot do this."
    ),
    responses={
        409: {"model": ErrorResponse, "description": "CASE_NOT_DECIDED, or LETTERS_ALREADY_RELEASED."},
    },
)
def release_letters(
    case_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.ADMIN_RELEASE_LETTERS))],
    payload: ReleaseIn | None = None,
):
    case = LetterReleaseService(session, clock).release(
        principal, case_id, payload.note if payload else None, tracking_id
    )
    if settings.fax_auto_dispatch:
        session.commit()  # the release + its outbox row are durable BEFORE we try to send anything
        background.add_task(dispatch_in_background, request.app, clock)
    return AdminCaseOut.from_model(case, queries.eligibility_evidence(session, case))
