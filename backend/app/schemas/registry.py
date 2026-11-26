"""Registry inputs and outputs: adding facilities, physicians, members, enrollments and coverage.

Validation lives here so every caller (provider portal, admin portal, partner systems) gets the same field-level errors.
"""

import re
import uuid
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo, available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.constants import MEMBER_NUMBER_RE, PERSON_NAME_RE, PTAN_RE, ZIP_RE
from app.models.enums import PartType
from app.schemas.auth import check_email, check_password, check_username

_ZONES = available_timezones()


def _clean_name(v: str) -> str:
    v = " ".join(v.split())
    if not PERSON_NAME_RE.match(v):
        raise ValueError("use letters, digits, spaces, apostrophes, periods and hyphens only (1-99 characters)")
    return v


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ------------------------------------------------------------------ members and coverage
class CoverageIn(Strict):
    plan_name: str = Field(min_length=1, max_length=120, examples=["Oxbridge Medicare Advantage PPO"])
    start_date: date
    end_date: date | None = Field(default=None, description="Blank = open-ended. Inclusive.")

    @model_validator(mode="after")
    def _order(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date cannot be before start_date")
        return self


def _check_ptan(v: str | None) -> str | None:
    if not v:
        return None
    v = v.strip().upper()
    if not PTAN_RE.match(v):
        raise ValueError("a PTAN is 6-10 letters or digits")
    return v


class AddressIn(Strict):
    """Optional street address."""

    address_line1: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    postal_code: str | None = Field(default=None, description="ZIP or ZIP+4.")

    @field_validator("postal_code")
    @classmethod
    def _postal(cls, v: str | None) -> str | None:
        if not v:
            return None
        if not ZIP_RE.match(v):
            raise ValueError("use a 5-digit ZIP code (or ZIP+4)")
        return v


class MemberIn(AddressIn):
    member_number: str = Field(
        description="Plan-issued id from the member's card: 6-20 letters/digits.", examples=["9ZZ0TE5ST01"]
    )
    first_name: str = Field(max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str = Field(max_length=100)
    date_of_birth: date
    gender: Literal["F", "M", "U"] | None = Field(default=None, description="F, M or U (unknown).")
    state: str | None = Field(default=None, min_length=2, max_length=2, description="Two-letter state of the address.")

    @field_validator("state")
    @classmethod
    def _state_of_address(cls, v: str | None) -> str | None:
        return v.upper() if v else None

    @field_validator("member_number")
    @classmethod
    def _number(cls, v: str) -> str:
        v = v.upper()
        if not MEMBER_NUMBER_RE.match(v):
            raise ValueError("member number must be 6-20 letters or digits, no spaces or symbols")
        return v

    @field_validator("first_name", "last_name")
    @classmethod
    def _names(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("middle_name")
    @classmethod
    def _middle(cls, v: str | None) -> str | None:
        return _clean_name(v) if v else None

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("date of birth cannot be in the future")
        if v < date(1900, 1, 1):
            raise ValueError("date of birth cannot be before 1900")
        return v


class ApprovedByIn(Strict):
    """Who vouches for the new member: the facility itself, or one of its approved physicians."""

    kind: Literal["facility", "physician"] = "facility"
    physician_id: uuid.UUID | None = Field(default=None, description="Required when kind is 'physician'.")

    @model_validator(mode="after")
    def _consistent(self):
        if self.kind == "physician" and self.physician_id is None:
            raise ValueError("choose which physician approves this member")
        if self.kind == "facility" and self.physician_id is not None:
            raise ValueError("physician_id is only for kind 'physician'")
        return self


class ProviderMemberIn(MemberIn):
    """Facility staff add a member WITH their coverage and who approves them. No admin step."""

    coverage: CoverageIn
    approved_by: ApprovedByIn = Field(default_factory=ApprovedByIn)


class AdminMemberIn(MemberIn):
    coverage: CoverageIn | None = Field(
        default=None, description="Admin only: record verified coverage at the same time."
    )


class CoverageCreateIn(CoverageIn):
    pass


# ------------------------------------------------------------------ physicians and enrollments
class EnrollmentIn(Strict):
    part_type: PartType
    status: Literal["approved", "pending", "revoked"] = "approved"
    mac_name: str = Field(min_length=1, max_length=80, examples=["Northeast MAC"])
    medicare_id: str = Field(min_length=3, max_length=30)
    ptan: str | None = Field(default=None, description="Provider transaction access number (6-10 letters/digits).")
    effective_date: date
    end_date: date | None = None

    @field_validator("ptan")
    @classmethod
    def _ptan(cls, v: str | None) -> str | None:
        return _check_ptan(v)

    @model_validator(mode="after")
    def _order(self):
        if self.end_date and self.end_date < self.effective_date:
            raise ValueError("end_date cannot be before effective_date")
        return self


class EnrollmentRequestIn(Strict):
    """Medicare details facility staff submit for a new physician. Always stored as PENDING until admin approves."""

    part_type: PartType
    mac_name: str = Field(min_length=1, max_length=80, examples=["Northeast MAC"])
    medicare_id: str = Field(min_length=3, max_length=30)
    ptan: str | None = Field(default=None, description="Provider transaction access number (6-10 letters/digits).")
    effective_date: date
    end_date: date | None = None

    @field_validator("ptan")
    @classmethod
    def _ptan(cls, v: str | None) -> str | None:
        return _check_ptan(v)

    @model_validator(mode="after")
    def _order(self):
        if self.end_date and self.end_date < self.effective_date:
            raise ValueError("end_date cannot be before effective_date")
        return self


class EnrollmentCreateIn(EnrollmentIn):
    owner_type: Literal["facility", "physician"]
    owner_id: uuid.UUID


class PhysicianIn(AddressIn):
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    npi: str = Field(description="10 digits with a valid NPI check digit.", examples=["2000000010"])
    specialty: str | None = Field(default=None, max_length=80)
    state: str = Field(min_length=2, max_length=2, description="Two-letter state code.", examples=["ME"])
    fax_number: str | None = Field(default=None, description="Where decision letters are faxed (10 digits).")
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("first_name", "last_name")
    @classmethod
    def _names(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("npi")
    @classmethod
    def _npi(cls, v: str) -> str:
        from app.domain.codes import npi_is_valid

        if not npi_is_valid(v):
            raise ValueError("not a valid NPI (10 digits with a valid check digit)")
        return v

    @field_validator("state")
    @classmethod
    def _state(cls, v: str) -> str:
        v = v.upper()
        if not v.isalpha():
            raise ValueError("use a two-letter state code, e.g. ME")
        return v

    @field_validator("fax_number")
    @classmethod
    def _fax(cls, v: str | None) -> str | None:
        if not v:
            return None
        digits = re.sub(r"\D", "", v)
        if len(digits) != 10:
            raise ValueError("a fax number has 10 digits, e.g. 207-555-0140")
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"


class ProviderPhysicianIn(PhysicianIn):
    """Facility staff request a new physician with their Part A and/or Part B details (kept pending)."""

    enrollments: list[EnrollmentRequestIn] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def _one_per_part(self):
        parts = [e.part_type for e in self.enrollments]
        if len(parts) != len(set(parts)):
            raise ValueError("give at most one enrollment per Medicare part")
        return self


class RejectIn(Strict):
    reason: str = Field(min_length=3, max_length=500, description="Shown to the facility.")


class AdminPhysicianIn(PhysicianIn):
    enrollments: list[EnrollmentIn] = Field(
        default_factory=list, max_length=4, description="Admin only: verified Medicare enrollments."
    )


class LinkPhysicianIn(Strict):
    npi: str

    @field_validator("npi")
    @classmethod
    def _npi(cls, v: str) -> str:
        return PhysicianIn._npi.__func__(PhysicianIn, v)  # same check as above


# ------------------------------------------------------------------ facilities
class RequesterIn(Strict):
    name: str = Field(max_length=100)
    title: str | None = Field(default=None, max_length=80)
    phone: str | None = Field(default=None, max_length=30)
    fax: str | None = Field(default=None, max_length=30)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_name(v)


class FacilityIn(AddressIn):
    name: str = Field(min_length=2, max_length=120, examples=["Maple Grove Orthopedics"])
    npi: str = Field(description="Facility NPI (valid check digit).", examples=["1000000012"])
    facility_type: Literal["hospital_outpatient", "ambulatory_surgery_center", "physician_office", "home"]
    state: str = Field(min_length=2, max_length=2)
    timezone: str = Field(
        description="IANA zone: drives 'today' for date-of-service rules.", examples=["America/Chicago"]
    )
    phone: str | None = Field(default=None, max_length=30)
    staff_display_name: str = Field(max_length=100, description="The first staff login created for this facility.")
    staff_username: str = Field(description="Sign-in name for that first staff member.")
    staff_password: str | None = Field(
        default=None, description="Required when an admin registers a facility directly; approval uses the applicant's."
    )
    enrollments: list[EnrollmentIn] = Field(default_factory=list, max_length=4)
    requester: RequesterIn | None = None

    @field_validator("staff_username")
    @classmethod
    def _uname(cls, v: str) -> str:
        return check_username(v)

    @field_validator("staff_password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return check_password(v) if v is not None else None

    @field_validator("npi")
    @classmethod
    def _npi(cls, v: str) -> str:
        return PhysicianIn._npi.__func__(PhysicianIn, v)

    @field_validator("state")
    @classmethod
    def _state(cls, v: str) -> str:
        return PhysicianIn._state.__func__(PhysicianIn, v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if v not in _ZONES:
            raise ValueError("unknown time zone; use an IANA name such as America/Chicago")
        ZoneInfo(v)
        return v

    @field_validator("staff_display_name")
    @classmethod
    def _staff(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("enter the staff member's name")
        return v


class FacilityRequestIn(Strict):
    """A public request to join. Nothing is created until an admin approves it."""

    name: str = Field(min_length=2, max_length=120, examples=["Maple Grove Orthopedics"])
    npi: str = Field(description="Facility NPI (valid check digit).", examples=["1000000012"])
    facility_type: Literal["hospital_outpatient", "ambulatory_surgery_center", "physician_office", "home"]
    state: str = Field(min_length=2, max_length=2)
    timezone: str = Field(examples=["America/Chicago"])
    staff_display_name: str = Field(max_length=100, description="Who will sign in first for this facility.")
    username: str = Field(description="The sign-in name they want.")
    password: str = Field(description="At least 8 characters with a letter and a digit. Stored hashed.")
    requester_name: str | None = Field(default=None, max_length=100, description="Prior-authorization contact.")
    enrollments: list[EnrollmentRequestIn] = Field(min_length=1, max_length=2)

    @field_validator("npi")
    @classmethod
    def _npi(cls, v: str) -> str:
        return PhysicianIn._npi.__func__(PhysicianIn, v)

    @field_validator("state")
    @classmethod
    def _state(cls, v: str) -> str:
        return PhysicianIn._state.__func__(PhysicianIn, v)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return FacilityIn._tz.__func__(FacilityIn, v)

    @field_validator("staff_display_name")
    @classmethod
    def _staff(cls, v: str) -> str:
        return FacilityIn._staff.__func__(FacilityIn, v)

    @field_validator("requester_name")
    @classmethod
    def _requester(cls, v: str | None) -> str | None:
        return _clean_name(v) if v else None

    @field_validator("username")
    @classmethod
    def _uname(cls, v: str) -> str:
        return check_username(v)

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        return check_password(v)

    @model_validator(mode="after")
    def _one_per_part(self):
        parts = [e.part_type for e in self.enrollments]
        if len(parts) != len(set(parts)):
            raise ValueError("give at most one enrollment per Medicare part")
        return self


# ------------------------------------------------------------------ outputs
class EnrollmentOut(BaseModel):
    id: uuid.UUID
    part_type: str
    status: str
    mac_name: str
    medicare_id: str
    ptan: str | None = None
    effective_date: date
    end_date: date | None
    in_force: bool


class MemberOut(BaseModel):
    id: uuid.UUID
    member_number: str
    name: str
    date_of_birth: date
    coverage_in_force: bool
    coverage_starts: date | None = Field(
        default=None, description="When the member has no coverage in force today but some starts later: that date."
    )
    plan_name: str | None
    gender: str | None = None
    address: str | None = None
    approved_by: str | None = Field(
        default=None, description="The facility, or the physician who approved this member."
    )
    facilities: list[str] = Field(default_factory=list, description="Admin view only.")


class PhysicianOut(BaseModel):
    id: uuid.UUID
    name: str
    npi: str
    specialty: str | None
    state: str
    fax_number: str | None
    phone: str | None = None
    address: str | None = None
    parts: list[str] = Field(description="Medicare parts with an approved enrollment in force today.")
    verified: bool = Field(description="True once approved for the facility AND an approved enrollment is in force.")
    approval_status: str = Field(
        default="approved", description="awaiting_facility | awaiting_admin | approved | rejected (for this facility)"
    )
    rejection_reason: str | None = None
    facilities: list[str] = Field(default_factory=list, description="Admin view only.")
    enrollments: list[EnrollmentOut] = Field(default_factory=list)


class FacilityOut(BaseModel):
    id: uuid.UUID
    name: str
    npi: str
    facility_type: str
    state: str
    timezone: str
    phone: str | None = None
    address: str | None = None
    parts: list[str]
    verified: bool
    physician_count: int
    member_count: int
    staff: list[str]


class RegisteredFacilityOut(FacilityOut):
    staff_user_id: uuid.UUID = Field(description="Sign in as this user (the dev picker lists it).")


class FacilityRequestOut(BaseModel):
    id: uuid.UUID
    name: str
    npi: str
    facility_type: str
    state: str
    timezone: str
    staff_display_name: str
    username: str | None = None
    requester_name: str | None
    enrollments: list[dict]
    status: str
    submitted_at: datetime
    rejection_reason: str | None = None


class FacilityRequestReceivedOut(BaseModel):
    id: uuid.UUID
    status: str
    message: str


class FacilityDetailOut(BaseModel):
    facility: FacilityOut
    physicians: list[PhysicianOut]
    members: list[MemberOut]
    case_count: int


class MemberCaseOut(BaseModel):
    id: uuid.UUID
    case_number: str
    case_name: str
    status: str
    facility_name: str


class MemberFacilityOut(BaseModel):
    facility_name: str
    approved_by: str
    approved_at: datetime | None


class CoverageOut(BaseModel):
    plan_name: str
    start_date: date
    end_date: date | None


class MemberDetailOut(BaseModel):
    member: MemberOut
    coverages: list[CoverageOut]
    facilities: list[MemberFacilityOut]
    cases: list[MemberCaseOut]


class PhysicianApprovalOut(BaseModel):
    facility_id: uuid.UUID
    facility_name: str
    requested_by: str | None
    requested_at: datetime | None
    facility_approved_by: str | None
    facility_approved_at: datetime | None
    physician: PhysicianOut


class VerificationQueueOut(BaseModel):
    facility_requests: list[FacilityRequestOut] = Field(default_factory=list)
    physician_approvals: list[PhysicianApprovalOut] = Field(default_factory=list)
    facilities: list[FacilityOut]
    physicians: list[PhysicianOut]
    members: list[MemberOut]


class RegistryEventOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_name: str
    actor_role: str
    action: str
    entity_type: str
    entity_id: uuid.UUID
    facility_name: str | None
    details: dict


# ------------------------------------------------------------------ reviewers (admin adds them)
class ReviewerIn(Strict):
    display_name: str = Field(
        min_length=2, max_length=100, examples=["Marcus Lee, RN"], description="Shown on screens."
    )
    username: str = Field(description="Sign-in name.")
    email: str | None = Field(default=None, description="Optional. Signing in also works with the email address.")
    password: str = Field(description="At least 8 characters with a letter and a digit. Stored hashed.")

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        return check_username(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        return check_email(v) if v else None

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        return check_password(v)


class ReviewerOut(BaseModel):
    id: uuid.UUID
    display_name: str
    username: str | None
    email: str | None
    is_active: bool
    open_cases: int = Field(description="Cases assigned to this reviewer that are not decided yet.")
    created_at: datetime
