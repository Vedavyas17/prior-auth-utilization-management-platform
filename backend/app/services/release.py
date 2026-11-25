"""Admin approval of decision letters. Until a case's letters are released they are internal drafts."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.errors import ConflictError, ErrorCode, NotFoundError
from app.models import Case, CaseMetadata, LetterRelease
from app.models.enums import AuditAction, CaseStatus
from app.security.principal import Principal
from app.services import audit
from app.services.delivery import enqueue_fax


class LetterReleaseService:
    def __init__(self, session: Session, clock: Clock):
        self.session, self.clock = session, clock

    def release(self, admin: Principal, case_id: uuid.UUID, note: str | None, tracking_id: uuid.UUID) -> Case:
        """Approve sending both letters: records who and when, queues the provider letter for fax to the physician,
        and from this moment the provider and member can see their letter and the outcome. One transaction."""
        meta = self.session.scalar(select(CaseMetadata).where(CaseMetadata.case_id == case_id).with_for_update())
        if meta is None:
            raise NotFoundError("Case not found.")
        case = meta.case
        if case.status == CaseStatus.READY_FOR_REVIEW:
            raise ConflictError(
                "The case has not been decided yet, so there are no letters to send.", code=ErrorCode.CASE_NOT_DECIDED
            )
        if case.release is not None:
            raise ConflictError("The letters for this case were already sent.", code=ErrorCode.LETTERS_ALREADY_RELEASED)

        now = self.clock.now()
        self.session.add(LetterRelease(case_id=case_id, released_by=admin.user_id, released_at=now, note=note))
        self.session.flush()  # the DB requires the release to exist before any delivery row
        letters = {x.recipient: x for x in case.letters}
        enqueue_fax(self.session, letter=letters["provider"], physician=meta.physician, clock=self.clock)
        audit.record(
            self.session,
            clock=self.clock,
            case_id=case_id,
            actor=admin,
            action=AuditAction.LETTERS_RELEASED,
            from_status=case.status,
            to_status=case.status,
            tracking_id=tracking_id,
            details={"letters": {r: x.tracking_id for r, x in letters.items()}, "note": note},
        )
        self.session.expire_all()
        return self.session.scalars(select(Case).where(Case.id == case_id)).one()
