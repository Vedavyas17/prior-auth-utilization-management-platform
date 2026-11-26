"""Settings. Every tunable business limit lives here so a policy change is a one-line edit.

One typed settings object, never `os.getenv` in business code.
"""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.constants import DEV_JWT_SECRET


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PA_", env_file=".env", extra="ignore")

    environment: str = "local"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/prior_auth"

    # Identity service token verification (HS256 shared secret here; swap for JWKS/RS256 in prod).
    jwt_secret: str = DEV_JWT_SECRET
    jwt_issuer: str = "oxbridge-identity"
    jwt_algorithm: str = "HS256"

    # Submission business rules (requirements: "more than 30 units ... a typo", "no more than a year out").
    max_units_per_procedure: int = 30
    max_months_ahead: int = 12
    max_procedures_per_request: int = 25
    max_clinical_note_chars: int = 20_000

    # Review SLA: a case is due this many days after it is submitted, by priority (POC assumption; tune here).
    sla_days_low: int = 14
    sla_days_standard: int = 3
    sla_days_expedited: int = 2

    # After a case is created, the same facility + physician + member + CPT cannot open another initial case for this
    # many days; the same number of days is how long a non-affirm UTN can be used to file a resubmission.
    duplicate_window_days: int = 15
    resubmission_window_days: int = 15

    # Wizard: an eligibility result is only good for creating a case for this long, and only once.
    eligibility_check_ttl_minutes: int = 60

    # Letter delivery by fax (outbox + dispatcher). The sender is simulated locally; see services/delivery.py.
    fax_max_attempts: int = 5
    fax_auto_dispatch: bool = True  # also dispatch right after a decision commits; the outbox makes this best-effort

    # PDF uploads. Local disk behind DocumentStorage; swap the implementation for S3 on AWS.
    storage_dir: str = "./storage"
    max_upload_bytes: int = 10 * 1024 * 1024

    @model_validator(mode="after")
    def _refuse_dev_secret_outside_local(self) -> "Settings":
        if self.environment != "local" and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("PA_JWT_SECRET must be set when PA_ENVIRONMENT is not 'local'")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
