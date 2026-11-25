"""ORM mapping. The authoritative schema (CHECK constraints, triggers) lives in migrations/versions/0001_*.

Layout: dimensions (facilities, physicians, provider_enrollments, members, ...) describe WHO and WHAT;
`cases` is the thin record (id, name, status, utn); `case_metadata` is the fact table with one FK per dimension.

Status-like columns are plain text + CHECK rather than Postgres ENUM types: business rules change often,
and adding a value to a CHECK is a trivial migration while altering an ENUM type is not.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

UUID = PGUUID(as_uuid=True)


class Base(DeclarativeBase):
    pass


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID, primary_key=True, default=uuid.uuid4)


def _fk(table: str, *, nullable: bool = False, **kw):
    return mapped_column(UUID, ForeignKey(f"{table}.id"), nullable=nullable, **kw)


# ----------------------------------------------------------------------------- identity
class User(Base):
    """Identity-service principal mirror. Role here must match the token's role claim."""

    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _pk()
    role: Mapped[str] = mapped_column(String)
    display_name: Mapped[str] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    username: Mapped[str | None] = mapped_column(String)
    password_hash: Mapped[str | None] = mapped_column(String)
    failed_logins: Mapped[int] = mapped_column(Integer, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_version: Mapped[int] = mapped_column(Integer, server_default="0")


# ----------------------------------------------------------------------------- dimensions: providers
class Facility(Base):
    __tablename__ = "facilities"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String)
    npi: Mapped[str] = mapped_column(String(10), unique=True)
    facility_type: Mapped[str] = mapped_column(String)
    state: Mapped[str] = mapped_column(String(2))
    timezone: Mapped[str] = mapped_column(String)  # IANA zone; drives "today" for date-of-service rules
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    address_line1: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    postal_code: Mapped[str | None] = mapped_column(String(10))
    phone: Mapped[str | None] = mapped_column(String)


class OfficeStaff(Base):
    __tablename__ = "office_staff"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("users.id"), primary_key=True)
    facility_id: Mapped[uuid.UUID] = _fk("facilities")


class Physician(Base):
    __tablename__ = "physicians"
    id: Mapped[uuid.UUID] = _pk()
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    npi: Mapped[str] = mapped_column(String(10), unique=True)
    specialty: Mapped[str | None] = mapped_column(String)
    state: Mapped[str] = mapped_column(String(2))
    fax_number: Mapped[str | None] = mapped_column(String)  # where decision letters are faxed
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    address_line1: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    postal_code: Mapped[str | None] = mapped_column(String(10))
    phone: Mapped[str | None] = mapped_column(String)

    @property
    def full_name(self) -> str:
        return f"Dr. {self.first_name} {self.last_name}"


class FacilityPhysician(Base):
    __tablename__ = "facility_physicians"
    facility_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("facilities.id"), primary_key=True)
    physician_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("physicians.id"), primary_key=True)
    # awaiting_facility -> awaiting_admin -> approved | rejected. Only 'approved' may be used on a case.
    approval_status: Mapped[str] = mapped_column(String, server_default="approved")
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    facility_approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"))
    facility_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(String)


class ProviderEnrollment(Base):
    """Medicare Part A / Part B enrollment of a facility OR a physician."""

    __tablename__ = "provider_enrollments"
    id: Mapped[uuid.UUID] = _pk()
    facility_id: Mapped[uuid.UUID | None] = _fk("facilities", nullable=True, index=True)
    physician_id: Mapped[uuid.UUID | None] = _fk("physicians", nullable=True, index=True)
    part_type: Mapped[str] = mapped_column(String)
    enrollment_type: Mapped[str] = mapped_column(String)
    medicare_id: Mapped[str] = mapped_column(String)
    ptan: Mapped[str | None] = mapped_column(String)  # provider transaction access number
    mac_name: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    effective_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)


class Requester(Base):
    __tablename__ = "requesters"
    id: Mapped[uuid.UUID] = _pk()
    facility_id: Mapped[uuid.UUID] = _fk("facilities", index=True)
    name: Mapped[str] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String)
    phone: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    fax: Mapped[str | None] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ----------------------------------------------------------------------------- dimensions: members
class Member(Base):
    __tablename__ = "members"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"), unique=True)
    member_number: Mapped[str] = mapped_column(String, unique=True)  # plan-issued id (Medicare-ID style)
    first_name: Mapped[str] = mapped_column(String)
    middle_name: Mapped[str | None] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String)  # F | M | U
    address_line1: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    state: Mapped[str | None] = mapped_column(String(2))
    postal_code: Mapped[str | None] = mapped_column(String(10))

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)


class Coverage(Base):
    __tablename__ = "coverages"
    id: Mapped[uuid.UUID] = _pk()
    member_id: Mapped[uuid.UUID] = _fk("members", index=True)
    plan_name: Mapped[str] = mapped_column(String)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)  # NULL = open-ended; both ends inclusive


class FacilityPatient(Base):
    """Patient-facility link: the only way a provider may open a case for a member."""

    __tablename__ = "facility_patients"
    facility_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("facilities.id"), primary_key=True)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("members.id"), primary_key=True)
    # who vouched for this patient: the facility itself, or one of its physicians (no admin step)
    approved_by_kind: Mapped[str] = mapped_column(String, server_default="facility")
    approved_by_physician_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewerPatientRelationship(Base):
    """Reviewer treats this patient => reviewer may never review this patient's cases."""

    __tablename__ = "reviewer_patient_relationships"
    reviewer_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("users.id"), primary_key=True)
    member_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("members.id"), primary_key=True)


# ----------------------------------------------------------------------------- dimensions: codes
class ProcedureCode(Base):
    __tablename__ = "procedure_codes"
    code: Mapped[str] = mapped_column(String, primary_key=True)
    code_system: Mapped[str] = mapped_column(String)
    short_description: Mapped[str] = mapped_column(String)
    requires_prior_auth: Mapped[bool] = mapped_column(Boolean, default=True)
    max_requested_units: Mapped[int | None] = mapped_column(SmallInteger)  # overrides the global units limit
    guideline_id: Mapped[str | None] = mapped_column(String)  # LCD / NCD the review follows


class DiagnosisCode(Base):
    __tablename__ = "diagnosis_codes"
    code: Mapped[str] = mapped_column(String, primary_key=True)
    short_description: Mapped[str] = mapped_column(String)


class ProcedureDiagnosisPair(Base):
    """A diagnosis accepted for a procedure. The wizard offers only these; the server enforces them."""

    __tablename__ = "procedure_diagnosis_pairs"
    procedure_code: Mapped[str] = mapped_column(String, ForeignKey("procedure_codes.code"), primary_key=True)
    diagnosis_code: Mapped[str] = mapped_column(String, ForeignKey("diagnosis_codes.code"), primary_key=True)


# ----------------------------------------------------------------------------- wizard evidence
class EligibilityCheck(Base):
    """Result of wizard step 1 (kind=provider) or step 2 (kind=member). Append-only; usable by exactly one case."""

    __tablename__ = "eligibility_checks"
    id: Mapped[uuid.UUID] = _pk()
    kind: Mapped[str] = mapped_column(String)
    performed_by: Mapped[uuid.UUID] = _fk("users")
    facility_id: Mapped[uuid.UUID] = _fk("facilities")
    date_of_service: Mapped[date] = mapped_column(Date)
    place_of_service: Mapped[str | None] = mapped_column(String)
    part_type: Mapped[str | None] = mapped_column(String(1))  # provider checks: the Medicare part this case is for
    physician_id: Mapped[uuid.UUID | None] = _fk("physicians", nullable=True)
    facility_enrollment_id: Mapped[uuid.UUID | None] = _fk("provider_enrollments", nullable=True)
    physician_enrollment_id: Mapped[uuid.UUID | None] = _fk("provider_enrollments", nullable=True)
    member_id: Mapped[uuid.UUID | None] = _fk("members", nullable=True)
    eligible: Mapped[bool] = mapped_column(Boolean)
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    tracking_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _pk()
    facility_id: Mapped[uuid.UUID] = _fk("facilities")
    uploaded_by: Mapped[uuid.UUID] = _fk("users")
    original_filename: Mapped[str] = mapped_column(String)
    content_type: Mapped[str] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String)
    storage_key: Mapped[str] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ----------------------------------------------------------------------------- the case
class Case(Base):
    """Thin case record: unique id, name, status, utn. Everything else is in case_metadata."""

    __tablename__ = "cases"
    id: Mapped[uuid.UUID] = _pk()
    case_number: Mapped[str] = mapped_column(String, unique=True, server_default=FetchedValue())  # PA-1000
    case_name: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    utn: Mapped[str | None] = mapped_column(String(14), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Extended case fields
    case_type: Mapped[str] = mapped_column(String, server_default="PA")  # PA | PREPAY (only PA is built)
    request_type: Mapped[str] = mapped_column(String, server_default="Initial")  # Initial | Resubmission
    priority: Mapped[str] = mapped_column(String, server_default="standard")  # low | standard | expedited
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # SLA: created_at + the priority's window
    claim_id: Mapped[str | None] = mapped_column(String)  # prepayment cases only
    previous_case_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("cases.id"))
    created_via: Mapped[str] = mapped_column(String, server_default="portal")  # portal | fax | esmd | api
    service_request_end_date: Mapped[date | None] = mapped_column(Date)

    previous_case: Mapped["Case | None"] = relationship(
        remote_side="Case.id", lazy="selectin", foreign_keys="Case.previous_case_id"
    )
    meta: Mapped["CaseMetadata"] = relationship(back_populates="case", lazy="selectin", uselist=False)
    procedures: Mapped[list["CaseProcedure"]] = relationship(order_by="CaseProcedure.line_number", lazy="selectin")
    letters: Mapped[list["Letter"]] = relationship(lazy="selectin")
    release: Mapped["LetterRelease | None"] = relationship(lazy="selectin", uselist=False)

    @property
    def released(self) -> bool:
        """True once an admin has approved sending the letters (and so the outcome is visible outside the plan)."""
        return self.release is not None

    @property
    def outcome_held(self) -> bool:
        """Decided, but the letters have not been released yet: providers and members must not see the outcome."""
        return self.status != "ready_for_review" and self.release is None


class CaseMetadata(Base):
    """The fact table: one row per case, one foreign key per dimension, plus assignment and decision."""

    __tablename__ = "case_metadata"
    case_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("cases.id"), primary_key=True)
    facility_id: Mapped[uuid.UUID] = _fk("facilities")
    physician_id: Mapped[uuid.UUID] = _fk("physicians")
    facility_enrollment_id: Mapped[uuid.UUID] = _fk("provider_enrollments")
    physician_enrollment_id: Mapped[uuid.UUID] = _fk("provider_enrollments")
    member_id: Mapped[uuid.UUID] = _fk("members", index=True)
    requester_id: Mapped[uuid.UUID] = _fk("requesters")
    diagnosis_code: Mapped[str] = mapped_column(String)
    document_id: Mapped[uuid.UUID] = _fk("documents", unique=True)
    provider_check_id: Mapped[uuid.UUID] = _fk("eligibility_checks", unique=True)
    member_check_id: Mapped[uuid.UUID] = _fk("eligibility_checks", unique=True)
    date_of_service: Mapped[date] = mapped_column(Date)
    place_of_service: Mapped[str] = mapped_column(String)
    part_type: Mapped[str] = mapped_column(String(1))  # Medicare Part A or B: facility AND physician enrolled in it
    submitted_by: Mapped[uuid.UUID] = _fk("users")
    clinical_note: Mapped[str | None] = mapped_column(Text)  # INTERNAL: never serialised for members
    assigned_reviewer_id: Mapped[uuid.UUID | None] = _fk("users", nullable=True, index=True)
    assigned_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str | None] = mapped_column(String)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    dismissal_reason_code: Mapped[str | None] = mapped_column(String)
    utn: Mapped[str | None] = mapped_column(String(14), unique=True)
    decided_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Submission metadata
    unique_id: Mapped[str] = mapped_column(String(15), unique=True)  # the submission's unique id
    place_of_service_code: Mapped[str | None] = mapped_column(String(2), server_default=FetchedValue())  # generated
    in_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_updated_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    version: Mapped[int] = mapped_column(Integer, server_default="1")

    case: Mapped[Case] = relationship(back_populates="meta")
    facility: Mapped[Facility] = relationship(lazy="selectin")
    physician: Mapped[Physician] = relationship(lazy="selectin")
    member: Mapped[Member] = relationship(lazy="selectin")
    requester: Mapped[Requester] = relationship(lazy="selectin")
    document: Mapped[Document] = relationship(lazy="selectin")
    submitter: Mapped[User] = relationship(foreign_keys=[submitted_by], lazy="selectin")
    assigned_reviewer: Mapped[User | None] = relationship(foreign_keys=[assigned_reviewer_id], lazy="selectin")
    assigner: Mapped[User | None] = relationship(foreign_keys=[assigned_by], lazy="selectin")
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by], lazy="selectin")
    updater: Mapped[User | None] = relationship(foreign_keys=[last_updated_by], lazy="selectin")
    diagnosis: Mapped[DiagnosisCode | None] = relationship(
        primaryjoin="CaseMetadata.diagnosis_code == foreign(DiagnosisCode.code)", viewonly=True, lazy="selectin"
    )


class CaseProcedure(Base):
    __tablename__ = "case_procedures"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = _fk("cases", index=True)
    line_number: Mapped[int] = mapped_column(SmallInteger)
    is_primary: Mapped[bool] = mapped_column(Boolean)
    code: Mapped[str] = mapped_column(String, ForeignKey("procedure_codes.code"))
    units: Mapped[int] = mapped_column(SmallInteger)
    decision: Mapped[str | None] = mapped_column(String)
    decision_reason: Mapped[str | None] = mapped_column(Text)  # INTERNAL to members; providers see it
    modifier: Mapped[str | None] = mapped_column(String)  # e.g. L4/L5
    decision_date: Mapped[date | None] = mapped_column(Date)

    definition: Mapped[ProcedureCode] = relationship(lazy="selectin")

    @property
    def description(self) -> str:
        return self.definition.short_description


class Letter(Base):
    __tablename__ = "letters"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID] = _fk("cases", index=True)
    tracking_id: Mapped[str] = mapped_column(String, unique=True)  # LTR-yy########, printed on the letter and fax
    recipient: Mapped[str] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    subject: Mapped[str] = mapped_column(String)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    deliveries: Mapped[list["LetterDelivery"]] = relationship(back_populates="letter", lazy="selectin")


class LetterRelease(Base):
    """An admin approved sending this case's letters. Until this row exists the letters are internal drafts: providers
    and members cannot see them or the outcome, and nothing is faxed. Append-only."""

    __tablename__ = "letter_releases"
    case_id: Mapped[uuid.UUID] = mapped_column(UUID, ForeignKey("cases.id"), primary_key=True)
    released_by: Mapped[uuid.UUID] = _fk("users")
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)

    releaser: Mapped[User] = relationship(lazy="selectin")


class LetterDelivery(Base):
    """Outbox row: written in the decision transaction, sent later by the dispatcher. 'sent' is final."""

    __tablename__ = "letter_deliveries"
    id: Mapped[uuid.UUID] = _pk()
    letter_id: Mapped[uuid.UUID] = _fk("letters", index=True)
    channel: Mapped[str] = mapped_column(String)
    recipient_npi: Mapped[str] = mapped_column(String(10))
    destination: Mapped[str | None] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    provider_reference: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    letter: Mapped[Letter] = relationship(back_populates="deliveries")


class AuditEvent(Base):
    """Append-only (enforced by DB triggers). One row per state change, written in the same transaction."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    case_id: Mapped[uuid.UUID] = _fk("cases", index=True)
    actor_user_id: Mapped[uuid.UUID | None] = _fk("users", nullable=True)  # empty only for a public applicant
    actor_role: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    from_status: Mapped[str | None] = mapped_column(String)
    to_status: Mapped[str] = mapped_column(String)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    tracking_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RegistryEvent(Base):
    """Append-only record of registry changes: who added or verified which facility, physician, member, enrollment."""

    __tablename__ = "registry_events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_user_id: Mapped[uuid.UUID] = _fk("users")
    actor_role: Mapped[str] = mapped_column(String)
    action: Mapped[str] = mapped_column(String)
    entity_type: Mapped[str] = mapped_column(String)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID)
    facility_id: Mapped[uuid.UUID | None] = _fk("facilities", nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    tracking_id: Mapped[uuid.UUID | None] = mapped_column(UUID)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FacilityRequest(Base):
    """Someone asking to join as a facility. Nothing exists until an admin approves."""

    __tablename__ = "facility_requests"
    id: Mapped[uuid.UUID] = _pk()
    name: Mapped[str] = mapped_column(String)
    npi: Mapped[str] = mapped_column(String)
    facility_type: Mapped[str] = mapped_column(String)
    state: Mapped[str] = mapped_column(String)
    timezone: Mapped[str] = mapped_column(String)
    staff_display_name: Mapped[str] = mapped_column(String)
    username: Mapped[str | None] = mapped_column(String)
    password_hash: Mapped[str | None] = mapped_column(String)
    requester_name: Mapped[str | None] = mapped_column(String)
    enrollments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String, server_default="awaiting_admin")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(String)
    facility_id: Mapped[uuid.UUID | None] = mapped_column(UUID, ForeignKey("facilities.id"))


class SubmissionAttempt(Base):
    """Every case-creation attempt, accepted or rejected, keyed by the tracking id the caller was given.

    This is what support searches when a provider says "my submission didn't go through". No clinical note inside.
    """

    __tablename__ = "submission_attempts"
    id: Mapped[uuid.UUID] = _pk()
    tracking_id: Mapped[uuid.UUID] = mapped_column(UUID, unique=True)
    user_id: Mapped[uuid.UUID] = _fk("users")
    facility_id: Mapped[uuid.UUID | None] = _fk("facilities", nullable=True, index=True)
    outcome: Mapped[str] = mapped_column(String)
    case_id: Mapped[uuid.UUID | None] = _fk("cases", nullable=True)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    payload_hash: Mapped[str | None] = mapped_column(String)
    idempotency_key: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
