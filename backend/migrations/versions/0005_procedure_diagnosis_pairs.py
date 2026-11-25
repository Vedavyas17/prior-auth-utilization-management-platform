"""Which diagnoses are accepted for which procedure (drives the diagnosis dropdown and a server-side rule)."""

from alembic import op

revision = "0005"
down_revision = "0004"

SQL = """
CREATE TABLE procedure_diagnosis_pairs (
    procedure_code text NOT NULL REFERENCES procedure_codes(code),
    diagnosis_code text NOT NULL REFERENCES diagnosis_codes(code),
    PRIMARY KEY (procedure_code, diagnosis_code)
);
CREATE INDEX ix_pdp_diagnosis ON procedure_diagnosis_pairs(diagnosis_code);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
