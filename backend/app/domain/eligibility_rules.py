"""Eligibility rules for wizard steps 1 (provider + facility) and 2 (member). Pure: facts in, verdict out.

A case is created for ONE Medicare part, chosen by the provider. The facility AND the rendering physician must each
hold an approved enrollment for THAT part on the date of service (a Part B facility or physician cannot open a Part A
case, and vice versa). The place of service must suit the part. Assumption, isolated here so it can be
changed in one place.
"""

from dataclasses import dataclass, field
from datetime import date

from app.domain.codes import npi_is_valid
from app.errors import ErrorCode, ErrorDetail
from app.models.enums import PartType, PlaceOfService

PLACES_BY_PART: dict[PartType, frozenset[PlaceOfService]] = {
    PartType.A: frozenset({PlaceOfService.HOSPITAL_OUTPATIENT}),
    PartType.B: frozenset(
        {PlaceOfService.PHYSICIAN_OFFICE, PlaceOfService.AMBULATORY_SURGERY_CENTER, PlaceOfService.HOME}
    ),
}


def place_part_errors(part: PartType, place: PlaceOfService) -> list[ErrorDetail]:
    if place in PLACES_BY_PART[part]:
        return []
    allowed = ", ".join(sorted(p.value.replace("_", " ") for p in PLACES_BY_PART[part]))
    return [
        ErrorDetail(
            code=ErrorCode.PLACE_PART_MISMATCH,
            field="place_of_service",
            message=f"A Part {part.value} case cannot be performed at '{place.value.replace('_', ' ')}'.",
            fix=f"For Part {part.value} choose: {allowed}. Or change the Medicare part.",
        )
    ]


@dataclass(frozen=True)
class EnrollmentFacts:
    id: object
    part_type: str
    status: str
    effective_date: date
    end_date: date | None
    mac_name: str
    medicare_id: str

    def covers(self, day: date) -> bool:
        return self.effective_date <= day and (self.end_date is None or day <= self.end_date)


@dataclass(frozen=True)
class EntityFacts:
    """What we know about one NPI. `found=False` when the NPI isn't in our records at all."""

    kind: str  # "facility" | "physician"
    npi: str
    found: bool = False
    name: str | None = None
    is_active: bool = True
    enrollments: tuple[EnrollmentFacts, ...] = ()
    affiliated: bool = True  # physician only: works at the submitting facility
    facility_name: str | None = None  # the submitting facility, for the affiliation message
    approval_status: str = "approved"  # physician only: this facility's request for them
    mismatch_with_caller: bool = False  # facility only: NPI isn't the caller's own facility
    id: object = None
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class EntityVerdict:
    eligible: bool
    required_part: PartType
    enrollment: EnrollmentFacts | None
    reasons: list[ErrorDetail]


def _why_not_enrolled(entity: EntityFacts, part: PartType, dos: date) -> str:
    wanted = [e for e in entity.enrollments if e.part_type == part]
    if wanted and wanted[0].status != "approved":
        return f"status is '{wanted[0].status}'"
    if wanted:
        return "it does not cover the date of service"
    other = sorted({e.part_type for e in entity.enrollments if e.status == "approved" and e.covers(dos)})
    return f"enrolled in Part {' and '.join(other)} only" if other else "none on file"


def evaluate_entity(entity: EntityFacts, required_part: PartType, dos: date) -> EntityVerdict:
    label = entity.kind
    field_name = f"{label}_npi"
    reasons: list[ErrorDetail] = []

    def stop(code: ErrorCode, message: str, fix: str) -> EntityVerdict:
        reasons.append(ErrorDetail(code=code, field=field_name, message=message, fix=fix))
        return EntityVerdict(False, required_part, None, reasons)

    if not npi_is_valid(entity.npi):
        return stop(
            ErrorCode.INVALID_NPI,
            f"'{entity.npi}' is not a valid NPI (10 digits with a valid check digit).",
            "Re-enter the 10-digit NPI exactly as printed on the enrollment record.",
        )
    if entity.mismatch_with_caller:
        return stop(
            ErrorCode.FACILITY_NPI_MISMATCH,
            "This NPI is not your facility's NPI.",
            "Cases can only be created for the facility you are signed in to. Use that facility's NPI.",
        )
    if not entity.found:
        return stop(
            ErrorCode.PROVIDER_NOT_FOUND,
            f"No {label} with NPI {entity.npi} was found in our records.",
            "Check the NPI. New providers must be enrolled with the plan before requesting authorizations.",
        )
    if not entity.affiliated:
        # Stop here and reveal nothing else about this physician: not their enrollments, name or workplace.
        return stop(
            ErrorCode.PHYSICIAN_NOT_AFFILIATED,
            f"The physician with NPI {entity.npi} is not part of {entity.facility_name or 'your facility'} "
            "and cannot be the rendering physician for this case.",
            "Use a physician who practices at your facility, or ask provider relations to add the affiliation.",
        )
    if entity.approval_status != "approved":
        who = {
            "awaiting_facility": "is waiting for your facility to approve them",
            "awaiting_admin": "is waiting for approval by the plan's operations team",
            "rejected": "was rejected by the plan's operations team",
        }.get(entity.approval_status, "is not approved")
        return stop(
            ErrorCode.PHYSICIAN_AWAITING_APPROVAL,
            f"{entity.name or 'This physician'} (NPI {entity.npi}) {who}, so cannot be the rendering physician yet.",
            "Approve the request in the Physicians tab, or wait for operations to approve it."
            if entity.approval_status != "rejected"
            else "See the reason in the Physicians tab, or ask operations.",
        )
    if not entity.is_active:
        reasons.append(
            ErrorDetail(
                code=ErrorCode.PROVIDER_INACTIVE,
                field=field_name,
                message=f"The {label} record is inactive.",
                fix="Contact provider relations to reactivate the record.",
            )
        )
    enrollment = next(
        (e for e in entity.enrollments if e.part_type == required_part and e.status == "approved" and e.covers(dos)),
        None,
    )
    if enrollment is None:
        reasons.append(
            ErrorDetail(
                code=ErrorCode.NO_APPROVED_ENROLLMENT,
                field=field_name,
                message=f"No approved Medicare Part {required_part.value} enrollment on {dos} "
                f"({_why_not_enrolled(entity, required_part, dos)}).",
                fix=(
                    f"No Medicare enrollment is on file for this {label}. Ask the plan's operations team to verify and "
                    "record it, then check again."
                    if not entity.enrollments
                    else f"A Part {required_part.value} case needs the {label} to hold an approved "
                    f"Part {required_part.value} enrollment covering the date of service. "
                    f"Choose the other Medicare part, or a different {label}."
                ),
            )
        )
    return EntityVerdict(not reasons, required_part, enrollment, reasons)
