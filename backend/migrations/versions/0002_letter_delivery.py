"""Letter tracking ids and fax delivery (transactional outbox).

* every letter gets a unique, human-quotable tracking id (LTR-yy########)
* physicians get a fax number
* letter_deliveries: one outbox row per letter per channel, written in the decision transaction; a dispatcher sends it
  later, so a decision can never be committed without its delivery being recorded (or lost on a crash)
"""

from alembic import op

revision = "0002"
down_revision = "0001"

SQL = """
CREATE SEQUENCE letter_tracking_seq;

ALTER TABLE physicians ADD COLUMN fax_number text;

-- letters are append-only; allow the one-time backfill, then re-arm the guard
ALTER TABLE letters DISABLE TRIGGER trg_letters_no_change;
ALTER TABLE letters ADD COLUMN tracking_id text;
UPDATE letters SET tracking_id =
    'LTR-' || to_char(created_at, 'YY') || lpad(nextval('letter_tracking_seq')::text, 8, '0');
ALTER TABLE letters ALTER COLUMN tracking_id SET NOT NULL;
ALTER TABLE letters ADD CONSTRAINT letters_tracking_id_key UNIQUE (tracking_id);
ALTER TABLE letters ENABLE TRIGGER trg_letters_no_change;

CREATE TABLE letter_deliveries (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    letter_id          uuid NOT NULL REFERENCES letters(id),
    channel            text NOT NULL CHECK (channel IN ('fax')),
    recipient_npi      varchar(10) NOT NULL CHECK (recipient_npi ~ '^[0-9]{10}$'),
    destination        text,  -- the fax number; NULL when none is on file
    status             text NOT NULL CHECK (status IN ('queued','sent','failed')),
    attempts           integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    last_error         text,
    provider_reference text,
    created_at         timestamptz NOT NULL,
    last_attempt_at    timestamptz,
    sent_at            timestamptz,
    UNIQUE (letter_id, channel),
    CONSTRAINT sent_iff_sent_at CHECK ((status = 'sent') = (sent_at IS NOT NULL)),
    CONSTRAINT queued_needs_destination CHECK (status <> 'queued' OR destination IS NOT NULL)
);
CREATE INDEX ix_letter_deliveries_status ON letter_deliveries(status, created_at);

-- A delivery's identity never changes, it can't be deleted, and "sent" is final.
CREATE FUNCTION letter_deliveries_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'letter_deliveries rows cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.status = 'sent' THEN
        RAISE EXCEPTION 'letter % was already delivered', OLD.letter_id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.letter_id <> OLD.letter_id OR NEW.channel <> OLD.channel
       OR NEW.recipient_npi <> OLD.recipient_npi OR NEW.destination IS DISTINCT FROM OLD.destination
       OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'delivery target is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_letter_deliveries_guard BEFORE UPDATE OR DELETE ON letter_deliveries
    FOR EACH ROW EXECUTE FUNCTION letter_deliveries_guard();
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
