import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile, status
from sqlalchemy import or_, select

from app.api.deps import ClockDep, PageDep, SessionDep, SettingsDep, StorageDep, TrackingIdDep, require
from app.api.responses import letter_pdf_response
from app.errors import ErrorResponse, ValidationFailedError
from app.models import (
    DiagnosisCode,
    Facility,
    FacilityPatient,
    FacilityPhysician,
    Member,
    Physician,
    ProcedureCode,
    ProcedureDiagnosisPair,
    ProviderEnrollment,
    Requester,
)
from app.schemas import registry as reg
from app.schemas.common import PageOut
from app.schemas.provider import (
    CodeOut,
    CreateCaseIn,
    FacilityOut,
    MemberEligibilityIn,
    MemberEligibilityOut,
    PhysicianOut,
    PrecheckIn,
    PrecheckOut,
    ProviderCaseOut,
    ProviderContextOut,
    ProviderEligibilityIn,
    ProviderEligibilityOut,
    RequesterOut,
    ResubmissionLookupIn,
    ResubmissionLookupOut,
    UploadedDocumentOut,
)
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services import queries, resubmission
from app.services.case_creation import CaseCreationService
from app.services.documents import DocumentService
from app.services.eligibility import EligibilityService
from app.services.registry import RegistryService

router = APIRouter(
    prefix="/v1/provider",
    tags=["Provider portal"],
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid token."},
        403: {"model": ErrorResponse, "description": "Caller is not a provider office user."},
    },
)

Wizard = Annotated[Principal, Depends(require(Permission.PROVIDER_WIZARD))]


@router.get("/context", response_model=ProviderContextOut, summary="Your facility, its physicians and requesters")
def context(session: SessionDep, clock: ClockDep, principal: Wizard):
    facility = session.get(Facility, principal.facility_id)
    today = clock.today_in(facility.timezone)

    def parts(column, owner_id) -> list[str]:
        """Medicare parts with an approved enrollment that is in force today."""
        rows = session.scalars(
            select(ProviderEnrollment).where(ProviderEnrollment.status == "approved", column == owner_id)
        )
        return sorted(
            {e.part_type for e in rows if e.effective_date <= today and (e.end_date is None or e.end_date >= today)}
        )

    physicians = session.scalars(
        select(Physician)
        .join(FacilityPhysician, FacilityPhysician.physician_id == Physician.id)
        .where(
            FacilityPhysician.facility_id == facility.id,
            FacilityPhysician.approval_status == "approved",
            Physician.is_active,
        )
        .order_by(Physician.last_name)
    )
    requesters = session.scalars(
        select(Requester).where(Requester.facility_id == facility.id, Requester.is_active).order_by(Requester.name)
    )
    return ProviderContextOut(
        facility=FacilityOut(
            id=facility.id,
            name=facility.name,
            npi=facility.npi,
            facility_type=facility.facility_type,
            state=facility.state,
            timezone=facility.timezone,
            parts=parts(ProviderEnrollment.facility_id, facility.id),
        ),
        physicians=[
            PhysicianOut(
                id=p.id,
                name=p.full_name,
                npi=p.npi,
                specialty=p.specialty,
                state=p.state,
                parts=parts(ProviderEnrollment.physician_id, p.id),
            )
            for p in physicians
        ],
        requesters=[RequesterOut(id=r.id, name=r.name, title=r.title, phone=r.phone) for r in requesters],
    )


@router.get("/reference/procedure-codes", response_model=list[CodeOut], summary="Search CPT / HCPCS codes (step 3)")
def procedure_codes(
    session: SessionDep,
    _: Wizard,
    q: Annotated[str, Query(max_length=40)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    stmt = select(ProcedureCode).order_by(ProcedureCode.code).limit(limit)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(ProcedureCode.code.ilike(like), ProcedureCode.short_description.ilike(like)))
    return [
        CodeOut(
            code=c.code,
            description=c.short_description,
            requires_prior_auth=c.requires_prior_auth,
            max_requested_units=c.max_requested_units,
            guideline_id=c.guideline_id,
        )
        for c in session.scalars(stmt)
    ]


@router.get(
    "/reference/diagnosis-codes",
    response_model=list[CodeOut],
    summary="Diagnoses accepted for a procedure (step 3)",
    description="Pass `procedure_code` (the primary CPT/HCPCS): only the ICD-10 codes accepted for it are returned, "
    "and the server rejects any other at case creation. Without `procedure_code`, all known diagnoses are returned.",
)
def diagnosis_codes(
    session: SessionDep,
    _: Wizard,
    procedure_code: Annotated[str | None, Query(max_length=16)] = None,
    q: Annotated[str, Query(max_length=40)] = "",
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
):
    stmt = select(DiagnosisCode).order_by(DiagnosisCode.code).limit(limit)
    if procedure_code is not None:
        stmt = stmt.join(ProcedureDiagnosisPair, ProcedureDiagnosisPair.diagnosis_code == DiagnosisCode.code).where(
            ProcedureDiagnosisPair.procedure_code == procedure_code.strip().upper()
        )
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(DiagnosisCode.code.ilike(like), DiagnosisCode.short_description.ilike(like)))
    return [CodeOut(code=c.code, description=c.short_description) for c in session.scalars(stmt)]


@router.post(
    "/eligibility/provider",
    response_model=ProviderEligibilityOut,
    summary="Step 1: provider and facility eligibility (Medicare Part A / B)",
    description=(
        "Checks the facility and the rendering physician by NPI: valid NPI, on file, active, physician affiliated with "
        "your facility, and an approved Part A/B enrollment covering the date of service. A failing result is a normal "
        "200 with `eligible=false` and per-entity `reasons`. Only a passing `check_id` can open a case."
    ),
)
def check_provider(
    payload: ProviderEligibilityIn,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Wizard,
):
    return EligibilityService(session, settings, clock).check_provider(principal, payload, tracking_id)


@router.post(
    "/eligibility/member",
    response_model=MemberEligibilityOut,
    summary="Step 2: member eligibility",
    description="Matches member number + name + date of birth for a patient linked to your facility, then checks "
    "coverage on the date of service.",
)
def check_member(
    payload: MemberEligibilityIn,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Wizard,
):
    return EligibilityService(session, settings, clock).check_member(principal, payload, tracking_id)


@router.post(
    "/resubmission/lookup",
    response_model=ResubmissionLookupOut,
    summary="Resubmission: look up the non-affirmed case a UTN belongs to",
    description=(
        "Give the UTN from a non-affirm letter. Returns the physician and member of that case and the earliest date "
        "of service a resubmission may use (the day after that case was created). `problems` says why a "
        "resubmission cannot be filed right now (window closed, already challenged). An unknown UTN, a UTN of "
        "another facility, a case that is not non-affirmed, or one whose letters were not sent are all 422."
    ),
)
def lookup_resubmission(
    payload: ResubmissionLookupIn, session: SessionDep, settings: SettingsDep, clock: ClockDep, principal: Wizard
):
    facility = session.get(Facility, principal.facility_id)
    resolved, problems = resubmission.resolve(
        session, settings, facility, payload.utn, clock.today_in(facility.timezone)
    )
    if resolved is None:
        raise ValidationFailedError("This UTN cannot be resubmitted.", details=problems)
    meta = resolved.previous.meta
    return ResubmissionLookupOut(
        previous_case_number=resolved.previous.case_number,
        previous_case_created=resolved.earliest_date_of_service - timedelta(days=1),
        physician_npi=meta.physician.npi,
        physician_name=meta.physician.full_name,
        member_number=meta.member.member_number,
        member_name=meta.member.full_name,
        earliest_date_of_service=resolved.earliest_date_of_service,
        valid_until=resolved.valid_until,
        problems=problems,
    )


@router.post(
    "/documents",
    status_code=status.HTTP_201_CREATED,
    response_model=UploadedDocumentOut,
    summary="Step 4: upload the supporting PDF",
    description="Multipart upload, field name `file`. Only PDFs up to 10 MB are accepted (checked by content). "
    "Use the returned `id` as `document_id` when creating the case.",
)
async def upload_document(
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    storage: StorageDep,
    principal: Wizard,
    file: Annotated[UploadFile, File()],
):
    data = await file.read(settings.max_upload_bytes + 1)  # never buffer more than the limit + 1 byte
    doc = DocumentService(session, settings, clock, storage).upload(principal, file.filename or "document.pdf", data)
    return UploadedDocumentOut(id=doc.id, filename=doc.original_filename, size_bytes=doc.size_bytes, sha256=doc.sha256)


@router.post(
    "/cases/precheck",
    response_model=PrecheckOut,
    summary="Would this case be refused as a duplicate? (step 3 early warning)",
    description=(
        "Applies the duplicate rules to the planned procedure codes without creating anything: an earlier case for "
        "the same facility, physician, member and CPT that is still being reviewed blocks a new one, and so does a "
        "decided (affirm / non-affirm) case for 15 days after it was created."
    ),
)
def precheck_case(
    payload: PrecheckIn,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_CREATE))],
):
    problems = CaseCreationService(session, settings, clock).precheck(principal, payload)
    return PrecheckOut(ok=not problems, problems=problems)


@router.post(
    "/cases",
    status_code=status.HTTP_201_CREATED,
    response_model=ProviderCaseOut,
    summary="Create a case (after steps 1-4)",
    description=(
        "Creates the case in `ready_for_review`. Requires the passing step 1 and step 2 `check_id`s, the uploaded "
        "`document_id`, ICD-10 diagnosis, a primary CPT/HCPCS procedure, optional additional procedures and the "
        "requester.\n\n**All problems are reported at once** in `error.details[]`, each with a `field` and a `fix`.\n\n"
        "**Retries:** send an `Idempotency-Key` header. Repeating the same key with the same body returns the original "
        "case (HTTP 200, `Idempotent-Replayed: true`); the same key with a different body is a 409."
    ),
    responses={
        200: {"model": ProviderCaseOut, "description": "Idempotent replay of an earlier identical submission."},
        409: {"model": ErrorResponse, "description": "Idempotency-Key reused with a different body."},
        422: {"model": ErrorResponse, "description": "Rejected. `details[]` lists everything to fix."},
    },
)
def create_case(
    payload: CreateCaseIn,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_CREATE))],
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
):
    case, replayed = CaseCreationService(session, settings, clock).create(
        principal, payload, tracking_id=tracking_id, idempotency_key=idempotency_key
    )
    if replayed:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replayed"] = "true"
    return ProviderCaseOut.from_model(case)


@router.get("/cases", response_model=PageOut[ProviderCaseOut], summary="Your facility's cases")
def list_cases(
    session: SessionDep,
    page: PageDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_READ_FACILITY))],
    physician_id: Annotated[uuid.UUID | None, Query(description="Only cases for this physician.")] = None,
    q: Annotated[
        str | None, Query(max_length=60, description="Case number, or patient / code in the case name.")
    ] = None,
):
    filters = queries.case_filters(physician_id=physician_id, q=q, search_utn=False)
    rows, total = queries.list_visible(session, principal, limit=page.limit, offset=page.offset, extra_filters=filters)
    return PageOut(
        items=[ProviderCaseOut.from_model(c) for c in rows], total=total, limit=page.limit, offset=page.offset
    )


@router.get(
    "/cases/{case_id}", response_model=ProviderCaseOut, summary="One case, with the provider letter once decided"
)
def get_case(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_READ_FACILITY))],
):
    return ProviderCaseOut.from_model(queries.get_visible(session, principal, case_id))


@router.get(
    "/cases/{case_id}/letter/download",
    summary="Download the decision letter addressed to your facility (PDF)",
    description="404 until the case is decided. The same letter is faxed to the requesting physician; its "
    "`tracking_id` is printed on the letter and on the fax cover sheet.",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_letter(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_READ_FACILITY))],
):
    case, letter = queries.get_letter(session, principal, case_id, "provider")
    return letter_pdf_response(letter)


# ---------------------------------------------------------------------------- your facility's registry
@router.get("/members", response_model=list[reg.MemberOut], summary="Your facility's members")
def my_members(
    session: SessionDep,
    clock: ClockDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_READ_FACILITY))],
):
    today = clock.today_in(session.get(Facility, principal.facility_id).timezone)
    svc = RegistryService(session, clock)
    rows = session.scalars(
        select(Member)
        .join(FacilityPatient, FacilityPatient.member_id == Member.id)
        .where(FacilityPatient.facility_id == principal.facility_id)
        .order_by(Member.last_name, Member.first_name)
    )
    return [svc.member_out(m, today, admin=False, facility_id=principal.facility_id) for m in rows]


@router.post(
    "/members/{member_id}/coverages",
    status_code=status.HTTP_201_CREATED,
    response_model=reg.MemberOut,
    summary="Record coverage for a member of YOUR facility",
    description="For a member who was added without coverage, or whose coverage has ended. The new period may not "
    "overlap coverage already on file (409 COVERAGE_ALREADY_ON_FILE). A member of another facility is 404. The change "
    "is recorded in the registry log with who made it.",
    responses={409: {"model": ErrorResponse, "description": "COVERAGE_ALREADY_ON_FILE"}},
)
def add_member_coverage(
    member_id: uuid.UUID,
    payload: reg.CoverageIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_ADD_MEMBER))],
):
    svc = RegistryService(session, clock)
    member, _ = svc.add_coverage_for_facility(principal, member_id, payload, tracking_id)
    today = clock.today_in(session.get(Facility, principal.facility_id).timezone)
    return svc.member_out(member, today, admin=False, facility_id=principal.facility_id)


@router.post(
    "/members",
    status_code=status.HTTP_201_CREATED,
    response_model=reg.MemberOut,
    summary="Add a new member (patient) to YOUR facility",
    description="Creates the member, records their coverage and links them to your facility. Someone must approve "
    "the member: the facility itself (`approved_by.kind = facility`) or one of your approved physicians "
    "(`kind = physician` + `physician_id`). That is enough: there is no admin step, so the member can be used on "
    "a case straight away. A member number that is already registered is refused.",
    responses={409: {"model": ErrorResponse, "description": "MEMBER_NUMBER_UNAVAILABLE"}},
)
def add_member(
    payload: reg.ProviderMemberIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_ADD_MEMBER))],
):
    svc = RegistryService(session, clock)
    member, _ = svc.add_member(
        principal, principal.facility_id, payload, tracking_id, payload.coverage, payload.approved_by
    )
    return svc.member_out(
        member,
        clock.today_in(session.get(Facility, principal.facility_id).timezone),
        admin=False,
        facility_id=principal.facility_id,
    )


@router.get("/physicians", response_model=list[reg.PhysicianOut], summary="Your facility's physicians")
def my_physicians(
    session: SessionDep,
    clock: ClockDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_READ_FACILITY))],
):
    today = clock.today_in(session.get(Facility, principal.facility_id).timezone)
    svc = RegistryService(session, clock)
    rows = session.scalars(
        select(Physician)
        .join(FacilityPhysician, FacilityPhysician.physician_id == Physician.id)
        .where(FacilityPhysician.facility_id == principal.facility_id)
        .order_by(Physician.last_name)
    )
    return [svc.physician_out(p, today, admin=False, facility_id=principal.facility_id) for p in rows]


@router.post(
    "/physicians",
    status_code=status.HTTP_201_CREATED,
    response_model=reg.PhysicianOut,
    summary="Request a new physician for YOUR facility (with their Medicare Part A / B details)",
    description="Creates the physician as a REQUEST (`awaiting_facility`). Their Medicare details are kept as "
    "`pending`. Two approvals follow: your facility (`POST /physicians/{id}/approve`), then the plan's operations "
    "team in the admin portal. Only after both can the physician be the rendering physician on a case. "
    "An NPI that is already registered is refused.",
    responses={409: {"model": ErrorResponse, "description": "NPI_ALREADY_REGISTERED"}},
)
def add_physician(
    payload: reg.ProviderPhysicianIn,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_ADD_PHYSICIAN))],
):
    svc = RegistryService(session, clock)
    physician = svc.add_physician(principal, principal.facility_id, payload, tracking_id, payload.enrollments)
    return svc.physician_out(
        physician,
        clock.today_in(session.get(Facility, principal.facility_id).timezone),
        admin=False,
        facility_id=principal.facility_id,
    )


@router.post(
    "/physicians/{physician_id}/approve",
    response_model=reg.PhysicianOut,
    summary="Facility approval of a physician request (step 1 of 2; then admin approves)",
    responses={409: {"model": ErrorResponse, "description": "INVALID_APPROVAL_STATE"}},
)
def approve_physician(
    physician_id: uuid.UUID,
    session: SessionDep,
    clock: ClockDep,
    tracking_id: TrackingIdDep,
    principal: Annotated[Principal, Depends(require(Permission.REGISTRY_APPROVE_PHYSICIAN))],
):
    svc = RegistryService(session, clock)
    svc.facility_approve_physician(principal, principal.facility_id, physician_id, tracking_id)
    p = session.get(Physician, physician_id)
    return svc.physician_out(
        p,
        clock.today_in(session.get(Facility, principal.facility_id).timezone),
        admin=False,
        facility_id=principal.facility_id,
    )
