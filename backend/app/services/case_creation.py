import hashlib
import json
import uuid
from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.domain import submission_rules as rules
from app.domain.codes import normalise_icd10, normalise_procedure_code
from app.domain.ids import generate_unique_id
from app.errors import ConflictError, ErrorCode, ErrorDetail, ValidationFailedError
from app.models import (
    Case,
    CaseMetadata,
    CaseProcedure,
    Document,
    EligibilityCheck,
    Facility,
    Member,
    ProcedureCode,
    ProcedureDiagnosisPair,
    Requester,
    SubmissionAttempt,
)
from app.models.enums import AttemptOutcome, AuditAction, CaseStatus
from app.schemas.provider import CreateCaseIn
from app.security.principal import Principal
from app.services import audit, duplicate_cases, resubmission


def safe_payload(payload: dict) -> dict:
    """What we keep for support: the submission minus the clinical note (PHI we have no need to duplicate)."""
    cleaned = {k: v for k, v in payload.items() if k != "clinical_note"}
    note = payload.get("clinical_note")
    cleaned["clinical_note_chars"] = len(note) if isinstance(note, str) else 0
    return cleaned


def record_rejection(
    session: Session,
    *,
    clock: Clock,
    principal: Principal,
    tracking_id: uuid.UUID,
    payload: dict,
    errors: list[ErrorDetail],
) -> None:
    """Persist a rejected attempt and COMMIT it. It must survive the request's own rollback."""
    session.add(
        SubmissionAttempt(
            tracking_id=tracking_id,
            user_id=principal.user_id,
            facility_id=principal.facility_id,
            outcome=AttemptOutcome.REJECTED,
            errors=[e.model_dump(mode="json", exclude_none=True) for e in errors],
            payload=safe_payload(payload),
            created_at=clock.now(),
        )
    )
    session.commit()


class CaseCreationService:
    def __init__(self, session: Session, settings: Settings, clock: Clock):
        self.session, self.settings, self.clock = session, settings, clock

    def create(
        self,
        principal: Principal,
        payload: CreateCaseIn,
        *,
        tracking_id: uuid.UUID,
        idempotency_key: str | None,
    ) -> tuple[Case, bool]:
        """Returns (case, replayed). `replayed` is True when an earlier identical submission is being returned."""
        body = payload.model_dump(mode="json")
        payload_hash = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

        if idempotency_key:
            replay = self._find_replay(principal, idempotency_key, payload_hash)
            if replay is not None:
                return replay, True

        facility = self.session.get(Facility, principal.facility_id)
        errors: list[ErrorDetail] = []

        provider_check = self._usable_check(
            principal, payload.provider_check_id, "provider", "provider_check_id", errors
        )
        member_check = self._usable_check(principal, payload.member_check_id, "member", "member_check_id", errors)
        if provider_check and member_check and provider_check.date_of_service != member_check.date_of_service:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.ELIGIBILITY_CHECK_INVALID,
                    field="member_check_id",
                    message="The provider check and the member check were run for different dates of service.",
                    fix="Re-run both checks with the same date of service.",
                )
            )
        requester = self.session.get(Requester, payload.requester_id)
        if requester is None or requester.facility_id != facility.id or not requester.is_active:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.REQUESTER_NOT_FOUND,
                    field="requester_id",
                    message="No such requester at your facility.",
                    fix="Choose a requester from the list for your facility.",
                )
            )
        document = self.session.get(Document, payload.document_id)
        if (
            document is None
            or document.facility_id != facility.id
            or self.session.scalar(select(CaseMetadata.case_id).where(CaseMetadata.document_id == document.id))
        ):
            errors.append(
                ErrorDetail(
                    code=ErrorCode.DOCUMENT_NOT_FOUND,
                    field="document_id",
                    message="No unattached document with this id was uploaded by your facility.",
                    fix="Upload the PDF again (step 4) and use the new document id. Each PDF belongs to one case.",
                )
            )

        dos = (
            provider_check.date_of_service
            if provider_check
            else (member_check.date_of_service if member_check else None)
        )
        codes = {
            c
            for p in (payload.primary_procedure, *payload.additional_procedures)
            if (c := (normalise_procedure_code(p.code) or (None,))[0])
        }
        known = {
            pc.code: pc.requires_prior_auth
            for pc in self.session.scalars(select(ProcedureCode).where(ProcedureCode.code.in_(codes)))
        }
        unit_limits = {
            pc.code: pc.max_requested_units
            for pc in self.session.scalars(select(ProcedureCode).where(ProcedureCode.code.in_(codes)))
            if pc.max_requested_units
        }
        primary = (normalise_procedure_code(payload.primary_procedure.code) or (None,))[0]
        allowed = (
            frozenset(
                self.session.scalars(
                    select(ProcedureDiagnosisPair.diagnosis_code).where(
                        ProcedureDiagnosisPair.procedure_code == primary
                    )
                )
            )
            if primary in known
            else None
        )
        today = self.clock.today_in(facility.timezone)
        is_resubmission = payload.request_type == "Resubmission"
        resolved = None
        if provider_check and member_check and member_check.member_id:
            # one submission at a time per facility + physician + member (duplicates and one-resubmission-per-UTN)
            duplicate_cases.lock_combination(
                self.session, facility.id, provider_check.physician_id, member_check.member_id
            )
        if is_resubmission:
            resolved, problems = resubmission.resolve(
                self.session,
                self.settings,
                facility,
                payload.previous_utn,
                today,
                physician_id=provider_check.physician_id if provider_check else None,
                member_id=member_check.member_id if member_check else None,
                date_of_service=dos,
            )
            errors += problems
        elif payload.previous_utn:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.RESUBMISSION_UTN_REQUIRED,
                    field="request_type",
                    message="A previous UTN was given, but the request type is Initial.",
                    fix="Set request_type to Resubmission to challenge that decision, or remove previous_utn.",
                )
            )
        errors += rules.evaluate(
            rules.CaseContext(
                payload=payload,
                settings=self.settings,
                date_of_service=dos,
                practice_today=today,
                known_procedures=known,
                allowed_diagnoses=allowed,
                unit_limits=unit_limits,
                resubmission=is_resubmission,
            )
        )
        if not is_resubmission:  # a resubmission challenges a decision; it is governed by its UTN instead
            errors += self._duplicate_errors(facility, provider_check, member_check, codes, today)

        if errors:
            record_rejection(
                self.session,
                clock=self.clock,
                principal=principal,
                tracking_id=tracking_id,
                payload=body,
                errors=errors,
            )
            raise ValidationFailedError("The case was rejected. See details for exactly what to fix.", details=errors)

        member = self.session.get(Member, member_check.member_id)
        case = self._create(
            principal,
            payload,
            facility,
            provider_check,
            member_check,
            member,
            document,
            requester,
            tracking_id,
            resolved.previous if resolved else None,
        )
        self.session.add(
            SubmissionAttempt(
                tracking_id=tracking_id,
                user_id=principal.user_id,
                facility_id=facility.id,
                outcome=AttemptOutcome.ACCEPTED,
                case_id=case.id,
                payload=safe_payload(body),
                payload_hash=payload_hash,
                idempotency_key=idempotency_key,
                created_at=self.clock.now(),
            )
        )
        self.session.flush()
        return case, False

    # ------------------------------------------------------------------ duplicates + pre-check
    def _duplicate_errors(self, facility, provider_check, member_check, codes, today) -> list[ErrorDetail]:
        if not (provider_check and member_check and member_check.member_id and codes):
            return []
        duplicate_cases.lock_combination(self.session, facility.id, provider_check.physician_id, member_check.member_id)
        conflicts = duplicate_cases.find_conflicts(
            self.session,
            facility_id=facility.id,
            physician_id=provider_check.physician_id,
            member_id=member_check.member_id,
            codes=codes,
            today=today,
            timezone=facility.timezone,
            window_days=self.settings.duplicate_window_days,
        )
        return duplicate_cases.to_errors(conflicts, today)

    def precheck(self, principal: Principal, payload) -> list[ErrorDetail]:
        """Wizard step 3 early warning: would these checks + codes be refused as a duplicate? Changes nothing."""
        facility = self.session.get(Facility, principal.facility_id)
        errors: list[ErrorDetail] = []
        pc = self._usable_check(principal, payload.provider_check_id, "provider", "provider_check_id", errors)
        mc = self._usable_check(principal, payload.member_check_id, "member", "member_check_id", errors)
        codes = {c for raw in payload.procedure_codes if (c := (normalise_procedure_code(raw) or (None,))[0])}
        today = self.clock.today_in(facility.timezone)
        return errors + self._duplicate_errors(facility, pc, mc, codes, today)

    def _new_unique_id(self) -> str:
        """A fresh submission id. A clash is astronomically unlikely, but it is checked anyway, and the column is
        UNIQUE, so the database would refuse a duplicate regardless."""
        while True:
            candidate = generate_unique_id()
            if not self.session.scalar(select(CaseMetadata.case_id).where(CaseMetadata.unique_id == candidate)):
                return candidate

    # ------------------------------------------------------------------ helpers
    def _usable_check(
        self, principal: Principal, check_id: uuid.UUID, kind: str, field: str, errors: list[ErrorDetail]
    ) -> EligibilityCheck | None:
        """A check proves the wizard step happened: it must be this caller's, passing, fresh and unused."""

        def bad(message: str, fix: str) -> None:
            errors.append(ErrorDetail(code=ErrorCode.ELIGIBILITY_CHECK_INVALID, field=field, message=message, fix=fix))

        check = self.session.get(EligibilityCheck, check_id)
        step = "1 (provider and facility eligibility)" if kind == "provider" else "2 (member eligibility)"
        if (
            check is None
            or check.kind != kind
            or check.performed_by != principal.user_id
            or check.facility_id != principal.facility_id
        ):
            bad(f"No {kind} eligibility check with this id was run by you.", f"Complete wizard step {step} first.")
            return None
        if not check.eligible:
            bad("That eligibility check did not pass.", f"Fix the problems it reported and run step {step} again.")
            return None
        if self.clock.now() - check.created_at > timedelta(minutes=self.settings.eligibility_check_ttl_minutes):
            bad(
                f"That eligibility check is older than {self.settings.eligibility_check_ttl_minutes} minutes.",
                f"Run step {step} again.",
            )
            return None
        column = CaseMetadata.provider_check_id if kind == "provider" else CaseMetadata.member_check_id
        if self.session.scalar(select(CaseMetadata.case_id).where(column == check.id)):
            bad("That eligibility check was already used to create a case.", f"Run step {step} again for the new case.")
            return None
        return check

    def _find_replay(self, principal: Principal, key: str, payload_hash: str) -> Case | None:
        # Serialise concurrent submissions that share a key; released automatically at commit/rollback.
        self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"{principal.user_id}:{key}"}
        )
        prior = self.session.scalar(
            select(SubmissionAttempt).where(
                SubmissionAttempt.user_id == principal.user_id,
                SubmissionAttempt.idempotency_key == key,
                SubmissionAttempt.outcome == AttemptOutcome.ACCEPTED,
            )
        )
        if prior is None:
            return None
        if prior.payload_hash != payload_hash:
            raise ConflictError(
                "This Idempotency-Key was already used for a different submission.",
                code=ErrorCode.IDEMPOTENCY_KEY_REUSED,
            )
        return self.session.get(Case, prior.case_id)

    def _create(
        self,
        principal,
        payload,
        facility,
        provider_check,
        member_check,
        member,
        document,
        requester,
        tracking_id,
        previous,
    ):
        now = self.clock.now()
        dos = provider_check.date_of_service
        primary_code = normalise_procedure_code(payload.primary_procedure.code)[0]
        days = {
            "low": self.settings.sla_days_low,
            "standard": self.settings.sla_days_standard,
            "expedited": self.settings.sla_days_expedited,
        }[payload.priority.value]
        case = Case(
            case_name=f"{member.last_name}, {member.first_name} | {primary_code} | DOS {dos.isoformat()}",
            status=CaseStatus.READY_FOR_REVIEW,
            created_at=now,
            case_type="PA",
            request_type="Resubmission" if previous else "Initial",
            previous_case_id=previous.id if previous else None,
            priority=payload.priority.value,
            due_date=now + timedelta(days=days),
            created_via="portal",
            service_request_end_date=payload.service_request_end_date,
        )
        self.session.add(case)
        self.session.flush()  # case id + DB-assigned case_number
        self.session.add(
            CaseMetadata(
                case_id=case.id,
                unique_id=self._new_unique_id(),
                facility_id=facility.id,
                physician_id=provider_check.physician_id,
                facility_enrollment_id=provider_check.facility_enrollment_id,
                physician_enrollment_id=provider_check.physician_enrollment_id,
                member_id=member.id,
                requester_id=requester.id,
                diagnosis_code=normalise_icd10(payload.diagnosis_code),
                document_id=document.id,
                provider_check_id=provider_check.id,
                member_check_id=member_check.id,
                date_of_service=dos,
                place_of_service=provider_check.place_of_service,
                part_type=provider_check.part_type,
                submitted_by=principal.user_id,
                clinical_note=payload.clinical_note,
                created_at=now,
            )
        )
        lines = [(True, payload.primary_procedure), *[(False, p) for p in payload.additional_procedures]]
        for number, (is_primary, proc) in enumerate(lines, start=1):
            code, _system = normalise_procedure_code(proc.code)
            self.session.add(
                CaseProcedure(
                    case_id=case.id,
                    line_number=number,
                    is_primary=is_primary,
                    code=code,
                    units=proc.units,
                    modifier=proc.modifier.strip().upper() if proc.modifier else None,
                )
            )
        self.session.flush()
        audit.record(
            self.session,
            clock=self.clock,
            case_id=case.id,
            actor=principal,
            action=AuditAction.CREATED,
            from_status=None,
            to_status=CaseStatus.READY_FOR_REVIEW,
            tracking_id=tracking_id,
            details={"case_number": case.case_number, "procedure_count": len(lines)},
        )
        self.session.refresh(case)
        return case
