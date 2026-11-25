"""Registry: who may add facilities, physicians, members, enrollments and coverage, and an append-only record of it.

* registry_events: one append-only row per registry change (who, what, when, for which facility)
* members.member_number must look like a member number (6-20 letters/digits, upper case)
"""

from alembic import op

revision = "0006"
down_revision = "0005"

SQL = """
CREATE TABLE registry_events (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_user_id uuid NOT NULL REFERENCES users(id),
    actor_role    text NOT NULL,
    action        text NOT NULL CHECK (action IN ('facility_registered','physician_added','physician_linked',
                  'member_added','member_linked','enrollment_added','coverage_added')),
    entity_type   text NOT NULL CHECK (entity_type IN ('facility','physician','member','enrollment','coverage')),
    entity_id     uuid NOT NULL,
    facility_id   uuid REFERENCES facilities(id),
    details       jsonb NOT NULL DEFAULT '{}'::jsonb,
    tracking_id   uuid,
    occurred_at   timestamptz NOT NULL
);
CREATE INDEX ix_registry_events_facility ON registry_events(facility_id, id);
CREATE TRIGGER trg_registry_events_no_change BEFORE UPDATE OR DELETE ON registry_events
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_registry_events_no_truncate BEFORE TRUNCATE ON registry_events
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

ALTER TABLE members ADD CONSTRAINT member_number_shape CHECK (member_number ~ '^[A-Z0-9]{6,20}$');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
