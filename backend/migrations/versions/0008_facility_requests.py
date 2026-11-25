"""A new facility needs the admin's permission.

* facility_requests: someone asks to join (name, NPI, type, state, time zone, first staff login, Medicare Part A / B
  details). Nothing exists (no facility, no login, no enrollment) until an admin approves; a rejection keeps its reason.
* registry_events: applicants are not users yet, so the actor may be empty for the single 'facility_requested' action.
"""

from alembic import op

revision = "0008"
down_revision = "0007"

SQL = """
CREATE TABLE facility_requests (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name               text NOT NULL,
    npi                varchar(10) NOT NULL CHECK (npi ~ '^[0-9]{10}$'),
    facility_type      text NOT NULL CHECK (facility_type IN
                       ('hospital_outpatient','ambulatory_surgery_center','physician_office','home')),
    state              varchar(2) NOT NULL,
    timezone           text NOT NULL,
    staff_display_name text NOT NULL,
    requester_name     text,
    enrollments        jsonb NOT NULL,
    status             text NOT NULL DEFAULT 'awaiting_admin'
                       CHECK (status IN ('awaiting_admin','approved','rejected')),
    submitted_at       timestamptz NOT NULL,
    decided_by_user_id uuid REFERENCES users(id),
    decided_at         timestamptz,
    rejection_reason   text,
    facility_id        uuid REFERENCES facilities(id),
    CONSTRAINT rejection_needs_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT approved_means_facility CHECK ((status = 'approved') = (facility_id IS NOT NULL))
);
-- one open request per NPI
CREATE UNIQUE INDEX ux_facility_requests_open_npi ON facility_requests(npi) WHERE status = 'awaiting_admin';

ALTER TABLE registry_events ALTER COLUMN actor_user_id DROP NOT NULL;
ALTER TABLE registry_events ADD CONSTRAINT only_applicants_have_no_actor
    CHECK (actor_user_id IS NOT NULL OR action = 'facility_requested');
ALTER TABLE registry_events DROP CONSTRAINT registry_events_action_check;
ALTER TABLE registry_events ADD CONSTRAINT registry_events_action_check CHECK (action IN
    ('facility_registered','physician_added','physician_linked','member_added','member_linked','enrollment_added',
     'coverage_added','physician_facility_approved','physician_approved','physician_rejected',
     'facility_requested','facility_request_approved','facility_request_rejected'));
ALTER TABLE registry_events DROP CONSTRAINT registry_events_entity_type_check;
ALTER TABLE registry_events ADD CONSTRAINT registry_events_entity_type_check CHECK (entity_type IN
    ('facility','physician','member','enrollment','coverage','facility_request'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
