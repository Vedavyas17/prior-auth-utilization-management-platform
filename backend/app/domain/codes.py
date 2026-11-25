"""Code-format validation and normalisation (format only; there is no code-set lookup in this service)."""

from app.constants import CPT_RE, HCPCS_RE, ICD10_RE, NPI_RE
from app.models.enums import CodeSystem


def normalise_procedure_code(raw: str) -> tuple[str, CodeSystem] | None:
    code = raw.strip().upper()
    if CPT_RE.match(code):
        return code, CodeSystem.CPT
    if HCPCS_RE.match(code):
        return code, CodeSystem.HCPCS
    return None


def normalise_icd10(raw: str) -> str | None:
    """Return the canonical dotted form (E11.621), or None if it isn't a plausible ICD-10-CM code."""
    code = raw.strip().upper()
    if not ICD10_RE.match(code):
        return None
    return code if "." in code or len(code) == 3 else f"{code[:3]}.{code[3:]}"


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def npi_is_valid(npi: str) -> bool:
    """10 digits and a valid Luhn check digit (computed over the 80840 prefix, per the NPI standard)."""
    return bool(NPI_RE.match(npi)) and _luhn_ok("80840" + npi)


def make_npi(first_nine: str) -> str:
    """Complete a 9-digit stem with its check digit. Used to build synthetic-but-valid NPIs for seed data."""
    return next(first_nine + str(c) for c in range(10) if _luhn_ok("80840" + first_nine + str(c)))
