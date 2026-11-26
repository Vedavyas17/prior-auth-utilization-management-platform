"""Every fixed value the backend uses, in ONE place.

What belongs here: values that are part of the product's rules and do not change per environment (formats, lockout
policy, code maps, fixed wording). What does NOT belong here: anything an operator may want to tune, such as unit
limits, SLA windows, file sizes or timeouts. Those are `app.config.Settings` (overridable with `PA_*` environment
variables). Business enums (statuses, roles, parts) live in `app.models.enums`; error codes in `app.errors`.
"""

import re
from datetime import timedelta

from app.models.enums import DismissalReason, PlaceOfService

# ---------------------------------------------------------------------------------------------------- organisation
ORGANISATION = "Oxbridge Health - Utilization Management"
LETTER_FOOTER = "Utilization Management Department"

# ---------------------------------------------------------------------------------------------------- sign-in
LOGIN_MAX_FAILURES = 5  # consecutive wrong passwords before the account locks
LOGIN_LOCK_FOR = timedelta(minutes=15)
INVALID_CREDENTIALS_MESSAGE = "Incorrect username, email or password."  # one message for every kind of failure
TOKEN_TTL = timedelta(hours=8)
USERNAME_RULE = "3-30 characters: lower-case letters, digits, dot, dash or underscore (start with a letter or digit)"
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
EMAIL_RULE = "a valid email address such as name@demo.com"
EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")
DEMO_EMAIL_DOMAIN = "demo.com"  # seeded accounts: <username>@demo.com
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
PASSWORD_RULE = "at least 8 characters, with at least one letter and one digit"

# Which role may enter which portal (the account's role must equal the portal's role).
PORTAL_ROLE = {"provider": "provider_office", "reviewer": "reviewer", "admin": "admin"}
ROLE_PORTAL = {role: portal for portal, role in PORTAL_ROLE.items()}

# scrypt cost parameters (stored inside every hash, so they can be raised later without a migration)
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
DEV_JWT_SECRET = "dev-only-secret-change-me-dev-only-secret"  # refused outside PA_ENVIRONMENT=local
DEMO_PASSWORD = "oXbRiDgEhEaLtH@26"  # every seeded demo account; local installs only

# ---------------------------------------------------------------------------------------------------- code formats
CPT_RE = re.compile(r"^\d{4}[\dFT]$")  # CPT Category I: 5 digits. Category II / III end in F or T
HCPCS_RE = re.compile(r"^[A-V]\d{4}$")  # HCPCS Level II: one letter A-V + 4 digits
ICD10_RE = re.compile(r"^[A-TV-Z]\d[0-9A-Z](\.?[0-9A-Z]{1,4})?$")  # letter (not U), 2 alphanumerics, optional '.' + 1-4
NPI_RE = re.compile(r"^\d{10}$")
MODIFIER_RE = re.compile(r"^[A-Z0-9]{2}(/[A-Z0-9]{2}){0,3}$")  # e.g. L4/L5
PTAN_RE = re.compile(r"^[A-Z0-9]{6,10}$")
MEMBER_NUMBER_RE = re.compile(r"^[A-Z0-9]{6,20}$")
PERSON_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .'\-]{0,98}$")  # digits allowed: demo members are "MEMBER 1A"
ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")

# ---------------------------------------------------------------------------------------------------- case rules
UNIQUE_ID_LENGTH = 15  # case_metadata.unique_id
UNIQUE_ID_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
CASE_NUMBER_PREFIX = "PA-"  # PA-1000, PA-1001, ... (the database sequence starts at 1000)
# CMS place-of-service codes. The database derives the same mapping in a generated column (migration 0010).
POS_CODE = {
    PlaceOfService.PHYSICIAN_OFFICE: "11",
    PlaceOfService.HOME: "12",
    PlaceOfService.HOSPITAL_OUTPATIENT: "22",
    PlaceOfService.AMBULATORY_SURGERY_CENTER: "24",
}
SERVICE_END_MAX_MONTHS_AFTER_START = 12

# The admin's case folders. "unassigned" and "open" are both still ready_for_review; "all" is everything.
CASE_FOLDERS = ("unassigned", "open", "affirm", "non_affirm", "dismissal", "all")

DISMISSAL_LABELS = {
    DismissalReason.DUPLICATE_REQUEST: "This request duplicates another request already on file.",
    DismissalReason.INSUFFICIENT_DOCUMENTATION: "The documentation submitted was not sufficient to review the request.",
    DismissalReason.INELIGIBLE_REQUEST: "The request is not eligible for review under the member's plan.",
    DismissalReason.WITHDRAWN_BY_PROVIDER: "The request was withdrawn by the requesting provider.",
    DismissalReason.OTHER: "The request could not be reviewed.",
}

# ---------------------------------------------------------------------------------------------------- registry
MAX_OPEN_FACILITY_REQUESTS = 100  # the public "request a facility" form refuses more than this many open requests
