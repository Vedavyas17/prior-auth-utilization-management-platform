"""Approval flows for the registry.

* facility_physicians.approval_status: a physician added by facility staff goes
  awaiting_facility -> awaiting_admin -> approved (or rejected). Only an approved link may be used on a case; the
  database re-checks that when a case is inserted.
* facility_patients: a member added by facility staff is approved by the facility itself or by one of its approved
  physicians (recorded who/when). No admin step for members.
* registry_events: new actions for the approvals.
"""

from alembic import op

revision = "0007"
down_revision = "0006"

SQL = """
ALTER TABLE facility_physicians
    ADD COLUMN approval_status text NOT NULL DEFAULT 'approved'
        CHECK (approval_status IN ('awaiting_facility','awaiting_admin','approved','rejected')),
    ADD COLUMN requested_by_user_id uuid REFERENCES users(id),
    ADD COLUMN requested_at timestamptz,
    ADD COLUMN facility_approved_by_user_id uuid REFERENCES users(id),
    ADD COLUMN facility_approved_at timestamptz,
    ADD COLUMN decided_by_user_id uuid REFERENCES users(id),
    ADD COLUMN decided_at timestamptz,
    ADD COLUMN rejection_reason text;
ALTER TABLE facility_physicians ADD CONSTRAINT admin_queue_needs_facility_approval
    CHECK (approval_status <> 'awaiting_admin' OR facility_approved_by_user_id IS NOT NULL);
ALTER TABLE facility_physicians ADD CONSTRAINT rejection_needs_reason
    CHECK (approval_status <> 'rejected' OR rejection_reason IS NOT NULL);

ALTER TABLE facility_patients
    ADD COLUMN approved_by_kind text NOT NULL DEFAULT 'facility' CHECK (approved_by_kind IN ('facility','physician')),
    ADD COLUMN approved_by_physician_id uuid,
    ADD COLUMN approved_by_user_id uuid REFERENCES users(id),
    ADD COLUMN approved_at timestamptz;
ALTER TABLE facility_patients ADD CONSTRAINT approver_matches_kind
    CHECK ((approved_by_kind = 'physician') = (approved_by_physician_id IS NOT NULL));
-- the approving physician must belong to the SAME facility
ALTER TABLE facility_patients ADD CONSTRAINT approver_is_a_physician_of_the_facility
    FOREIGN KEY (facility_id, approved_by_physician_id) REFERENCES facility_physicians(facility_id, physician_id);

CREATE OR REPLACE FUNCTION case_metadata_part_consistency() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM provider_enrollments e WHERE e.id = NEW.facility_enrollment_id
                   AND e.facility_id = NEW.facility_id AND e.part_type = NEW.part_type AND e.status = 'approved') THEN
        RAISE EXCEPTION 'the facility is not enrolled in Medicare Part %', NEW.part_type
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM provider_enrollments e WHERE e.id = NEW.physician_enrollment_id
                   AND e.physician_id = NEW.physician_id AND e.part_type = NEW.part_type AND e.status = 'approved') THEN
        RAISE EXCEPTION 'the physician is not enrolled in Medicare Part %', NEW.part_type
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM facility_physicians fp
                   WHERE fp.facility_id = NEW.facility_id AND fp.physician_id = NEW.physician_id
                   AND fp.approval_status = 'approved') THEN
        RAISE EXCEPTION 'the physician is not an approved physician of the facility'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;

ALTER TABLE registry_events DROP CONSTRAINT registry_events_action_check;
ALTER TABLE registry_events ADD CONSTRAINT registry_events_action_check CHECK (action IN
    ('facility_registered','physician_added','physician_linked','member_added','member_linked','enrollment_added',
     'coverage_added','physician_facility_approved','physician_approved','physician_rejected'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
