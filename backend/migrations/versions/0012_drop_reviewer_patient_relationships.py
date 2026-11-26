"""Reviewers no longer have a "treats this patient" restriction, so the table that recorded it is dropped."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("DROP TABLE reviewer_patient_relationships")


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
