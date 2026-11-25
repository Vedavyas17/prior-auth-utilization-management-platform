"""Row-level visibility: which cases a principal may see. The ONLY place this is decided.

Unknown roles get `false()`: a role added to the enum but forgotten here sees nothing rather than everything.
Every query that uses this must select from `cases` joined to `case_metadata` (see services/queries.py).
"""

import uuid

from sqlalchemy import ColumnElement, and_, exists, false, or_, true

from app.models import Case, CaseMetadata, ReviewerPatientRelationship
from app.models.enums import CaseStatus, Role
from app.security.principal import Principal


def reviewer_treats_patient(reviewer_id: uuid.UUID) -> ColumnElement[bool]:
    """Correlated EXISTS: this reviewer has a treating relationship with the case's patient."""
    return exists().where(
        ReviewerPatientRelationship.reviewer_id == reviewer_id,
        ReviewerPatientRelationship.member_id == CaseMetadata.member_id,
    )


def reviewer_queue_filter(reviewer_id: uuid.UUID) -> ColumnElement[bool]:
    """Unassigned, undecided cases this reviewer is allowed to pick up."""
    return and_(
        CaseMetadata.assigned_reviewer_id.is_(None),
        Case.status == CaseStatus.READY_FOR_REVIEW,
        ~reviewer_treats_patient(reviewer_id),
    )


def visible_to(principal: Principal) -> ColumnElement[bool]:
    match principal.role:
        case Role.MEMBER:
            return CaseMetadata.member_id == principal.member_id
        case Role.PROVIDER_OFFICE:
            return CaseMetadata.facility_id == principal.facility_id
        case Role.REVIEWER:
            # Their own work, plus unassigned cases they're allowed to pick up.
            return or_(CaseMetadata.assigned_reviewer_id == principal.user_id, reviewer_queue_filter(principal.user_id))
        case Role.ADMIN:
            return true()
        case _:
            return false()
