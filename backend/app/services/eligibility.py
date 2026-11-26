"""Wizard steps 1 and 2. Every check, passing or failing, is stored: support can see exactly what a provider saw,
and case creation later proves the steps were done by requiring a passing, unused check id."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.domain import eligibility_rules as rules
from app.domain.submission_rules import date_of_service_errors
from app.errors import ErrorCode, ErrorDetail
from app.models import (
    Coverage,
    EligibilityCheck,
    Facility,
    FacilityPatient,
    FacilityPhysician,
    Member,
    Physician,
    ProviderEnrollment,
)
from app.models.enums import EligibilityKind
from app.schemas.provider import (
    EnrollmentOut,
    EntityEligibilityOut,
    MemberEligibilityIn,
    MemberEligibilityOut,
    MemberSummary,
    ProviderEligibilityIn,
    ProviderEligibilityOut,
)
from app.security.principal import Principal
from app.services import resubmission


def _enrollment_facts(rows) -> tuple[rules.EnrollmentFacts, ...]:
    return tuple(
        rules.EnrollmentFacts(r.id, r.part_type, r.status, r.effective_date, r.end_date, r.mac_name, r.medicare_id)
        for r in rows
    )


def _entity_out(facts: rules.EntityFacts, verdict: rules.EntityVerdict) -> EntityEligibilityOut:
    e = verdict.enrollment
    return EntityEligibilityOut(
        npi=facts.npi,
        name=facts.name,
        found=facts.found and not facts.mismatch_with_caller,
        eligible=verdict.eligible,
        required_part_type=verdict.required_part.value,
        enrollment=EnrollmentOut(
            part_type=e.part_type,
            status=e.status,
            mac_name=e.mac_name,
            medicare_id=e.medicare_id,
            effective_date=e.effective_date,
            end_date=e.end_date,
        )
        if e
        else None,
        reasons=verdict.reasons,
    )


class EligibilityService:
    def __init__(self, session: Session, settings: Settings, clock: Clock):
        self.session, self.settings, self.clock = session, settings, clock

    # ---------------------------------------------------------------- step 1
    def check_provider(
        self, principal: Principal, payload: ProviderEligibilityIn, tracking_id: uuid.UUID
    ) -> ProviderEligibilityOut:
        facility = self.session.get(Facility, principal.facility_id)
        today = self.clock.today_in(facility.timezone)
        dos_reasons = date_of_service_errors(
            payload.date_of_service, today, self.settings, allow_past=payload.previous_utn is not None
        ) + rules.place_part_errors(payload.part_type, payload.place_of_service)

        fac_npi, phys_npi = payload.facility_npi.strip(), payload.physician_npi.strip()
        fac_enrollments = self.session.scalars(
            select(ProviderEnrollment).where(ProviderEnrollment.facility_id == facility.id)
        ).all()
        fac_facts = rules.EntityFacts(
            kind="facility",
            npi=fac_npi,
            found=True,
            name=facility.name,
            is_active=facility.is_active,
            enrollments=_enrollment_facts(fac_enrollments),
            facility_name=facility.name,
            mismatch_with_caller=fac_npi != facility.npi,
            id=facility.id,
        )
        if fac_facts.mismatch_with_caller:  # never reveal who else's NPI this might be
            fac_facts = rules.EntityFacts(kind="facility", npi=fac_npi, found=False, mismatch_with_caller=True)

        physician = self.session.scalar(select(Physician).where(Physician.npi == phys_npi))
        if physician is None:
            phys_facts = rules.EntityFacts(kind="physician", npi=phys_npi)
            phys_enrollments = []
        else:
            phys_enrollments = self.session.scalars(
                select(ProviderEnrollment).where(ProviderEnrollment.physician_id == physician.id)
            ).all()
            link = self.session.get(FacilityPhysician, (facility.id, physician.id))
            if link is not None:
                phys_facts = rules.EntityFacts(
                    kind="physician",
                    npi=phys_npi,
                    found=True,
                    name=physician.full_name,
                    is_active=physician.is_active,
                    enrollments=_enrollment_facts(phys_enrollments),
                    facility_name=facility.name,
                    approval_status=link.approval_status,
                    id=physician.id,
                )
            else:  # real physician, but not of this facility: reveal nothing about them
                phys_facts = rules.EntityFacts(
                    kind="physician", npi=phys_npi, found=True, affiliated=False, facility_name=facility.name
                )

        if payload.previous_utn is not None:  # a resubmission: same physician, fixed date, UTN still usable
            _, problems = resubmission.resolve(
                self.session,
                self.settings,
                facility,
                payload.previous_utn,
                today,
                physician_id=physician.id if physician else None,
                date_of_service=payload.date_of_service,
            )
            dos_reasons += problems

        fac_verdict = rules.evaluate_entity(fac_facts, payload.part_type, payload.date_of_service)
        phys_verdict = rules.evaluate_entity(phys_facts, payload.part_type, payload.date_of_service)
        eligible = fac_verdict.eligible and phys_verdict.eligible and not dos_reasons

        check_id = uuid.uuid4()
        out = ProviderEligibilityOut(
            check_id=check_id,
            eligible=eligible,
            date_of_service=payload.date_of_service,
            part_type=payload.part_type.value,
            place_of_service=payload.place_of_service.value,
            facility=_entity_out(fac_facts, fac_verdict),
            physician=_entity_out(phys_facts, phys_verdict),
            reasons=dos_reasons,
        )
        self.session.add(
            EligibilityCheck(
                id=check_id,
                kind=EligibilityKind.PROVIDER,
                performed_by=principal.user_id,
                facility_id=facility.id,
                date_of_service=payload.date_of_service,
                place_of_service=payload.place_of_service.value,
                part_type=payload.part_type.value,
                physician_id=physician.id if physician and phys_facts.id else None,
                facility_enrollment_id=fac_verdict.enrollment.id if fac_verdict.enrollment else None,
                physician_enrollment_id=phys_verdict.enrollment.id if phys_verdict.enrollment else None,
                eligible=eligible,
                request=payload.model_dump(mode="json"),
                result=out.model_dump(mode="json"),
                tracking_id=tracking_id,
                created_at=self.clock.now(),
            )
        )
        self.session.flush()
        return out

    # ---------------------------------------------------------------- step 2
    def check_member(
        self, principal: Principal, payload: MemberEligibilityIn, tracking_id: uuid.UUID
    ) -> MemberEligibilityOut:
        facility = self.session.get(Facility, principal.facility_id)
        today = self.clock.today_in(facility.timezone)
        reasons = date_of_service_errors(
            payload.date_of_service, today, self.settings, allow_past=payload.previous_utn is not None
        )

        member = self.session.scalar(
            select(Member)
            .join(FacilityPatient, FacilityPatient.member_id == Member.id)
            .where(Member.member_number == payload.member_number.strip(), FacilityPatient.facility_id == facility.id)
        )
        # Wrong name or date of birth is reported exactly like "no such member": nothing to probe.
        if member and not (
            member.first_name.casefold() == payload.first_name.strip().casefold()
            and member.last_name.casefold() == payload.last_name.strip().casefold()
            and member.date_of_birth == payload.date_of_birth
        ):
            member = None

        if payload.previous_utn is not None:  # a resubmission: same member, fixed date, UTN still usable
            _, problems = resubmission.resolve(
                self.session,
                self.settings,
                facility,
                payload.previous_utn,
                today,
                member_id=member.id if member else None,
                date_of_service=payload.date_of_service,
            )
            reasons += problems

        coverage = None
        if member is None:
            reasons.append(
                ErrorDetail(
                    code=ErrorCode.MEMBER_NOT_FOUND_FOR_FACILITY,
                    field="member_number",
                    message="No member matching this member number, name and date of birth is linked to your facility.",
                    fix="Check all four fields against the patient's card. If they are correct, the patient has not "
                    "been linked to your facility yet; contact your account manager to add the link.",
                )
            )
        else:
            coverage = next(
                (
                    c
                    for c in self.session.scalars(select(Coverage).where(Coverage.member_id == member.id))
                    if c.start_date <= payload.date_of_service
                    and (c.end_date is None or payload.date_of_service <= c.end_date)
                ),
                None,
            )
            if coverage is None:
                reasons.append(
                    ErrorDetail(
                        code=ErrorCode.NO_ACTIVE_COVERAGE,
                        field="date_of_service",
                        message=f"The member has no active coverage on {payload.date_of_service}.",
                        fix="Choose a date of service within the member's coverage period, or confirm the member's "
                        "coverage dates with the plan.",
                    )
                )

        eligible = member is not None and coverage is not None and not reasons
        check_id = uuid.uuid4()
        out = MemberEligibilityOut(
            check_id=check_id,
            eligible=eligible,
            date_of_service=payload.date_of_service,
            member=MemberSummary(
                member_number=member.member_number, name=member.full_name, date_of_birth=member.date_of_birth
            )
            if member
            else None,
            plan_name=coverage.plan_name if coverage else None,
            plan_status=("active" if coverage else "inactive") if member else None,
            coverage_start=coverage.start_date if coverage else None,
            coverage_end=coverage.end_date if coverage else None,
            reasons=reasons,
        )
        self.session.add(
            EligibilityCheck(
                id=check_id,
                kind=EligibilityKind.MEMBER,
                performed_by=principal.user_id,
                facility_id=facility.id,
                date_of_service=payload.date_of_service,
                member_id=member.id if member else None,
                eligible=eligible,
                request=payload.model_dump(mode="json", exclude={"date_of_birth"}),  # no DOB in the stored request
                result=out.model_dump(mode="json"),
                tracking_id=tracking_id,
                created_at=self.clock.now(),
            )
        )
        self.session.flush()
        return out
