"""case_metadata also stores the readable values (NPIs, MBI, names, case number), not only the ids behind them.

The foreign keys stay: they are the integrity. These extra columns are a snapshot of what was submitted, filled in by
the database itself when the row is inserted, so the table reads sensibly in any database viewer and the audit record
no longer depends on joining five other tables. They cannot change afterwards, like the rest of the submitted content.
"""

from alembic import op

revision = "0014"
down_revision = "0013"

SQL = """
ALTER TABLE case_metadata
    ADD COLUMN case_number          text,
    ADD COLUMN facility_npi         text,
    ADD COLUMN facility_name        text,
    ADD COLUMN facility_medicare_id text,
    ADD COLUMN physician_npi        text,
    ADD COLUMN physician_name       text,
    ADD COLUMN physician_medicare_id text,
    ADD COLUMN member_number        text,
    ADD COLUMN member_name          text,
    ADD COLUMN requester_name       text,
    ADD COLUMN submitted_by_name    text,
    ADD COLUMN document_name        text;

CREATE FUNCTION case_metadata_fill_readable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.case_number := (SELECT c.case_number FROM cases c WHERE c.id = NEW.case_id);
    SELECT f.npi, f.name INTO NEW.facility_npi, NEW.facility_name FROM facilities f WHERE f.id = NEW.facility_id;
    NEW.facility_medicare_id :=
        (SELECT e.medicare_id FROM provider_enrollments e WHERE e.id = NEW.facility_enrollment_id);
    SELECT p.npi, 'Dr. ' || p.first_name || ' ' || p.last_name INTO NEW.physician_npi, NEW.physician_name
        FROM physicians p WHERE p.id = NEW.physician_id;
    NEW.physician_medicare_id :=
        (SELECT e.medicare_id FROM provider_enrollments e WHERE e.id = NEW.physician_enrollment_id);
    SELECT m.member_number, concat_ws(' ', m.first_name, m.middle_name, m.last_name)
        INTO NEW.member_number, NEW.member_name FROM members m WHERE m.id = NEW.member_id;
    NEW.requester_name := (SELECT r.name FROM requesters r WHERE r.id = NEW.requester_id);
    NEW.submitted_by_name := (SELECT u.display_name FROM users u WHERE u.id = NEW.submitted_by);
    NEW.document_name := (SELECT d.original_filename FROM documents d WHERE d.id = NEW.document_id);
    RETURN NEW;
END $$;

CREATE TRIGGER trg_case_metadata_fill_readable BEFORE INSERT ON case_metadata
    FOR EACH ROW EXECUTE FUNCTION case_metadata_fill_readable();

-- existing rows: fill them once (the guard would refuse the update of a decided case, so it is off for this statement)
ALTER TABLE case_metadata DISABLE TRIGGER trg_case_metadata_guard;
UPDATE case_metadata m SET
    case_number = c.case_number,
    facility_npi = f.npi, facility_name = f.name,
    facility_medicare_id = fe.medicare_id,
    physician_npi = p.npi, physician_name = 'Dr. ' || p.first_name || ' ' || p.last_name,
    physician_medicare_id = pe.medicare_id,
    member_number = mb.member_number, member_name = concat_ws(' ', mb.first_name, mb.middle_name, mb.last_name),
    requester_name = r.name, submitted_by_name = u.display_name, document_name = d.original_filename
FROM cases c, facilities f, provider_enrollments fe, physicians p, provider_enrollments pe, members mb,
     requesters r, users u, documents d
WHERE c.id = m.case_id AND f.id = m.facility_id AND fe.id = m.facility_enrollment_id AND p.id = m.physician_id
  AND pe.id = m.physician_enrollment_id AND mb.id = m.member_id AND r.id = m.requester_id
  AND u.id = m.submitted_by AND d.id = m.document_id;
ALTER TABLE case_metadata ENABLE TRIGGER trg_case_metadata_guard;

ALTER TABLE case_metadata
    ALTER COLUMN case_number SET NOT NULL, ALTER COLUMN facility_npi SET NOT NULL,
    ALTER COLUMN facility_name SET NOT NULL, ALTER COLUMN facility_medicare_id SET NOT NULL,
    ALTER COLUMN physician_npi SET NOT NULL, ALTER COLUMN physician_name SET NOT NULL,
    ALTER COLUMN physician_medicare_id SET NOT NULL, ALTER COLUMN member_number SET NOT NULL,
    ALTER COLUMN member_name SET NOT NULL, ALTER COLUMN requester_name SET NOT NULL,
    ALTER COLUMN submitted_by_name SET NOT NULL, ALTER COLUMN document_name SET NOT NULL;

-- the readable values are part of the submitted content, so they are just as immutable
CREATE OR REPLACE FUNCTION case_metadata_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'case_metadata cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.decision IS NOT NULL THEN
        RAISE EXCEPTION 'case % is decided and final', OLD.case_id USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.case_id <> OLD.case_id OR NEW.facility_id <> OLD.facility_id OR NEW.physician_id <> OLD.physician_id
       OR NEW.facility_enrollment_id <> OLD.facility_enrollment_id
       OR NEW.physician_enrollment_id <> OLD.physician_enrollment_id OR NEW.member_id <> OLD.member_id
       OR NEW.requester_id <> OLD.requester_id OR NEW.document_id <> OLD.document_id
       OR NEW.provider_check_id <> OLD.provider_check_id OR NEW.member_check_id <> OLD.member_check_id
       OR NEW.diagnosis_code <> OLD.diagnosis_code OR NEW.date_of_service <> OLD.date_of_service
       OR NEW.place_of_service <> OLD.place_of_service OR NEW.part_type <> OLD.part_type
       OR NEW.submitted_by <> OLD.submitted_by OR NEW.unique_id <> OLD.unique_id
       OR NEW.case_number <> OLD.case_number OR NEW.facility_npi <> OLD.facility_npi
       OR NEW.facility_name <> OLD.facility_name OR NEW.facility_medicare_id <> OLD.facility_medicare_id
       OR NEW.physician_npi <> OLD.physician_npi OR NEW.physician_name <> OLD.physician_name
       OR NEW.physician_medicare_id <> OLD.physician_medicare_id OR NEW.member_number <> OLD.member_number
       OR NEW.member_name <> OLD.member_name OR NEW.requester_name <> OLD.requester_name
       OR NEW.submitted_by_name <> OLD.submitted_by_name OR NEW.document_name <> OLD.document_name
       OR NEW.clinical_note IS DISTINCT FROM OLD.clinical_note OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'submitted case content is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
