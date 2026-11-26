"""A read-only view with one readable row per case: the values first, no ids to decode.

For anyone looking at the database directly (a viewer, a report, support). It reads the same tables, adds nothing to
store and cannot change any data.
"""

from alembic import op

revision = "0015"
down_revision = "0014"

SQL = """
CREATE VIEW case_overview AS
SELECT
    c.case_number,
    c.status,
    c.request_type,
    p.case_number            AS challenges_case,
    c.priority,
    c.utn,
    m.unique_id              AS submission_id,
    m.facility_npi,
    m.facility_name,
    m.physician_npi,
    m.physician_name,
    m.member_number          AS mbi,
    m.member_name,
    m.diagnosis_code,
    m.part_type,
    m.place_of_service,
    m.date_of_service,
    m.requester_name,
    m.submitted_by_name,
    m.document_name,
    ur.display_name          AS assigned_reviewer,
    ud.display_name          AS decided_by,
    m.decision,
    m.decision_reason,
    c.created_at,
    c.due_date,
    m.decided_at
FROM cases c
JOIN case_metadata m ON m.case_id = c.id
LEFT JOIN cases p  ON p.id = c.previous_case_id
LEFT JOIN users ur ON ur.id = m.assigned_reviewer_id
LEFT JOIN users ud ON ud.id = m.decided_by;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
