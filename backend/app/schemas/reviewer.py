"""Reviewer audience: the clinical picture for cases they may review, plus the decision payload."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Case
from app.models.enums import DismissalReason
from app.schemas.parts import DocumentRef, LetterOut, ProcedureOut, TimelineEvent, build_timeline, letter_for


class ReviewerMemberOut(BaseModel):
    member_number: str
    name: str
    date_of_birth: date
    gender: str | None = None
    address: str | None = None


class ReviewerCaseOut(BaseModel):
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
    claim_id: str | None
    previous_case_number: str | None
    service_request_end_date: date | None
    place_of_service_code: str | None
    in_review_at: datetime | None
    updated_at: datetime | None
    last_updated_by_name: str | None
    version: int
    member: ReviewerMemberOut
    facility_id: uuid.UUID
    facility_name: str
    facility_npi: str
    physician_id: uuid.UUID
    physician_name: str
    physician_npi: str
    requester_name: str
    submitted_by: str
    diagnosis_code: str
    diagnosis_description: str | None
    date_of_service: date
    place_of_service: str
    part_type: str
    clinical_note: str | None
    procedures: list[ProcedureOut]
    document: DocumentRef
    assigned_reviewer_id: uuid.UUID | None
    assigned_reviewer_name: str | None
    assigned_at: datetime | None
    assigned_by_name: str | None
    submitted_at: datetime
    decided_at: datetime | None
    decided_by_name: str | None
    dismissal_reason_code: str | None
    decision_reason: str | None
    provider_letter: LetterOut | None
    member_letter: LetterOut | None
    letters_released: bool = Field(description="True once an admin approved sending the letters.")
    letters_released_at: datetime | None
    letters_released_by: str | None
    eligibility: dict[str, Any] | None = Field(default=None, description="Step 1/2 evidence (detail endpoints only).")
    timeline: list[TimelineEvent] = Field(default_factory=list)

    @classmethod
    def from_model(cls, c: Case, eligibility: dict[str, Any] | None = None) -> "ReviewerCaseOut":
        m = c.meta
        return cls(
            id=c.id,
            case_number=c.case_number,
            case_name=c.case_name,
            status=c.status,
            utn=c.utn,
            unique_id=m.unique_id,
            case_type=c.case_type,
            request_type=c.request_type,
            priority=c.priority,
            due_date=c.due_date,
            created_via=c.created_via,
            claim_id=c.claim_id,
            previous_case_number=c.previous_case.case_number if c.previous_case else None,
            service_request_end_date=c.service_request_end_date,
            place_of_service_code=m.place_of_service_code,
            in_review_at=m.in_review_at,
            updated_at=m.updated_at,
            last_updated_by_name=m.updater.display_name if m.updater else None,
            version=m.version,
            member=ReviewerMemberOut(
                member_number=m.member.member_number,
                name=m.member.full_name,
                date_of_birth=m.member.date_of_birth,
                gender=m.member.gender,
                address=", ".join(
                    p for p in (m.member.address_line1, m.member.city, m.member.state, m.member.postal_code) if p
                )
                or None,
            ),
            facility_id=m.facility_id,
            facility_name=m.facility.name,
            facility_npi=m.facility.npi,
            physician_id=m.physician_id,
            physician_name=m.physician.full_name,
            physician_npi=m.physician.npi,
            requester_name=m.requester.name,
            submitted_by=m.submitter.display_name,
            diagnosis_code=m.diagnosis_code,
            diagnosis_description=m.diagnosis.short_description if m.diagnosis else None,
            date_of_service=m.date_of_service,
            place_of_service=m.place_of_service,
            part_type=m.part_type,
            clinical_note=m.clinical_note,
            procedures=[ProcedureOut.from_model(p) for p in c.procedures],
            document=DocumentRef(
                id=m.document.id, filename=m.document.original_filename, size_bytes=m.document.size_bytes
            ),
            assigned_reviewer_id=m.assigned_reviewer_id,
            assigned_reviewer_name=m.assigned_reviewer.display_name if m.assigned_reviewer else None,
            assigned_at=m.assigned_at,
            assigned_by_name=m.assigner.display_name if m.assigner else None,
            submitted_at=c.created_at,
            decided_at=m.decided_at,
            decided_by_name=m.decider.display_name if m.decider else None,
            dismissal_reason_code=m.dismissal_reason_code,
            decision_reason=m.decision_reason,
            provider_letter=letter_for(c, "provider"),
            member_letter=letter_for(c, "member"),
            letters_released=c.released,
            letters_released_at=c.release.released_at if c.release else None,
            letters_released_by=c.release.releaser.display_name if c.release else None,
            eligibility=eligibility,
            timeline=build_timeline(c, internal=True),
        )


class LineDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    procedure_id: uuid.UUID
    decision: Literal["affirm", "non_affirm"]
    reason: str | None = Field(default=None, description="Required when non-affirming a line.")

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None


class DecisionIn(BaseModel):
    """Finalises the case. One of three shapes:

    * `affirm`      no other fields: every procedure is affirmed.
    * `non_affirm`  `lines`: one entry per procedure, at least one non-affirmed (each with a reason).
    * `dismissal`   `dismissal_reason_code` + `reason`: no clinical determination, no UTN.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {"decision": "affirm"},
                {
                    "decision": "non_affirm",
                    "lines": [
                        {"procedure_id": "00000000-0000-0000-0000-000000000001", "decision": "affirm"},
                        {
                            "procedure_id": "00000000-0000-0000-0000-000000000002",
                            "decision": "non_affirm",
                            "reason": "No documented trial of conservative therapy.",
                        },
                    ],
                },
                {
                    "decision": "dismissal",
                    "dismissal_reason_code": "insufficient_documentation",
                    "reason": "The attached PDF is missing the imaging report.",
                },
            ]
        },
    )
    decision: Literal["affirm", "non_affirm", "dismissal"]
    lines: list[LineDecisionIn] | None = None
    dismissal_reason_code: DismissalReason | None = None
    reason: str | None = Field(default=None, description="Dismissal detail (required for dismissal).")

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return (v.strip() or None) if v is not None else None
