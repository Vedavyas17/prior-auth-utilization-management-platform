"""Duplicate / overlapping case rules for the same facility + physician + member + CPT code.

1. **An earlier case is still ready for review** -> a new case for any of the same codes is refused, whatever its date.
2. **An earlier case is decided (affirm / non-affirm)** -> a new case is refused for every date of service from TODAY
   through the earlier case's date of service ("that period is already covered"). Later dates are allowed.

Dismissals never block: no clinical determination was made and the dismissal letter invites a new request.
"Same CPT" means ANY code in common between the two cases' procedure lines (so splitting one service across two cases
doesn't dodge the rule). The message never reveals an outcome that the admin has not yet released to the provider.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import ErrorCode, ErrorDetail
from app.models import Case, CaseMetadata
from app.models.enums import CaseStatus


@dataclass(frozen=True)
class CaseConflict:
    case_number: str
    visible_status: str  # masked: a decided case with held letters shows as ready_for_review
    date_of_service: date
    overlapping_codes: tuple[str, ...]
    in_review: bool  # True: rule 1. False: rule 2 (date window)


def lock_combination(session: Session, facility_id: uuid.UUID, physician_id: uuid.UUID, member_id: uuid.UUID) -> None:
    """Serialise concurrent submissions for the same combination so two requests can't both pass the check.
    Transaction-scoped: released at commit / rollback."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 1))"),
        {"k": f"dup:{facility_id}:{physician_id}:{member_id}"},
    )


def find_conflicts(
    session: Session,
    *,
    facility_id: uuid.UUID,
    physician_id: uuid.UUID,
    member_id: uuid.UUID,
    new_dos: date,
    codes: set[str],
    today: date,
) -> list[CaseConflict]:
    rows = session.scalars(
        select(Case)
        .join(CaseMetadata, CaseMetadata.case_id == Case.id)
        .where(
            CaseMetadata.facility_id == facility_id,
            CaseMetadata.physician_id == physician_id,
            CaseMetadata.member_id == member_id,
            Case.status != CaseStatus.DISMISSAL,
        )
        .order_by(Case.created_at)
    ).all()
    conflicts: list[CaseConflict] = []
    for case in rows:
        overlap = tuple(sorted(codes & {p.code for p in case.procedures}))
        if not overlap:
            continue
        existing_dos = case.meta.date_of_service
        shown = CaseStatus.READY_FOR_REVIEW if case.outcome_held else case.status
        if case.status == CaseStatus.READY_FOR_REVIEW:
            conflicts.append(CaseConflict(case.case_number, shown, existing_dos, overlap, in_review=True))
        elif today <= new_dos <= existing_dos:
            conflicts.append(CaseConflict(case.case_number, shown, existing_dos, overlap, in_review=False))
    return conflicts


def to_errors(conflicts: list[CaseConflict], today: date) -> list[ErrorDetail]:
    errors = []
    for c in conflicts:
        codes = ", ".join(c.overlapping_codes)
        if c.in_review:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.DUPLICATE_CASE_IN_REVIEW,
                    field="primary_procedure.code",
                    message=f"Case {c.case_number} for the same patient, physician and CPT {codes} is still "
                    f"ready for review (date of service {c.date_of_service}). A second case cannot be created "
                    "until it is decided.",
                    fix=f"Wait for case {c.case_number} to be decided (or contact the plan's operations team if it "
                    "was a mistake).",
                )
            )
        else:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.DATE_COVERED_BY_EXISTING_CASE,
                    field="date_of_service",
                    message=f"Case {c.case_number} (status {c.visible_status.replace('_', ' ')}) already covers "
                    f"CPT {codes} for this patient and physician through {c.date_of_service}. A new case cannot have "
                    f"a date of service from today ({today}) through {c.date_of_service}.",
                    fix=f"Choose a date of service after {c.date_of_service}.",
                )
            )
    return errors
