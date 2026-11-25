"""Initial schema: dimensions + the case / case_metadata fact tables.

Dimensions (reference data): facilities, physicians, provider_enrollments (Medicare Part A/B), members, coverages,
requesters, procedure_codes, diagnosis_codes. Facts: cases (id, name, status, utn) and case_metadata (the fact table:
one FK per dimension, plus assignment and decision). Evidence: eligibility_checks, documents, letters, audit_events,
submission_attempts.

Integrity that must hold no matter which code path (or engineer, or psql session) touches the data lives HERE:
  * a case can only become affirm / non_affirm / dismissal if case_metadata records who decided it and when
  * decided cases, their line decisions, letters and audit rows can never change
  * affirm / non_affirm always carry a UTN, dismissal never does and always carries a reason
"""

from alembic import op

revision = "0001"
down_revision = None

SCHEMA = """
-- ============================================================ identity
CREATE TABLE users (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    role         text NOT NULL CHECK (role IN ('member','provider_office','reviewer','admin')),
    display_name text NOT NULL,
    is_active    boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- ============================================================ dimensions: providers
CREATE TABLE facilities (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name          text NOT NULL,
    npi           varchar(10) NOT NULL UNIQUE CHECK (npi ~ '^[0-9]{10}$'),
    facility_type text NOT NULL CHECK (facility_type IN
                  ('hospital_outpatient','ambulatory_surgery_center','physician_office','home')),
    state         varchar(2) NOT NULL,
    timezone      text NOT NULL,
    is_active     boolean NOT NULL DEFAULT true
);

CREATE TABLE office_staff (
    user_id     uuid PRIMARY KEY REFERENCES users(id),
    facility_id uuid NOT NULL REFERENCES facilities(id)
);

CREATE TABLE physicians (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    first_name text NOT NULL,
    last_name  text NOT NULL,
    npi        varchar(10) NOT NULL UNIQUE CHECK (npi ~ '^[0-9]{10}$'),
    specialty  text,
    state      varchar(2) NOT NULL,
    is_active  boolean NOT NULL DEFAULT true
);

CREATE TABLE facility_physicians (
    facility_id  uuid NOT NULL REFERENCES facilities(id),
    physician_id uuid NOT NULL REFERENCES physicians(id),
    PRIMARY KEY (facility_id, physician_id)
);

-- Medicare Part A / Part B enrollment for a facility OR a physician.
CREATE TABLE provider_enrollments (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id     uuid REFERENCES facilities(id),
    physician_id    uuid REFERENCES physicians(id),
    part_type       text NOT NULL CHECK (part_type IN ('A','B')),
    enrollment_type text NOT NULL,
    medicare_id     text NOT NULL,
    mac_name        text NOT NULL,
    status          text NOT NULL CHECK (status IN ('approved','pending','revoked')),
    effective_date  date NOT NULL,
    end_date        date,
    CHECK ((facility_id IS NULL) <> (physician_id IS NULL)),
    CHECK (end_date IS NULL OR end_date >= effective_date)
);
CREATE INDEX ix_enrollments_facility ON provider_enrollments(facility_id);
CREATE INDEX ix_enrollments_physician ON provider_enrollments(physician_id);

CREATE TABLE requesters (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id uuid NOT NULL REFERENCES facilities(id),
    name        text NOT NULL,
    title       text,
    phone       text,
    email       text,
    is_active   boolean NOT NULL DEFAULT true
);

-- ============================================================ dimensions: members
CREATE TABLE members (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       uuid UNIQUE REFERENCES users(id),
    member_number text NOT NULL UNIQUE,
    first_name    text NOT NULL,
    middle_name   text,
    last_name     text NOT NULL,
    date_of_birth date NOT NULL
);

CREATE TABLE coverages (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    member_id  uuid NOT NULL REFERENCES members(id),
    plan_name  text NOT NULL,
    start_date date NOT NULL,
    end_date   date,
    CHECK (end_date IS NULL OR end_date >= start_date)
);
CREATE INDEX ix_coverages_member_id ON coverages(member_id);

CREATE TABLE facility_patients (
    facility_id uuid NOT NULL REFERENCES facilities(id),
    member_id   uuid NOT NULL REFERENCES members(id),
    PRIMARY KEY (facility_id, member_id)
);

CREATE TABLE reviewer_patient_relationships (
    reviewer_id uuid NOT NULL REFERENCES users(id),
    member_id   uuid NOT NULL REFERENCES members(id),
    PRIMARY KEY (reviewer_id, member_id)
);

-- ============================================================ dimensions: clinical codes
CREATE TABLE procedure_codes (
    code                text PRIMARY KEY,
    code_system         text NOT NULL CHECK (code_system IN ('CPT','HCPCS')),
    short_description   text NOT NULL,
    requires_prior_auth boolean NOT NULL DEFAULT true
);

CREATE TABLE diagnosis_codes (
    code              text PRIMARY KEY,
    short_description text NOT NULL
);

-- ============================================================ evidence of the wizard steps
CREATE TABLE eligibility_checks (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind                    text NOT NULL CHECK (kind IN ('provider','member')),
    performed_by            uuid NOT NULL REFERENCES users(id),
    facility_id             uuid NOT NULL REFERENCES facilities(id),
    date_of_service         date NOT NULL,
    place_of_service        text,
    physician_id            uuid REFERENCES physicians(id),
    facility_enrollment_id  uuid REFERENCES provider_enrollments(id),
    physician_enrollment_id uuid REFERENCES provider_enrollments(id),
    member_id               uuid REFERENCES members(id),
    eligible                boolean NOT NULL,
    request                 jsonb NOT NULL,
    result                  jsonb NOT NULL,
    tracking_id             uuid,
    created_at              timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_eligibility_checks_facility ON eligibility_checks(facility_id, created_at DESC);

CREATE TABLE documents (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    facility_id       uuid NOT NULL REFERENCES facilities(id),
    uploaded_by       uuid NOT NULL REFERENCES users(id),
    original_filename text NOT NULL,
    content_type      text NOT NULL,
    size_bytes        integer NOT NULL CHECK (size_bytes > 0),
    sha256            text NOT NULL,
    storage_key       text NOT NULL UNIQUE,
    created_at        timestamptz NOT NULL DEFAULT now()
);

-- ============================================================ the case: thin record + fact table
CREATE SEQUENCE case_number_seq;
CREATE SEQUENCE utn_seq;

CREATE TABLE cases (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_number text NOT NULL UNIQUE
                DEFAULT ('PA-' || lpad(nextval('case_number_seq')::text, 8, '0')),
    case_name   text NOT NULL,
    status      text NOT NULL CHECK (status IN ('ready_for_review','affirm','non_affirm','dismissal')),
    utn         varchar(14) UNIQUE,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT utn_iff_affirm_or_non_affirm CHECK ((status IN ('affirm','non_affirm')) = (utn IS NOT NULL))
);
CREATE INDEX ix_cases_status_created ON cases(status, created_at);

CREATE TABLE case_metadata (
    case_id                 uuid PRIMARY KEY REFERENCES cases(id),
    -- one FK per dimension
    facility_id             uuid NOT NULL REFERENCES facilities(id),
    physician_id            uuid NOT NULL REFERENCES physicians(id),
    facility_enrollment_id  uuid NOT NULL REFERENCES provider_enrollments(id),
    physician_enrollment_id uuid NOT NULL REFERENCES provider_enrollments(id),
    member_id               uuid NOT NULL REFERENCES members(id),
    requester_id            uuid NOT NULL REFERENCES requesters(id),
    diagnosis_code          text NOT NULL,
    -- evidence: each wizard step is usable by exactly one case
    document_id             uuid NOT NULL UNIQUE REFERENCES documents(id),
    provider_check_id       uuid NOT NULL UNIQUE REFERENCES eligibility_checks(id),
    member_check_id         uuid NOT NULL UNIQUE REFERENCES eligibility_checks(id),
    date_of_service         date NOT NULL,
    place_of_service        text NOT NULL,
    submitted_by            uuid NOT NULL REFERENCES users(id),
    clinical_note           text,
    -- assignment
    assigned_reviewer_id    uuid REFERENCES users(id),
    assigned_by             uuid REFERENCES users(id),
    assigned_at             timestamptz,
    -- decision
    decision                text CHECK (decision IN ('affirm','non_affirm','dismissal')),
    decision_reason         text,
    dismissal_reason_code   text CHECK (dismissal_reason_code IN
                            ('duplicate_request','insufficient_documentation','ineligible_request',
                             'withdrawn_by_provider','other')),
    utn                     varchar(14) UNIQUE,
    decided_by              uuid REFERENCES users(id),
    decided_at              timestamptz,
    created_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT assignment_shape CHECK (
        (assigned_reviewer_id IS NULL) = (assigned_at IS NULL)
        AND (assigned_reviewer_id IS NULL) = (assigned_by IS NULL)),
    CONSTRAINT decision_shape CHECK (
        (decision IS NULL AND decided_by IS NULL AND decided_at IS NULL AND utn IS NULL
            AND decision_reason IS NULL AND dismissal_reason_code IS NULL)
     OR (decision = 'affirm' AND assigned_reviewer_id IS NOT NULL AND decided_by = assigned_reviewer_id
            AND decided_at IS NOT NULL AND utn IS NOT NULL
            AND decision_reason IS NULL AND dismissal_reason_code IS NULL)
     OR (decision = 'non_affirm' AND assigned_reviewer_id IS NOT NULL AND decided_by = assigned_reviewer_id
            AND decided_at IS NOT NULL AND utn IS NOT NULL AND dismissal_reason_code IS NULL)
     OR (decision = 'dismissal' AND assigned_reviewer_id IS NOT NULL AND decided_by = assigned_reviewer_id
            AND decided_at IS NOT NULL AND utn IS NULL AND dismissal_reason_code IS NOT NULL
            AND length(btrim(coalesce(decision_reason, ''))) > 0)
    )
);
CREATE INDEX ix_case_metadata_member ON case_metadata(member_id);
CREATE INDEX ix_case_metadata_facility ON case_metadata(facility_id);
CREATE INDEX ix_case_metadata_reviewer ON case_metadata(assigned_reviewer_id);

CREATE TABLE case_procedures (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id         uuid NOT NULL REFERENCES cases(id),
    line_number     smallint NOT NULL,
    is_primary      boolean NOT NULL,
    code            text NOT NULL REFERENCES procedure_codes(code),
    units           smallint NOT NULL CHECK (units >= 1),  -- upper bound is a business rule (settings)
    decision        text CHECK (decision IN ('affirm','non_affirm')),
    decision_reason text,
    UNIQUE (case_id, line_number),
    UNIQUE (case_id, code),
    CONSTRAINT non_affirm_needs_reason CHECK (
        decision IS DISTINCT FROM 'non_affirm' OR length(btrim(coalesce(decision_reason, ''))) > 0)
);
CREATE UNIQUE INDEX uq_one_primary_per_case ON case_procedures(case_id) WHERE is_primary;

CREATE TABLE letters (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id    uuid NOT NULL REFERENCES cases(id),
    recipient  text NOT NULL CHECK (recipient IN ('provider','member')),
    kind       text NOT NULL CHECK (kind IN ('affirm','non_affirm','dismissal')),
    subject    text NOT NULL,
    body       text NOT NULL,
    created_at timestamptz NOT NULL,
    UNIQUE (case_id, recipient)
);

CREATE TABLE audit_events (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_id       uuid NOT NULL REFERENCES cases(id),
    actor_user_id uuid NOT NULL REFERENCES users(id),
    actor_role    text NOT NULL,
    action        text NOT NULL CHECK (action IN ('created','claimed','assigned','reassigned','decided')),
    from_status   text,
    to_status     text NOT NULL,
    details       jsonb NOT NULL DEFAULT '{}'::jsonb,
    tracking_id   uuid,
    occurred_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_events_case ON audit_events(case_id, id);

CREATE TABLE submission_attempts (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tracking_id     uuid NOT NULL UNIQUE,
    user_id         uuid NOT NULL REFERENCES users(id),
    facility_id     uuid REFERENCES facilities(id),
    outcome         text NOT NULL CHECK (outcome IN ('accepted','rejected')),
    case_id         uuid REFERENCES cases(id),
    errors          jsonb NOT NULL DEFAULT '[]'::jsonb,
    payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
    payload_hash    text,
    idempotency_key text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((outcome = 'accepted') = (case_id IS NOT NULL))
);
CREATE INDEX ix_submission_attempts_facility ON submission_attempts(facility_id, created_at DESC);
-- Only ACCEPTED attempts bind an idempotency key; a rejected submission can be fixed and retried with the same key.
CREATE UNIQUE INDEX uq_submission_idempotency ON submission_attempts(user_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL AND outcome = 'accepted';

-- ============================================================ immutability / append-only guards
CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'integrity_constraint_violation';
END $$;
CREATE TRIGGER trg_audit_events_no_change BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_audit_events_no_truncate BEFORE TRUNCATE ON audit_events
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_letters_no_change BEFORE UPDATE OR DELETE ON letters
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_eligibility_checks_no_change BEFORE UPDATE OR DELETE ON eligibility_checks
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
CREATE TRIGGER trg_documents_no_change BEFORE UPDATE OR DELETE ON documents
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- A case may only move ready_for_review -> terminal status, and only if case_metadata already records that very
-- decision with a decider. So "affirmed by nobody" cannot exist, whatever code path writes the row.
CREATE FUNCTION cases_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'cases cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.status <> 'ready_for_review' THEN
        RAISE EXCEPTION 'case % is decided and final', OLD.id USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.case_number <> OLD.case_number OR NEW.case_name <> OLD.case_name
       OR NEW.created_at <> OLD.created_at THEN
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
CREATE TRIGGER trg_cases_guard BEFORE UPDATE OR DELETE ON cases
    FOR EACH ROW EXECUTE FUNCTION cases_guard();

CREATE FUNCTION case_metadata_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
       OR NEW.place_of_service <> OLD.place_of_service OR NEW.submitted_by <> OLD.submitted_by
       OR NEW.clinical_note IS DISTINCT FROM OLD.clinical_note OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'submitted case content is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_case_metadata_guard BEFORE UPDATE OR DELETE ON case_metadata
    FOR EACH ROW EXECUTE FUNCTION case_metadata_guard();

CREATE FUNCTION case_procedures_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'case_procedures rows cannot be deleted' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.decision IS NOT NULL THEN
        RAISE EXCEPTION 'procedure decision is final' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.case_id <> OLD.case_id OR NEW.line_number <> OLD.line_number
       OR NEW.is_primary <> OLD.is_primary OR NEW.code <> OLD.code OR NEW.units <> OLD.units THEN
        RAISE EXCEPTION 'submitted procedure content is immutable' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER trg_case_procedures_guard BEFORE UPDATE OR DELETE ON case_procedures
    FOR EACH ROW EXECUTE FUNCTION case_procedures_guard();
"""


def upgrade() -> None:
    op.execute(SCHEMA)


def downgrade() -> None:
    raise NotImplementedError("Forward-only: this schema holds compliance data. Restore from backup instead.")
