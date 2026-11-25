import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.clock import Clock
from app.domain import letters as letter_templates
from app.errors import (
    ConflictError,
    ErrorCode,
    ErrorDetail,
    ForbiddenError,
    NotFoundError,
    ValidationFailedError,
)
from app.models import Case, CaseMetadata, Letter, User
from app.models.enums import AuditAction, CaseStatus, LetterRecipient, LineDecision, Role
from app.schemas.reviewer import DecisionIn
from app.security.principal import Principal
from app.services import audit
from app.services.visibility import reviewer_treats_patient


def _err(code: ErrorCode, field: str | None, message: str, fix: str) -> ErrorDetail:
    return ErrorDetail(code=code, field=field, message=message, fix=fix)


class ReviewService:
    def __init__(self, session: Session, clock: Clock):
        self.session, self.clock = session, clock

    # ------------------------------------------------------------------ reviewer picks a case from the queue
    def claim(self, reviewer: Principal, case_id: uuid.UUID, tracking_id: uuid.UUID) -> Case:
        """Atomically take an unassigned case.

        One conditional UPDATE decides the race: only a still-unassigned, undecided case whose patient this reviewer
        does not treat can be claimed, so two reviewers can never both win and a conflicted reviewer can never win.
        """
        now = self.clock.now()
        claimed = self.session.execute(
            update(CaseMetadata)
            .where(
                CaseMetadata.case_id == case_id,
                CaseMetadata.assigned_reviewer_id.is_(None),
                CaseMetadata.decision.is_(None),
                ~reviewer_treats_patient(reviewer.user_id),
            )
            .values(
                assigned_reviewer_id=reviewer.user_id,
                assigned_by=reviewer.user_id,
                assigned_at=now,
                in_review_at=now,
                updated_at=now,
                last_updated_by=reviewer.user_id,
                version=CaseMetadata.version + 1,
            )
            .returning(CaseMetadata.case_id)
        ).scalar_one_or_none()

        if claimed is None:
            return self._explain_failed_claim(reviewer, case_id)

        case = self._reload(case_id)
        audit.record(
            self.session,
            clock=self.clock,
            case_id=case.id,
            actor=reviewer,
            action=AuditAction.CLAIMED,
            from_status=CaseStatus.READY_FOR_REVIEW,
            to_status=CaseStatus.READY_FOR_REVIEW,
            tracking_id=tracking_id,
            details={"assigned_to": str(reviewer.user_id)},
        )
        return case

    def _explain_failed_claim(self, reviewer: Principal, case_id: uuid.UUID) -> Case:
        meta = self.session.get(CaseMetadata, case_id)
        if meta is None or self._treats(reviewer.user_id, case_id):
            raise NotFoundError("Case not found.")  # conflicted reviewers must not learn it exists
        if meta.assigned_reviewer_id == reviewer.user_id and meta.decision is None:
            return self._reload(case_id)  # retry of our own successful claim: idempotent, no second audit row
        raise ConflictError("This case is no longer in the queue.", code=ErrorCode.CASE_NOT_AVAILABLE)

    # ------------------------------------------------------------------ admin assigns / reassigns
    def assign(
        self, admin: Principal, case_id: uuid.UUID, reviewer_id: uuid.UUID, reason: str, tracking_id: uuid.UUID
    ) -> Case:
        meta = self._lock(case_id)
        if meta.decision is not None:
            raise ConflictError(
                "Decided cases are final and cannot be reassigned.", code=ErrorCode.CASE_ALREADY_DECIDED
            )
        target = self.session.get(User, reviewer_id)
        if target is None or target.role != Role.REVIEWER or not target.is_active:
            raise ValidationFailedError(
                "Cannot assign.",
                details=[
                    _err(
                        ErrorCode.REVIEWER_NOT_FOUND,
                        "reviewer_id",
                        "No active reviewer with this id.",
                        "Pick a reviewer from the workload list.",
                    )
                ],
            )
        if meta.assigned_reviewer_id == target.id:
            raise ConflictError("The case is already assigned to this reviewer.", code=ErrorCode.ALREADY_ASSIGNED)
        if self._treats(target.id, case_id):
            raise ValidationFailedError(
                "Cannot assign.",
                details=[
                    _err(
                        ErrorCode.REVIEWER_CONFLICT_OF_INTEREST,
                        "reviewer_id",
                        "This reviewer treats the patient and may not review the case.",
                        "Choose a different reviewer.",
                    )
                ],
            )
        previous = meta.assigned_reviewer_id
        meta.assigned_reviewer_id, meta.assigned_by, meta.assigned_at = target.id, admin.user_id, self.clock.now()
        meta.in_review_at = meta.in_review_at or meta.assigned_at  # first time a reviewer holds it
        meta.updated_at, meta.last_updated_by, meta.version = meta.assigned_at, admin.user_id, meta.version + 1
        self.session.flush()
        audit.record(
            self.session,
            clock=self.clock,
            case_id=case_id,
            actor=admin,
            action=AuditAction.REASSIGNED if previous else AuditAction.ASSIGNED,
            from_status=CaseStatus.READY_FOR_REVIEW,
            to_status=CaseStatus.READY_FOR_REVIEW,
            tracking_id=tracking_id,
            details={
                "from_reviewer_id": str(previous) if previous else None,
                "to_reviewer_id": str(target.id),
                "reason": reason,
            },
        )
        return self._reload(case_id)

    # ------------------------------------------------------------------ reviewer decides
    def decide(self, reviewer: Principal, case_id: uuid.UUID, payload: DecisionIn, tracking_id: uuid.UUID) -> Case:
        meta = self._lock(case_id)
        if meta.assigned_reviewer_id != reviewer.user_id:
            if meta.assigned_reviewer_id is None and not self._treats(reviewer.user_id, case_id):
                raise ConflictError(
                    "Claim this case from the queue (or get it assigned) before deciding it.",
                    code=ErrorCode.CASE_NOT_ASSIGNED,
                )
            raise NotFoundError("Case not found.")  # someone else's, or conflicted: don't confirm it exists
        if meta.decision is not None:
            raise ConflictError(
                "This case has already been decided; decisions are final.", code=ErrorCode.CASE_ALREADY_DECIDED
            )
        # Re-check at decision time: a treating relationship may have been recorded after the assignment.
        if self._treats(reviewer.user_id, case_id):
            raise ForbiddenError(
                "You treat this patient and cannot review their case. Ask an admin to reassign it.",
                code=ErrorCode.CONFLICT_OF_INTEREST,
            )

        case = meta.case
        errors = self._validate(case, payload)
        if errors:
            raise ValidationFailedError("The decision is incomplete or invalid.", details=errors)

        now = self.clock.now()
        decision = CaseStatus(payload.decision)
        utn = self._next_utn() if decision in (CaseStatus.AFFIRM, CaseStatus.NON_AFFIRM) else None

        # Line decisions (none for a dismissal: no clinical determination was made).
        if decision is CaseStatus.AFFIRM:
            for p in case.procedures:
                p.decision = LineDecision.AFFIRM
        elif decision is CaseStatus.NON_AFFIRM:
            by_id = {line.procedure_id: line for line in payload.lines}
            for p in case.procedures:
                p.decision, p.decision_reason = by_id[p.id].decision, by_id[p.id].reason

        meta.decision = decision
        meta.decision_reason = payload.reason if decision is CaseStatus.DISMISSAL else None
        meta.dismissal_reason_code = payload.dismissal_reason_code if decision is CaseStatus.DISMISSAL else None
        meta.utn, meta.decided_by, meta.decided_at = utn, reviewer.user_id, now
        meta.updated_at, meta.last_updated_by, meta.version = now, reviewer.user_id, meta.version + 1
        for p in case.procedures:
            p.decision_date = now.date()
        self.session.flush()  # the DB trigger on `cases` requires this decision to be recorded first
        case.status, case.utn = decision, utn
        self.session.flush()

        letter_ids = self._write_letters(case, meta, decision, utn, now)
        audit.record(
            self.session,
            clock=self.clock,
            case_id=case.id,
            actor=reviewer,
            action=AuditAction.DECIDED,
            from_status=CaseStatus.READY_FOR_REVIEW,
            to_status=decision,
            tracking_id=tracking_id,
            details={
                "decision": decision.value,
                "utn": utn,
                "lines": [{"line_number": p.line_number, "decision": p.decision} for p in case.procedures],
                "dismissal_reason_code": meta.dismissal_reason_code,
                "letters": {r.value: t for r, t in letter_ids.items()},
            },
        )
        return self._reload(case_id)

    @staticmethod
    def _validate(case: Case, payload: DecisionIn) -> list[ErrorDetail]:
        errors: list[ErrorDetail] = []
        lines = payload.lines or []
        if payload.decision == "affirm":
            if lines:
                errors.append(
                    _err(
                        ErrorCode.UNEXPECTED_LINES,
                        "lines",
                        "An affirm applies to every procedure; per-line decisions were sent.",
                        "Omit `lines`, or use decision=non_affirm if any procedure is not affirmed.",
                    )
                )
        elif payload.decision == "dismissal":
            if lines:
                errors.append(
                    _err(
                        ErrorCode.UNEXPECTED_LINES,
                        "lines",
                        "A dismissal makes no clinical determination, so it takes no per-line decisions.",
                        "Omit `lines`.",
                    )
                )
            if payload.dismissal_reason_code is None:
                errors.append(
                    _err(
                        ErrorCode.DISMISSAL_REASON_REQUIRED,
                        "dismissal_reason_code",
                        "A dismissal needs a reason code.",
                        "Choose one of the dismissal reason codes.",
                    )
                )
            if not payload.reason:
                errors.append(
                    _err(
                        ErrorCode.DISMISSAL_REASON_REQUIRED,
                        "reason",
                        "A dismissal needs a written reason; it is printed in the letters.",
                        "Add a non-empty `reason`.",
                    )
                )
        else:  # non_affirm
            if not lines:
                errors.append(
                    _err(
                        ErrorCode.DECISION_LINES_REQUIRED,
                        "lines",
                        "A non-affirm needs a decision for every procedure.",
                        "Send one entry in `lines` per procedure (see GET on the case for the ids).",
                    )
                )
            valid_ids = {p.id for p in case.procedures}
            seen: set[uuid.UUID] = set()
            for i, line in enumerate(lines):
                field = f"lines[{i}]"
                if line.procedure_id not in valid_ids:
                    errors.append(
                        _err(
                            ErrorCode.DECISION_UNKNOWN_PROCEDURE,
                            f"{field}.procedure_id",
                            f"{line.procedure_id} is not a procedure on this case.",
                            "Use the procedure ids returned by GET on this case.",
                        )
                    )
                elif line.procedure_id in seen:
                    errors.append(
                        _err(
                            ErrorCode.DECISION_DUPLICATE_PROCEDURE,
                            f"{field}.procedure_id",
                            f"Procedure {line.procedure_id} is decided more than once.",
                            "Send exactly one decision per procedure.",
                        )
                    )
                seen.add(line.procedure_id)
                if line.decision == "non_affirm" and not line.reason:
                    errors.append(
                        _err(
                            ErrorCode.NON_AFFIRM_REASON_REQUIRED,
                            f"{field}.reason",
                            "A non-affirmed procedure needs a reason.",
                            "Add a non-empty `reason` explaining the non-affirmation.",
                        )
                    )
            if lines:
                for p in case.procedures:
                    if p.id not in seen:
                        errors.append(
                            _err(
                                ErrorCode.DECISION_MISSING_PROCEDURE,
                                "lines",
                                f"No decision for procedure line {p.line_number} ({p.code}, id {p.id}).",
                                "Decide every procedure in a single submission; partial decisions are not accepted.",
                            )
                        )
                if not any(line.decision == "non_affirm" for line in lines):
                    errors.append(
                        _err(
                            ErrorCode.NO_NON_AFFIRMED_LINE,
                            "lines",
                            "decision=non_affirm but every procedure is affirmed.",
                            "Use decision=affirm, or non-affirm at least one procedure.",
                        )
                    )
        return errors

    def _write_letters(self, case: Case, meta: CaseMetadata, decision: CaseStatus, utn, now) -> dict:
        """One letter per recipient, each with its own tracking id. They are drafts: nothing is visible to the provider
        or member, and nothing is faxed, until an admin releases them (services/release.py)."""
        tracking = {r: self._next_letter_tracking_id() for r in LetterRecipient}
        base = dict(
            case_number=case.case_number,
            case_name=case.case_name,
            kind=decision,
            utn=utn,
            decided_on=now.date(),
            date_of_service=meta.date_of_service,
            member_name=meta.member.full_name,
            member_number=meta.member.member_number,
            facility_name=meta.facility.name,
            physician_name=meta.physician.full_name,
            requester_name=meta.requester.name,
            lines=tuple(
                letter_templates.LetterLine(
                    p.line_number, p.code, p.description, p.units, p.decision, p.decision_reason
                )
                for p in case.procedures
            ),
            dismissal_reason_code=meta.dismissal_reason_code,
            dismissal_detail=meta.decision_reason,
        )
        for recipient, build in (
            (LetterRecipient.PROVIDER, letter_templates.provider_letter),
            (LetterRecipient.MEMBER, letter_templates.member_letter),
        ):
            subject, body = build(letter_templates.LetterFacts(letter_tracking_id=tracking[recipient], **base))
            letter = Letter(
                case_id=case.id,
                tracking_id=tracking[recipient],
                recipient=recipient,
                kind=decision,
                subject=subject,
                body=body,
                created_at=now,
            )
            self.session.add(letter)
            self.session.flush()
        self.session.flush()
        return tracking

    # ------------------------------------------------------------------ helpers
    def _next_utn(self) -> str:
        """14 characters: 'UT' + 2-digit year + 10-digit sequence. Unique by sequence and by a UNIQUE constraint."""
        n = self.session.scalar(select(func.nextval("utn_seq")))
        return f"UT{self.clock.now():%y}{n:010d}"

    def _next_letter_tracking_id(self) -> str:
        """'LTR-' + 2-digit year + 8-digit sequence = 14 characters. Printed on the letter and the fax cover sheet."""
        n = self.session.scalar(select(func.nextval("letter_tracking_seq")))
        return f"LTR-{self.clock.now():%y}{n:08d}"

    def _reload(self, case_id: uuid.UUID) -> Case:
        self.session.flush()
        self.session.expire_all()  # relationships loaded before our UPDATEs (e.g. assigned_reviewer) are now stale
        return self.session.scalars(select(Case).where(Case.id == case_id)).one()

    def _lock(self, case_id: uuid.UUID) -> CaseMetadata:
        """SELECT ... FOR UPDATE: decide / assign on one case are serialised."""
        meta = self.session.scalar(select(CaseMetadata).where(CaseMetadata.case_id == case_id).with_for_update())
        if meta is None:
            raise NotFoundError("Case not found.")
        return meta

    def _treats(self, reviewer_id: uuid.UUID, case_id: uuid.UUID) -> bool:
        return bool(
            self.session.scalar(select(reviewer_treats_patient(reviewer_id)).where(CaseMetadata.case_id == case_id))
        )
