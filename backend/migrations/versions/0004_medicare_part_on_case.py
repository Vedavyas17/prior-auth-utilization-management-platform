"""A case is for ONE Medicare part (A or B), and the database enforces it.

* eligibility_checks.part_type and case_metadata.part_type record which part the case is for
* a case_metadata row can only be inserted if BOTH the facility enrollment and the physician enrollment it points
  to are approved enrollments of THAT part belonging to THAT facility / physician (a Part B enrollment cannot back
  a Part A case), and the physician is part of the facility
* part_type joins the immutable columns of a submitted case
"""

from alembic import op

revision = "0004"
down_revision = "0003"

SQL = """
-- eligibility_checks are append-only: allow the one-time backfill, then re-arm the guard
ALTER TABLE eligibility_checks DISABLE TRIGGER trg_eligibility_checks_no_change;
ALTER TABLE eligibility_checks ADD COLUMN part_type varchar(1) CHECK (part_type IN ('A','B'));
UPDATE eligibility_checks c SET part_type = coalesce(
    (SELECT e.part_type FROM provider_enrollments e WHERE e.id = c.facility_enrollment_id),
    CASE WHEN c.place_of_service = 'hospital_outpatient' THEN 'A' ELSE 'B' END)
WHERE c.kind = 'provider';
ALTER TABLE eligibility_checks ADD CONSTRAINT provider_check_has_part
    CHECK ((kind = 'provider') = (part_type IS NOT NULL));
ALTER TABLE eligibility_checks ENABLE TRIGGER trg_eligibility_checks_no_change;

ALTER TABLE case_metadata DISABLE TRIGGER trg_case_metadata_guard;
ALTER TABLE case_metadata ADD COLUMN part_type varchar(1);
UPDATE case_metadata m SET part_type = e.part_type FROM provider_enrollments e WHERE e.id = m.facility_enrollment_id;
ALTER TABLE case_metadata ALTER COLUMN part_type SET NOT NULL;
ALTER TABLE case_metadata ADD CONSTRAINT case_part_is_a_or_b CHECK (part_type IN ('A','B'));
ALTER TABLE case_metadata ENABLE TRIGGER trg_case_metadata_guard;

CREATE FUNCTION case_metadata_part_consistency() RETURNS trigger LANGUAGE plpgsql AS $$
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
                   WHERE fp.facility_id = NEW.facility_id AND fp.physician_id = NEW.physician_id) THEN
        RAISE EXCEPTION 'the physician is not part of the facility' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_case_metadata_part_consistency BEFORE INSERT ON case_metadata
    FOR EACH ROW EXECUTE FUNCTION case_metadata_part_consistency();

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
       OR NEW.submitted_by <> OLD.submitted_by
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
