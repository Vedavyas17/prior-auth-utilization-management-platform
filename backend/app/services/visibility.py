"""Row-level visibility: which cases a principal may see. The ONLY place this is decided.

Unknown roles get `false()`: a role added to the enum but forgotten here sees nothing rather than everything.
Every query that uses this must select from `cases` joined to `case_metadata` (see services/queries.py).
"""

from sqlalchemy import ColumnElement, and_, false, true

from app.models import Case, CaseMetadata
from app.models.enums import CaseStatus, Role
from app.security.principal import Principal


def reviewer_queue_filter() -> ColumnElement[bool]:
    """Unassigned, undecided cases any reviewer may pick up."""
    return and_(CaseMetadata.assigned_reviewer_id.is_(None), Case.status == CaseStatus.READY_FOR_REVIEW)


def visible_to(principal: Principal) -> ColumnElement[bool]:
    match principal.role:
        case Role.MEMBER:
            return CaseMetadata.member_id == principal.member_id
        case Role.PROVIDER_OFFICE:
            return CaseMetadata.facility_id == principal.facility_id
        case Role.REVIEWER:
            # Every reviewer can read every case; only the assigned reviewer may decide it (see ReviewService).
            return true()
        case Role.ADMIN:
            return true()
        case _:
            return false()
