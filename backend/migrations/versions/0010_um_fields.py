"""Richer case fields: type, request type, priority and SLA, place-of-service code, versioning, demographics.

cases:                      case_type, request_type, priority, due_date (SLA), claim_id, previous_case_id,
                            created_via, service_request_end_date
case_metadata:              place_of_service_code (generated from place_of_service), in_review_at, updated_at,
                            last_updated_by, version (optimistic locking)
case_procedures:            modifier, decision_date
dimensions:                 members (gender, address), physicians / facilities (address, phone), provider_enrollments
                            (ptan), requesters (fax), procedure_codes (max_requested_units, guideline_id)

Everything the submitter chose is immutable once submitted (the guards below are replaced to say so).
"""

from alembic import op

revision = "0010"
down_revision = "0009"

SQL = """
-- ============================================================ cases
ALTER TABLE cases
    ADD COLUMN case_type text NOT NULL DEFAULT 'PA' CHECK (case_type IN ('PA','PREPAY')),
    ADD COLUMN request_type text NOT NULL DEFAULT 'Initial' CHECK (request_type IN ('Initial','Resubmission')),
    ADD COLUMN priority text NOT NULL DEFAULT 'standard' CHECK (priority IN ('low','standard','expedited')),
    ADD COLUMN due_date timestamptz,
    ADD COLUMN claim_id text,
    ADD COLUMN previous_case_id uuid REFERENCES cases(id),
    ADD COLUMN created_via text NOT NULL DEFAULT 'portal' CHECK (created_via IN ('portal','fax','esmd','api')),
    ADD COLUMN service_request_end_date date;
ALTER TABLE cases DISABLE TRIGGER trg_cases_guard;
UPDATE cases SET due_date = created_at + interval '7 days' WHERE due_date IS NULL;
ALTER TABLE cases ENABLE TRIGGER trg_cases_guard;
ALTER TABLE cases ALTER COLUMN due_date SET DEFAULT (now() + interval '7 days');
ALTER TABLE cases ALTER COLUMN due_date SET NOT NULL;
ALTER TABLE cases ADD CONSTRAINT claim_only_for_prepayment CHECK (claim_id IS NULL OR case_type = 'PREPAY');
ALTER TABLE cases ADD CONSTRAINT prepayment_needs_claim CHECK (case_type <> 'PREPAY' OR claim_id IS NOT NULL);
ALTER TABLE cases ADD CONSTRAINT previous_case_only_on_resubmission
    CHECK (previous_case_id IS NULL OR request_type = 'Resubmission');
CREATE INDEX ix_cases_due_date ON cases(due_date);
CREATE INDEX ix_cases_priority ON cases(priority);

CREATE OR REPLACE FUNCTION cases_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'cases cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.status <> 'ready_for_review' THEN
        RAISE EXCEPTION 'case % is decided and final', OLD.id USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.case_number <> OLD.case_number OR NEW.case_name <> OLD.case_name
       OR NEW.created_at <> OLD.created_at OR NEW.case_type <> OLD.case_type OR NEW.request_type <> OLD.request_type
       OR NEW.priority <> OLD.priority OR NEW.due_date <> OLD.due_date OR NEW.created_via <> OLD.created_via
       OR NEW.claim_id IS DISTINCT FROM OLD.claim_id OR NEW.previous_case_id IS DISTINCT FROM OLD.previous_case_id
       OR NEW.service_request_end_date IS DISTINCT FROM OLD.service_request_end_date THEN
        RAISE EXCEPTION 'case identity is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.status = 'ready_for_review' OR NOT EXISTS (
        SELECT 1 FROM case_metadata m
        WHERE m.case_id = NEW.id AND m.decision = NEW.status AND m.decided_by IS NOT NULL
          AND m.utn IS NOT DISTINCT FROM NEW.utn) THEN
        RAISE EXCEPTION 'case status must match the decision recorded in case_metadata'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;

-- ============================================================ case_metadata
ALTER TABLE case_metadata
    ADD COLUMN place_of_service_code varchar(2) GENERATED ALWAYS AS (
        CASE place_of_service
            WHEN 'physician_office' THEN '11'
            WHEN 'home' THEN '12'
            WHEN 'hospital_outpatient' THEN '22'
            WHEN 'ambulatory_surgery_center' THEN '24'
        END) STORED,
    ADD COLUMN in_review_at timestamptz,
    ADD COLUMN updated_at timestamptz,
    ADD COLUMN last_updated_by uuid REFERENCES users(id),
    ADD COLUMN version integer NOT NULL DEFAULT 1;

-- ============================================================ case_procedures
ALTER TABLE case_procedures
    ADD COLUMN modifier text CHECK (modifier IS NULL OR modifier ~ '^[A-Z0-9]{2}(/[A-Z0-9]{2}){0,3}$'),
    ADD COLUMN decision_date date;
CREATE OR REPLACE FUNCTION case_procedures_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'case_procedures rows cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.decision IS NOT NULL THEN
        RAISE EXCEPTION 'procedure decision is final' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.case_id <> OLD.case_id OR NEW.line_number <> OLD.line_number
       OR NEW.is_primary <> OLD.is_primary OR NEW.code <> OLD.code OR NEW.units <> OLD.units
       OR NEW.modifier IS DISTINCT FROM OLD.modifier THEN
        RAISE EXCEPTION 'submitted procedure content is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;

-- ============================================================ dimensions
ALTER TABLE members
    ADD COLUMN gender text CHECK (gender IS NULL OR gender IN ('F','M','U')),
    ADD COLUMN address_line1 text, ADD COLUMN city text,
    ADD COLUMN state varchar(2), ADD COLUMN postal_code varchar(10);
ALTER TABLE physicians
    ADD COLUMN address_line1 text, ADD COLUMN city text, ADD COLUMN postal_code varchar(10), ADD COLUMN phone text;
ALTER TABLE facilities
    ADD COLUMN address_line1 text, ADD COLUMN city text, ADD COLUMN postal_code varchar(10), ADD COLUMN phone text;
ALTER TABLE provider_enrollments
    ADD COLUMN ptan text CHECK (ptan IS NULL OR ptan ~ '^[A-Z0-9]{6,10}$');
ALTER TABLE requesters ADD COLUMN fax text;
ALTER TABLE procedure_codes
    ADD COLUMN max_requested_units smallint CHECK (max_requested_units IS NULL OR max_requested_units BETWEEN 1 AND 99),
    ADD COLUMN guideline_id text;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
