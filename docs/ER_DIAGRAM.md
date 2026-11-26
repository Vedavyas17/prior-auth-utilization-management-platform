# Entity-relationship diagrams

Generated from the live database by `make er-diagram`: **26 tables, 264 columns, 57 foreign keys**. Do not edit by hand; re-run the script after a migration.

## How to read it

* **FACT** tables record *what happened* (a case, its procedure lines, an eligibility check, a letter). **`case_metadata` is the central fact table**: one row per case with one foreign key to every dimension around it.
* **DIM** (dimension) tables describe *who and what* (facilities, physicians, members, codes, users, enrollments, coverages).
* **BRIDGE** tables link dimensions many-to-many (a physician works at several facilities, a patient belongs to several facilities).
* **AUDIT** tables are append-only history (database triggers refuse any update or delete). **WORKFLOW** holds approval requests.
* `PK` primary key · `FK` foreign key · `UK` unique · `null` = the column may be empty.
* Lines: `||` exactly one, `|o` zero or one, `o{` zero or many, `o|` zero or one (the foreign key is itself unique or the whole primary key, a one-to-one). A parent drawn with `|o` is *optional* (its foreign key is nullable).

| Role | Tables |
|---|---|
| **FACT** | `case_metadata`, `case_procedures`, `cases`, `documents`, `eligibility_checks`, `letter_deliveries`, `letter_releases`, `letters` |
| **DIM** | `coverages`, `diagnosis_codes`, `facilities`, `members`, `physicians`, `procedure_codes`, `provider_enrollments`, `requesters`, `users` |
| **BRIDGE** | `facility_patients`, `facility_physicians`, `office_staff`, `procedure_diagnosis_pairs` |
| **AUDIT** | `audit_events`, `registry_events`, `submission_attempts` |
| **WORKFLOW** | `facility_requests` |
| **META** | `alembic_version` |

## Overview A: the star schema (the case fact and its dimensions)

Arrows run **child → parent** (the child holds the foreign key) and are labelled with the foreign-key column. **Yellow = facts, blue = dimensions, purple = bridges, grey = audit, green = workflow.**
`case_metadata` is the fact table: one row per case, one foreign key to each dimension. Links to `users` (who submitted / assigned / decided / released / approved) are not drawn because almost every table has one; they are all listed in the foreign-key table at the end.

```mermaid
flowchart TB
  case_metadata["<b>case_metadata</b><br/>FACT (central)<br/>PK case_id"]:::fact
  cases["<b>cases</b><br/>FACT<br/>PK id"]:::fact
  case_procedures["<b>case_procedures</b><br/>FACT<br/>PK id"]:::fact
  documents["<b>documents</b><br/>FACT<br/>PK id"]:::fact
  eligibility_checks["<b>eligibility_checks</b><br/>FACT<br/>PK id"]:::fact
  facilities["<b>facilities</b><br/>DIM<br/>PK id"]:::dim
  physicians["<b>physicians</b><br/>DIM<br/>PK id"]:::dim
  members["<b>members</b><br/>DIM<br/>PK id"]:::dim
  requesters["<b>requesters</b><br/>DIM<br/>PK id"]:::dim
  provider_enrollments["<b>provider_enrollments</b><br/>DIM<br/>PK id"]:::dim
  procedure_codes["<b>procedure_codes</b><br/>DIM<br/>PK code"]:::dim
  case_metadata -->|"case_id"| cases
  case_metadata -->|"document_id"| documents
  case_metadata -->|"facility_enrollment_id"| provider_enrollments
  case_metadata -->|"facility_id"| facilities
  case_metadata -->|"member_check_id"| eligibility_checks
  case_metadata -->|"member_id"| members
  case_metadata -->|"physician_enrollment_id"| provider_enrollments
  case_metadata -->|"physician_id"| physicians
  case_metadata -->|"provider_check_id"| eligibility_checks
  case_metadata -->|"requester_id"| requesters
  case_procedures -->|"case_id"| cases
  case_procedures -->|"code"| procedure_codes
  documents -->|"facility_id"| facilities
  eligibility_checks -->|"facility_enrollment_id"| provider_enrollments
  eligibility_checks -->|"facility_id"| facilities
  eligibility_checks -->|"member_id"| members
  eligibility_checks -->|"physician_enrollment_id"| provider_enrollments
  eligibility_checks -->|"physician_id"| physicians
  requesters -->|"facility_id"| facilities
  provider_enrollments -->|"facility_id"| facilities
  provider_enrollments -->|"physician_id"| physicians
  classDef fact fill:#fde68a,stroke:#b45309,color:#1f2937
  classDef dim fill:#bfdbfe,stroke:#1d4ed8,color:#1f2937
  classDef bridge fill:#e9d5ff,stroke:#7e22ce,color:#1f2937
  classDef audit fill:#e5e7eb,stroke:#4b5563,color:#1f2937
  classDef flow fill:#bbf7d0,stroke:#15803d,color:#1f2937
```

## Overview B: everything around the case (bridges, letters, audit, approvals)

The supporting tables and how they hang off the dimensions and `cases`.

```mermaid
flowchart LR
  facilities["<b>facilities</b><br/>DIM<br/>PK id"]:::dim
  physicians["<b>physicians</b><br/>DIM<br/>PK id"]:::dim
  members["<b>members</b><br/>DIM<br/>PK id"]:::dim
  procedure_codes["<b>procedure_codes</b><br/>DIM<br/>PK code"]:::dim
  diagnosis_codes["<b>diagnosis_codes</b><br/>DIM<br/>PK code"]:::dim
  cases["<b>cases</b><br/>FACT<br/>PK id"]:::fact
  coverages["<b>coverages</b><br/>DIM<br/>PK id"]:::dim
  provider_enrollments["<b>provider_enrollments</b><br/>DIM<br/>PK id"]:::dim
  facility_physicians["<b>facility_physicians</b><br/>BRIDGE<br/>PK facility_id, physician_id"]:::bridge
  facility_patients["<b>facility_patients</b><br/>BRIDGE<br/>PK facility_id, member_id"]:::bridge
  office_staff["<b>office_staff</b><br/>BRIDGE<br/>PK user_id"]:::bridge
  procedure_diagnosis_pairs["<b>procedure_diagnosis_pairs</b><br/>BRIDGE<br/>PK procedure_code, diagnosis_code"]:::bridge
  letters["<b>letters</b><br/>FACT<br/>PK id"]:::fact
  letter_releases["<b>letter_releases</b><br/>FACT<br/>PK case_id"]:::fact
  letter_deliveries["<b>letter_deliveries</b><br/>FACT<br/>PK id"]:::fact
  audit_events["<b>audit_events</b><br/>AUDIT<br/>PK id"]:::audit
  submission_attempts["<b>submission_attempts</b><br/>AUDIT<br/>PK id"]:::audit
  registry_events["<b>registry_events</b><br/>AUDIT<br/>PK id"]:::audit
  facility_requests["<b>facility_requests</b><br/>WORKFLOW<br/>PK id"]:::flow
  coverages -->|"member_id"| members
  provider_enrollments -->|"facility_id"| facilities
  provider_enrollments -->|"physician_id"| physicians
  facility_physicians -->|"facility_id"| facilities
  facility_physicians -->|"physician_id"| physicians
  facility_patients -->|"facility_id, approved_by_physician_id"| facility_physicians
  facility_patients -->|"facility_id"| facilities
  facility_patients -->|"member_id"| members
  office_staff -->|"facility_id"| facilities
  procedure_diagnosis_pairs -->|"diagnosis_code"| diagnosis_codes
  procedure_diagnosis_pairs -->|"procedure_code"| procedure_codes
  letters -->|"case_id"| cases
  letter_releases -->|"case_id"| cases
  letter_deliveries -->|"letter_id"| letters
  audit_events -->|"case_id"| cases
  submission_attempts -->|"case_id"| cases
  submission_attempts -->|"facility_id"| facilities
  registry_events -->|"facility_id"| facilities
  facility_requests -->|"facility_id"| facilities
  classDef fact fill:#fde68a,stroke:#b45309,color:#1f2937
  classDef dim fill:#bfdbfe,stroke:#1d4ed8,color:#1f2937
  classDef bridge fill:#e9d5ff,stroke:#7e22ce,color:#1f2937
  classDef audit fill:#e5e7eb,stroke:#4b5563,color:#1f2937
  classDef flow fill:#bbf7d0,stroke:#15803d,color:#1f2937
```

The detailed diagrams below show **every column**. Where a diagram has no `users` box, its `*_by` / `actor` columns point to `users.id` (see the foreign-key table).

## 1. The case: the fact table and the dimensions around it

```mermaid
erDiagram
    case_metadata["case_metadata · FACT (central)"] {
        uuid case_id PK,FK
        uuid facility_id FK
        uuid physician_id FK
        uuid facility_enrollment_id FK
        uuid physician_enrollment_id FK
        uuid member_id FK
        uuid requester_id FK
        text diagnosis_code
        uuid document_id FK,UK
        uuid provider_check_id FK,UK
        uuid member_check_id FK,UK
        date date_of_service
        text place_of_service
        uuid submitted_by FK
        text clinical_note "null"
        uuid assigned_reviewer_id FK "null"
        uuid assigned_by FK "null"
        timestamp assigned_at "null"
        text decision "null"
        text decision_reason "null"
        text dismissal_reason_code "null"
        varchar14 utn UK "null"
        uuid decided_by FK "null"
        timestamp decided_at "null"
        timestamp created_at
        varchar1 part_type
        varchar2 place_of_service_code "null"
        timestamp in_review_at "null"
        timestamp updated_at "null"
        uuid last_updated_by FK "null"
        integer version
        varchar15 unique_id UK
        text case_number
        text facility_npi
        text facility_name
        text facility_medicare_id
        text physician_npi
        text physician_name
        text physician_medicare_id
        text member_number
        text member_name
        text requester_name
        text submitted_by_name
        text document_name
    }
    cases["cases · FACT"] {
        uuid id PK
        text case_number UK
        text case_name
        text status
        varchar14 utn UK "null"
        timestamp created_at
        text case_type
        text request_type
        text priority
        timestamp due_date
        text claim_id "null"
        uuid previous_case_id FK "null"
        text created_via
        date service_request_end_date "null"
    }
    case_procedures["case_procedures · FACT"] {
        uuid id PK
        uuid case_id FK
        smallint line_number
        boolean is_primary
        text code FK
        smallint units
        text decision "null"
        text decision_reason "null"
        text modifier "null"
        date decision_date "null"
    }
    documents["documents · FACT"] {
        uuid id PK
        uuid facility_id FK
        uuid uploaded_by FK
        text original_filename
        text content_type
        integer size_bytes
        text sha256
        text storage_key UK
        timestamp created_at
    }
    eligibility_checks["eligibility_checks · FACT"] {
        uuid id PK
        text kind
        uuid performed_by FK
        uuid facility_id FK
        date date_of_service
        text place_of_service "null"
        uuid physician_id FK "null"
        uuid facility_enrollment_id FK "null"
        uuid physician_enrollment_id FK "null"
        uuid member_id FK "null"
        boolean eligible
        jsonb request
        jsonb result
        uuid tracking_id "null"
        timestamp created_at
        varchar1 part_type "null"
    }
    facilities["facilities · DIM"] {
        uuid id PK
        text name
        varchar10 npi UK
        text facility_type
        varchar2 state
        text timezone
        boolean is_active
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    physicians["physicians · DIM"] {
        uuid id PK
        text first_name
        text last_name
        varchar10 npi UK
        text specialty "null"
        varchar2 state
        boolean is_active
        text fax_number "null"
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    members["members · DIM"] {
        uuid id PK
        uuid user_id FK,UK "null"
        text member_number UK
        text first_name
        text middle_name "null"
        text last_name
        date date_of_birth
        text gender "null"
        text address_line1 "null"
        text city "null"
        varchar2 state "null"
        varchar10 postal_code "null"
    }
    requesters["requesters · DIM"] {
        uuid id PK
        uuid facility_id FK
        text name
        text title "null"
        text phone "null"
        text email "null"
        boolean is_active
        text fax "null"
    }
    provider_enrollments["provider_enrollments · DIM"] {
        uuid id PK
        uuid facility_id FK "null"
        uuid physician_id FK "null"
        text part_type
        text enrollment_type
        text medicare_id
        text mac_name
        text status
        date effective_date
        date end_date "null"
        text ptan "null"
    }
    procedure_codes["procedure_codes · DIM"] {
        text code PK
        text code_system
        text short_description
        boolean requires_prior_auth
        smallint max_requested_units "null"
        text guideline_id "null"
    }
    diagnosis_codes["diagnosis_codes · DIM"] {
        text code PK
        text short_description
    }
    cases |o--o{ cases : "previous_case_id"
    cases ||--o{ case_procedures : "case_id"
    cases ||--o| case_metadata : "case_id"
    documents ||--o| case_metadata : "document_id"
    eligibility_checks ||--o| case_metadata : "member_check_id"
    eligibility_checks ||--o| case_metadata : "provider_check_id"
    facilities |o--o{ provider_enrollments : "facility_id"
    facilities ||--o{ case_metadata : "facility_id"
    facilities ||--o{ documents : "facility_id"
    facilities ||--o{ eligibility_checks : "facility_id"
    facilities ||--o{ requesters : "facility_id"
    members |o--o{ eligibility_checks : "member_id"
    members ||--o{ case_metadata : "member_id"
    physicians |o--o{ eligibility_checks : "physician_id"
    physicians |o--o{ provider_enrollments : "physician_id"
    physicians ||--o{ case_metadata : "physician_id"
    procedure_codes ||--o{ case_procedures : "code"
    provider_enrollments |o--o{ eligibility_checks : "facility_enrollment_id"
    provider_enrollments |o--o{ eligibility_checks : "physician_enrollment_id"
    provider_enrollments ||--o{ case_metadata : "facility_enrollment_id"
    provider_enrollments ||--o{ case_metadata : "physician_enrollment_id"
    requesters ||--o{ case_metadata : "requester_id"
```

## 2. Letters, release and fax delivery

```mermaid
erDiagram
    cases["cases · FACT"] {
        uuid id PK
        text case_number UK
        text case_name
        text status
        varchar14 utn UK "null"
        timestamp created_at
        text case_type
        text request_type
        text priority
        timestamp due_date
        text claim_id "null"
        uuid previous_case_id FK "null"
        text created_via
        date service_request_end_date "null"
    }
    letters["letters · FACT"] {
        uuid id PK
        uuid case_id FK
        text recipient
        text kind
        text subject
        text body
        timestamp created_at
        text tracking_id UK
    }
    letter_releases["letter_releases · FACT"] {
        uuid case_id PK,FK
        uuid released_by FK
        timestamp released_at
        text note "null"
    }
    letter_deliveries["letter_deliveries · FACT"] {
        uuid id PK
        uuid letter_id FK
        text channel
        varchar10 recipient_npi
        text destination "null"
        text status
        integer attempts
        text last_error "null"
        text provider_reference "null"
        timestamp created_at
        timestamp last_attempt_at "null"
        timestamp sent_at "null"
    }
    cases |o--o{ cases : "previous_case_id"
    cases ||--o{ letters : "case_id"
    cases ||--o| letter_releases : "case_id"
    letters ||--o{ letter_deliveries : "letter_id"
```

## 3. Providers: facilities, physicians, staff, enrollment and approvals

```mermaid
erDiagram
    facilities["facilities · DIM"] {
        uuid id PK
        text name
        varchar10 npi UK
        text facility_type
        varchar2 state
        text timezone
        boolean is_active
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    physicians["physicians · DIM"] {
        uuid id PK
        text first_name
        text last_name
        varchar10 npi UK
        text specialty "null"
        varchar2 state
        boolean is_active
        text fax_number "null"
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    facility_physicians["facility_physicians · BRIDGE"] {
        uuid facility_id PK,FK
        uuid physician_id PK,FK
        text approval_status
        uuid requested_by_user_id FK "null"
        timestamp requested_at "null"
        uuid facility_approved_by_user_id FK "null"
        timestamp facility_approved_at "null"
        uuid decided_by_user_id FK "null"
        timestamp decided_at "null"
        text rejection_reason "null"
    }
    provider_enrollments["provider_enrollments · DIM"] {
        uuid id PK
        uuid facility_id FK "null"
        uuid physician_id FK "null"
        text part_type
        text enrollment_type
        text medicare_id
        text mac_name
        text status
        date effective_date
        date end_date "null"
        text ptan "null"
    }
    requesters["requesters · DIM"] {
        uuid id PK
        uuid facility_id FK
        text name
        text title "null"
        text phone "null"
        text email "null"
        boolean is_active
        text fax "null"
    }
    office_staff["office_staff · BRIDGE"] {
        uuid user_id PK,FK
        uuid facility_id FK
    }
    facility_requests["facility_requests · WORKFLOW"] {
        uuid id PK
        text name
        varchar10 npi
        text facility_type
        varchar2 state
        text timezone
        text staff_display_name
        text requester_name "null"
        jsonb enrollments
        text status
        timestamp submitted_at
        uuid decided_by_user_id FK "null"
        timestamp decided_at "null"
        text rejection_reason "null"
        uuid facility_id FK "null"
        text username "null"
        text password_hash "null"
    }
    users["users · DIM"] {
        uuid id PK
        text role
        text display_name
        boolean is_active
        timestamp created_at
        text username "null"
        text password_hash "null"
        integer failed_logins
        timestamp locked_until "null"
        integer token_version
        text email "null"
    }
    facilities |o--o{ facility_requests : "facility_id"
    facilities |o--o{ provider_enrollments : "facility_id"
    facilities ||--o{ facility_physicians : "facility_id"
    facilities ||--o{ office_staff : "facility_id"
    facilities ||--o{ requesters : "facility_id"
    physicians |o--o{ provider_enrollments : "physician_id"
    physicians ||--o{ facility_physicians : "physician_id"
    users |o--o{ facility_physicians : "decided_by_user_id"
    users |o--o{ facility_physicians : "facility_approved_by_user_id"
    users |o--o{ facility_physicians : "requested_by_user_id"
    users |o--o{ facility_requests : "decided_by_user_id"
    users ||--o| office_staff : "user_id"
```

## 4. Members: coverage, who approved them, reviewer conflicts

```mermaid
erDiagram
    members["members · DIM"] {
        uuid id PK
        uuid user_id FK,UK "null"
        text member_number UK
        text first_name
        text middle_name "null"
        text last_name
        date date_of_birth
        text gender "null"
        text address_line1 "null"
        text city "null"
        varchar2 state "null"
        varchar10 postal_code "null"
    }
    coverages["coverages · DIM"] {
        uuid id PK
        uuid member_id FK
        text plan_name
        date start_date
        date end_date "null"
    }
    facility_patients["facility_patients · BRIDGE"] {
        uuid facility_id PK,FK
        uuid member_id PK,FK
        text approved_by_kind
        uuid approved_by_physician_id FK "null"
        uuid approved_by_user_id FK "null"
        timestamp approved_at "null"
    }
    facility_physicians["facility_physicians · BRIDGE"] {
        uuid facility_id PK,FK
        uuid physician_id PK,FK
        text approval_status
        uuid requested_by_user_id FK "null"
        timestamp requested_at "null"
        uuid facility_approved_by_user_id FK "null"
        timestamp facility_approved_at "null"
        uuid decided_by_user_id FK "null"
        timestamp decided_at "null"
        text rejection_reason "null"
    }
    facilities["facilities · DIM"] {
        uuid id PK
        text name
        varchar10 npi UK
        text facility_type
        varchar2 state
        text timezone
        boolean is_active
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    physicians["physicians · DIM"] {
        uuid id PK
        text first_name
        text last_name
        varchar10 npi UK
        text specialty "null"
        varchar2 state
        boolean is_active
        text fax_number "null"
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    users["users · DIM"] {
        uuid id PK
        text role
        text display_name
        boolean is_active
        timestamp created_at
        text username "null"
        text password_hash "null"
        integer failed_logins
        timestamp locked_until "null"
        integer token_version
        text email "null"
    }
    facilities ||--o{ facility_patients : "facility_id"
    facilities ||--o{ facility_physicians : "facility_id"
    facility_physicians |o--o{ facility_patients : "facility_id, approved_by_physician_id"
    members ||--o{ coverages : "member_id"
    members ||--o{ facility_patients : "member_id"
    physicians ||--o{ facility_physicians : "physician_id"
    users |o--o{ facility_patients : "approved_by_user_id"
    users |o--o{ facility_physicians : "decided_by_user_id"
    users |o--o{ facility_physicians : "facility_approved_by_user_id"
    users |o--o{ facility_physicians : "requested_by_user_id"
    users |o--o| members : "user_id"
```

## 5. Codes: CPT / HCPCS, ICD-10 and which diagnoses fit which procedure

```mermaid
erDiagram
    procedure_codes["procedure_codes · DIM"] {
        text code PK
        text code_system
        text short_description
        boolean requires_prior_auth
        smallint max_requested_units "null"
        text guideline_id "null"
    }
    diagnosis_codes["diagnosis_codes · DIM"] {
        text code PK
        text short_description
    }
    procedure_diagnosis_pairs["procedure_diagnosis_pairs · BRIDGE"] {
        text procedure_code PK,FK
        text diagnosis_code PK,FK
    }
    case_procedures["case_procedures · FACT"] {
        uuid id PK
        uuid case_id FK
        smallint line_number
        boolean is_primary
        text code FK
        smallint units
        text decision "null"
        text decision_reason "null"
        text modifier "null"
        date decision_date "null"
    }
    case_metadata["case_metadata · FACT (central)"] {
        uuid case_id PK,FK
        uuid facility_id FK
        uuid physician_id FK
        uuid facility_enrollment_id FK
        uuid physician_enrollment_id FK
        uuid member_id FK
        uuid requester_id FK
        text diagnosis_code
        uuid document_id FK,UK
        uuid provider_check_id FK,UK
        uuid member_check_id FK,UK
        date date_of_service
        text place_of_service
        uuid submitted_by FK
        text clinical_note "null"
        uuid assigned_reviewer_id FK "null"
        uuid assigned_by FK "null"
        timestamp assigned_at "null"
        text decision "null"
        text decision_reason "null"
        text dismissal_reason_code "null"
        varchar14 utn UK "null"
        uuid decided_by FK "null"
        timestamp decided_at "null"
        timestamp created_at
        varchar1 part_type
        varchar2 place_of_service_code "null"
        timestamp in_review_at "null"
        timestamp updated_at "null"
        uuid last_updated_by FK "null"
        integer version
        varchar15 unique_id UK
        text case_number
        text facility_npi
        text facility_name
        text facility_medicare_id
        text physician_npi
        text physician_name
        text physician_medicare_id
        text member_number
        text member_name
        text requester_name
        text submitted_by_name
        text document_name
    }
    diagnosis_codes ||--o{ procedure_diagnosis_pairs : "diagnosis_code"
    procedure_codes ||--o{ case_procedures : "code"
    procedure_codes ||--o{ procedure_diagnosis_pairs : "procedure_code"
```

## 6. Audit, evidence and support

```mermaid
erDiagram
    cases["cases · FACT"] {
        uuid id PK
        text case_number UK
        text case_name
        text status
        varchar14 utn UK "null"
        timestamp created_at
        text case_type
        text request_type
        text priority
        timestamp due_date
        text claim_id "null"
        uuid previous_case_id FK "null"
        text created_via
        date service_request_end_date "null"
    }
    audit_events["audit_events · AUDIT"] {
        bigint id PK
        uuid case_id FK
        uuid actor_user_id FK
        text actor_role
        text action
        text from_status "null"
        text to_status
        jsonb details
        uuid tracking_id "null"
        timestamp occurred_at
    }
    submission_attempts["submission_attempts · AUDIT"] {
        uuid id PK
        uuid tracking_id UK
        uuid user_id FK
        uuid facility_id FK "null"
        text outcome
        uuid case_id FK "null"
        jsonb errors
        jsonb payload
        text payload_hash "null"
        text idempotency_key "null"
        timestamp created_at
    }
    eligibility_checks["eligibility_checks · FACT"] {
        uuid id PK
        text kind
        uuid performed_by FK
        uuid facility_id FK
        date date_of_service
        text place_of_service "null"
        uuid physician_id FK "null"
        uuid facility_enrollment_id FK "null"
        uuid physician_enrollment_id FK "null"
        uuid member_id FK "null"
        boolean eligible
        jsonb request
        jsonb result
        uuid tracking_id "null"
        timestamp created_at
        varchar1 part_type "null"
    }
    registry_events["registry_events · AUDIT"] {
        bigint id PK
        uuid actor_user_id FK "null"
        text actor_role
        text action
        text entity_type
        uuid entity_id
        uuid facility_id FK "null"
        jsonb details
        uuid tracking_id "null"
        timestamp occurred_at
    }
    facilities["facilities · DIM"] {
        uuid id PK
        text name
        varchar10 npi UK
        text facility_type
        varchar2 state
        text timezone
        boolean is_active
        text address_line1 "null"
        text city "null"
        varchar10 postal_code "null"
        text phone "null"
    }
    cases |o--o{ cases : "previous_case_id"
    cases |o--o{ submission_attempts : "case_id"
    cases ||--o{ audit_events : "case_id"
    facilities |o--o{ registry_events : "facility_id"
    facilities |o--o{ submission_attempts : "facility_id"
    facilities ||--o{ eligibility_checks : "facility_id"
```

## Data dictionary: foreign keys

| Child table | Column(s) | References | Nullable | Cardinality |
|---|---|---|---|---|
| `audit_events` | `actor_user_id` | `users(id)` | no | many-to-one |
| `audit_events` | `case_id` | `cases(id)` | no | many-to-one |
| `case_metadata` | `assigned_by` | `users(id)` | yes | many-to-one |
| `case_metadata` | `assigned_reviewer_id` | `users(id)` | yes | many-to-one |
| `case_metadata` | `case_id` | `cases(id)` | no | one-to-one |
| `case_metadata` | `decided_by` | `users(id)` | yes | many-to-one |
| `case_metadata` | `document_id` | `documents(id)` | no | one-to-one |
| `case_metadata` | `facility_enrollment_id` | `provider_enrollments(id)` | no | many-to-one |
| `case_metadata` | `facility_id` | `facilities(id)` | no | many-to-one |
| `case_metadata` | `last_updated_by` | `users(id)` | yes | many-to-one |
| `case_metadata` | `member_check_id` | `eligibility_checks(id)` | no | one-to-one |
| `case_metadata` | `member_id` | `members(id)` | no | many-to-one |
| `case_metadata` | `physician_enrollment_id` | `provider_enrollments(id)` | no | many-to-one |
| `case_metadata` | `physician_id` | `physicians(id)` | no | many-to-one |
| `case_metadata` | `provider_check_id` | `eligibility_checks(id)` | no | one-to-one |
| `case_metadata` | `requester_id` | `requesters(id)` | no | many-to-one |
| `case_metadata` | `submitted_by` | `users(id)` | no | many-to-one |
| `case_procedures` | `case_id` | `cases(id)` | no | many-to-one |
| `case_procedures` | `code` | `procedure_codes(code)` | no | many-to-one |
| `cases` | `previous_case_id` | `cases(id)` | yes | many-to-one |
| `coverages` | `member_id` | `members(id)` | no | many-to-one |
| `documents` | `facility_id` | `facilities(id)` | no | many-to-one |
| `documents` | `uploaded_by` | `users(id)` | no | many-to-one |
| `eligibility_checks` | `facility_enrollment_id` | `provider_enrollments(id)` | yes | many-to-one |
| `eligibility_checks` | `facility_id` | `facilities(id)` | no | many-to-one |
| `eligibility_checks` | `member_id` | `members(id)` | yes | many-to-one |
| `eligibility_checks` | `performed_by` | `users(id)` | no | many-to-one |
| `eligibility_checks` | `physician_enrollment_id` | `provider_enrollments(id)` | yes | many-to-one |
| `eligibility_checks` | `physician_id` | `physicians(id)` | yes | many-to-one |
| `facility_patients` | `facility_id, approved_by_physician_id` | `facility_physicians(facility_id, physician_id)` | yes | many-to-one |
| `facility_patients` | `approved_by_user_id` | `users(id)` | yes | many-to-one |
| `facility_patients` | `facility_id` | `facilities(id)` | no | many-to-one |
| `facility_patients` | `member_id` | `members(id)` | no | many-to-one |
| `facility_physicians` | `decided_by_user_id` | `users(id)` | yes | many-to-one |
| `facility_physicians` | `facility_approved_by_user_id` | `users(id)` | yes | many-to-one |
| `facility_physicians` | `facility_id` | `facilities(id)` | no | many-to-one |
| `facility_physicians` | `physician_id` | `physicians(id)` | no | many-to-one |
| `facility_physicians` | `requested_by_user_id` | `users(id)` | yes | many-to-one |
| `facility_requests` | `decided_by_user_id` | `users(id)` | yes | many-to-one |
| `facility_requests` | `facility_id` | `facilities(id)` | yes | many-to-one |
| `letter_deliveries` | `letter_id` | `letters(id)` | no | many-to-one |
| `letter_releases` | `case_id` | `cases(id)` | no | one-to-one |
| `letter_releases` | `released_by` | `users(id)` | no | many-to-one |
| `letters` | `case_id` | `cases(id)` | no | many-to-one |
| `members` | `user_id` | `users(id)` | yes | one-to-one |
| `office_staff` | `facility_id` | `facilities(id)` | no | many-to-one |
| `office_staff` | `user_id` | `users(id)` | no | one-to-one |
| `procedure_diagnosis_pairs` | `diagnosis_code` | `diagnosis_codes(code)` | no | many-to-one |
| `procedure_diagnosis_pairs` | `procedure_code` | `procedure_codes(code)` | no | many-to-one |
| `provider_enrollments` | `facility_id` | `facilities(id)` | yes | many-to-one |
| `provider_enrollments` | `physician_id` | `physicians(id)` | yes | many-to-one |
| `registry_events` | `actor_user_id` | `users(id)` | yes | many-to-one |
| `registry_events` | `facility_id` | `facilities(id)` | yes | many-to-one |
| `requesters` | `facility_id` | `facilities(id)` | no | many-to-one |
| `submission_attempts` | `case_id` | `cases(id)` | yes | many-to-one |
| `submission_attempts` | `facility_id` | `facilities(id)` | yes | many-to-one |
| `submission_attempts` | `user_id` | `users(id)` | no | many-to-one |
