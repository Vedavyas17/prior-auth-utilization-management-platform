"""Duplicate / overlapping case rules for the same facility + physician + member + CPT code.

A new INITIAL case is refused when an earlier case for the same facility, physician and member shares a CPT code and:

1. **it is still being reviewed** (not decided yet), whatever its age; or
2. **it was decided affirm or non-affirm and was created within the last N days** (N = `duplicate_window_days`, 15):
   the window runs from the day the earlier case was created, in the facility's own calendar, and the earlier case's
   creation day plus N days is the last blocked day.

Dismissals never block: no clinical determination was made and the dismissal letter invites a new request.
A *resubmission* (a challenge of a non-affirm decision by its UTN) is not checked here; see services/resubmission.
"Same CPT" means ANY code in common between the two cases' procedure lines (so splitting one service across two cases
doesn't dodge the rule). The message never reveals an outcome that the admin has not yet released to the provider.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import ErrorCode, ErrorDetail
from app.models import Case, CaseMetadata
from app.models.enums import CaseStatus


@dataclass(frozen=True)
class CaseConflict:
    case_number: str
    visible_status: str  # masked: a decided case with held letters shows as ready_for_review
    created_on: date  # in the facility's calendar
    overlapping_codes: tuple[str, ...]
    in_review: bool  # True: rule 1. False: rule 2 (creation window)
    blocked_until: date | None  # rule 2: the last day a new case is refused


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
    codes: set[str],
    today: date,
    timezone: str,
    window_days: int,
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
    zone = ZoneInfo(timezone)
    conflicts: list[CaseConflict] = []
    for case in rows:
        overlap = tuple(sorted(codes & {p.code for p in case.procedures}))
        if not overlap:
            continue
        created_on = case.created_at.astimezone(zone).date()
        shown = CaseStatus.READY_FOR_REVIEW if case.outcome_held else case.status
        if case.status == CaseStatus.READY_FOR_REVIEW:
            conflicts.append(CaseConflict(case.case_number, shown, created_on, overlap, True, None))
        else:
            blocked_until = created_on + timedelta(days=window_days)
            if today <= blocked_until:
                conflicts.append(CaseConflict(case.case_number, shown, created_on, overlap, False, blocked_until))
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
                    f"ready for review (created {c.created_on}). A second case cannot be created "
                    "until it is decided.",
                    fix=f"Wait for case {c.case_number} to be decided (or contact the plan's operations team if it "
                    "was a mistake).",
                )
            )
        else:
            again = c.blocked_until + timedelta(days=1)
            challenge = (
                " If you disagree with its decision, file a resubmission with its UTN instead."
                if c.visible_status == CaseStatus.NON_AFFIRM
                else ""
            )
            errors.append(
                ErrorDetail(
                    code=ErrorCode.DUPLICATE_CASE_WITHIN_WINDOW,
                    field="primary_procedure.code",
                    message=f"Case {c.case_number} (status {c.visible_status.replace('_', ' ')}) was created on "
                    f"{c.created_on} for the same patient, physician and CPT {codes}. A new request is not accepted "
                    f"until {again} (the case's creation day plus its window).{challenge}",
                    fix=f"Submit again on or after {again}.{challenge}",
                )
            )
    return errors
