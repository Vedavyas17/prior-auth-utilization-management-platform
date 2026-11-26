"""One error vocabulary for the whole API.

Every non-2xx response has the same envelope (see `ErrorResponse`). `code` values are a stable contract for
partner integrations: add new ones freely, never rename or reuse. They are catalogued in docs/ERROR_CODES.md
(a test fails if a code is missing there).
"""

from enum import StrEnum

from pydantic import BaseModel, Field


class ErrorCode(StrEnum):
    # Top-level
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    CASE_NOT_AVAILABLE = "CASE_NOT_AVAILABLE"
    CASE_NOT_ASSIGNED = "CASE_NOT_ASSIGNED"
    CASE_ASSIGNED_TO_ANOTHER_REVIEWER = "CASE_ASSIGNED_TO_ANOTHER_REVIEWER"
    CASE_ALREADY_DECIDED = "CASE_ALREADY_DECIDED"
    ALREADY_ASSIGNED = "ALREADY_ASSIGNED"
    CASE_NOT_DECIDED = "CASE_NOT_DECIDED"
    LETTERS_ALREADY_RELEASED = "LETTERS_ALREADY_RELEASED"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    NPI_ALREADY_REGISTERED = "NPI_ALREADY_REGISTERED"
    MEMBER_NUMBER_UNAVAILABLE = "MEMBER_NUMBER_UNAVAILABLE"
    USERNAME_UNAVAILABLE = "USERNAME_UNAVAILABLE"
    EMAIL_UNAVAILABLE = "EMAIL_UNAVAILABLE"
    COVERAGE_ALREADY_ON_FILE = "COVERAGE_ALREADY_ON_FILE"
    MEMBER_DETAILS_MISMATCH = "MEMBER_DETAILS_MISMATCH"
    INVALID_APPROVAL_STATE = "INVALID_APPROVAL_STATE"
    FACILITY_REQUEST_EXISTS = "FACILITY_REQUEST_EXISTS"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    # Field-level: eligibility (steps 1 and 2)
    MALFORMED_REQUEST = "MALFORMED_REQUEST"
    INVALID_NPI = "INVALID_NPI"
    FACILITY_NPI_MISMATCH = "FACILITY_NPI_MISMATCH"
    PROVIDER_NOT_FOUND = "PROVIDER_NOT_FOUND"
    PROVIDER_INACTIVE = "PROVIDER_INACTIVE"
    NO_APPROVED_ENROLLMENT = "NO_APPROVED_ENROLLMENT"
    PHYSICIAN_NOT_AFFILIATED = "PHYSICIAN_NOT_AFFILIATED"
    PHYSICIAN_AWAITING_APPROVAL = "PHYSICIAN_AWAITING_APPROVAL"
    PLACE_PART_MISMATCH = "PLACE_PART_MISMATCH"
    MEMBER_NOT_FOUND_FOR_FACILITY = "MEMBER_NOT_FOUND_FOR_FACILITY"
    NO_ACTIVE_COVERAGE = "NO_ACTIVE_COVERAGE"
    # Field-level: case creation (steps 3 and 4)
    ELIGIBILITY_CHECK_INVALID = "ELIGIBILITY_CHECK_INVALID"
    REQUESTER_NOT_FOUND = "REQUESTER_NOT_FOUND"
    DOCUMENT_NOT_FOUND = "DOCUMENT_NOT_FOUND"
    INVALID_DOCUMENT = "INVALID_DOCUMENT"
    DOCUMENT_TOO_LARGE = "DOCUMENT_TOO_LARGE"
    DATE_OF_SERVICE_IN_PAST = "DATE_OF_SERVICE_IN_PAST"
    DATE_OF_SERVICE_TOO_FAR_AHEAD = "DATE_OF_SERVICE_TOO_FAR_AHEAD"
    INVALID_PROCEDURE_CODE = "INVALID_PROCEDURE_CODE"
    UNKNOWN_PROCEDURE_CODE = "UNKNOWN_PROCEDURE_CODE"
    PRIOR_AUTH_NOT_REQUIRED = "PRIOR_AUTH_NOT_REQUIRED"
    UNITS_OUT_OF_RANGE = "UNITS_OUT_OF_RANGE"
    INVALID_SERVICE_END_DATE = "INVALID_SERVICE_END_DATE"
    INVALID_MODIFIER = "INVALID_MODIFIER"
    DUPLICATE_PROCEDURE = "DUPLICATE_PROCEDURE"
    TOO_MANY_PROCEDURES = "TOO_MANY_PROCEDURES"
    INVALID_DIAGNOSIS_CODE = "INVALID_DIAGNOSIS_CODE"
    DIAGNOSIS_NOT_VALID_FOR_PROCEDURE = "DIAGNOSIS_NOT_VALID_FOR_PROCEDURE"
    DUPLICATE_CASE_IN_REVIEW = "DUPLICATE_CASE_IN_REVIEW"
    DUPLICATE_CASE_WITHIN_WINDOW = "DUPLICATE_CASE_WITHIN_WINDOW"
    RESUBMISSION_UTN_REQUIRED = "RESUBMISSION_UTN_REQUIRED"
    RESUBMISSION_UTN_NOT_FOUND = "RESUBMISSION_UTN_NOT_FOUND"
    RESUBMISSION_WINDOW_CLOSED = "RESUBMISSION_WINDOW_CLOSED"
    RESUBMISSION_ALREADY_FILED = "RESUBMISSION_ALREADY_FILED"
    RESUBMISSION_DETAILS_MISMATCH = "RESUBMISSION_DETAILS_MISMATCH"
    RESUBMISSION_DATE_OF_SERVICE = "RESUBMISSION_DATE_OF_SERVICE"
    CLINICAL_NOTE_TOO_LONG = "CLINICAL_NOTE_TOO_LONG"
    # Field-level: review
    DECISION_LINES_REQUIRED = "DECISION_LINES_REQUIRED"
    DECISION_MISSING_PROCEDURE = "DECISION_MISSING_PROCEDURE"
    DECISION_UNKNOWN_PROCEDURE = "DECISION_UNKNOWN_PROCEDURE"
    DECISION_DUPLICATE_PROCEDURE = "DECISION_DUPLICATE_PROCEDURE"
    NON_AFFIRM_REASON_REQUIRED = "NON_AFFIRM_REASON_REQUIRED"
    NO_NON_AFFIRMED_LINE = "NO_NON_AFFIRMED_LINE"
    UNEXPECTED_LINES = "UNEXPECTED_LINES"
    DISMISSAL_REASON_REQUIRED = "DISMISSAL_REASON_REQUIRED"
    REVIEWER_NOT_FOUND = "REVIEWER_NOT_FOUND"


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str = Field(description="What is wrong.")
    field: str | None = Field(
        default=None, description="JSON path of the offending input, e.g. primary_procedure.units."
    )
    fix: str | None = Field(default=None, description="Exactly what to change to make the request acceptable.")


class ErrorBody(BaseModel):
    code: ErrorCode
    message: str
    tracking_id: str = Field(description="Quote this to support; also returned in the X-Tracking-Id header.")
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorBody


class AppError(Exception):
    status_code = 500
    code = ErrorCode.INTERNAL_ERROR

    def __init__(self, message: str, *, code: ErrorCode | None = None, details: list[ErrorDetail] | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.details = details or []


class UnauthenticatedError(AppError):
    status_code = 401
    code = ErrorCode.UNAUTHENTICATED


class TooManyAttemptsError(AppError):
    status_code = 429
    code = ErrorCode.ACCOUNT_LOCKED


class ForbiddenError(AppError):
    status_code = 403
    code = ErrorCode.FORBIDDEN


class NotFoundError(AppError):
    """Also used when the resource exists but the caller may not see it: never confirm existence."""

    status_code = 404
    code = ErrorCode.NOT_FOUND

    def __init__(self, message: str = "Resource not found."):
        super().__init__(message)


class ConflictError(AppError):
    status_code = 409


class ValidationFailedError(AppError):
    status_code = 422
    code = ErrorCode.VALIDATION_FAILED
