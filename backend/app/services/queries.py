"""Read side. Every read goes through `visible_to`, so scoping can't be forgotten per endpoint."""

import re
import uuid

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.constants import CASE_NUMBER_PREFIX
from app.errors import NotFoundError
from app.models import Case, CaseMetadata, CaseProcedure, EligibilityCheck, Letter
from app.models.enums import CaseStatus, Role
from app.security.principal import Principal
from app.services.visibility import visible_to


def get_visible(session: Session, principal: Principal, case_id: uuid.UUID) -> Case:
    """404 for both 'doesn't exist' and 'exists but isn't yours' so callers can't probe for other people's cases."""
    found = session.scalar(
        select(Case)
        .join(CaseMetadata, CaseMetadata.case_id == Case.id)
        .where(Case.id == case_id, visible_to(principal))
    )
    if found is None:
        raise NotFoundError("Case not found.")
    return found


def bucket_filter(bucket: str | None):
    """The admin's case folders. 'unassigned' and 'open' are both still ready_for_review: no reviewer yet / a reviewer
    has it. The other three are the final decisions. 'all' is everything."""
    match bucket:
        case "unassigned":
            return [Case.status == CaseStatus.READY_FOR_REVIEW, CaseMetadata.assigned_reviewer_id.is_(None)]
        case "open":
            return [Case.status == CaseStatus.READY_FOR_REVIEW, CaseMetadata.assigned_reviewer_id.is_not(None)]
        case "affirm" | "non_affirm" | "dismissal":
            return [Case.status == bucket]
        case _:
            return []


def has_procedure(code: str):
    """Any line of the case (primary or additional) has this CPT / HCPCS code."""
    return exists().where(CaseProcedure.case_id == Case.id, CaseProcedure.code == code.strip().upper())


def case_filters(*, physician_id=None, facility_id=None, q: str | None = None, status=None, search_utn: bool = True):
    """Optional list filters shared by every portal. They only ever NARROW what `visible_to` already allows.
    Providers must not search by UTN: a held case's UTN is not theirs to see yet, and searching would confirm it."""
    out = []
    if physician_id:
        out.append(CaseMetadata.physician_id == physician_id)
    if facility_id:
        out.append(CaseMetadata.facility_id == facility_id)
    if status:
        out.append(Case.status == status)
    if q and q.strip():
        like = f"%{q.strip()}%"
        digits = re.fullmatch(r"(?:pa-?)?0*(\d{1,8})", q.strip(), flags=re.IGNORECASE)
        if digits:  # "4", "pa-4" and "PA-00000004" all mean exactly case 4 (not every case whose name has a 4 in it)
            out.append(Case.case_number == f"{CASE_NUMBER_PREFIX}{int(digits.group(1))}")
            return out
        cols = [Case.case_number.ilike(like), Case.case_name.ilike(like), CaseMetadata.unique_id.ilike(like)]
        if search_utn:
            cols.append(Case.utn.ilike(like))
        out.append(or_(*cols))
    return out


def list_visible(
    session: Session, principal: Principal, *, limit: int, offset: int, extra_filters=(), oldest_first: bool = False
) -> tuple[list[Case], int]:
    where = (visible_to(principal), *extra_filters)
    total = (
        session.scalar(
            select(func.count()).select_from(Case).join(CaseMetadata, CaseMetadata.case_id == Case.id).where(*where)
        )
        or 0
    )
    order = Case.created_at.asc() if oldest_first else Case.created_at.desc()
    rows = session.scalars(
        select(Case)
        .join(CaseMetadata, CaseMetadata.case_id == Case.id)
        .where(*where)
        .order_by(order, Case.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def eligibility_evidence(session: Session, case: Case) -> dict:
    """The step 1 / step 2 results that were used to open the case (shown to reviewers and admins)."""
    ids = [case.meta.provider_check_id, case.meta.member_check_id]
    checks = {c.id: c for c in session.scalars(select(EligibilityCheck).where(EligibilityCheck.id.in_(ids)))}
    return {
        "provider": checks[case.meta.provider_check_id].result,
        "member": checks[case.meta.member_check_id].result,
    }


def get_letter(session: Session, principal: Principal, case_id: uuid.UUID, recipient: str) -> tuple[Case, Letter]:
    """Admins and reviewers see letters once the case is decided; providers and members only after release."""
    case = get_visible(session, principal, case_id)
    letter = next((x for x in case.letters if x.recipient == recipient), None)
    internal = principal.role in (Role.ADMIN, Role.REVIEWER)  # everyone else sees a letter only once it was released
    if letter is None or (not internal and not case.released):
        raise NotFoundError("No letter has been issued for this case yet.")
    return case, letter
