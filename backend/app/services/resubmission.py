"""Resubmissions: challenging a non-affirm decision by quoting its UTN.

A provider who disagrees with a NON-AFFIRM decision files a new case of request type *Resubmission* with the UTN
of that case.
It must be:

* the same facility, physician and member as the case it challenges;
* dated **on or after the day after the challenged case was created** (not the original date of service), as late
  as any date of service may be (12 months ahead);
* filed within `resubmission_window_days` (15) of the challenged case's creation day;
* filed once per UTN: if the resubmission is non-affirmed too, the next challenge uses THAT case's UTN.

The UTN only means something to the provider once the admin has sent the letters, so an unsent case is reported as
"not found" and its outcome is never confirmed early.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ErrorCode, ErrorDetail
from app.models import Case, CaseMetadata, Facility
from app.models.enums import CaseStatus


@dataclass(frozen=True)
class Resolved:
    previous: Case
    earliest_date_of_service: date  # the day after the previous case was created: the first date that may be chosen
    valid_until: date  # last day the UTN can be used


def _err(code: ErrorCode, field: str, message: str, fix: str) -> ErrorDetail:
    return ErrorDetail(code=code, field=field, message=message, fix=fix)


def resolve(
    session: Session,
    settings: Settings,
    facility: Facility,
    utn: str | None,
    today: date,
    *,
    physician_id: uuid.UUID | None = None,
    member_id: uuid.UUID | None = None,
    date_of_service: date | None = None,
) -> tuple[Resolved | None, list[ErrorDetail]]:
    """Look the UTN up for this facility and check every resubmission rule that can be checked from what is given."""
    if not utn or not utn.strip():
        return None, [
            _err(
                ErrorCode.RESUBMISSION_UTN_REQUIRED,
                "previous_utn",
                "A resubmission needs the UTN of the non-affirmed case it challenges.",
                "Enter the UTN from the non-affirm letter.",
            )
        ]
    previous = session.scalar(
        select(Case)
        .join(CaseMetadata, CaseMetadata.case_id == Case.id)
        .where(Case.utn == utn.strip().upper(), CaseMetadata.facility_id == facility.id)
    )
    if previous is None or previous.status != CaseStatus.NON_AFFIRM or not previous.released:
        return None, [
            _err(
                ErrorCode.RESUBMISSION_UTN_NOT_FOUND,
                "previous_utn",
                "No non-affirmed case of your facility has this UTN (or its letters have not been sent yet).",
                "Check the UTN on the non-affirm letter. Only a non-affirm decision can be resubmitted.",
            )
        ]
    zone = ZoneInfo(facility.timezone)
    created_on = previous.created_at.astimezone(zone).date()
    resolved = Resolved(
        previous=previous,
        earliest_date_of_service=created_on + timedelta(days=1),
        valid_until=created_on + timedelta(days=settings.resubmission_window_days),
    )
    errors: list[ErrorDetail] = []
    if today > resolved.valid_until:
        errors.append(
            _err(
                ErrorCode.RESUBMISSION_WINDOW_CLOSED,
                "previous_utn",
                f"The UTN {previous.utn} of case {previous.case_number} could be used until {resolved.valid_until} "
                f"({settings.resubmission_window_days} days after the case was created).",
                "A new initial request is now needed instead.",
            )
        )
    taken = session.scalar(
        select(Case)
        .where(Case.previous_case_id == previous.id, Case.request_type == "Resubmission")
        .order_by(Case.created_at.desc())
    )
    if taken is not None:
        errors.append(
            _err(
                ErrorCode.RESUBMISSION_ALREADY_FILED,
                "previous_utn",
                f"Case {previous.case_number} was already challenged by resubmission {taken.case_number}.",
                f"To challenge a further non-affirm decision, use the UTN of {taken.case_number}, not this one.",
            )
        )
    meta = previous.meta
    if physician_id is not None and physician_id != meta.physician_id:
        errors.append(
            _err(
                ErrorCode.RESUBMISSION_DETAILS_MISMATCH,
                "physician_npi",
                f"A resubmission must have the same physician as case {previous.case_number}.",
                "Use the rendering physician of the case you are challenging.",
            )
        )
    if member_id is not None and member_id != meta.member_id:
        errors.append(
            _err(
                ErrorCode.RESUBMISSION_DETAILS_MISMATCH,
                "member_number",
                f"A resubmission must have the same member as case {previous.case_number}.",
                "Use the member of the case you are challenging.",
            )
        )
    if date_of_service is not None and date_of_service < resolved.earliest_date_of_service:
        errors.append(
            _err(
                ErrorCode.RESUBMISSION_DATE_OF_SERVICE,
                "date_of_service",
                f"The date of service of a resubmission cannot be before the day after case {previous.case_number} "
                f"was created: {resolved.earliest_date_of_service}.",
                f"Use {resolved.earliest_date_of_service} or a later date.",
            )
        )
    return resolved, errors
