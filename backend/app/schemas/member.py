"""Member audience.

This schema is the privacy boundary: it has NO field for the clinical note, the diagnosis, per-line reasons or any
reviewer reasoning, so they cannot leak by accident or by a future careless `return case`. Don't add them.
The member's LETTER is built from a template that omits clinical reasoning (see domain/letters.py).
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models import Case
from app.schemas.parts import LetterOut, letter_for


class MemberProcedureOut(BaseModel):
    line_number: int
    code: str
    description: str
    units: int
    status: Literal["pending", "affirm", "non_affirm"]


class MemberCaseOut(BaseModel):
    id: uuid.UUID
    case_number: str
    status: str
    utn: str | None
    requested_by: str
    date_of_service: date
    procedures: list[MemberProcedureOut]
    submitted_at: datetime
    decided_at: datetime | None
    letter: LetterOut | None

    @classmethod
    def from_model(cls, c: Case) -> "MemberCaseOut":
        held = c.outcome_held  # decided, but the admin has not released the letters yet: nothing to tell the member
        return cls(
            id=c.id,
            case_number=c.case_number,
            status="ready_for_review" if held else c.status,
            utn=None if held else c.utn,
            requested_by=c.meta.facility.name,
            date_of_service=c.meta.date_of_service,
            procedures=[
                MemberProcedureOut(
                    line_number=p.line_number,
                    code=p.code,
                    description=p.description,
                    units=p.units,
                    status="pending" if held else (p.decision or "pending"),
                )
                for p in c.procedures
            ],
            submitted_at=c.created_at,
            decided_at=None if held else c.meta.decided_at,
            letter=None if held else letter_for(c, "member"),
        )
