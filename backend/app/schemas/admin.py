"""Admin audience: everything, plus operational views (audit trail, support lookups, workload)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models import AuditEvent, Case, EligibilityCheck, SubmissionAttempt
from app.schemas.reviewer import ReviewerCaseOut


class AdminCaseOut(ReviewerCaseOut):
    submitted_by_user_id: uuid.UUID
    assigned_by: uuid.UUID | None
    decided_by: uuid.UUID | None

    @classmethod
    def from_model(cls, c: Case, eligibility: dict[str, Any] | None = None) -> "AdminCaseOut":
        base = ReviewerCaseOut.from_model(c, eligibility)
        m = c.meta
        return cls(
            **base.model_dump(),
            submitted_by_user_id=m.submitted_by,
            assigned_by=m.assigned_by,
            decided_by=m.decided_by,
        )


class ReleaseIn(BaseModel):
    note: str | None = Field(default=None, max_length=500, description="Optional; recorded in the audit trail.")


class AssignIn(BaseModel):
    reviewer_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=500, description="Recorded in the audit trail.")


class AuditEventOut(BaseModel):
    id: int
    occurred_at: datetime
    action: str
    actor_user_id: uuid.UUID
    actor_name: str
    actor_role: str
    from_status: str | None
    to_status: str
    details: dict[str, Any]
    tracking_id: uuid.UUID | None

    @classmethod
    def from_model(cls, e: AuditEvent, actor_name: str) -> "AuditEventOut":
        return cls(
            id=e.id,
            occurred_at=e.occurred_at,
            action=e.action,
            actor_user_id=e.actor_user_id,
            actor_name=actor_name,
            actor_role=e.actor_role,
            from_status=e.from_status,
            to_status=e.to_status,
            details=e.details,
            tracking_id=e.tracking_id,
        )


class SubmissionAttemptOut(BaseModel):
    tracking_id: uuid.UUID
    created_at: datetime
    outcome: str
    user_id: uuid.UUID
    facility_id: uuid.UUID | None
    case_id: uuid.UUID | None
    errors: list[dict[str, Any]]
    payload: dict[str, Any]

    @classmethod
    def from_model(cls, a: SubmissionAttempt) -> "SubmissionAttemptOut":
        return cls(
            tracking_id=a.tracking_id,
            created_at=a.created_at,
            outcome=a.outcome,
            user_id=a.user_id,
            facility_id=a.facility_id,
            case_id=a.case_id,
            errors=a.errors,
            payload=a.payload,
        )


class EligibilityCheckOut(BaseModel):
    id: uuid.UUID
    kind: str
    eligible: bool
    facility_id: uuid.UUID
    performed_by: uuid.UUID
    date_of_service: str
    created_at: datetime
    result: dict[str, Any]

    @classmethod
    def from_model(cls, c: EligibilityCheck, *, member_has_case: bool = True) -> "EligibilityCheckOut":
        result = c.result
        if not member_has_case and "member" in result:
            # a member with no case is not shown to admins: keep the verdict and reasons, drop who it was
            result = {**result, "member": None, "plan_name": None}
        return cls(
            id=c.id,
            kind=c.kind,
            eligible=c.eligible,
            facility_id=c.facility_id,
            performed_by=c.performed_by,
            date_of_service=c.date_of_service.isoformat(),
            created_at=c.created_at,
            result=result,
        )


class ReviewerWorkloadOut(BaseModel):
    reviewer_id: uuid.UUID
    name: str
    open_cases: int = Field(description="Cases assigned to this reviewer and not yet decided.")


class WorkloadOut(BaseModel):
    unassigned_in_queue: int
    letters_awaiting_release: int = Field(description="Decided cases whose letters an admin has not yet sent.")
    reviewers: list[ReviewerWorkloadOut]


class DeliveryRowOut(BaseModel):
    letter_tracking_id: str
    case_id: uuid.UUID
    case_number: str
    channel: str
    status: str
    recipient_name: str
    recipient_npi: str
    destination: str | None
    attempts: int
    last_error: str | None
    created_at: datetime
    last_attempt_at: datetime | None
    sent_at: datetime | None


class DispatchOut(BaseModel):
    attempted: int
    sent: int
    failed: int
