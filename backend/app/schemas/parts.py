"""Pieces shared by several audiences' views. NOT used by the member schema: that one is deliberately separate."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models import Case, CaseProcedure, Letter


class ProcedureOut(BaseModel):
    id: uuid.UUID
    line_number: int
    code: str
    description: str
    is_primary: bool
    units: int
    modifier: str | None = None
    decision: str | None
    decision_reason: str | None
    decision_date: date | None = None

    @classmethod
    def from_model(cls, p: CaseProcedure, *, hide_decision: bool = False) -> "ProcedureOut":
        return cls(
            id=p.id,
            line_number=p.line_number,
            code=p.code,
            description=p.description,
            is_primary=p.is_primary,
            units=p.units,
            modifier=p.modifier,
            decision=None if hide_decision else p.decision,
            decision_reason=None if hide_decision else p.decision_reason,
            decision_date=None if hide_decision else p.decision_date,
        )


class DeliveryOut(BaseModel):
    channel: str
    status: str = Field(description="queued | sent | failed")
    destination: str | None = Field(description="Fax number the letter is addressed to.")
    recipient_npi: str
    attempts: int
    last_error: str | None
    sent_at: datetime | None


class LetterOut(BaseModel):
    tracking_id: str = Field(description="Quote this when asking about the letter or its fax.")
    recipient: str
    kind: str
    subject: str
    body: str
    created_at: datetime
    delivery: DeliveryOut | None = Field(default=None, description="Fax delivery of the provider letter.")

    @classmethod
    def from_model(cls, letter: Letter) -> "LetterOut":
        fax = next((d for d in letter.deliveries if d.channel == "fax"), None)
        return cls(
            tracking_id=letter.tracking_id,
            delivery=DeliveryOut(
                channel=fax.channel,
                status=fax.status,
                destination=fax.destination,
                recipient_npi=fax.recipient_npi,
                attempts=fax.attempts,
                last_error=fax.last_error,
                sent_at=fax.sent_at,
            )
            if fax
            else None,
            recipient=letter.recipient,
            kind=letter.kind,
            subject=letter.subject,
            body=letter.body,
            created_at=letter.created_at,
        )


def letter_for(case: Case, recipient: str) -> LetterOut | None:
    found = next((x for x in case.letters if x.recipient == recipient), None)
    return LetterOut.from_model(found) if found else None


class DocumentRef(BaseModel):
    id: uuid.UUID
    filename: str
    size_bytes: int


class TimelineEvent(BaseModel):
    at: datetime
    label: str
    actor: str | None = None
    detail: str | None = None


def build_timeline(case: Case, *, internal: bool) -> list[TimelineEvent]:
    """The story of a case, oldest first. Providers get the same story minus anything the admin has not released:
    assignment is internal, and the decision only shows once the letters were sent."""
    m = case.meta
    events = [
        TimelineEvent(
            at=case.created_at,
            label="Case submitted",
            actor=m.submitter.display_name,
            detail=f"{m.facility.name}, for Dr. {m.physician.last_name}, requested by {m.requester.name}",
        )
    ]
    if internal and m.assigned_at and m.assigned_reviewer:
        self_claimed = m.assigned_by == m.assigned_reviewer_id
        events.append(
            TimelineEvent(
                at=m.assigned_at,
                label="Claimed by reviewer" if self_claimed else "Assigned to reviewer",
                actor=m.assigner.display_name if m.assigner else None,
                detail=m.assigned_reviewer.display_name,
            )
        )
    shown = internal or case.released
    if shown and m.decided_at and m.decision:
        events.append(
            TimelineEvent(
                at=m.decided_at,
                label=f"Decision: {m.decision.replace('_', '-')}",
                actor=m.decider.display_name if m.decider else None,
                detail=f"UTN {m.utn}" if m.utn else None,
            )
        )
    if case.release:
        events.append(
            TimelineEvent(
                at=case.release.released_at,
                label="Letters sent to provider and member",
                actor=case.release.releaser.display_name,
                detail=case.release.note,
            )
        )
    return sorted(events, key=lambda e: e.at)


class PersonRef(BaseModel):
    name: str
    npi: str | None = None
    detail: str | None = None


class EligibilitySnapshot(BaseModel):
    provider: dict[str, Any] | None = None
    member: dict[str, Any] | None = None


def service_date(case: Case) -> date:
    return case.meta.date_of_service
