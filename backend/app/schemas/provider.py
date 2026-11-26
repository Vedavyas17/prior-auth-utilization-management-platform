"""Provider-portal audience: the 4-step wizard (eligibility, eligibility, clinical details, PDF) and its cases."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.errors import ErrorDetail
from app.models import Case
from app.models.enums import PartType, PlaceOfService, Priority
from app.schemas.parts import DocumentRef, LetterOut, ProcedureOut, TimelineEvent, build_timeline, letter_for


# ------------------------------------------------------------------ step 1: provider + facility eligibility
class ProviderEligibilityIn(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "facility_npi": "1000000019",
                "physician_npi": "2000000010",
                "part_type": "B",
                "place_of_service": "physician_office",
                "date_of_service": "2027-01-15",
            }
        },
    )
    facility_npi: str = Field(max_length=16, description="Must be the NPI of the facility you are signed in to.")
    physician_npi: str = Field(
        max_length=16, description="Rendering physician. Must be part of your facility (any other NPI is refused)."
    )
    part_type: PartType = Field(
        description="Medicare part this case is for. The facility AND the physician must hold an approved enrollment "
        "in this part on the date of service."
    )
    place_of_service: PlaceOfService = Field(
        description="Part A: hospital_outpatient. Part B: physician_office, ambulatory_surgery_center or home."
    )
    date_of_service: date = Field(description="Today or later, at most 12 months ahead (facility's local calendar).")
    previous_utn: str | None = Field(
        default=None,
        max_length=40,
        description="Resubmission only: the UTN of the non-affirmed case being challenged. The date of service must "
        "then be on or after the day after that case was created (the 'today or later' rule does not apply).",
    )


class EnrollmentOut(BaseModel):
    part_type: str
    status: str
    mac_name: str
    medicare_id: str
    effective_date: date
    end_date: date | None


class EntityEligibilityOut(BaseModel):
    npi: str
    name: str | None
    found: bool
    eligible: bool
    required_part_type: str
    enrollment: EnrollmentOut | None
    reasons: list[ErrorDetail]


class ProviderEligibilityOut(BaseModel):
    check_id: uuid.UUID = Field(description="Pass this to POST /cases. Valid for one case, for a limited time.")
    eligible: bool
    date_of_service: date
    part_type: str
    place_of_service: str
    facility: EntityEligibilityOut
    physician: EntityEligibilityOut
    reasons: list[ErrorDetail] = Field(
        description="Problems with the date of service or with the part / place of service combination."
    )


# ------------------------------------------------------------------ step 2: member eligibility
class MemberEligibilityIn(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "member_number": "1EG4TE5MK73",
                "first_name": "Alice",
                "last_name": "Whitaker",
                "date_of_birth": "1948-03-14",
                "date_of_service": "2027-01-15",
            }
        },
    )
    member_number: str = Field(max_length=64)
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    date_of_birth: date
    date_of_service: date
    previous_utn: str | None = Field(
        default=None, max_length=40, description="Resubmission only: the UTN of the non-affirmed case being challenged."
    )


class MemberSummary(BaseModel):
    member_number: str
    name: str
    date_of_birth: date


class MemberEligibilityOut(BaseModel):
    check_id: uuid.UUID
    eligible: bool
    date_of_service: date
    member: MemberSummary | None
    plan_name: str | None
    plan_status: str | None = Field(description="active | inactive on the date of service")
    coverage_start: date | None
    coverage_end: date | None
    reasons: list[ErrorDetail]


# ------------------------------------------------------------------ steps 3 + 4: create the case
class ProcedureIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=16, examples=["29881"], description="CPT or HCPCS code.")
    units: StrictInt = Field(examples=[1], description="Whole number, 1-30 by default (some codes have a lower limit).")
    modifier: str | None = Field(
        default=None, max_length=15, examples=["L4/L5"], description="Optional CPT modifier(s), joined with '/'."
    )


class CreateCaseIn(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "provider_check_id": "00000000-0000-0000-0000-0000000000a1",
                "member_check_id": "00000000-0000-0000-0000-0000000000a2",
                "diagnosis_code": "M17.11",
                "primary_procedure": {"code": "29881", "units": 1},
                "additional_procedures": [{"code": "E0748", "units": 1}],
                "requester_id": "00000000-0000-0000-0000-0000000000b1",
                "document_id": "00000000-0000-0000-0000-0000000000c1",
                "clinical_note": "Failed 6 months conservative therapy; MRI shows meniscus tear.",
            }
        },
    )
    provider_check_id: uuid.UUID = Field(description="Result of step 1. Must be eligible, yours, recent and unused.")
    member_check_id: uuid.UUID = Field(description="Result of step 2. Same rules; same date of service as step 1.")
    diagnosis_code: str = Field(max_length=16, description="ICD-10-CM.")
    primary_procedure: ProcedureIn
    additional_procedures: list[ProcedureIn] = Field(
        default_factory=list, description="Optional extra CPT/HCPCS codes."
    )
    requester_id: uuid.UUID = Field(description="Who is requesting: a staff contact at your facility.")
    document_id: uuid.UUID = Field(description="The uploaded PDF (POST /documents).")
    clinical_note: str | None = Field(default=None, description="Optional note. Internal; never shown to members.")
    priority: Priority = Field(
        default=Priority.STANDARD,
        description="standard (default, due in 3 days) or expedited (due in 2 days). The windows come from Settings.",
    )
    request_type: Literal["Initial", "Resubmission"] = Field(
        default="Initial",
        description="Initial (default), or Resubmission to challenge a non-affirm decision: then `previous_utn` is "
        "required and the date of service is on or after the day after the challenged case was created.",
    )
    previous_utn: str | None = Field(
        default=None, max_length=40, description="Resubmission only: the UTN of the non-affirmed case being challenged."
    )
    service_request_end_date: date | None = Field(
        default=None, description="Optional last day of a multi-day service; blank for a single-day service."
    )


class ResubmissionLookupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    utn: str = Field(max_length=40, description="The UTN on the non-affirm letter.")


class ResubmissionLookupOut(BaseModel):
    previous_case_number: str
    previous_case_created: date
    physician_npi: str
    physician_name: str
    member_number: str
    member_name: str
    earliest_date_of_service: date = Field(
        description="The day after the challenged case was created: the first date of service that may be chosen."
    )
    valid_until: date = Field(description="Last day this UTN can be used for a resubmission.")
    problems: list[ErrorDetail] = Field(description="Why a resubmission cannot be filed right now, if it cannot.")


class PrecheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_check_id: uuid.UUID
    member_check_id: uuid.UUID
    procedure_codes: list[str] = Field(min_length=1, max_length=30, description="Every CPT/HCPCS on the planned case.")


class PrecheckOut(BaseModel):
    ok: bool
    problems: list[ErrorDetail] = Field(
        description="Duplicate / overlapping cases that would make the final submit fail, plus unusable checks."
    )


class UploadedDocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int
    sha256: str


# ------------------------------------------------------------------ reference data for the wizard dropdowns
class FacilityOut(BaseModel):
    id: uuid.UUID
    name: str
    npi: str
    facility_type: str
    state: str
    timezone: str = Field(description="IANA zone: 'today' for date-of-service rules is judged here.")
    parts: list[str] = Field(description="Medicare parts this facility currently holds an approved enrollment for.")


class PhysicianOut(BaseModel):
    id: uuid.UUID
    name: str
    npi: str
    specialty: str | None
    state: str
    parts: list[str] = Field(description="Medicare parts this physician currently holds an approved enrollment for.")


class RequesterOut(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    phone: str | None


class ProviderContextOut(BaseModel):
    facility: FacilityOut
    physicians: list[PhysicianOut]
    requesters: list[RequesterOut]


class CodeOut(BaseModel):
    code: str
    description: str
    requires_prior_auth: bool | None = None
    max_requested_units: int | None = Field(default=None, description="This code's own unit limit, if it has one.")
    guideline_id: str | None = Field(default=None, description="The LCD / NCD the review follows.")


# ------------------------------------------------------------------ what a provider sees of a case
class ProviderCaseOut(BaseModel):
    id: uuid.UUID
    case_number: str
    case_name: str
    status: str
    utn: str | None
    unique_id: str
    case_type: str
    request_type: str
    priority: str
    due_date: datetime
    created_via: str
    previous_case_number: str | None
    service_request_end_date: date | None
    place_of_service_code: str | None
    facility_name: str
    facility_npi: str
    physician_id: uuid.UUID
    physician_name: str
    physician_npi: str
    member_name: str
    member_number: str
    member_date_of_birth: date
    requester_name: str
    diagnosis_code: str
    diagnosis_description: str | None
    date_of_service: date
    place_of_service: str
    part_type: str
    procedures: list[ProcedureOut]
    document: DocumentRef
    submitted_by: str
    submitted_at: datetime
    decided_at: datetime | None
    dismissal_reason_code: str | None
    dismissal_detail: str | None
    letter: LetterOut | None = Field(description="The letter addressed to the provider, once decided.")
    reviewed_by: str | None = Field(
        default=None, description="The reviewer who decided, shown once the letters were sent."
    )
    timeline: list[TimelineEvent] = Field(default_factory=list)

    @classmethod
    def from_model(cls, c: Case) -> "ProviderCaseOut":
        m = c.meta
        held = c.outcome_held  # decided, but the admin has not released the letters: the outcome is still internal
        return cls(
            id=c.id,
            case_number=c.case_number,
            case_name=c.case_name,
            status="ready_for_review" if held else c.status,
            utn=None if held else c.utn,
            unique_id=m.unique_id,
            case_type=c.case_type,
            request_type=c.request_type,
            priority=c.priority,
            due_date=c.due_date,
            created_via=c.created_via,
            previous_case_number=c.previous_case.case_number if c.previous_case else None,
            service_request_end_date=c.service_request_end_date,
            place_of_service_code=m.place_of_service_code,
            facility_name=m.facility.name,
            facility_npi=m.facility.npi,
            physician_id=m.physician_id,
            physician_name=m.physician.full_name,
            physician_npi=m.physician.npi,
            member_name=m.member.full_name,
            member_number=m.member.member_number,
            member_date_of_birth=m.member.date_of_birth,
            requester_name=m.requester.name,
            diagnosis_code=m.diagnosis_code,
            diagnosis_description=m.diagnosis.short_description if m.diagnosis else None,
            date_of_service=m.date_of_service,
            place_of_service=m.place_of_service,
            part_type=m.part_type,
            procedures=[ProcedureOut.from_model(p, hide_decision=held) for p in c.procedures],
            document=DocumentRef(
                id=m.document.id, filename=m.document.original_filename, size_bytes=m.document.size_bytes
            ),
            submitted_by=m.submitter.display_name,
            submitted_at=c.created_at,
            decided_at=None if held else m.decided_at,
            dismissal_reason_code=None if held else m.dismissal_reason_code,
            dismissal_detail=None if held else (m.decision_reason if m.decision == "dismissal" else None),
            letter=None if held else letter_for(c, "provider"),
            reviewed_by=None if held or not m.decider else m.decider.display_name,
            timeline=build_timeline(c, internal=False),
        )


JsonDict = dict[str, Any]
