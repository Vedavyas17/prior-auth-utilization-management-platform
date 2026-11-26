"""Registry: adding facilities, physicians and members, and recording enrollment / coverage.

Who may do what (the point of this module):
  * PHYSICIANS  facility staff request a new physician WITH their Medicare Part A / B details. The request goes
                awaiting_facility -> (the facility approves) awaiting_admin -> (admin approves) approved. Only then
                can the physician be the rendering physician on a case; until then the enrollment details stay
                'pending'. Admin approval is what makes the enrollment 'approved'.
  * MEMBERS     facility staff add a member WITH their coverage and name who approves them: the facility itself or one
                of its approved physicians. Usable immediately; there is no admin step.
  * admin       does everything for ANY facility (physicians are approved at once), registers facilities with a first
                staff login, links existing physicians / members and records enrollments and coverage.
Every change writes an append-only registry_events row in the same transaction.
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.constants import MAX_OPEN_FACILITY_REQUESTS
from app.errors import ConflictError, ErrorCode, ErrorDetail, NotFoundError, ValidationFailedError
from app.models import (
    Case,
    CaseMetadata,
    Coverage,
    Facility,
    FacilityPatient,
    FacilityPhysician,
    FacilityRequest,
    Member,
    OfficeStaff,
    Physician,
    ProviderEnrollment,
    RegistryEvent,
    Requester,
    User,
)
from app.models.enums import CaseStatus, Role
from app.schemas import registry as s
from app.security.passwords import hash_password
from app.security.principal import Principal


def _address(*parts) -> str | None:
    return ", ".join(p for p in parts if p) or None


def _in_force(e: ProviderEnrollment, today: date) -> bool:
    return e.status == "approved" and e.effective_date <= today and (e.end_date is None or e.end_date >= today)


class RegistryService:
    def __init__(self, session: Session, clock: Clock):
        self.session, self.clock = session, clock

    # ------------------------------------------------------------------ audit
    def _event(
        self,
        actor: Principal | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        facility_id,
        tracking_id,
        **details: Any,
    ) -> None:
        self.session.add(
            RegistryEvent(
                actor_user_id=actor.user_id if actor else None,
                actor_role=actor.role.value if actor else "applicant",
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                facility_id=facility_id,
                details=details,
                tracking_id=tracking_id,
                occurred_at=self.clock.now(),
            )
        )

    def _facility(self, facility_id: uuid.UUID) -> Facility:
        facility = self.session.get(Facility, facility_id)
        if facility is None:
            raise NotFoundError("Facility not found.")
        return facility

    # ------------------------------------------------------------------ members
    def _approver_label(self, facility_id: uuid.UUID, kind: str, physician_id) -> str:
        if kind == "physician" and physician_id:
            p = self.session.get(Physician, physician_id)
            return p.full_name if p else "a physician"
        return self._facility(facility_id).name

    def add_member(
        self,
        actor: Principal,
        facility_id: uuid.UUID,
        data: s.MemberIn,
        tracking_id,
        coverage: s.CoverageIn | None = None,
        approved_by: s.ApprovedByIn | None = None,
    ) -> tuple[Member, bool]:
        """Returns (member, created). Staff may only CREATE: a number that already exists is refused, so nobody can
        attach themselves to someone else's patient. Admin may link an existing member when the identity details
        match. A staff-added member is approved by the facility or by one of its approved physicians (recorded)."""
        self._facility(facility_id)
        approved_by = approved_by or s.ApprovedByIn()
        if approved_by.kind == "physician":
            link = self.session.get(FacilityPhysician, (facility_id, approved_by.physician_id))
            if link is None or link.approval_status != "approved":
                raise ValidationFailedError(
                    "The request was rejected.",
                    details=[
                        ErrorDetail(
                            code=ErrorCode.VALIDATION_FAILED,
                            field="approved_by",
                            message="Choose an approved physician of your facility, or approve as the facility.",
                        )
                    ],
                )
        existing = self.session.scalar(select(Member).where(Member.member_number == data.member_number))
        if existing is not None:
            if actor.role is not Role.ADMIN:
                raise ConflictError(
                    "That member number is already registered. If this patient is yours, ask the plan's operations "
                    "team to link them to your facility.",
                    code=ErrorCode.MEMBER_NUMBER_UNAVAILABLE,
                )
            same = (
                existing.first_name.casefold() == data.first_name.casefold()
                and existing.last_name.casefold() == data.last_name.casefold()
                and existing.date_of_birth == data.date_of_birth
            )
            if not same:
                raise ConflictError(
                    "A member with this number exists but the name or date of birth does not match our record.",
                    code=ErrorCode.MEMBER_DETAILS_MISMATCH,
                )
            if self.session.get(FacilityPatient, (facility_id, existing.id)) is None:
                self.session.add(
                    FacilityPatient(
                        facility_id=facility_id,
                        member_id=existing.id,
                        approved_by_kind="facility",
                        approved_by_user_id=actor.user_id,
                        approved_at=self.clock.now(),
                    )
                )
                self.session.flush()
                self._event(actor, "member_linked", "member", existing.id, facility_id, tracking_id)
            return existing, False

        member = Member(
            id=uuid.uuid4(),
            member_number=data.member_number,
            first_name=data.first_name,
            middle_name=data.middle_name,
            last_name=data.last_name,
            date_of_birth=data.date_of_birth,
            gender=data.gender,
            address_line1=data.address_line1,
            city=data.city,
            state=data.state,
            postal_code=data.postal_code,
        )
        self.session.add(member)
        self.session.flush()
        self.session.add(
            FacilityPatient(
                facility_id=facility_id,
                member_id=member.id,
                approved_by_kind=approved_by.kind,
                approved_by_physician_id=approved_by.physician_id,
                approved_by_user_id=actor.user_id,
                approved_at=self.clock.now(),
            )
        )
        if coverage:
            self.session.add(
                Coverage(
                    member_id=member.id,
                    plan_name=coverage.plan_name,
                    start_date=coverage.start_date,
                    end_date=coverage.end_date,
                )
            )
        self.session.flush()
        self._event(
            actor,
            "member_added",
            "member",
            member.id,
            facility_id,
            tracking_id,
            with_coverage=bool(coverage),
            approved_by=self._approver_label(facility_id, approved_by.kind, approved_by.physician_id),
        )
        return member, True

    def add_coverage(self, actor: Principal, member_id: uuid.UUID, data: s.CoverageIn, tracking_id) -> Coverage:
        member = self.session.get(Member, member_id)
        if member is None:
            raise NotFoundError("Member not found.")
        cov = Coverage(
            member_id=member_id, plan_name=data.plan_name, start_date=data.start_date, end_date=data.end_date
        )
        self.session.add(cov)
        self.session.flush()
        self._event(
            actor,
            "coverage_added",
            "coverage",
            cov.id,
            None,
            tracking_id,
            member_id=str(member_id),
            plan=data.plan_name,
        )
        return cov

    def add_coverage_for_facility(
        self, actor: Principal, member_id: uuid.UUID, data: s.CoverageIn, tracking_id
    ) -> tuple[Member, Coverage]:
        """Facility staff record coverage for a member of THEIR facility (e.g. one added without any).

        A member who is not linked to the caller's facility is "not found". The new period may not overlap coverage
        already on file, so staff can fill a gap but cannot rewrite or shadow existing coverage."""
        member = self.session.scalar(
            select(Member)
            .join(FacilityPatient, FacilityPatient.member_id == Member.id)
            .where(Member.id == member_id, FacilityPatient.facility_id == actor.facility_id)
        )
        if member is None:
            raise NotFoundError("Member not found.")
        for c in self.session.scalars(select(Coverage).where(Coverage.member_id == member_id)):
            if c.start_date <= (data.end_date or date.max) and (c.end_date is None or c.end_date >= data.start_date):
                raise ConflictError(
                    f"{member.full_name} already has coverage on file that overlaps these dates "
                    f"({c.start_date} to {c.end_date or 'open'}).",
                    code=ErrorCode.COVERAGE_ALREADY_ON_FILE,
                )
        cov = self.add_coverage(actor, member_id, data, tracking_id)
        return member, cov

    # ------------------------------------------------------------------ physicians
    def add_physician(
        self,
        actor: Principal,
        facility_id: uuid.UUID,
        data: s.PhysicianIn,
        tracking_id,
        enrollments: list | None = None,
    ) -> Physician:
        """Admin: approved at once, enrollments as given. Staff: a REQUEST (awaiting_facility) whose Medicare details
        are stored as 'pending' until the admin approves."""
        self._facility(facility_id)
        is_admin = actor.role is Role.ADMIN
        if self.session.scalar(select(Physician.id).where(Physician.npi == data.npi)):
            raise ConflictError(
                "A physician with this NPI is already registered. Ask the plan's operations team to add them "
                "to your facility."
                if not is_admin
                else "A physician with this NPI is already registered. Use 'link existing physician' instead.",
                code=ErrorCode.NPI_ALREADY_REGISTERED,
                details=[
                    ErrorDetail(
                        code=ErrorCode.NPI_ALREADY_REGISTERED, field="npi", message="This NPI is already registered."
                    )
                ],
            )
        physician = Physician(
            id=uuid.uuid4(),
            first_name=data.first_name,
            last_name=data.last_name,
            npi=data.npi,
            specialty=data.specialty,
            state=data.state,
            fax_number=data.fax_number,
            phone=data.phone,
            address_line1=data.address_line1,
            city=data.city,
            postal_code=data.postal_code,
        )
        self.session.add(physician)
        self.session.flush()
        now = self.clock.now()
        self.session.add(
            FacilityPhysician(
                facility_id=facility_id,
                physician_id=physician.id,
                approval_status="approved" if is_admin else "awaiting_facility",
                requested_by_user_id=actor.user_id,
                requested_at=now,
                decided_by_user_id=actor.user_id if is_admin else None,
                decided_at=now if is_admin else None,
            )
        )
        for e in enrollments or []:
            status = getattr(e, "status", "pending") if is_admin else "pending"
            self.session.add(self._enrollment(physician_id=physician.id, data=e, status=status))
        self.session.flush()
        self._event(
            actor,
            "physician_added",
            "physician",
            physician.id,
            facility_id,
            tracking_id,
            enrollments=len(enrollments or []),
            parts=sorted(e.part_type.value for e in enrollments or []),
            approval="approved" if is_admin else "awaiting_facility",
        )
        return physician

    def _request(self, facility_id: uuid.UUID, physician_id: uuid.UUID) -> FacilityPhysician:
        link = self.session.get(FacilityPhysician, (facility_id, physician_id))
        if link is None:
            raise NotFoundError("Physician not found.")
        return link

    def facility_approve_physician(
        self, actor: Principal, facility_id: uuid.UUID, physician_id: uuid.UUID, tracking_id
    ) -> FacilityPhysician:
        """Step 1 of 2: the facility confirms the physician belongs to it. The request then goes to admin."""
        link = self._request(facility_id, physician_id)
        if link.approval_status != "awaiting_facility":
            raise ConflictError(
                f"This physician is '{link.approval_status.replace('_', ' ')}', so it cannot be approved by the "
                "facility now.",
                code=ErrorCode.INVALID_APPROVAL_STATE,
            )
        link.approval_status = "awaiting_admin"
        link.facility_approved_by_user_id = actor.user_id
        link.facility_approved_at = self.clock.now()
        self.session.flush()
        self._event(actor, "physician_facility_approved", "physician", physician_id, facility_id, tracking_id)
        return link

    def admin_decide_physician(
        self,
        actor: Principal,
        facility_id: uuid.UUID,
        physician_id: uuid.UUID,
        tracking_id,
        *,
        approve: bool,
        reason: str | None = None,
    ) -> FacilityPhysician:
        """Step 2 of 2 (admin only): approving also approves the physician's pending Medicare enrollments."""
        link = self._request(facility_id, physician_id)
        if link.approval_status != "awaiting_admin":
            waiting = (
                " It is still waiting for the facility to approve it first."
                if link.approval_status == "awaiting_facility"
                else ""
            )
            raise ConflictError(
                f"This physician is '{link.approval_status.replace('_', ' ')}', "
                f"not waiting for admin approval.{waiting}",
                code=ErrorCode.INVALID_APPROVAL_STATE,
            )
        pending = self.session.scalars(
            select(ProviderEnrollment).where(
                ProviderEnrollment.physician_id == physician_id, ProviderEnrollment.status == "pending"
            )
        ).all()
        for e in pending:
            e.status = "approved" if approve else "revoked"
        link.approval_status = "approved" if approve else "rejected"
        link.rejection_reason = None if approve else reason
        link.decided_by_user_id = actor.user_id
        link.decided_at = self.clock.now()
        self.session.flush()
        self._event(
            actor,
            "physician_approved" if approve else "physician_rejected",
            "physician",
            physician_id,
            facility_id,
            tracking_id,
            enrollments=len(pending),
            **({} if approve else {"reason": reason}),
        )
        return link

    def link_physician(self, actor: Principal, facility_id: uuid.UUID, npi: str, tracking_id) -> Physician:
        self._facility(facility_id)
        physician = self.session.scalar(select(Physician).where(Physician.npi == npi))
        if physician is None:
            raise NotFoundError("No physician with this NPI is registered. Add them as a new physician instead.")
        link = self.session.get(FacilityPhysician, (facility_id, physician.id))
        if link is None:
            self.session.add(
                FacilityPhysician(
                    facility_id=facility_id,
                    physician_id=physician.id,
                    approval_status="approved",
                    decided_by_user_id=actor.user_id,
                    decided_at=self.clock.now(),
                )
            )
            self.session.flush()
            self._event(actor, "physician_linked", "physician", physician.id, facility_id, tracking_id)
        elif link.approval_status != "approved":  # admin overrides a pending or rejected request
            link.approval_status, link.rejection_reason = "approved", None
            link.decided_by_user_id, link.decided_at = actor.user_id, self.clock.now()
            self.session.flush()
            self._event(actor, "physician_linked", "physician", physician.id, facility_id, tracking_id)
        return physician

    # ------------------------------------------------------------------ enrollments
    @staticmethod
    def _enrollment(*, data, facility_id=None, physician_id=None, status: str | None = None) -> ProviderEnrollment:
        return ProviderEnrollment(
            facility_id=facility_id,
            physician_id=physician_id,
            part_type=data.part_type.value,
            enrollment_type="PROVIDER" if facility_id else "PHYSICIAN",
            medicare_id=data.medicare_id,
            ptan=data.ptan,
            mac_name=data.mac_name,
            status=status or data.status,
            effective_date=data.effective_date,
            end_date=data.end_date,
        )

    def add_enrollment(self, actor: Principal, data: s.EnrollmentCreateIn, tracking_id) -> ProviderEnrollment:
        owner = self.session.get(Facility if data.owner_type == "facility" else Physician, data.owner_id)
        if owner is None:
            raise NotFoundError("That facility or physician does not exist.")
        enrollment = self._enrollment(
            data=data,
            facility_id=data.owner_id if data.owner_type == "facility" else None,
            physician_id=data.owner_id if data.owner_type == "physician" else None,
        )
        self.session.add(enrollment)
        self.session.flush()
        self._event(
            actor,
            "enrollment_added",
            "enrollment",
            enrollment.id,
            data.owner_id if data.owner_type == "facility" else None,
            tracking_id,
            owner_type=data.owner_type,
            owner_id=str(data.owner_id),
            part=data.part_type.value,
            status=data.status,
        )
        return enrollment

    # ------------------------------------------------------------------ facilities (admin)
    def username_taken(self, username: str) -> bool:
        return bool(
            self.session.scalar(select(User.id).where(User.username == username))
            or self.session.scalar(
                select(FacilityRequest.id).where(
                    FacilityRequest.username == username, FacilityRequest.status == "awaiting_admin"
                )
            )
        )

    def register_facility(
        self, actor: Principal, data: s.FacilityIn, tracking_id, *, password_hash: str | None = None
    ) -> tuple[Facility, User]:
        if self.session.scalar(select(Facility.id).where(Facility.npi == data.npi)):
            raise ConflictError(
                "A facility with this NPI is already registered.",
                code=ErrorCode.NPI_ALREADY_REGISTERED,
                details=[
                    ErrorDetail(
                        code=ErrorCode.NPI_ALREADY_REGISTERED, field="npi", message="This NPI is already registered."
                    )
                ],
            )
        if password_hash is None and data.staff_password is None:
            raise ValidationFailedError(
                "The request was rejected.",
                details=[
                    ErrorDetail(code=ErrorCode.VALIDATION_FAILED, field="staff_password", message="Choose a password.")
                ],
            )
        if self.session.scalar(select(User.id).where(User.username == data.staff_username)):
            raise ConflictError(
                "That username is already taken.",
                code=ErrorCode.NPI_ALREADY_REGISTERED,
                details=[
                    ErrorDetail(code=ErrorCode.NPI_ALREADY_REGISTERED, field="staff_username", message="Already taken.")
                ],
            )
        facility = Facility(
            id=uuid.uuid4(),
            name=data.name,
            npi=data.npi,
            facility_type=data.facility_type,
            state=data.state.upper(),
            timezone=data.timezone,
            phone=data.phone,
            address_line1=data.address_line1,
            city=data.city,
            postal_code=data.postal_code,
        )
        self.session.add(facility)
        self.session.flush()
        staff = User(
            id=uuid.uuid4(),
            role=Role.PROVIDER_OFFICE.value,
            display_name=data.staff_display_name,
            username=data.staff_username,
            password_hash=password_hash or hash_password(data.staff_password),
        )
        self.session.add(staff)
        self.session.flush()
        self.session.add(OfficeStaff(user_id=staff.id, facility_id=facility.id))
        for e in data.enrollments:
            self.session.add(self._enrollment(facility_id=facility.id, data=e))
        if data.requester:
            r = data.requester
            self.session.add(Requester(facility_id=facility.id, name=r.name, title=r.title, phone=r.phone, fax=r.fax))
        self.session.flush()
        self._event(
            actor,
            "facility_registered",
            "facility",
            facility.id,
            facility.id,
            tracking_id,
            staff_user_id=str(staff.id),
            enrollments=len(data.enrollments),
        )
        return facility, staff

    # ------------------------------------------------------------------ reviewers (admin adds them)
    def list_reviewers(self) -> list[s.ReviewerOut]:
        open_cases = (
            select(CaseMetadata.assigned_reviewer_id, func.count().label("n"))
            .join(Case, Case.id == CaseMetadata.case_id)
            .where(CaseMetadata.assigned_reviewer_id.is_not(None), Case.status == CaseStatus.READY_FOR_REVIEW)
            .group_by(CaseMetadata.assigned_reviewer_id)
            .subquery()
        )
        rows = self.session.execute(
            select(User, func.coalesce(open_cases.c.n, 0))
            .outerjoin(open_cases, open_cases.c.assigned_reviewer_id == User.id)
            .where(User.role == Role.REVIEWER.value)
            .order_by(User.display_name)
        ).all()
        return [
            s.ReviewerOut(
                id=u.id,
                display_name=u.display_name,
                username=u.username,
                email=u.email,
                is_active=u.is_active,
                open_cases=n,
                created_at=u.created_at,
            )
            for u, n in rows
        ]

    def add_reviewer(self, actor: Principal, data: s.ReviewerIn, tracking_id) -> User:
        """An admin adds a reviewer login. Usernames and email addresses are unique across every kind of login."""
        if self.session.scalar(select(User.id).where(User.username == data.username)):
            raise ConflictError(
                "That username is already taken.",
                code=ErrorCode.USERNAME_UNAVAILABLE,
                details=[ErrorDetail(code=ErrorCode.USERNAME_UNAVAILABLE, field="username", message="Already taken.")],
            )
        if data.email and self.session.scalar(select(User.id).where(func.lower(User.email) == data.email)):
            raise ConflictError(
                "That email address is already used by another login.",
                code=ErrorCode.EMAIL_UNAVAILABLE,
                details=[ErrorDetail(code=ErrorCode.EMAIL_UNAVAILABLE, field="email", message="Already used.")],
            )
        reviewer = User(
            id=uuid.uuid4(),
            role=Role.REVIEWER.value,
            display_name=data.display_name,
            username=data.username,
            email=data.email,
            password_hash=hash_password(data.password),
        )
        self.session.add(reviewer)
        self.session.flush()
        self._event(actor, "reviewer_added", "user", reviewer.id, None, tracking_id, username=data.username)
        return reviewer

    # ------------------------------------------------------------------ facility requests (admin permission)
    def submit_facility_request(self, data: s.FacilityRequestIn, tracking_id) -> FacilityRequest:
        """Public. Creates ONLY a request: no facility, login or enrollment exists until an admin approves."""
        clash = self.session.scalar(select(Facility.id).where(Facility.npi == data.npi)) or self.session.scalar(
            select(FacilityRequest.id).where(
                FacilityRequest.npi == data.npi, FacilityRequest.status == "awaiting_admin"
            )
        )
        open_count = self.session.scalar(
            select(func.count()).select_from(FacilityRequest).where(FacilityRequest.status == "awaiting_admin")
        )
        if clash or self.username_taken(data.username) or (open_count or 0) >= MAX_OPEN_FACILITY_REQUESTS:
            raise ConflictError(
                "A provider or an open request with this NPI already exists, or requests are paused. "
                "Please contact the plan's operations team.",
                code=ErrorCode.FACILITY_REQUEST_EXISTS,
            )
        req = FacilityRequest(
            id=uuid.uuid4(),
            name=data.name,
            npi=data.npi,
            facility_type=data.facility_type,
            state=data.state,
            timezone=data.timezone,
            staff_display_name=data.staff_display_name,
            username=data.username,
            password_hash=hash_password(data.password),
            requester_name=data.requester_name,
            enrollments=[e.model_dump(mode="json") for e in data.enrollments],
            status="awaiting_admin",
            submitted_at=self.clock.now(),
        )
        self.session.add(req)
        self.session.flush()
        self._event(
            None,
            "facility_requested",
            "facility_request",
            req.id,
            None,
            tracking_id,
            name=data.name,
            parts=sorted(e.part_type.value for e in data.enrollments),
        )
        return req

    def decide_facility_request(
        self, actor: Principal, request_id: uuid.UUID, tracking_id, *, approve: bool, reason: str | None = None
    ) -> tuple[FacilityRequest, Facility | None, User | None]:
        req = self.session.get(FacilityRequest, request_id)
        if req is None:
            raise NotFoundError("Facility request not found.")
        if req.status != "awaiting_admin":
            raise ConflictError(
                f"This request is already '{req.status}'.",
                code=ErrorCode.INVALID_APPROVAL_STATE,
            )
        facility = staff = None
        if approve:
            payload = s.FacilityIn(
                name=req.name,
                npi=req.npi,
                facility_type=req.facility_type,
                state=req.state,
                timezone=req.timezone,
                staff_display_name=req.staff_display_name,
                staff_username=req.username,
                enrollments=[s.EnrollmentIn(**e, status="approved") for e in req.enrollments],
                requester=s.RequesterIn(name=req.requester_name) if req.requester_name else None,
            )
            facility, staff = self.register_facility(actor, payload, tracking_id, password_hash=req.password_hash)
            req.facility_id = facility.id
        req.status = "approved" if approve else "rejected"
        req.rejection_reason = None if approve else reason
        req.decided_by_user_id = actor.user_id
        req.decided_at = self.clock.now()
        self.session.flush()
        self._event(
            actor,
            "facility_request_approved" if approve else "facility_request_rejected",
            "facility_request",
            req.id,
            facility.id if facility else None,
            tracking_id,
            **({} if approve else {"reason": reason}),
        )
        return req, facility, staff

    @staticmethod
    def request_out(r: FacilityRequest) -> s.FacilityRequestOut:
        return s.FacilityRequestOut(
            id=r.id,
            name=r.name,
            npi=r.npi,
            facility_type=r.facility_type,
            state=r.state,
            timezone=r.timezone,
            staff_display_name=r.staff_display_name,
            username=r.username,
            requester_name=r.requester_name,
            enrollments=r.enrollments,
            status=r.status,
            submitted_at=r.submitted_at,
            rejection_reason=r.rejection_reason,
        )

    def facility_requests(self, status: str | None = "awaiting_admin") -> list[s.FacilityRequestOut]:
        stmt = select(FacilityRequest).order_by(FacilityRequest.submitted_at)
        if status:
            stmt = stmt.where(FacilityRequest.status == status)
        return [self.request_out(r) for r in self.session.scalars(stmt)]

    # ------------------------------------------------------------------ admin drill-downs: one facility / member
    @staticmethod
    def _has_case(facility_id: uuid.UUID | None = None):
        """SQL condition: this member has at least one case (at `facility_id`, if given).

        Admins only see a member once a case exists for them; until then the member is known to the facility alone.
        """
        cond = [CaseMetadata.member_id == Member.id]
        if facility_id is not None:
            cond.append(CaseMetadata.facility_id == facility_id)
        return select(CaseMetadata.case_id).where(*cond).exists()

    def facility_detail(self, facility_id: uuid.UUID, today: date) -> s.FacilityDetailOut:
        f = self._facility(facility_id)
        physicians = self.session.scalars(
            select(Physician)
            .join(FacilityPhysician, FacilityPhysician.physician_id == Physician.id)
            .where(FacilityPhysician.facility_id == facility_id)
            .order_by(Physician.last_name)
        ).all()
        members = self.session.scalars(
            select(Member)
            .join(FacilityPatient, FacilityPatient.member_id == Member.id)
            .where(FacilityPatient.facility_id == facility_id, self._has_case(facility_id))
            .order_by(Member.last_name, Member.first_name)
        ).all()
        cases = (
            self.session.scalar(
                select(func.count()).select_from(CaseMetadata).where(CaseMetadata.facility_id == facility_id)
            )
            or 0
        )
        return s.FacilityDetailOut(
            facility=self.facility_out(f, today),
            physicians=[self.physician_out(p, today, admin=True, facility_id=facility_id) for p in physicians],
            members=[self.member_out(m, today, admin=True, facility_id=facility_id) for m in members],
            case_count=cases,
        )

    def member_detail(self, member_id: uuid.UUID, today: date) -> s.MemberDetailOut:
        m = self.session.get(Member, member_id)
        if m is None or not self.session.scalar(select(Member.id).where(Member.id == member_id, self._has_case())):
            raise NotFoundError("Member not found.")
        covs = self.session.scalars(
            select(Coverage).where(Coverage.member_id == m.id).order_by(Coverage.start_date.desc())
        ).all()
        links = self.session.execute(
            select(FacilityPatient, Facility)
            .join(Facility, Facility.id == FacilityPatient.facility_id)
            .where(FacilityPatient.member_id == m.id)
            .order_by(Facility.name)
        ).all()
        cases = self.session.execute(
            select(Case, Facility.name)
            .join(CaseMetadata, CaseMetadata.case_id == Case.id)
            .join(Facility, Facility.id == CaseMetadata.facility_id)
            .where(CaseMetadata.member_id == m.id)
            .order_by(Case.case_number.desc())
        ).all()
        return s.MemberDetailOut(
            member=self.member_out(m, today, admin=True),
            coverages=[
                s.CoverageOut(plan_name=c.plan_name, start_date=c.start_date, end_date=c.end_date) for c in covs
            ],
            facilities=[
                s.MemberFacilityOut(
                    facility_name=f.name,
                    approved_by=self._approver_label(f.id, link.approved_by_kind, link.approved_by_physician_id),
                    approved_at=link.approved_at,
                )
                for link, f in links
            ],
            cases=[
                s.MemberCaseOut(
                    id=c.id, case_number=c.case_number, case_name=c.case_name, status=c.status, facility_name=fn
                )
                for c, fn in cases
            ],
        )

    # ------------------------------------------------------------------ read models
    def _parts(self, enrollments, today: date) -> list[str]:
        return sorted({e.part_type for e in enrollments if _in_force(e, today)})

    def physician_out(self, p: Physician, today: date, *, admin: bool, facility_id=None) -> s.PhysicianOut:
        """`facility_id` = the viewing facility: adds the approval state of THIS facility's request."""
        enrollments = self.session.scalars(
            select(ProviderEnrollment).where(ProviderEnrollment.physician_id == p.id)
        ).all()
        parts = self._parts(enrollments, today)
        link = self.session.get(FacilityPhysician, (facility_id, p.id)) if facility_id else None
        status = link.approval_status if link else "approved"
        facilities = (
            self.session.scalars(
                select(Facility.name)
                .join(FacilityPhysician, FacilityPhysician.facility_id == Facility.id)
                .where(FacilityPhysician.physician_id == p.id, FacilityPhysician.approval_status == "approved")
            ).all()
            if admin
            else []
        )
        return s.PhysicianOut(
            id=p.id,
            name=p.full_name,
            npi=p.npi,
            specialty=p.specialty,
            state=p.state,
            fax_number=p.fax_number,
            phone=p.phone,
            address=_address(p.address_line1, p.city, p.state, p.postal_code),
            parts=parts if status == "approved" else [],
            verified=bool(parts) and status == "approved",
            approval_status=status,
            rejection_reason=link.rejection_reason if link else None,
            facilities=list(facilities),
            enrollments=[
                s.EnrollmentOut(
                    id=e.id,
                    part_type=e.part_type,
                    status=e.status,
                    mac_name=e.mac_name,
                    medicare_id=e.medicare_id,
                    ptan=e.ptan,
                    effective_date=e.effective_date,
                    end_date=e.end_date,
                    in_force=_in_force(e, today),
                )
                for e in enrollments
            ],
        )

    def member_out(self, m: Member, today: date, *, admin: bool, facility_id=None) -> s.MemberOut:
        covs = self.session.scalars(select(Coverage).where(Coverage.member_id == m.id)).all()
        active = next((c for c in covs if c.start_date <= today and (c.end_date is None or c.end_date >= today)), None)
        facilities = (
            self.session.scalars(
                select(Facility.name)
                .join(FacilityPatient, FacilityPatient.facility_id == Facility.id)
                .where(FacilityPatient.member_id == m.id)
            ).all()
            if admin
            else []
        )
        link = self.session.get(FacilityPatient, (facility_id, m.id)) if facility_id else None
        return s.MemberOut(
            approved_by=self._approver_label(facility_id, link.approved_by_kind, link.approved_by_physician_id)
            if link
            else None,
            id=m.id,
            member_number=m.member_number,
            name=m.full_name,
            date_of_birth=m.date_of_birth,
            coverage_in_force=active is not None,
            coverage_starts=None if active else min((c.start_date for c in covs if c.start_date > today), default=None),
            plan_name=active.plan_name if active else None,
            gender=m.gender,
            address=_address(m.address_line1, m.city, m.state, m.postal_code),
            facilities=list(facilities),
        )

    def facility_out(self, f: Facility, today: date) -> s.FacilityOut:
        enrollments = self.session.scalars(
            select(ProviderEnrollment).where(ProviderEnrollment.facility_id == f.id)
        ).all()
        parts = self._parts(enrollments, today)
        staff = self.session.scalars(
            select(User.display_name)
            .join(OfficeStaff, OfficeStaff.user_id == User.id)
            .where(OfficeStaff.facility_id == f.id)
        ).all()
        return s.FacilityOut(
            id=f.id,
            name=f.name,
            npi=f.npi,
            facility_type=f.facility_type,
            state=f.state,
            timezone=f.timezone,
            phone=f.phone,
            address=_address(f.address_line1, f.city, f.state, f.postal_code),
            parts=parts,
            verified=bool(parts),
            physician_count=self.session.scalar(
                select(func.count())
                .select_from(FacilityPhysician)
                .where(FacilityPhysician.facility_id == f.id, FacilityPhysician.approval_status == "approved")
            )
            or 0,
            member_count=self.session.scalar(
                select(func.count())
                .select_from(FacilityPatient)
                .join(Member, Member.id == FacilityPatient.member_id)
                .where(FacilityPatient.facility_id == f.id, self._has_case(f.id))
            )
            or 0,
            staff=list(staff),
        )

    def physician_approvals(self, today: date) -> list[s.PhysicianApprovalOut]:
        """Requests the facility has approved and that now wait for the admin (oldest first)."""
        rows = self.session.execute(
            select(FacilityPhysician, Facility, Physician)
            .join(Facility, Facility.id == FacilityPhysician.facility_id)
            .join(Physician, Physician.id == FacilityPhysician.physician_id)
            .where(FacilityPhysician.approval_status == "awaiting_admin")
            .order_by(FacilityPhysician.facility_approved_at)
        ).all()

        def who(user_id):
            u = self.session.get(User, user_id) if user_id else None
            return u.display_name if u else None

        return [
            s.PhysicianApprovalOut(
                facility_id=f.id,
                facility_name=f.name,
                requested_by=who(link.requested_by_user_id),
                requested_at=link.requested_at,
                facility_approved_by=who(link.facility_approved_by_user_id),
                facility_approved_at=link.facility_approved_at,
                physician=self.physician_out(p, today, admin=True, facility_id=f.id),
            )
            for link, f, p in rows
        ]

    def verification_queue(self, today: date, limit: int = 50) -> s.VerificationQueueOut:
        facilities = [
            self.facility_out(f, today) for f in self.session.scalars(select(Facility).order_by(Facility.name))
        ]
        # requests still moving through approval are listed under physician_approvals, not here
        physicians = [
            self.physician_out(p, today, admin=True)
            for p in self.session.scalars(
                select(Physician)
                .where(
                    select(FacilityPhysician.physician_id)
                    .where(
                        FacilityPhysician.physician_id == Physician.id, FacilityPhysician.approval_status == "approved"
                    )
                    .exists()
                )
                .order_by(Physician.last_name)
            )
        ]
        members = [
            self.member_out(m, today, admin=True)
            for m in self.session.scalars(select(Member).where(self._has_case()).order_by(Member.last_name))
        ]
        return s.VerificationQueueOut(
            facility_requests=self.facility_requests(),
            physician_approvals=self.physician_approvals(today),
            facilities=[f for f in facilities if not f.verified][:limit],
            physicians=[p for p in physicians if not p.verified][:limit],
            members=[m for m in members if not m.coverage_in_force][:limit],
        )

    def search_members(self, q: str, today: date, limit: int, offset: int) -> list[s.MemberOut]:
        stmt = (
            select(Member)
            .where(self._has_case())
            .order_by(Member.last_name, Member.first_name)
            .limit(limit)
            .offset(offset)
        )
        if q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(Member.member_number.ilike(like), Member.first_name.ilike(like), Member.last_name.ilike(like))
            )
        return [self.member_out(m, today, admin=True) for m in self.session.scalars(stmt)]

    def search_physicians(self, q: str, today: date, limit: int, offset: int) -> list[s.PhysicianOut]:
        stmt = select(Physician).order_by(Physician.last_name).limit(limit).offset(offset)
        if q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(Physician.npi.ilike(like), Physician.first_name.ilike(like), Physician.last_name.ilike(like))
            )
        return [self.physician_out(p, today, admin=True) for p in self.session.scalars(stmt)]

    def validate_or_raise(self, errors: list[ErrorDetail]) -> None:
        if errors:
            raise ValidationFailedError("The request was rejected.", details=errors)
