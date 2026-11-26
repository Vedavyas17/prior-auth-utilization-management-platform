"""Business rules for creating a case (wizard steps 3 and 4).

Each rule is a small pure function `(CaseContext) -> list[ErrorDetail]`. `evaluate()` runs them ALL and returns
every problem at once, because providers complained they can't tell why we reject: one round trip should tell them
everything to fix. When a policy changes, you change or add one rule here (limits live in Settings).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from dateutil.relativedelta import relativedelta

from app.config import Settings
from app.constants import MODIFIER_RE, SERVICE_END_MAX_MONTHS_AFTER_START
from app.domain.codes import normalise_icd10, normalise_procedure_code
from app.errors import ErrorCode, ErrorDetail
from app.schemas.provider import CreateCaseIn


@dataclass(frozen=True)
class CaseContext:
    payload: CreateCaseIn
    settings: Settings
    date_of_service: date | None  # None when the eligibility checks were unusable (already reported)
    practice_today: date  # "today" in the facility's own timezone
    known_procedures: dict[str, bool]  # code -> requires_prior_auth, for codes in the procedure dimension
    resubmission: bool = False  # a challenge of a non-affirm decision: its date of service may be in the past
    allowed_diagnoses: frozenset[str] | None = None  # ICD-10s accepted for the PRIMARY procedure; None = unknown
    unit_limits: dict[str, int] | None = None  # code -> max requested units, for codes that have their own limit


Rule = Callable[[CaseContext], list[ErrorDetail]]


def date_of_service_errors(
    dos: date, today: date, settings: Settings, *, field: str = "date_of_service", allow_past: bool = False
) -> list[ErrorDetail]:
    """Shared by the eligibility steps and case creation, so the wizard fails early with the same wording.

    `allow_past` is for a resubmission, whose date of service is fixed by the case it challenges (see
    services/resubmission) and may therefore already have passed."""
    latest = today + relativedelta(months=settings.max_months_ahead)
    if dos < today and not allow_past:
        return [
            ErrorDetail(
                code=ErrorCode.DATE_OF_SERVICE_IN_PAST,
                field=field,
                message=f"date_of_service {dos} has already passed (today at your facility is {today}).",
                fix=f"Use {today} or later. Procedures that already happened go through retro review, not prior auth.",
            )
        ]
    if dos > latest:
        return [
            ErrorDetail(
                code=ErrorCode.DATE_OF_SERVICE_TOO_FAR_AHEAD,
                field=field,
                message=f"date_of_service {dos} is more than {settings.max_months_ahead} months away.",
                fix=f"Use {latest} or earlier, or submit closer to the date of service.",
            )
        ]
    return []


def date_of_service_window(ctx: CaseContext) -> list[ErrorDetail]:
    if ctx.date_of_service is None:
        return []
    return date_of_service_errors(ctx.date_of_service, ctx.practice_today, ctx.settings, allow_past=ctx.resubmission)


def diagnosis_is_valid(ctx: CaseContext) -> list[ErrorDetail]:
    if normalise_icd10(ctx.payload.diagnosis_code) is not None:
        return []
    return [
        ErrorDetail(
            code=ErrorCode.INVALID_DIAGNOSIS_CODE,
            field="diagnosis_code",
            message=f"'{ctx.payload.diagnosis_code}' is not a valid ICD-10-CM code.",
            fix="Use an ICD-10-CM code such as E11.621 or M17.11 (the decimal point is optional).",
        )
    ]


def diagnosis_suits_procedure(ctx: CaseContext) -> list[ErrorDetail]:
    """The diagnosis must be one of those accepted for the primary procedure (the same list the wizard offers)."""
    dx = normalise_icd10(ctx.payload.diagnosis_code)
    if dx is None or not ctx.allowed_diagnoses or dx in ctx.allowed_diagnoses:
        return []  # a malformed code is reported by diagnosis_is_valid; an unknown procedure by procedures_are_valid
    primary = (normalise_procedure_code(ctx.payload.primary_procedure.code) or (ctx.payload.primary_procedure.code,))[0]
    return [
        ErrorDetail(
            code=ErrorCode.DIAGNOSIS_NOT_VALID_FOR_PROCEDURE,
            field="diagnosis_code",
            message=f"{dx} is not an accepted diagnosis for CPT {primary}.",
            fix=f"Choose one of: {', '.join(sorted(ctx.allowed_diagnoses))}.",
        )
    ]


def procedures_are_valid(ctx: CaseContext) -> list[ErrorDetail]:
    errors: list[ErrorDetail] = []
    lines = [("primary_procedure", ctx.payload.primary_procedure)] + [
        (f"additional_procedures[{i}]", p) for i, p in enumerate(ctx.payload.additional_procedures)
    ]
    limit = ctx.settings.max_procedures_per_request
    if len(lines) > limit:
        errors.append(
            ErrorDetail(
                code=ErrorCode.TOO_MANY_PROCEDURES,
                field="additional_procedures",
                message=f"{len(lines)} procedures submitted; the maximum is {limit} per case.",
                fix=f"Split the procedures across {-(-len(lines) // limit)} cases.",
            )
        )
    seen: dict[str, str] = {}
    max_units = ctx.settings.max_units_per_procedure
    for path, proc in lines:
        normalised = normalise_procedure_code(proc.code)
        if normalised is None:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.INVALID_PROCEDURE_CODE,
                    field=f"{path}.code",
                    message=f"'{proc.code}' is not a valid CPT or HCPCS code.",
                    fix="Use a 5-digit CPT code (e.g. 29881) or an HCPCS Level II code: one letter A-V plus 4 "
                    "digits (e.g. E0748).",
                )
            )
        else:
            code = normalised[0]
            if code in seen:
                errors.append(
                    ErrorDetail(
                        code=ErrorCode.DUPLICATE_PROCEDURE,
                        field=f"{path}.code",
                        message=f"{code} appears more than once (also at {seen[code]}).",
                        fix=f"List {code} once and put the total in units.",
                    )
                )
            seen.setdefault(code, path)
            requires_pa = ctx.known_procedures.get(code)
            if requires_pa is None:
                errors.append(
                    ErrorDetail(
                        code=ErrorCode.UNKNOWN_PROCEDURE_CODE,
                        field=f"{path}.code",
                        message=f"{code} is not in the plan's procedure list.",
                        fix="Pick the code from the procedure search in step 3, or check it for a typo.",
                    )
                )
            elif requires_pa is False:
                errors.append(
                    ErrorDetail(
                        code=ErrorCode.PRIOR_AUTH_NOT_REQUIRED,
                        field=f"{path}.code",
                        message=f"{code} does not require prior authorization.",
                        fix="Remove it from this case; no authorization is needed for this procedure.",
                    )
                )
        code_limit = (ctx.unit_limits or {}).get((normalised or (None,))[0])
        limit = min(max_units, code_limit) if code_limit else max_units
        if not 1 <= proc.units <= limit:
            own = (
                f" ({normalised[0]} allows at most {code_limit} per case under its guideline)"
                if code_limit and code_limit < max_units
                else ""
            )
            errors.append(
                ErrorDetail(
                    code=ErrorCode.UNITS_OUT_OF_RANGE,
                    field=f"{path}.units",
                    message=f"units is {proc.units}; it must be between 1 and {limit}{own}.",
                    fix=f"Enter a whole number from 1 to {limit}. More than {limit} units is almost always "
                    "a typo; if the quantity is genuine, contact the plan's operations team before submitting.",
                )
            )
        if proc.modifier and not MODIFIER_RE.match(proc.modifier.strip().upper()):
            errors.append(
                ErrorDetail(
                    code=ErrorCode.INVALID_MODIFIER,
                    field=f"{path}.modifier",
                    message=f"'{proc.modifier}' is not a valid modifier.",
                    fix="Use 2 letters or digits per modifier, joined with '/' (up to 4), e.g. L4/L5, or none.",
                )
            )
    return errors


def service_end_date(ctx: CaseContext) -> list[ErrorDetail]:
    end, start = ctx.payload.service_request_end_date, ctx.date_of_service
    if end is None or start is None:
        return []
    if end < start or end > start + relativedelta(months=SERVICE_END_MAX_MONTHS_AFTER_START):
        return [
            ErrorDetail(
                code=ErrorCode.INVALID_SERVICE_END_DATE,
                field="service_request_end_date",
                message=f"The service end date {end} must be from the date of service ({start}) to 12 months after it.",
                fix="Leave it blank for a single-day service, or choose a date in that window.",
            )
        ]
    return []


def clinical_note_length(ctx: CaseContext) -> list[ErrorDetail]:
    note, limit = ctx.payload.clinical_note, ctx.settings.max_clinical_note_chars
    if note is not None and len(note) > limit:
        return [
            ErrorDetail(
                code=ErrorCode.CLINICAL_NOTE_TOO_LONG,
                field="clinical_note",
                message=f"clinical_note is {len(note)} characters; the maximum is {limit}.",
                fix="Shorten the note to the clinically relevant excerpt.",
            )
        ]
    return []


RULES: tuple[Rule, ...] = (
    date_of_service_window,
    service_end_date,
    diagnosis_is_valid,
    diagnosis_suits_procedure,
    procedures_are_valid,
    clinical_note_length,
)


def evaluate(ctx: CaseContext) -> list[ErrorDetail]:
    return [error for rule in RULES for error in rule(ctx)]
