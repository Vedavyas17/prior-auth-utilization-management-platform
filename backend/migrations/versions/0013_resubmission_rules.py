"""A resubmission must name the case it challenges, and each case can be challenged once."""

from alembic import op

revision = "0013"
down_revision = "0012"

SQL = """
ALTER TABLE cases ADD CONSTRAINT resubmission_names_previous_case
    CHECK (request_type <> 'Resubmission' OR previous_case_id IS NOT NULL);
CREATE UNIQUE INDEX ux_cases_one_resubmission_per_case ON cases (previous_case_id)
    WHERE request_type = 'Resubmission';
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
