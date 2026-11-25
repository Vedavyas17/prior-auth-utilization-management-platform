from enum import StrEnum


class Role(StrEnum):
    MEMBER = "member"
    PROVIDER_OFFICE = "provider_office"
    REVIEWER = "reviewer"
    ADMIN = "admin"


class CaseStatus(StrEnum):
    READY_FOR_REVIEW = "ready_for_review"  # created; may or may not be assigned yet
    AFFIRM = "affirm"  # final, UTN issued
    NON_AFFIRM = "non_affirm"  # final, UTN issued
    DISMISSAL = "dismissal"  # final, no UTN, reason required


class LineDecision(StrEnum):
    AFFIRM = "affirm"
    NON_AFFIRM = "non_affirm"


class PartType(StrEnum):
    A = "A"
    B = "B"


class PlaceOfService(StrEnum):
    HOSPITAL_OUTPATIENT = "hospital_outpatient"
    AMBULATORY_SURGERY_CENTER = "ambulatory_surgery_center"
    PHYSICIAN_OFFICE = "physician_office"
    HOME = "home"


class Priority(StrEnum):
    LOW = "low"
    STANDARD = "standard"
    EXPEDITED = "expedited"


class CodeSystem(StrEnum):
    CPT = "CPT"
    HCPCS = "HCPCS"


class EligibilityKind(StrEnum):
    PROVIDER = "provider"
    MEMBER = "member"


class DismissalReason(StrEnum):
    DUPLICATE_REQUEST = "duplicate_request"
    INSUFFICIENT_DOCUMENTATION = "insufficient_documentation"
    INELIGIBLE_REQUEST = "ineligible_request"
    WITHDRAWN_BY_PROVIDER = "withdrawn_by_provider"
    OTHER = "other"


class LetterRecipient(StrEnum):
    PROVIDER = "provider"
    MEMBER = "member"


class AuditAction(StrEnum):
    CREATED = "created"
    CLAIMED = "claimed"  # reviewer picked it up from the queue
    ASSIGNED = "assigned"  # admin assigned an unassigned case
    REASSIGNED = "reassigned"  # admin moved it to another reviewer
    DECIDED = "decided"
    LETTERS_RELEASED = "letters_released"  # an admin approved sending the decision letters


class AttemptOutcome(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class DeliveryChannel(StrEnum):
    FAX = "fax"


class DeliveryStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
