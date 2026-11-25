"""Letter release: decision letters are held until an admin approves sending them.

* letter_releases: one append-only row per case = "an admin approved sending this case's letters, at this time"
* a release is only possible for a decided case
* a fax delivery can only be created for a letter whose case has been released (nothing is faxed before approval)
* audit_events gains the 'letters_released' action
"""

from alembic import op

revision = "0003"
down_revision = "0002"

SQL = """
CREATE TABLE letter_releases (
    case_id     uuid PRIMARY KEY REFERENCES cases(id),
    released_by uuid NOT NULL REFERENCES users(id),
    released_at timestamptz NOT NULL,
    note        text
);

-- Cases decided before this step existed were already delivered under the old rules: record them as released.
INSERT INTO letter_releases (case_id, released_by, released_at, note)
SELECT m.case_id, m.decided_by, coalesce(m.decided_at, now()), 'backfilled: delivered before the approval step existed'
FROM case_metadata m WHERE m.decision IS NOT NULL;

CREATE TRIGGER trg_letter_releases_no_change BEFORE UPDATE OR DELETE ON letter_releases
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE FUNCTION letter_releases_require_decision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM case_metadata m WHERE m.case_id = NEW.case_id AND m.decision IS NOT NULL) THEN
        RAISE EXCEPTION 'letters can only be released for a decided case'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_letter_releases_require_decision BEFORE INSERT ON letter_releases
    FOR EACH ROW EXECUTE FUNCTION letter_releases_require_decision();

CREATE FUNCTION letter_deliveries_require_release() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM letters l JOIN letter_releases r ON r.case_id = l.case_id WHERE l.id = NEW.letter_id
    ) THEN
        RAISE EXCEPTION 'a letter cannot be delivered before an admin releases it'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_letter_deliveries_require_release BEFORE INSERT ON letter_deliveries
    FOR EACH ROW EXECUTE FUNCTION letter_deliveries_require_release();

ALTER TABLE audit_events DROP CONSTRAINT audit_events_action_check;
ALTER TABLE audit_events ADD CONSTRAINT audit_events_action_check
    CHECK (action IN ('created','claimed','assigned','reassigned','decided','letters_released'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
