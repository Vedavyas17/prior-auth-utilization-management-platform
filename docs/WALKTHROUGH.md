# Prior Authorization POC: portal-by-portal walkthrough and test guide

**Who this is for:** someone who has never seen this project and needs to click through every screen, understand what each action does in the
backend and the database, and confirm that every feature works. Every section has the same shape:
**what you see → what you do → what the backend does → what is stored → how to check it → what should happen when it goes wrong.**

> **Which dataset?** This guide describes the **showcase** dataset (Pine Tree, Aloha, Dr. Hartwell, `PA-00000001` ... and six pre-made cases). Load it with `make reset SEED=seed-showcase`.
> The default `make seed` loads the small **demo** dataset instead (FACILITY-1 / FACILITY-2, PHYSICIAN-1A ..., ADMIN-1/2, **no cases**, case numbers from **PA-1000**). The README's "Try the flow" section walks through it.
> In the showcase dataset the usernames are the ones in the table below (`admin`, `marcus.lee`, `pinetree.frontdesk` ...); in the demo dataset they are `admin1`, `reviewer1`, `facility1.frontdesk` ....
> Case numbers in this guide use the old zero-padded form (`PA-00000004`); with the current database they print as `PA-1004` style numbers starting at 1000.

> Diagrams are [Mermaid](https://mermaid.js.org/). They render on GitHub, in VS Code (Markdown Preview Mermaid Support extension) and in
> `WALKTHROUGH.html` (open it in a browser; needs internet for the diagram library).

## Contents
- [0. Quick start](#0-quick-start)
- [1. The big picture](#1-the-big-picture): portals, case lifecycle, end-to-end sequence, data model, who can do what
- [2. Test data cheat sheet](#2-test-data-cheat-sheet): who to sign in as, facilities, physicians, members, codes, the six demo cases
- [3. Provider portal](#3-provider-portal): the 4-step wizard and the cases list
- [4. Reviewer portal](#4-reviewer-portal): queue, claim, affirm / non-affirm / dismiss
- [5. Admin portal](#5-admin-portal): workload, assign, send letters, audit trail, faxes, support
- [6. Members (inside the admin portal)](#6-members-inside-the-admin-portal)
- [7. Letters, tracking IDs and fax](#7-letters-tracking-ids-and-fax)
- [8. Cross-cutting behaviour](#8-cross-cutting-behaviour-and-how-to-demo-it)
- [9. Master test checklist](#9-master-test-checklist): tick-box list of every test
- [10. Data dictionary](#10-data-dictionary) · [11. API cheat sheet](#11-api-cheat-sheet) · [12. Automated tests, reset and troubleshooting](#12-automated-tests-reset-and-troubleshooting) · [13. Glossary](#13-glossary)

---

## 0. Quick start

| What | Where |
|---|---|
| UI (all three portals) | http://localhost:5173 |
| API documentation (Swagger, try endpoints) | http://localhost:8100/docs |
| Database | PostgreSQL in Docker, container `prior-auth-api-challenge-db-1`, database `prior_auth` |
| Fax "outbox" (simulated fax machine) | `backend/storage/outbox/fax/` (a PDF + JSON receipt per fax) |
| Uploaded PDFs | `backend/storage/<facility-id>/<document-id>.pdf` |

Start everything (from the project folder, Docker running):

```bash
make db        # PostgreSQL
make migrate   # create tables
make seed-showcase   # the showcase cast + 6 demo cases in different states (this guide's dataset)
make run       # API  -> terminal 1
make ui        # UI   -> terminal 2   (run `make ui-install` once first)
```

**Reset to the clean demo state** (do this before a full walkthrough; the checklist in section 9 assumes it):

```bash
make reset SEED=seed-showcase    # drops the database, migrates, loads the showcase dataset and its six cases
make run
```

**Signing in.** Every portal needs a **username and password**. The home screen has three cards:

* **Provider portal** first asks **which facility you are working for**, then asks for that facility's username and password. A **Request a new facility** card lets anyone ask to join (an admin must approve it, section 5.8; the applicant chooses their own username and password in the request).
* **Reviewer portal** asks for a reviewer's username and password.
* **Admin portal** asks for the admin's username and password.

Each account works **only in its own portal**: a provider's correct password does not open the admin or reviewer portal (and a facility's account does not open another facility). Wrong username, wrong password, wrong portal and wrong facility all give the same message, and **five wrong passwords lock the account for 15 minutes**.

The session is kept in the browser's `localStorage`, so reloading keeps you signed in. **Sign out** (top right) removes it **and revokes it on the server** (every token issued for that account stops working), so the Back button, a copied token or an old tab cannot sign you in again.
While signed in there is no way to switch accounts: the browser's Back button stays inside your portal, and you must sign out first. There is no member portal; admins see all member details (section 6).

**Demo accounts** (every seeded account has the password `oXbRiDgEhEaLtH@26`; on a local install the sign-in page also lists them and fills them in for you):

| Portal | Username | Person |
|---|---|---|
| Admin | `admin` | Ops Admin |
| Reviewer | `marcus.lee` · `priya.nair` · `elena.rossi` | Marcus Lee, RN · Dr. Priya Nair · Dr. Elena Rossi |
| Provider: Pine Tree | `pinetree.frontdesk` · `pinetree.billing` | Pine Tree front desk · Pine Tree billing |
| Provider: Aloha | `aloha.frontdesk` | Aloha front desk |
| Provider: Desert Sun | `desertsun.frontdesk` | Desert Sun front desk |
| Provider: Harbor | `harbor.frontdesk` | Harbor front desk |
| Provider: Lakeshore | `lakeshore.intake` | Lakeshore intake |

Wherever this guide says **"Sign in as X"**, that means: *Sign out → pick the portal (→ the facility) → enter X's username and the password.*

*Sign-in tests (any browser):*

| # | Try this | Expected |
|---|---|---|
| S1 | **Admin portal** → username `admin`, a wrong password | *Incorrect username or password.* Nothing is stored (DevTools → Application → Local Storage shows no `pa.session`). |
| S2 | **Admin portal** → `pinetree.frontdesk` / `oXbRiDgEhEaLtH@26`; then `marcus.lee` | The same message each time: provider and reviewer accounts cannot enter the admin portal even with the right password. |
| S3 | **Admin portal** → `admin` / `oXbRiDgEhEaLtH@26` | You are in *Operations*. Local Storage now has `pa.session`. Reload: still signed in. The top bar has your name and **Sign out** only (no account switcher). |
| S4 | Press the browser **Back** button while signed in | You stay in the admin portal; you cannot reach a login or portal picker to switch accounts. |
| S5 | **Sign out**, then press **Back** and **Forward** | You are on the public screens and **not** signed in; `pa.session` is gone. |
| S6 | Before signing out, copy the value of `pa.session`; after signing out run `fetch('/api/v1/admin/cases',{headers:{authorization:'Bearer <value>'}})` in the console | **401**: the server revoked it. Pasting the old value back into Local Storage and reloading removes it again. |
| S7 | **Provider portal** → *Pine Tree* → username `aloha.frontdesk` | Refused. With `pinetree.frontdesk` you enter Pine Tree and see only Pine Tree. Back does not offer another facility. |
| S8 | **Reviewer portal** → `marcus.lee` → Back → **Sign out** → `priya.nair` | Back keeps you as Marcus; only after Sign out can Dr. Nair sign in. Five wrong passwords for any account (e.g. `elena.rossi`) show *Too many failed attempts*. |

**About dates.** Seeded dates are relative to the day you seed. Examples in this guide use **today = 2026-11-25**. Adjust accordingly.
The wizard's default date of service is today + 21 days.

---

## 1. The big picture

### 1.1 Three portals, one API, one database

```mermaid
flowchart LR
  subgraph Browser["Browser: React UI on :5173"]
    P["Provider portal<br/>4-step wizard + my cases"]
    R["Reviewer portal<br/>queue, claim, decide"]
    A["Admin portal<br/>assign, send letters, audit, support,<br/>approve facilities + physicians, all members"]
  end
  Browser -->|"/api/* (proxied)"| API["FastAPI :8100<br/>thin routers per portal<br/>services + pure rules"]
  API --> DB[("PostgreSQL<br/>dimensions + fact tables<br/>CHECKs and triggers")]
  API --> FS["File storage<br/>PDFs and fax outbox"]
  API -.->|"later: real fax provider"| FAX["Fax"]
```

### 1.2 Case lifecycle

A case has exactly four statuses. Assignment and letter release are *not* statuses; they are extra facts about a `ready_for_review` or decided case.

```mermaid
stateDiagram-v2
  [*] --> ready_for_review: provider creates case (wizard steps 1-4)
  state ready_for_review {
    [*] --> unassigned
    unassigned --> assigned: reviewer claims OR admin assigns
    assigned --> assigned: admin reassigns
  }
  ready_for_review --> affirm: reviewer affirms (UTN issued)
  ready_for_review --> non_affirm: reviewer non-affirms (UTN issued)
  ready_for_review --> dismissal: reviewer dismisses (no UTN, reason required)
  affirm --> [*]
  non_affirm --> [*]
  dismissal --> [*]
```

After a decision the **letters are held**; an admin must approve sending them:

```mermaid
flowchart LR
  D["Reviewer decides<br/>2 letters generated"] --> H["HELD"]
  H -->|"admin clicks Send letters"| R["RELEASED"]
```

| | Provider and member see | Fax |
|---|---|---|
| **Held** | The case as *ready for review*: no status, no UTN, no result, no letter | nothing queued |
| **Released** | Outcome, UTN and the letter (PDF download) | provider letter queued for fax to the physician |

### 1.3 End to end: who does what, in order

```mermaid
sequenceDiagram
  autonumber
  actor Prov as Provider office
  actor Rev as Reviewer
  actor Adm as Admin
  actor Mem as Member
  participant API as API
  participant DB as PostgreSQL
  Prov->>API: Step 1 provider + facility eligibility
  API->>DB: write eligibility_checks (provider)
  Prov->>API: Step 2 member eligibility
  API->>DB: write eligibility_checks (member)
  Prov->>API: Step 3 codes + requester, Step 4 upload PDF
  API->>DB: write documents
  Prov->>API: Create case (needs both check ids + document id)
  API->>DB: write cases, case_metadata, case_procedures, audit (created), submission_attempts
  Note over DB: status = ready_for_review
  Adm->>API: assign case to reviewer (or reviewer claims)
  API->>DB: update case_metadata.assigned_*, audit (assigned/claimed)
  Rev->>API: decision: affirm / non-affirm / dismissal
  API->>DB: line decisions, case_metadata decision, cases.status + UTN, 2 letters, audit (decided)
  Note over DB: letters HELD. Provider and member see nothing yet
  Adm->>API: Send letters
  API->>DB: letter_releases, letter_deliveries (fax queued), audit (letters_released)
  API-->>Prov: letter visible + PDF download, fax sent to physician
  API-->>Mem: outcome + letter visible + PDF download
```

### 1.4 Data model: dimensions around a fact table

*Dimensions* describe who and what (they rarely change). `cases` is the thin record; `case_metadata` is the **fact table** that points to one row in each dimension.

```mermaid
erDiagram
  facilities ||--o{ office_staff : "has staff"
  facilities ||--o{ facility_physicians : "employs"
  physicians ||--o{ facility_physicians : "works at"
  facilities ||--o{ provider_enrollments : "Part A/B"
  physicians ||--o{ provider_enrollments : "Part A/B"
  facilities ||--o{ requesters : "has"
  facilities ||--o{ facility_patients : "treats"
  members ||--o{ facility_patients : "linked to"
  members ||--o{ coverages : "has"
  users ||--o{ reviewer_patient_relationships : "reviewer treats"
  members ||--o{ reviewer_patient_relationships : "patient"
  cases ||--|| case_metadata : "1 to 1 (the fact table)"
  case_metadata }o--|| facilities : "dimension"
  case_metadata }o--|| physicians : "dimension"
  case_metadata }o--|| provider_enrollments : "facility + physician enrollment"
  case_metadata }o--|| members : "dimension"
  case_metadata }o--|| requesters : "dimension"
  case_metadata ||--|| documents : "the PDF"
  case_metadata ||--|| eligibility_checks : "step 1 evidence"
  case_metadata ||--|| eligibility_checks : "step 2 evidence"
  cases ||--o{ case_procedures : "lines (primary + additional)"
  case_procedures }o--|| procedure_codes : "CPT/HCPCS"
  cases ||--o{ letters : "provider + member"
  letters ||--o{ letter_deliveries : "fax"
  cases ||--o| letter_releases : "admin approval"
  cases ||--o{ audit_events : "who/what/when"
```

### 1.5 Who can see and do what

| | Provider | Reviewer | Admin | Member (API only) |
|---|---|---|---|---|
| Run eligibility, create cases | **Yes** (own facility only) | | | |
| See cases | Own facility's | Assigned to them + unassigned they may take (never patients they treat) | **All** | Own only |
| See clinical note, diagnosis, PDF | Own (note not re-shown) | **Yes** | **Yes** | **Never** |
| Claim / decide | | **Yes** | | |
| Assign / reassign | | | **Yes** | |
| Send letters | | **No** (cannot approve own decision) | **Yes** | |
| See outcome + letter | **After admin sends** | Always | Always | **After admin sends** (no clinical reasons) |
| Audit trail, support lookups, deliveries | | | **Yes** | |
| **Add a physician** | **Own facility**: a request that the facility then approves, then admin approves | | **Any facility**, approved at once; **approves the requests staff send** | |
| **Add a member** | **Own facility**, with coverage; approved by the facility or one of its physicians (**no admin step**) | | Any facility | |
| **Add a facility** | Anyone may **request** one; nothing exists until approved | | **Approves** (or rejects) the request, or registers one directly | |
| **See other facilities' physicians, members, cases** | **Never** (one facility only) | | **Yes** (everything) | |
| **Record / verify Medicare enrollment and later coverage changes** | Submits the details for a new physician (kept *pending*) | | **Yes** (approves them) | |

Anything outside your scope returns **404 (not found)**, never 403, so people can't discover that other people's cases exist.

---

## 2. Test data cheat sheet

All data is synthetic. NPIs have valid check digits but are not real.

### 2.1 People to sign in as

Password for all: `oXbRiDgEhEaLtH@26`. Usernames are in the table in section 0.

| Portal | Person | Notes |
|---|---|---|
| Provider | **Pine Tree front desk** | Main test user. Facility: Pine Tree Regional Medical Center (Maine) |
| Provider | Pine Tree billing | Same facility, so sees the same cases |
| Provider | Aloha front desk | Hawaii; Dr. Akana has **no fax number** |
| Provider | Desert Sun front desk | Arizona (no daylight saving) |
| Provider | Lakeshore intake | Illinois; facility enrollment **revoked** |
| Provider | **Harbor front desk** | Rhode Island; a **Part A-only** facility |
| Reviewer | **Marcus Lee, RN** | No conflicts |
| Reviewer | **Dr. Priya Nair, MD** | **Treats Alice Whitaker** (cannot review her cases) |
| Reviewer | Dr. Elena Rossi, MD | Treats Franklin Brooks (no login) |
| Admin | **Ops Admin** | |
| *(Member)* | Alice Whitaker, Robert Okafor | No portal and no password; admins see all member details (section 6). The member API still exists for a future member app |

### 2.2 Facilities (each is enrolled in specific Medicare parts)

| Facility | NPI | Medicare enrollment | State / time zone | Requesters |
|---|---|---|---|---|
| Pine Tree Regional Medical Center | `1000000012` | **Part A and Part B** (dual) | ME / New York | Dana Whitfield, Chris Landry |
| Harbor Rehabilitation Hospital | `1000000053` | **Part A only** | RI / New York | Owen Fitch |
| Aloha Surgery Center | `1000000020` | **Part B only** | HI / Honolulu | Leilani Kahale |
| Desert Sun Neurology Clinic | `1000000038` | **Part B only** | AZ / Phoenix | Marcus Ibarra |
| Lakeshore Home Health | `1000000046` | Part B, **revoked** | IL / Chicago | Priya Raman |

### 2.3 Physicians and what each one demonstrates

| Physician | NPI | Part of (facility) | Fax | Medicare enrollment | Use it to demonstrate |
|---|---|---|---|---|---|
| Dr. Naomi Hartwell | `2000000010` | Pine Tree | 207-555-0140 | **Part B only** | Happy path for a **Part B** case |
| Dr. Nadia Brennan | `2000000085` | Pine Tree | 207-555-0146 | **Part A only** | Happy path for a **Part A** case |
| Dr. Samuel Boateng | `2000000028` | Pine Tree | 207-555-0141 | Part B **pending** | Physician not eligible |
| Dr. Elias Marlowe | `2000000093` | Harbor | 401-555-0147 | **Part A only** | Part A at a Part A-only facility |
| Dr. Kalani Akana | `2000000036` | Aloha | **(none)** | Part B only | Fax **fails**: no fax number; also "a physician of another facility" |
| Dr. Rebecca Ortiz | `2000000044` | Desert Sun | 602-555-0142 | Part B only | Happy path in Arizona |
| Dr. Victor Lindqvist | `2000000051` | Desert Sun | 602-555-0143 | Part B **ended 2025-11-25** | Enrollment expired |
| Dr. Mei Zhang | `2000000069` | Lakeshore | 312-555-0144 | Part B only | (the facility is the problem) |
| Dr. Arthur Penn | `2000000077` | **nobody** | 207-555-0145 | Part B only | Not part of any facility |

**The rule (one sentence):** you choose the Medicare **part** for the case; then **both the facility and the physician must hold an approved enrollment in that part**
on the date of service, **and the physician must be part of your facility**. Part A cases use *hospital outpatient*; Part B cases use *physician office, ambulatory surgery center or home*.

Which combinations work (try them in the wizard; section 3.1 has the exact expected messages):

| You sign in as (facility) | Physician (NPI) | Part A case | Part B case |
|---|---|---|---|
| Pine Tree front desk | Hartwell `2000000010` | ✗ physician is Part B only | **✓** |
| Pine Tree front desk | Brennan `2000000085` | **✓** | ✗ physician is Part A only |
| Pine Tree front desk | Boateng `2000000028` | ✗ | ✗ enrollment pending |
| Pine Tree front desk | **Akana `2000000036`** (works at Aloha) | ✗ **not part of Pine Tree** | ✗ **not part of Pine Tree** |
| Harbor front desk | Marlowe `2000000093` | **✓** | ✗ facility **and** physician are Part A only |
| Harbor front desk | Hartwell (works at Pine Tree) | ✗ not part of Harbor | ✗ not part of Harbor |
| Aloha front desk | Akana | ✗ facility **and** physician are Part B only | **✓** |
| Aloha front desk | **Hartwell** (works at Pine Tree) | ✗ **not part of Aloha** | ✗ **not part of Aloha** |
| Desert Sun front desk | Ortiz `2000000044` | ✗ | **✓** |
| Lakeshore intake | Zhang `2000000069` | ✗ | ✗ facility enrollment revoked |

### 2.4 Members (patients)

| Member number | Name | Date of birth | Coverage | Linked to | Demonstrates |
|---|---|---|---|---|---|
| `1EG4TE5MK73` | Alice M Whitaker | 1948-03-14 | open-ended | Pine Tree, Harbor | Happy path; **Dr. Nair treats her** |
| `2AB7CD9XY41` | Robert Okafor | 1951-09-02 | ends **2027-01-25** | Pine Tree, Desert Sun | Coverage end date (inclusive) |
| `3QR2ST6UV58` | Carol J Nakamura | 1944-11-30 | open-ended | Aloha | Linked to a different facility |
| `4WX9YZ1AB22` | Dmitri Volkov | 1957-06-21 | ended 2026-08-25 | Pine Tree | Coverage expired |
| `5CD3EF8GH96` | Elena R Santos | 1949-01-08 | starts **2027-03-25** | Desert Sun | Coverage not started yet |
| `6JK5MN2PQ07` | Franklin Brooks | 1953-04-17 | open-ended | Aloha, Desert Sun | **Dr. Rossi treats him** |
| `7RS8TU4VW63` | Grace L Delacroix | 1946-08-25 | none | Pine Tree | Never covered |
| `8XY1ZA6BC35` | Henry Aldridge | 1950-12-03 | open-ended | **nobody** | Not linked to any facility |

### 2.5 Procedure codes and the diagnoses accepted for each

In step 3 you type the **primary CPT/HCPCS first**; the **diagnosis dropdown then lists only the ICD-10 codes accepted for that CPT** (the server enforces the same list).
The 20 procedure codes, the 20 diagnoses and the 108 accepted pairs below are the demo reference data (descriptions are this POC's own wording).

| CPT / HCPCS | What it is | # accepted | Accepted ICD-10 codes (the dropdown) |
|---|---|---|---|
| `64483` | Epidural steroid injection through the nerve opening, lumbar/sacral, first level | 17 | `M54.16`, `M48.062`, `M54.12`, `M54.17`, `M48.061`, `M51.16`, `M96.1`, `M47.26`, `M54.14`, `G47.33`, `M80.08XA`, `M47.816`, `M48.02`, `M99.53`, `M51.360`, `M43.16`, `M99.73` |
| `62323` | Epidural injection between the vertebrae, lumbar/sacral, with imaging | 16 | `M54.16`, `M48.062`, `M54.12`, `M54.17`, `M48.061`, `M51.16`, `M96.1`, `M47.26`, `M54.14`, `M80.08XA`, `M47.816`, `M48.02`, `M99.53`, `M51.360`, `M43.16`, `M99.73` |
| `64484` | Epidural steroid injection through the nerve opening, lumbar/sacral, each added level | 15 | `M54.16`, `M48.062`, `M54.12`, `M54.17`, `M48.061`, `M51.16`, `M96.1`, `M47.26`, `M54.14`, `M47.816`, `M48.02`, `M99.53`, `M51.360`, `M43.16`, `M99.73` |
| `62321` | Epidural injection between the vertebrae, cervical/thoracic, with imaging | 13 | `M54.16`, `M48.062`, `M54.12`, `M54.17`, `M48.061`, `M51.16`, `M96.1`, `M47.26`, `M54.14`, `M80.08XA`, `M47.816`, `M48.02`, `M51.360` |
| `64479` | Epidural steroid injection through the nerve opening, cervical/thoracic, first level | 6 | `M54.16`, `M48.062`, `M54.12`, `M96.1`, `M54.14`, `M48.02` |
| `15271` | Skin substitute graft, trunk/arms/legs, first 25 sq cm | 1 | `E11.621` |
| `15275` | Skin substitute graft, face/neck/hands/feet/genitalia, first 25 sq cm | 1 | `E11.621` |
| `64561` | Sacral nerve neurostimulator electrode placement | 3 | `M54.12`, `N39.41`, `N39.3` |
| `57288` | Bladder neck sling procedure for incontinence | 2 | `N39.41`, `N39.3` |
| `22514` | Percutaneous vertebral augmentation (cement), lumbar | 5 | `M54.16`, `M48.062`, `M96.1`, `M80.08XA`, `M47.816` |
| `22513` | Percutaneous vertebral augmentation (cement), thoracic | 3 | `M48.061`, `M80.08XA`, `M47.816` |
| `64480` | Epidural steroid injection through the nerve opening, cervical/thoracic, each added level | 6 | `M54.16`, `M48.062`, `M54.12`, `M96.1`, `M54.14`, `M48.02` |
| `64582` | Hypoglossal nerve stimulator implantation for sleep apnea | 1 | `G47.33` |
| `54405` | Inflatable penile prosthesis insertion | 1 | `N39.3` |
| `15272` | Skin substitute graft, trunk/arms/legs, each additional 25 sq cm | 1 | `E11.621` |
| `64581` | Open implantation of a sacral nerve neurostimulator electrode array | 3 | `N39.41`, `G47.33`, `N39.3` |
| `64590` | Insertion or replacement of a peripheral or gastric neurostimulator generator | 3 | `M96.1`, `N39.41`, `N39.3` |
| `C8007` | Hypoglossal nerve stimulator with sensing lead (hospital outpatient) | 1 | `G47.33` |
| `64493` | Facet joint injection, lumbar/sacral, first level, with imaging | 9 | `M54.16`, `M48.062`, `M54.12`, `M54.17`, `M48.061`, `M47.26`, `M54.14`, `M47.816`, `M43.16` |
| `15276` | Skin substitute graft, face/neck/hands/feet/genitalia, each additional 25 sq cm | 1 | `E11.621` |

* **Valid code that does NOT need prior auth (rejected on purpose):** `99213` office visit. It has no accepted diagnoses, so as a *primary* code the wizard offers none; as an *additional* code the server rejects it.
* **Valid format but unknown (rejected):** `12345`.
* **Only the primary CPT drives the diagnosis list.** Additional CPTs need not pair with the diagnosis.

| ICD-10 | Meaning |
|---|---|
| `M54.16` | Radiculopathy, lumbar region |
| `M54.17` | Radiculopathy, lumbosacral region |
| `M54.12` | Radiculopathy, cervical region |
| `M54.14` | Radiculopathy, thoracic region |
| `M48.061` | Spinal stenosis, lumbar, without neurogenic claudication |
| `M48.062` | Spinal stenosis, lumbar, with neurogenic claudication |
| `M48.02` | Spinal stenosis, cervical region |
| `M51.16` | Disc disorder with radiculopathy, lumbar |
| `M51.360` | Disc degeneration, lumbar, with discogenic back pain only |
| `M47.26` | Spondylosis with radiculopathy, lumbar |
| `M47.816` | Spondylosis without myelopathy or radiculopathy, lumbar |
| `M43.16` | Spondylolisthesis, lumbar |
| `M99.53` | Disc stenosis of the neural canal, lumbar |
| `M99.73` | Connective tissue and disc stenosis of the foramina, lumbar |
| `M96.1` | Postlaminectomy syndrome |
| `M80.08XA` | Age-related osteoporosis with vertebral fracture, initial encounter |
| `E11.621` | Type 2 diabetes with foot ulcer |
| `N39.41` | Urge urinary incontinence |
| `N39.3` | Stress urinary incontinence |
| `G47.33` | Obstructive sleep apnea |

### 2.6 The six demo cases after `make seed-showcase`

| Case | Patient | Facility / physician | Procedures (primary first) · diagnosis | Date of service | Status | Reviewer | Letters | Why it exists |
|---|---|---|---|---|---|---|---|---|
| PA-00000001 | Alice Whitaker | Pine Tree / **Dr. Brennan** (**Part A**) | `22514`, `64493` · `M80.08XA` | 2026-12-16 | ready_for_review | unassigned | n/a | In the queue; Dr. Nair must **not** see it; the Part A demo case (the other five are Part B) |
| PA-00000002 | Carol Nakamura | Aloha / Dr. Akana | `64483`, `64484` · `M54.16` | 2026-12-09 | ready_for_review | unassigned | n/a | In the queue for everyone |
| PA-00000003 | Robert Okafor | Desert Sun / Dr. Ortiz | `64479` · `M54.12` | 2026-12-25 | ready_for_review | **Marcus Lee** (assigned by admin) | n/a | Assigned work; also a **duplicate-rule** example (pending) |
| PA-00000004 | Robert Okafor | Pine Tree / Dr. Hartwell | `64483` · `M54.16` | **2026-12-05** | **affirm** | Dr. Rossi | **Sent**, fax delivered | Finished happy path; blocks new `64483` cases for Bob **today through 2026-12-05** |
| PA-00000005 | Robert Okafor | Pine Tree / Dr. Hartwell | `62323`, `64484` · `M48.062` | **2026-12-07** | **non_affirm** | Marcus Lee | **HELD** | Try **Send letters**; blocks new `62323` / `64484` cases through 2026-12-07 (status shown as *ready for review* while held) |
| PA-00000006 | Franklin Brooks | Aloha / Dr. Akana | `64493` · `M54.16` | 2026-12-04 | **dismissal** | Marcus Lee | Sent, **fax failed** (no fax number) | Failed delivery visible to admin; a **dismissal never blocks** a new case |

---

## 3. Provider portal

Choose **Provider portal**, then the facility **Pine Tree Regional Medical Center** (as **Pine Tree front desk**). The top bar shows *Provider portal* and the facility's name; the page header shows its NPI and Medicare parts. Four tabs: **New request** (the wizard), **Cases**, **Physicians** and **Members**.

```mermaid
flowchart TD
  S0["Sign in as a provider user"] --> W1
  subgraph WIZ["New prior authorization wizard"]
    W1["Step 1: Provider and facility<br/>facility NPI, physician NPI, Medicare part A/B, place, date"]
    W2["Step 2: Member<br/>number, name, DOB"]
    W3["Step 3: Clinical details<br/>ICD-10, primary CPT, extra CPTs, requester, note"]
    W4["Step 4: PDF and submit"]
    W1 -->|"Check eligibility: facility + physician green, part and date OK.<br/>Edit anything afterwards and the check is void"| W1N["Next enabled"] --> W2
    W2 -->|"Check member: green"| W2N["Next enabled"] --> W3
    W3 -->|"diagnosis + primary CPT + requester filled"| W3N["Next enabled"] --> W4
    W4 -->|"choose PDF, Create case"| CREATE{"Server validates<br/>everything"}
  end
  CREATE -->|"all good"| OK["Green banner: Case PA-... created<br/>status Ready for review"]
  CREATE -->|"problems"| ERR["Red box lists EVERY problem + the fix + tracking id<br/>(use Back to correct, checks are NOT used up)"]
  OK --> LIST["Cases tab: your facility's cases"]
  LIST --> DETAIL["Click a row: case detail<br/>procedures, PDF, letter (after admin sends)"]
```

### 3.0 Choosing a facility, and asking to add a new one

```mermaid
flowchart TD
  H["Home: Provider portal"] --> PK["'Which facility are you working for?'<br/>one card per approved facility"]
  PK -->|"click a facility / staff name"| IN["That facility's portal only<br/>no switcher, only Sign out"]
  PK -->|"Request a new facility"| RQ["Form: name, NPI, type, state, time zone,<br/>first staff name, Part A/B details"]
  RQ --> W["'Request received': NOTHING exists yet"]
  W --> AD{"Admin: Registry, Facility requests"}
  AD -->|"approve"| OK["Facility + first login + enrollments created<br/>appears in the picker"]
  AD -->|"reject + reason"| NO["Nothing is created"]
```

*Starting point: the home screen.*

| # | Try this | Expected |
|---|---|---|
| P0.1 | Click **Provider portal** | *Which facility are you working for?* with a card for each facility (Aloha, Desert Sun, Harbor, Lakeshore, Pine Tree …) and a dashed **Request a new facility** card. Nothing is shown about any facility beyond its name and state. |
| P0.2 | Click **Aloha Surgery Center**, sign in as `aloha.frontdesk` | You are in Aloha's portal. The top bar shows *Aloha Surgery Center*. **Nothing from Pine Tree appears anywhere** (physicians: only Dr. Akana; members: only Aloha's). There is no facility switcher. |
| P0.3 | Click **Sign out** | Back to the three portal cards. To work for another facility you choose it and sign in with *its* account. |
| P0.4 | **Provider portal → Request a new facility**: **Test NPI**, name `Maple Grove Orthopedics`, first staff `Maple front desk`, username `maple.frontdesk`, password `Passw0rd!x`, Part B with Medicare ID `FB900001` → **Send request for approval** | *Request received. … Nothing is set up until an admin approves.* **Back to facilities**: Maple Grove is **not** in the list, and `maple.frontdesk` cannot sign in anywhere yet. |
| P0.5 | After the admin approves it (A10.1): **Provider portal** → *Maple Grove Orthopedics* → `maple.frontdesk` / `Passw0rd!x` | You are in; the page shows *Medicare Part B* and empty Physicians / Members tabs. |

---

### 3.1 Step 1: provider and facility eligibility

**You see:** a line telling you which Medicare parts your facility is enrolled in, then six fields:
*Facility NPI* (pre-filled, editable), *Rendering physician NPI* (type any NPI; the list suggests your facility's physicians and their parts),
*Medicare part for this case* (Part B / Part A), *Place of service* (choices depend on the part), *Planned date of service*, and **Check eligibility**.

**Safeguards you can feel in this step**

| Safeguard | What happens |
|---|---|
| **No back dates** | The date picker will not offer days before today (in the **facility's** time zone) or after today + 12 months. If you type a past date anyway, a red message appears and **Check eligibility** is disabled. The server enforces the same rule. |
| **Typed details are really checked** | You may type any facility NPI or physician NPI. Wrong ones come back red with a reason, and **Next stays disabled**. |
| **A physician must be part of YOUR facility** | A physician of another facility is refused: *The physician with NPI … is not part of Pine Tree Regional Medical Center and cannot be the rendering physician for this case.* Nothing else is revealed about them (no name, workplace or enrollments), even though they are a real physician. |
| **Part-specific providers** | You choose Part A or Part B. The facility **and** the physician must each hold an approved enrollment in **that** part. A Part B-only physician or facility cannot open a Part A case, and the reverse. The red message says which part they *do* hold ("enrolled in Part B only"). |
| **Place must suit the part** | Part A → *Hospital outpatient* only. Part B → *Physician office / Ambulatory surgery center / Home*. Changing the part changes the place list. |
| **A passing check expires the moment you edit anything** | Change the facility, physician, part, place or date after a green result and a yellow note appears (*You changed the details after the last check*), the result is hidden and **Next is disabled** until you check again. |

**Backend** (`POST /v1/provider/eligibility/provider`):

```mermaid
flowchart TD
  IN["facility NPI, physician NPI,<br/>Medicare part A or B, place of service, date"] --> D{"Date today or later,<br/>within 12 months?<br/>(today in the FACILITY's time zone)"}
  D -->|no| DR["reason: date in past / too far ahead"]
  IN --> PL{"Place suits the part?<br/>A: hospital outpatient<br/>B: office, surgery center, home"}
  PL -->|no| PLR["PLACE_PART_MISMATCH"]
  IN --> F1{"Valid NPI check digit?"}
  F1 -->|no| FR1["INVALID_NPI"]
  F1 -->|yes| F2{"Is it YOUR facility's NPI?"}
  F2 -->|no| FR2["FACILITY_NPI_MISMATCH<br/>(never says whose NPI it is)"]
  F2 -->|yes| F3{"Facility holds an APPROVED enrollment<br/>in the chosen part covering the date?"}
  F3 -->|no| FR3["NO_APPROVED_ENROLLMENT<br/>(pending / revoked / expired / enrolled in the other part only / none)"]
  IN --> P1{"Physician NPI valid and on file?"}
  P1 -->|no| PR1["INVALID_NPI / PROVIDER_NOT_FOUND"]
  P1 -->|yes| P2{"Physician is PART OF YOUR facility?"}
  P2 -->|no| PR2["PHYSICIAN_NOT_AFFILIATED<br/>(nothing else revealed)"]
  P2 -->|yes| P3{"Physician holds an APPROVED enrollment<br/>in the SAME part covering the date?"}
  P3 -->|no| PR3["NO_APPROVED_ENROLLMENT"]
  F3 -->|yes| OK["eligible"]
  P3 -->|yes| OK
  OK --> SAVE[("eligibility_checks row<br/>saved EVEN IF it failed")]
```

**Stored:** one `eligibility_checks` row: `kind='provider'`, `performed_by`, `facility_id`, `date_of_service`, **`part_type`**, `place_of_service`, `physician_id`,
`facility_enrollment_id`, `physician_enrollment_id` (the exact enrollments relied upon, both of the chosen part), `eligible` (true/false), `request` (what you sent) and `result`
(what you were shown) as JSON, `tracking_id`. The row can never be edited or deleted. The part later becomes `case_metadata.part_type`, and the **database refuses** a case whose
enrollments are not of that part or whose physician is not part of the facility.

**Check it:**
```bash
docker exec prior-auth-api-challenge-db-1 psql -U postgres -d prior_auth -c \
 "select kind, eligible, part_type, date_of_service, place_of_service, result->>'eligible' as shown_eligible, created_at from eligibility_checks order by created_at desc limit 3"
```

*Sign in as **Pine Tree front desk** unless stated. Today = 2026-11-25. Default date of service is today + 21 days.*

| # | Try this | Expected |
|---|---|---|
| P1.1 | Physician NPI `2000000010` (Hartwell), part **B**, *Physician office*, default date → **Check eligibility** | Two green **Eligible** cards. Facility *Part B · Northeast MAC*; physician *Part B*. **Next** enabled. |
| P1.2 | Physician `2000000085` (Brennan), part **A** (place becomes *Hospital outpatient*) | Eligible; both cards show **Part A**. |
| P1.3 | Part **A** with Hartwell `2000000010` | Physician red: *No approved Medicare Part A enrollment … (enrolled in Part B only)*; facility stays green. **Next disabled.** |
| P1.4 | Part **B** with Brennan `2000000085` | Physician red: *No approved Medicare Part B enrollment … (enrolled in Part A only)*. Next disabled. |
| P1.5 | **F1 / P3 test.** Physician `2000000036` (Dr. Akana, who works at *Aloha*) | Physician red: *The physician with NPI 2000000036 is not part of Pine Tree Regional Medical Center and cannot be the rendering physician for this case.* No name, no enrollment shown. Facility green. **Next disabled.** |
| P1.6 | Sign in as **Aloha front desk**, physician `2000000010` (Hartwell, who works at Pine Tree) | *… is not part of Aloha Surgery Center …* (the reverse direction). Next disabled. |
| P1.7 | Sign in as **Harbor front desk** (Part A-only facility). Part **A** with `2000000093` (Marlowe) | Eligible. Switch to part **B** → facility **and** physician red (*enrolled in Part A only*). |
| P1.8 | Sign in as **Aloha front desk**, part **A** with `2000000036` (Akana) | Facility red *(enrolled in Part B only)* **and** physician red. A Part B facility cannot open a Part A case. |
| P1.9 | Sign in as **Aloha front desk**, part **B** with `2000000036` | Eligible (Aloha is Part B). |
| P1.10 | Physician `2000000028` (Dr. Boateng) | Physician red: *… (status is 'pending')*. |
| P1.11 | Physician `2000000077` (Dr. Penn, works nowhere) | *… is not part of Pine Tree Regional Medical Center …* |
| P1.12 | Physician `1234567890` or `2000000010x` | *'…' is not a valid NPI (10 digits with a valid check digit).* Next disabled. |
| P1.13 | A valid NPI that is not a physician of ours, e.g. `1000000012` in the physician box | *No physician with NPI … was found in our records.* |
| P1.14 | Facility NPI `1000000020` (Aloha's) | Facility red: *This NPI is not your facility's NPI.* (no hint it belongs to Aloha) |
| P1.15 | Facility NPI `1234567890` | *'1234567890' is not a valid NPI (10 digits with a valid check digit).* |
| P1.16 | **Back dates.** Open the date picker | Days before **2026-11-25** are greyed out; nothing after **2027-11-25** can be chosen. |
| P1.17 | Type `2020-01-01` into the date box | Red *Back dates are not allowed. Today at your facility is 2026-11-25; choose today or later.* **Check eligibility** disabled. Typing **today's date** is accepted. |
| P1.18 | Switch the **Medicare part** and look at *Place of service* | Part **A** offers only *Hospital outpatient*; Part **B** offers *Physician office / Ambulatory surgery center / Home*. (Via Swagger, Part A with `physician_office` returns `PLACE_PART_MISMATCH`: *A Part A case cannot be performed at 'physician office'*.) |
| P1.19 | Pass a check (P1.1), then change **anything** (physician NPI, part, place or date) | Yellow *You changed the details after the last check*, green cards disappear, **Next disabled** until you check again. Change it back and re-check to continue. |
| P1.20 | Sign in as **Lakeshore intake**, Dr. Zhang `2000000069`, part B | Facility red: *… (status is 'revoked')*. |
| P1.21 | Sign in as **Desert Sun front desk**, Dr. Lindqvist `2000000051`, part B | Physician red: *… (it does not cover the date of service)*. |
| P1.22 | Look at `eligibility_checks` after the above | Every check is stored, failed ones too (`eligible = false`), each with its `part_type`. This is what support uses later. |

### 3.2 Step 2: member eligibility

**You see:** *Member number, First name, Last name, Date of birth*, a hint with demo members, button **Check member**. The date of service is the one from step 1.

**You do:** `1EG4TE5MK73`, Alice, Whitaker, 1948-03-14 → **Check member**.

**Backend** (`POST /v1/provider/eligibility/member`): find the member by number **among patients linked to your facility**; require first name, last name and
date of birth to match; then look for a coverage period containing the date of service (start and end both inclusive).

**Stored:** one `eligibility_checks` row, `kind='member'`, `member_id`, `eligible`, `result` (member summary, plan, dates, reasons). The **date of birth is
deliberately not saved** in `request` (less PHI at rest).

| # | Try this | Expected |
|---|---|---|
| P2.1 | Alice's details (above) | Green **Eligible**: *Alice M Whitaker · 1EG4TE5MK73 · DOB 1948-03-14*; *Oxbridge Medicare Advantage PPO · active · 2024-11-25 → open*. |
| P2.2 | Same but DOB 1948-03-15 | Red: *No member matching this member number, name and date of birth is linked to your facility.* |
| P2.3 | Number `DOES-NOT-EXIST` | **Same message** as P2.2 (nobody can probe which numbers exist). |
| P2.4 | Carol Nakamura `3QR2ST6UV58` (belongs to Aloha) | **Same message** (not your patient). |
| P2.5 | Henry Aldridge `8XY1ZA6BC35` (linked to nobody) | **Same message.** |
| P2.6 | Dmitri Volkov `4WX9YZ1AB22`, 1957-06-21 | *The member has no active coverage on …* (his coverage ended 2026-08-25). |
| P2.7 | Grace Delacroix `7RS8TU4VW63`, 1946-08-25 | No active coverage (none on file). |
| P2.8 | Go **Back**, set date of service **2027-01-25**, re-check step 1; then Robert Okafor `2AB7CD9XY41`, 1951-09-02 | **Eligible**: coverage end date is inclusive. |
| P2.9 | Same, but date **2027-01-26** | **Not eligible**: no coverage on 2027-01-26. |
| P2.10 | Desert Sun front desk, Elena Santos `5CD3EF8GH96`, 1949-01-08, date **2026-12-15** | No active coverage (starts 2027-03-25). With date **2027-04-01** → eligible. |
| P2.11 | Re-run step 1 after a good step 2 | The step-2 result is cleared; you must re-check the member (the two checks must share one date of service). |
| P2.12 | After a green member result, change the first name, date of birth or any member field | Yellow *You changed the details after the last check*; **Next disabled** until you click **Check member** again. |

### 3.3 Step 3: clinical details

**You see, top to bottom:** *Primary CPT / HCPCS* (search-as-you-type) + *Units*, then *Diagnosis (ICD-10), as accepted for this CPT* (a dropdown that stays disabled until the CPT is a known code),
**+ Add additional CPT code** (extra lines with units, removable), *Requested by* (your facility's requesters) and *Clinical note (internal)*.

**Backend while you work:**
* `GET /v1/provider/reference/procedure-codes?q=` searches the CPT table.
* `GET /v1/provider/reference/diagnosis-codes?procedure_code=64483` returns **only the diagnoses paired with that CPT** (`procedure_diagnosis_pairs`). Change the CPT and the list changes; a diagnosis that no longer fits is cleared.
* `POST /v1/provider/cases/precheck` (about 0.3 s after you stop typing) applies the **duplicate rules** (section 3.6) to the codes you entered and returns any conflicts. If there are any, a red box appears and **Next is disabled**. Nothing is saved.
* `GET /v1/provider/context` supplies the requesters.

**Next** is enabled once a primary CPT, a diagnosis from its list and a requester are chosen **and** no duplicate conflict is shown.

### 3.4 Step 4: PDF and submit (this is where the case is created)

**You see:** a file chooser (PDF, max 10 MB), **Priority** (standard: review due in 7 days; expedited: 2 days) and an optional **Service end date**, a **Summary** box, **Create case**. The case also records its type (`PA`), its request type (`Initial`, or `Resubmission` when it follows a *dismissed* case for the same facility, physician and patient, linked back to it) and that it was created via the portal.

**Backend, in order** when you click **Create case**:

```mermaid
sequenceDiagram
  autonumber
  participant UI
  participant API
  participant DB
  participant FS as File storage
  UI->>API: POST /v1/provider/documents (multipart PDF)
  API->>API: check it really is a PDF (first bytes), size, safe filename
  API->>FS: save backend/storage/<facility>/<doc-id>.pdf
  API->>DB: insert documents (sha256, size, original filename)
  API-->>UI: document id
  UI->>API: POST /v1/provider/cases (Idempotency-Key, both check ids, codes, requester, document id)
  API->>DB: load both eligibility checks, requester, document, procedure codes
  API->>API: validate EVERYTHING and collect all problems
  alt any problem
    API->>DB: insert submission_attempts (rejected, errors) and COMMIT
    API-->>UI: 422 with every error, its field and the fix, plus tracking id
  else all good
    API->>DB: insert cases (ready_for_review) + case_metadata (all dimension FKs)
    API->>DB: insert case_procedures (line 1 = primary, rest additional)
    API->>DB: insert audit_events (created)
    API->>DB: insert submission_attempts (accepted)
    API-->>UI: 201 case
  end
```

**What the server verifies** (all at once, so you get every problem in one response):
the two check ids are **yours, passing, under 60 minutes old, never used for another case**, and for the **same date of service**; requester belongs to your facility;
the PDF is unattached and from your facility; diagnosis is valid ICD-10 **and one of those accepted for the primary CPT**; each code is valid CPT/HCPCS, known, and requires prior auth; **no duplicate or overlapping case (section 3.6)**; no duplicate codes;
1 to 30 units each; at most 25 lines; note under 20,000 characters; date of service still in the allowed window.

The Medicare part and both enrollments come from the step-1 check, so a Part B enrollment can never end up on a Part A case. **Stored on success** (one database transaction; all or nothing):

| Table | What is written | Example |
|---|---|---|
| `cases` | `id`, `case_number` (from a sequence), `case_name`, `status='ready_for_review'`, `utn=NULL` | `PA-00000007`, *Whitaker, Alice \| 64483 \| DOS 2026-12-15* |
| `case_metadata` | **The fact table**: `facility_id`, `physician_id`, `facility_enrollment_id`, `physician_enrollment_id`, `member_id`, `requester_id`, `document_id`, `provider_check_id`, `member_check_id`, `diagnosis_code`, `date_of_service`, `place_of_service`, **`part_type`**, `submitted_by`, `clinical_note`. Assignment and decision columns are empty. | one row, 1:1 with the case |
| `case_procedures` | One row per CPT/HCPCS: `line_number`, `is_primary`, `code`, `units`, decision empty | line 1 `64483` primary ×1; line 2 `64484` ×1 |
| `audit_events` | `action='created'`, actor, role, time, `tracking_id` | |
| `submission_attempts` | `outcome='accepted'`, `case_id`, payload **without the clinical note**, idempotency key | |

On failure only `submission_attempts` (`outcome='rejected'`, the exact errors) is written, so support can find it. The two eligibility checks stay unused and can be retried.

**Check it:**
```bash
Q="docker exec prior-auth-api-challenge-db-1 psql -U postgres -d prior_auth -P pager=off -c"
$Q "select case_number, case_name, status, utn from cases order by created_at desc limit 3"
$Q "select cm.case_id, f.name facility, 'Dr. '||p.last_name physician, m.last_name member, r.name requester, cm.diagnosis_code, cm.date_of_service, cm.place_of_service from case_metadata cm join facilities f on f.id=cm.facility_id join physicians p on p.id=cm.physician_id join members m on m.id=cm.member_id join requesters r on r.id=cm.requester_id order by cm.created_at desc limit 3"
$Q "select line_number, is_primary, code, units, decision from case_procedures where case_id=(select id from cases order by created_at desc limit 1) order by line_number"
$Q "select action, actor_role, to_status, occurred_at from audit_events where case_id=(select id from cases order by created_at desc limit 1) order by id"
```

| # | Try this | Expected |
|---|---|---|
| P3.1 | Alice (steps 1-2 as before), primary `64483`, diagnosis `M54.16`, **+ Add additional CPT** `64484`, requester, any PDF → **Create case** | Green banner *Case PA-… created. Status: Ready for review.* The case appears in the list below. |
| P3.2 | Primary `64483` with **31** units | Red box: `primary_procedure.units` *units is 31; it must be between 1 and 30.* with a fix. Back → fix → Create works (checks not used up). |
| P3.3 | Add `99213` as an **additional** code | *99213 does not require prior authorization.* (As the *primary* code the wizard offers no diagnoses, so you cannot continue.) |
| P3.4 | Add `12345` as an **additional** code | *12345 is not in the plan's procedure list.* |
| P3.5 | Primary `64483` and additional `64483` | *64483 appears more than once (also at primary_procedure)* with the field path of the duplicate. |
| P3.6 | In Swagger, send diagnosis `XYZ` | *'XYZ' is not a valid ICD-10-CM code.* (The dropdown cannot produce this; the server still checks.) |
| P3.7 | Several mistakes at once, e.g. 31 units + additional `99213` + additional `64483` | **All** listed together, each with a fix, plus a **Tracking id**. Copy it for the admin support test (A8.1). |
| P3.8 | Choose a text file renamed `.pdf` | *The file is not a PDF.* (checked by content, not by name) |
| P3.9 | Choose a PDF larger than 10 MB | *The file is larger than 10 MB.* |
| P3.10 | In Swagger (`/docs`), send `POST /v1/provider/cases` twice with the **same** two check ids (and two different uploaded document ids) | The first returns 201. The second returns 422 `ELIGIBILITY_CHECK_INVALID`: *That eligibility check was already used to create a case.* Each case needs fresh checks (the UI always redoes steps 1 and 2 for a new case). |
| P3.11 | After a success, look at the PDF on disk | `backend/storage/<facility-id>/<doc-id>.pdf` exists; `documents.sha256` is its hash. |
| P3.12 | Type primary CPT `64483` | The diagnosis dropdown lists **17** codes, including `M54.16` and `G47.33`, and **not** `E11.621`. |
| P3.13 | Change the CPT to `15271` | The list shrinks to exactly **one**: `E11.621`. |
| P3.14 | Change the CPT to `64582` (or `C8007`) | Exactly one: `G47.33`. `57288` gives two: `N39.3`, `N39.41`. |
| P3.15 | Pick a diagnosis, then change the CPT to one that does not accept it | The diagnosis is **cleared**, Next is disabled until you choose again. |
| P3.16 | Type an unknown CPT (`99999`) or `99213` | The dropdown stays disabled: *No diagnoses on file for this CPT*. |
| P3.17 | In Swagger, `POST /v1/provider/cases` with primary `64483` and diagnosis `E11.621` (a real ICD-10, but not paired) | 422 `DIAGNOSIS_NOT_VALID_FOR_PROCEDURE`: *E11.621 is not an accepted diagnosis for CPT 64483.* and the `fix` lists the accepted codes. |
| P3.18 | Primary `64483` + `M54.16`, additional `15271` | Accepted: only the **primary** CPT decides which diagnoses are valid. |

#### Extended case fields (priority, SLA, resubmission, modifier, unit limits)

These fields extend the case with the operational data a review team works from.

| # | Try this | Expected |
|---|---|---|
| P3.19 | Create a case with **Standard** priority, then another with **Expedited** | The Cases list's *Priority / due* column shows *standard* due in 7 days and *expedited* due in 2 days. The details page has a **Case** card: *Prior authorization*, request type *Initial*, priority, review due, created via *portal*. |
| P3.20 | Admin: have a reviewer decide a case as **Dismissal**; then, as the same facility, create a new case for the same physician, patient and CPT | The new case is a **Resubmission**: its Case card says *resubmission of PA-…* (an affirmed or non-affirmed case never makes a resubmission; those block new cases instead, see 3.6). |
| P3.21 | Enter service end date **before** the date of service (Swagger or the wizard) | Refused: *The service end date … must be from the date of service … to 12 months after it.* |
| P3.22 | Step 3, CPT **15271**, units **4** | Refused: *units is 4; it must be between 1 and 3 (15271 allows at most 3 per case under its guideline).* Units 3 is accepted. Other codes still allow up to 30. (15271's limit and guideline `L36690` are example reference data.) |
| P3.23 | In Swagger add `"modifier": "L4/L5"` to a procedure; then try `"L"` | The details page shows the modifier. `L` is refused with a message under `…modifier`. Modifiers cannot be changed after submission. |
| P3.24 | In an admin or reviewer details page look at **Case**, **Request** and **Procedures** | *Place of service code* (11 office, 22 hospital outpatient, 24 surgery center, 12 home), *In review since*, *Record version* (v1 on submission, +1 on assignment/claim and again on the decision), per-line *decision date*, and the patient's gender and address. The provider's page shows none of the internal review fields or the address. |

### 3.5 The Cases tab: your facility's cases and the case details page

The tab opens on a **list** (case, patient, **physician**, procedures, date of service, status, UTN) with a **search box** (case number, patient name or code) and an **All physicians** filter. Click any row: the list is replaced by a **details page** (back link *All cases*) with
sections **Request** (facility and NPI, rendering physician and NPI, patient, **created by** and when, requester, **date of service**, **place of service**, Medicare part, diagnosis), **Procedures** (with each decision once the letters are sent), **Review and decision** (status, final decision and UTN,
**reviewed by**, letters), **Attached document** (the PDF, **Open PDF**), **Timeline** (submitted → decision → letters sent) and the provider letter. Until an admin sends the letters the page shows *Ready for review* with no outcome, UTN, reviewer or decision step, and searching by a UTN finds nothing.

| # | Try this | Expected |
|---|---|---|
| P4.9 | **Cases** tab: **All physicians** → *Dr. Nadia Brennan* | Only PA-00000001. *Dr. Naomi Hartwell* shows PA-4 and PA-5. Clearing it shows all three. Typing `Okafor` in the search narrows to his cases. |
| P4.10 | Click **PA-00000004** | A details page: Pine Tree Regional Medical Center (NPI), Dr. Naomi Hartwell (NPI), Robert Okafor (member number, date of birth), *Created by Pine Tree front desk*, place of service *physician office*, date of service, Part B, diagnosis; the procedure with **Affirm**; *Reviewed by Dr. Elena Rossi*; the PDF with **Open PDF**; a timeline ending in *Letters sent to provider and member*; the letter. **All cases** returns to the list. |
| P4.11 | Open **PA-00000005** (letters held) | *Ready for review*; no UTN, no reviewer, no decision in the timeline (only *Case submitted*). |


**You see:** table (*Case, Patient, Procedures, Service date, Status, UTN*). Click a row for the detail: case name, physician, requester, procedure table (code, description,
units, decision, reason), **Open PDF**, and the **Letter** once released.

**Backend:** `GET /v1/provider/cases` and `/cases/{id}`, filtered by *your facility* (colleagues share a view). Letter download: `/cases/{id}/letter/download`.

**Important rule: held decisions are invisible here.** If a reviewer has decided a case but the admin has not sent the letters, the provider still sees
**Ready for review**, no UTN, no per-procedure result, no reason and no letter.

| # | Try this | Expected |
|---|---|---|
| P4.1 | Open PA-00000004 (affirmed and sent) | Status **Affirm**, a UTN (`UT26…`), both procedure rows **Affirm**, a letter with tracking ID and a green **Faxed to 207-555-0140** badge, **Download PDF** button. |
| P4.2 | Open PA-00000005 (decided but **held**) | Status shows **Ready for review**, UTN `—`, no letter. After the admin sends the letters (A5.x), refresh: **Non-affirm**, UTN, per-line reasons, letter. |
| P4.3 | Click **Download PDF** on a letter | A file `letter-LTR-26….pdf` downloads; it contains the tracking ID and UTN. |
| P4.4 | Sign in as **Pine Tree billing** | Same list as *Pine Tree front desk* (facility-level visibility). |
| P4.5 | Sign in as **Aloha front desk** | Sees only Aloha's cases (PA-2 and PA-6); never Pine Tree's. |
| P4.6 | **Open PDF** on a case | The uploaded PDF opens in a new tab. |

---

### 3.6 Duplicate and overlapping cases (same facility, physician, member and CPT)

Two rules stop a provider from submitting the same service twice. Both look for earlier cases with the **same facility, same physician, same member**
and **at least one CPT/HCPCS code in common** with the new case (so adding a second code to dodge the rule does not work).

```mermaid
flowchart TD
  NEW["New case: facility + physician + member<br/>+ CPT codes + date of service"] --> FIND["Find earlier cases with the same facility,<br/>physician and member that share a CPT code<br/>(dismissals are ignored)"]
  FIND --> R{"Status of the earlier case"}
  R -->|"ready for review"| B1["REFUSED: DUPLICATE_CASE_IN_REVIEW<br/>whatever the new date of service is"]
  R -->|"decided: affirm or non-affirm"| W{"New date of service is<br/>from TODAY through the<br/>earlier case's date of service?"}
  W -->|"yes"| B2["REFUSED: DATE_COVERED_BY_EXISTING_CASE<br/>fix: choose a date after the earlier date"]
  W -->|"no, later than that"| OK["allowed"]
  R -->|"no overlapping case"| OK
```

Where it is enforced: the wizard warns at **step 3** (`POST /v1/provider/cases/precheck`, Next disabled); the server refuses again at **create** (the real guarantee), and a database lock per
facility + physician + member means two simultaneous submissions cannot both slip through (proved by an automated test with real parallel requests).

**Choices worth knowing**
* *Dismissed* cases never block: no clinical decision was made and the dismissal letter tells the provider to submit a new request.
* A case that is decided but whose letters are **still held** blocks too, but the message calls it *ready for review* and never reveals the outcome before the admin sends the letters.
* The window starts **today**, not when the earlier case was created, and ends on the earlier case's **date of service, inclusive**. A decided case whose date of service is already past blocks nothing.

*Sign in as **Pine Tree front desk** unless stated. Today = 2026-11-25. Use the demo cases in section 2.6.*

| # | Try this | Expected |
|---|---|---|
| P5.1 | Create a case for **Alice**, Dr. Hartwell (`2000000010`), primary `64483` + `M54.16`, date 2026-12-20. Then start another wizard run for **Alice**, same physician, primary `64483`, date **2027-02-10** | At step 3 a red box: *Case PA-… for the same patient, physician and CPT 64483 is still ready for review (date of service 2026-12-20). A second case cannot be created until it is decided.* **Next disabled.** The date does not matter. |
| P5.2 | In that second run change the primary CPT to `62323` | The warning disappears (no CPT in common). |
| P5.3 | Same run: keep `62323` as primary but add `64483` as an **additional** code | Warning again: any shared CPT counts. |
| P5.4 | **Robert Okafor** `2AB7CD9XY41` (1951-09-02), Dr. Hartwell, date **2026-12-02**, primary `64483` | Red box: *Case PA-00000004 (status affirm) already covers CPT 64483 for this patient and physician through 2026-12-05. A new case cannot have a date of service from today (2026-11-25) through 2026-12-05.* Fix: *Choose a date of service after 2026-12-05.* Next disabled. |
| P5.5 | Same, date **2026-11-25** (today) and **2026-12-05** (the earlier date itself) | Both blocked: the window is inclusive at both ends. |
| P5.6 | Same, date **2026-12-06** | **Not blocked** (the day after the covered period). |
| P5.7 | Robert, Dr. Hartwell, primary `62323`, date **2026-12-06** | Blocked by **PA-00000005** (non-affirmed but letters still held): the message says *status ready for review*, **not** non-affirm. Date 2026-12-08 is allowed. |
| P5.8 | **Alice**, Dr. Hartwell, primary `64483` | Not blocked by Bob's cases: a different member. |
| P5.9 | Sign in as **Desert Sun front desk**, Robert, Dr. Ortiz (`2000000044`), primary `64479`, any date | Blocked by **PA-00000003** (ready for review). With primary `62323` it is allowed. |
| P5.10 | Robert at **Pine Tree** with primary `64479` | Not blocked: PA-00000003 belongs to another facility and physician. |
| P5.11 | Sign in as **Aloha front desk**, **Franklin Brooks** `6JK5MN2PQ07` (1953-04-17), Dr. Akana (`2000000036`), primary `64493`, any date | **Not blocked**: PA-00000006 for the same patient, physician and CPT was **dismissed**. |
| P5.12 | In Swagger call `POST /v1/provider/cases/precheck` with the two check ids and `procedure_codes` | `{"ok": false, "problems": [...]}` listing the same conflicts; nothing is created or used up. |
| P5.13 | In Swagger, try to create the duplicate anyway (skip the UI) | 422 with the same `DUPLICATE_CASE_IN_REVIEW` / `DATE_COVERED_BY_EXISTING_CASE` error: the rule is enforced by the server, not just the UI. |
| P5.14 | After the admin and reviewer decide your new case as affirm | The window rule now applies instead: no new case for those CPTs from today through that case's date of service. |

---

### 3.7 The Physicians and Members tabs: adding people to your facility

Everything on these tabs belongs to **your facility only**. The two kinds of person follow different approval rules:

| | Who approves | Admin involved? | Usable in a new request when |
|---|---|---|---|
| **Physician** | 1) your facility, then 2) the plan's operations team (admin) | **Yes** | both approvals are done (the admin approval also verifies the Medicare Part A / B details you submitted) |
| **Member** | your facility **or any one of its approved physicians** | **No** | immediately |

```mermaid
flowchart TD
  A["Staff: Physicians tab, Add a physician<br/>name, NPI, Part A and/or B details (Medicare ID, MAC, start date)"] --> V{"Valid? NPI check digit,<br/>NPI not already registered"}
  V -->|"no"| E["field-level messages under each input"]
  V -->|"yes"| R1["Request created: 'Needs your approval'<br/>enrollment details stored as PENDING"]
  R1 --> FA["Staff clicks Approve<br/>(facility approval)"]
  FA --> R2["'Awaiting operations approval'<br/>appears in the admin Physician approvals tab"]
  R2 --> AD{"Admin decides"}
  AD -->|"approve"| OK["Physician APPROVED, enrollments APPROVED<br/>now listed in the wizard and usable on cases"]
  AD -->|"reject + reason"| NO["'Rejected' + reason shown to the facility<br/>enrollments revoked"]
  R1 -.->|"until then"| W["wizard step 1 says:<br/>waiting for your facility / operations to approve"]
  R2 -.-> W
```

```mermaid
flowchart TD
  M["Staff: Members tab, Add a member<br/>number, name, date of birth, coverage (plan, dates)"] --> AB["Choose 'Approved by':<br/>the facility, or one of its approved physicians"]
  AB --> V{"Valid? number not already registered,<br/>approving physician is approved at THIS facility"}
  V -->|"no"| E["field-level message"]
  V -->|"yes"| OK["Member created, linked to your facility,<br/>coverage recorded, who approved + when stored<br/>Usable in a new request at once (no admin)"]
```

**Backend:** `GET/POST /v1/provider/physicians`, `POST /v1/provider/physicians/{id}/approve`, `GET/POST /v1/provider/members`. **Stored:** `facility_physicians.approval_status` (`awaiting_facility → awaiting_admin → approved | rejected`, plus who requested, who approved
at the facility, who decided and when, and a rejection reason) with the Medicare details in `provider_enrollments` (`pending` until admin approves). For members: `members`, `coverages` and `facility_patients` (`approved_by_kind` facility or physician,
`approved_by_physician_id`, who/when). The database checks that the approving physician belongs to the same facility and that a case can only be inserted for an *approved* physician. Every step writes a `registry_events` row (no patient names).

*Sign in as **Pine Tree front desk**. **Test NPI** / **Test ID** fill in valid-looking identifiers.*

| # | Try this | Expected |
|---|---|---|
| P6.1 | **Physicians** tab → **Test NPI**, first name `Ana`, last name `Delgado`, fax `2075550199`; tick **Part A** and **Part B**, enter Medicare IDs `PA900001` and `PB900001` → **Request physician** | A toast. The row shows a yellow **Needs your approval** badge and *Requested: Part A + Part B*, with an **Approve** button. Fax is normalised to `207-555-0199`. |
| P6.2 | **New request** tab → type her NPI → **Check eligibility** | Physician red: *Dr. Ana Delgado … is waiting for your facility to approve them, so cannot be the rendering physician yet.* She is also not among the physician chips. |
| P6.3 | **Physicians** tab → **Approve** on her row | Toast; the badge becomes **Awaiting operations approval**. The Approve button is gone. Step 1 now says *waiting for approval by the plan's operations team*. |
| P6.4 | Sign in as **Ops Admin** → Registry → **Physician approvals** (section 5.8, A9.1-A9.2) → **Approve physician** | Toast *…Their Medicare enrollment is now verified*. |
| P6.5 | Back as **Pine Tree front desk** → New request → her NPI → **Check eligibility** | Physician **Eligible** (Part A and B). She is now in the chips and the dropdown. |
| P6.6 | **Members** tab → **Test ID**, first name `Ingrid`, last name `Solberg`, date of birth `1955-02-11`. Plan and start date are pre-filled. **Approved by**: leave *The facility (me)*, or pick a physician. → **Add and approve member** | Toast *…approved by …*. The row shows **Coverage verified** and the **Approved by** name. No admin step. In New request step 2 she is **Eligible** straight away (use her number, name and date of birth). |
| P6.7 | In **Approved by** open the list | *The facility (me)* plus your facility's **approved** physicians only. A physician who is still waiting for approval, or a physician of another facility, is not offered (and the server refuses them too, with a message under the field). |
| P6.8 | Add another member with the **same member number** | Red message *That member number is already registered. If this patient is yours, ask the plan's operations team to link them to your facility.* Nothing about the other member is shown. Try `1EG4TE5MK73` (another facility's patient) for the same message. |
| P6.9 | Member number `ab`; first name `R2D2`; date of birth in the future; an end date before the start date | A red message **under the field** each time. |
| P6.10 | Physician NPI `1234567890`, or an existing one such as `2000000036` (Dr. Akana, Aloha's); or no Part ticked / no Medicare ID | `1234567890`: *not a valid NPI…*; `2000000036`: *A physician with this NPI is already registered. Ask the plan's operations team to add them to your facility.* (no name leaked); the button stays disabled until a Medicare ID is given for each ticked part. |
| P6.11 | Sign in as **Aloha front desk** → Physicians / Members | Aloha never sees Pine Tree's people or requests (own facility only). **Pine Tree billing** (same facility) does see them and may approve a request. |
| P6.12 | Use a reviewer or member token (`backend/scripts/mint_token`) in Swagger on `POST /v1/provider/members` or `.../physicians/{id}/approve` | **403**. Reviewers and members cannot add or approve anyone. |

---

## 4. Reviewer portal

Sign in as **Marcus Lee, RN**. Header shows *Reviewer portal*. Two tabs: **My cases (n)** and **Queue (n)**, a table, and a detail card when you click a row.

```mermaid
flowchart TD
  S["Sign in as reviewer"] --> TABS{"Tab"}
  TABS --> Q["Queue: unassigned cases you may take<br/>(oldest first, never patients you treat)"]
  TABS --> MY["My cases: assigned to you<br/>(by you or by an admin)"]
  Q -->|"click row"| D1["Detail: patient, physician, PDF,<br/>clinical note, procedures"]
  MY -->|"click row"| D2["Detail (same)"]
  D1 -->|"Claim this case"| CL{"Atomic claim"}
  CL -->|"won"| D2
  CL -->|"someone was faster"| LOST["This case is no longer in the queue"]
  D2 -->|"undecided + yours"| DEC["Decision panel:<br/>Affirm | Non-affirm | Dismiss"]
  DEC --> V{"Server validates"}
  V -->|"problems"| E["Red box: every problem + fix"]
  V -->|"ok"| DONE["Case decided (final)<br/>UTN (affirm / non-affirm)<br/>2 letters generated, HELD"]
  DONE --> HOLD["Detail shows: Letters are on hold until an admin approves sending them"]
```

### 4.0 Filters and the case details page

Both lists (**My cases**, **Queue**) have a search box and **All physicians / All facilities** filters (**My cases** also has a status filter). The filter choices only list physicians and facilities that appear on cases *you may see*: patients you treat never contribute.
Clicking a case opens the same **details page** as the provider portal plus the clinical note, assignment (who assigned it and when), the decision panel for the reviewer who owns it, and both letters.

| # | Try this | Expected |
|---|---|---|
| R0.1 | **Queue** → **All physicians** → *Dr. Naomi Hartwell* | Only her unassigned cases. Dr. Nair's queue never offers Alice's physician options (she treats Alice). |
| R0.2 | **My cases** → click a case | *Back to the list*, Request / Procedures / Review and decision / Attached document / Timeline, then the decision panel (if it is yours and undecided). |

### 4.1 Lists and detail

**Queue** = cases with no reviewer, undecided, whose patient you do not treat. **My cases** = cases assigned to you (including ones you already decided).
Backend: `GET /v1/reviewer/queue`, `GET /v1/reviewer/cases`, `GET /v1/reviewer/cases/{id}`.

**Detail card shows:** patient (name, member number, DOB), facility, physician, requester, diagnosis with description, date, **Medicare part** and place of service, **clinical note**,
**Open PDF**, procedure table. For decided cases also the decision, any reasons, the letters and whether the admin has sent them.

| # | Try this (sign in as…) | Expected |
|---|---|---|
| R1.1 | **Marcus Lee** | **Queue (2)**: PA-00000001, PA-00000002. **My cases (3)**: PA-00000003 (assigned), PA-00000005, PA-00000006 (decided). |
| R1.2 | **Dr. Priya Nair** | **Queue (1)**: only PA-00000002. **PA-00000001 (Alice) is not there** because Dr. Nair treats Alice. |
| R1.3 | In Swagger (`/docs`, Authorize with Nair's token from `cd backend && .venv/bin/python -m scripts.mint_token reviewer_nair`) call `GET /v1/reviewer/cases/{PA-1 id}` and `POST …/claim` | Both **404** (she is never told the case exists). |
| R1.4 | **Dr. Elena Rossi** | Queue (2): PA-1, PA-2. My cases (1): PA-00000004 (already affirmed). |
| R1.5 | Marcus Lee → open PA-00000001 → **Open PDF** | The PDF opens (reviewers may read the PDF of cases they can take). |
| R1.6 | Rossi tries to open a case Lee has claimed (via API) | 404. Assigned work is private to its reviewer (admins excepted). |

### 4.2 Claim

**Click:** *Claim this case* on an unassigned case. **Backend:** `POST /v1/reviewer/cases/{id}/claim` runs **one conditional UPDATE**:
`… WHERE assigned_reviewer_id IS NULL AND decision IS NULL AND NOT (reviewer treats this patient)`. If two reviewers click at the same instant, the database lets exactly one
row change, so only one wins.

**Stored:** `case_metadata.assigned_reviewer_id = you`, `assigned_by = you`, `assigned_at = now`; `audit_events` row `claimed`. Status stays `ready_for_review`.

| # | Try this | Expected |
|---|---|---|
| R2.1 | Lee claims PA-00000001 | Case moves from Queue to **My cases**; the Decision panel appears. Admin portal now shows Lee as its reviewer. |
| R2.2 | Open two browser windows (normal + private), Lee in one and Rossi in the other, both open PA-00000002, click **Claim** one after the other | The first succeeds. The second shows **This case is no longer in the queue.** (automated test `test_two_reviewers_racing…` proves it with real simultaneous requests) |
| R2.3 | Lee clicks *Claim* again on his own case via API | Succeeds, no change, no second audit row (idempotent). |
| R2.4 | In the DB: `select action, actor_role from audit_events order by id desc limit 3` | A `claimed` row for Lee. |

### 4.3 The decision panel

Three buttons: **Affirm**, **Non-affirm**, **Dismiss**. Whatever you choose is **final** and generates both letters, which are **held** until an admin sends them.

```mermaid
flowchart TD
  C{"Choose"} -->|"Affirm"| A["No more input.<br/>ALL procedures affirmed"]
  C -->|"Non-affirm"| N["For EACH procedure: Affirm or Non-affirm.<br/>At least one must be Non-affirm.<br/>Every Non-affirm needs a reason"]
  C -->|"Dismiss"| X["Pick a reason (dropdown) AND write details.<br/>No procedure decisions"]
  A --> OUT1["status = affirm, UTN issued"]
  N --> OUT2["status = non_affirm, UTN issued"]
  X --> OUT3["status = dismissal, NO UTN"]
  OUT1 --> L["2 letters created with tracking IDs (held)"]
  OUT2 --> L
  OUT3 --> L
```

**Backend** (`POST /v1/reviewer/cases/{id}/decision`), in one transaction:

1. Lock the case row. Must be assigned to you; if not assigned at all → *Claim this case from the queue (or get it assigned) before deciding it.*; if someone else's → 404.
2. Must be undecided; otherwise → *This case has already been decided; decisions are final.*
3. **Re-check conflict of interest now** (a treating relationship may have been recorded after you claimed): if you treat the patient → 403 *You treat this patient…*
4. Validate the decision shape (below). Any problem → 422 listing **all** of them; nothing is changed.
5. Write the line decisions, then `case_metadata` (decision, reason, decider, time, UTN), then `cases.status` and `cases.utn`. A database trigger refuses the `cases` change unless
   `case_metadata` already records the same decision and a decider.
6. Allocate the **UTN** (`UT` + 2-digit year + 10-digit sequence = 14 characters) for affirm / non-affirm only.
7. Build and store the **two letters** (provider, member), each with its own tracking ID (`LTR-` + year + 8 digits).
8. Add the `decided` audit row (decision, UTN, per-line results, both letter tracking IDs).

**Stored after a decision:**

| Table | Columns changed |
|---|---|
| `case_procedures` | `decision` (`affirm` / `non_affirm`) and `decision_reason` per line (none for a dismissal) |
| `case_metadata` | `decision`, `decision_reason` (dismissal text), `dismissal_reason_code`, `utn`, `decided_by`, `decided_at` |
| `cases` | `status` (`affirm` / `non_affirm` / `dismissal`), `utn` |
| `letters` | two new rows (`recipient` = provider / member, `tracking_id`, `subject`, `body`) |
| `audit_events` | one `decided` row |

**Rules the database enforces on its own** (they hold even if someone bypasses the app): affirm / non-affirm **must** carry a UTN, a dismissal **never** does and must have a
reason code and text; `decided_by` must be the assigned reviewer; a decided case, its lines, its letters and its audit rows can never be changed or deleted.

| # | Try this | Expected |
|---|---|---|
| R3.1 | Lee: PA-00000003 → **Affirm** → *Submit final decision* | Status **Affirm**, UTN shown (`UT26…`), both lines **Affirm**. Decision panel disappears. Line: *Letters are on hold until an admin approves sending them.* Both letters shown below, each with a tracking ID (`LTR-26…`). |
| R3.2 | Lee: PA-00000001 (claim first) → **Non-affirm**: leave both lines Affirm → submit | Red: *decision=non_affirm but every procedure is affirmed. Use decision=affirm, or non-affirm at least one procedure.* |
| R3.3 | Same, set one line to **Non-affirm** and leave its reason empty | Red: *A non-affirmed procedure needs a reason.* (names the line) |
| R3.4 | Same with a reason | Status **Non-affirm**, UTN issued, one line Affirm, one Non-affirm with its reason. **Provider letter shows the reason; member letter does not.** |
| R3.5 | **Dismiss**: pick *Insufficient documentation*, leave details empty | Red: *A dismissal needs a written reason; it is printed in the letters.* |
| R3.6 | Dismiss with details | Status **Dismissal**, **UTN —** (none), both letters contain the reason; no per-line decisions. |
| R3.7 | Try to decide an already-decided case (via Swagger) | 409 *This case has already been decided; decisions are final.* |
| R3.8 | Try to decide an unclaimed case (via Swagger as Lee) | 409 *Claim this case…* |
| R3.9 | Look at the audit trail in the DB: `select action, details from audit_events order by id desc limit 1` | `decided` with decision, UTN, per-line results, and both `letters` tracking IDs. |
| R3.10 | Conflict of interest at decision time (automated test `test_conflict_is_rechecked_at_decision_time`) | Insert a `reviewer_patient_relationships` row for the assigned reviewer, then decide: **403 CONFLICT_OF_INTEREST**. |
| R3.11 | Try in SQL: `update cases set status='affirm' where status='ready_for_review'` | Rejected by the database: *case status must match the decision recorded in case_metadata*. |

---

## 5. Admin portal

Sign in as **Ops Admin**. The page header says *Operations*. Six tabs:

| Tab | What is in it |
|---|---|
| **Overview** | Four counters (waiting for assignment, letters awaiting approval, registry items to verify, total cases), reviewer workload, and a "Needs your attention" list whose rows jump to the right place |
| **Cases** | Folders (Unassigned · Open · Affirmed · Non-affirmed · Dismissed · All cases) with search by case ID, CPT code, physician and facility; click a row for the case detail (assign, send letters, audit trail) |
| **Letters & faxes** | Cases whose letters await your approval, plus the fax delivery table |
| **Registry** | Sub-tabs: Facility requests · Physician approvals · Facilities · Physicians · Needs verification · Activity (section 5.8) |
| **Members** | Every member across every facility, with coverage, who approved them and their cases (section 6) |
| **Support** | Find a submission by tracking id; recent rejections; failed eligibility checks |

```mermaid
flowchart TD
  S["Sign in as Ops Admin"] --> OV["Overview: counters, workload, attention list"]
  OV --> CA["Cases tab: table + search + filters"]
  CA -->|"click a row"| DET["Case detail"]
  DET --> ASG{"Not decided?"}
  ASG -->|"yes"| ASSIGN["Assign / Reassign to a reviewer<br/>(reason required, audited)"]
  DET --> DECD{"Decided?"}
  DECD -->|"yes, letters held"| HOLD["Yellow panel: Letters are ready and on hold<br/>read both letters, optional note, Send letters"]
  DECD -->|"yes, letters sent"| SENT["Green panel: sent by whom, when"]
  DET --> AUD["Audit trail: when, who, what, details"]
  S --> LF["Letters & faxes tab:<br/>awaiting approval list + fax deliveries"]
  S --> RG["Registry tab: facility requests, physician approvals,<br/>facilities, physicians, needs verification, activity"]
  S --> MB["Members tab: all members, coverage, cases"]
  S --> SUP["Support tab: find by tracking id, rejections,<br/>failed eligibility checks"]
```

### 5.1 Overview: counters and reviewer workload

**Shows (Overview tab):** four counters, then each reviewer with their number of **open cases** (assigned, undecided), how many cases are **waiting for assignment**, and how many
**decision letters are awaiting your approval**. Backend: `GET /v1/admin/reviewers/workload` (counts from `case_metadata` and `letter_releases`).

| # | Expected after `make seed-showcase` |
|---|---|
| A1.1 | Counters: **2** waiting for assignment (PA-1, PA-2), **1** letter awaiting approval (PA-5), **6** registry items to verify, **6** cases. Workload: Marcus Lee **1 open** (PA-3); Rossi 0; Nair 0. Clicking a row in *Needs your attention* jumps to the filtered Cases tab or the Registry. |

### 5.2 Cases: folders, search, CPT filter and the details page

The **Cases** tab is organised into **folders** (sub-tabs, each with a live count):

| Folder | What is in it |
|---|---|
| **Unassigned** | *Ready for review* and no reviewer yet. This is where every new case starts. |
| **Open** | Still *ready for review*, but a reviewer has it (assigned by you, or claimed from the queue). |
| **Affirmed** · **Non-affirmed** · **Dismissed** | The closed cases, one folder per final decision. |
| **All cases** | The superset of the five folders above. |

A case moves **Unassigned → Open → (Affirmed | Non-affirmed | Dismissed)** by itself as it is assigned and decided. Above the table: **search by case ID** (`PA-00000004`, `pa-4` or just `4`), a **CPT code** dropdown (every code on any case, with how many cases use it; a case matches if *any* of its lines has the code), **physician**, **facility**, and (on closed folders) *Letters awaiting approval*.
The tab counts follow the filters, so they always match the list.
Clicking a case replaces the list with the **details page**: everything in the provider view plus *assigned by*, the assign / reassign card, the letters panel, both letters, the **audit trail** and the **eligibility evidence** from the wizard.

| # | Try this | Expected |
|---|---|---|
| A2.1 | **Cases** | Opens on **Unassigned (2)**: PA-00000001 and PA-00000002. Open shows **1** (PA-00000003), Affirmed **1** (PA-4), Non-affirmed **1** (PA-5), Dismissed **1** (PA-6), All cases **6**. |
| A2.2 | Open each folder | Each lists exactly its cases. *All cases* shows all six. |
| A2.3 | Search `pa-4`, then `00000002`, then `4` | Exactly PA-00000004, then PA-00000002, then PA-00000004 (a case ID is matched exactly, not "contains"). Clear the box to return. |
| A2.4 | **CPT code** → `64483` (in *All cases*) | Only the cases with a 64483 line (PA-2 and PA-4). The tab counts change to match. Switch to **Affirmed**: only PA-4. Clear the filter. |
| A2.5 | **Unassigned** → click PA-00000001 → assign to *Marcus Lee* with a reason → **All cases** (back link) | PA-00000001 is no longer in **Unassigned** (now 1) and is in **Open** (2) with Marcus as reviewer. |
| A2.6 | Have a reviewer decide an open case (R3.x), then look at the folders | It leaves **Open** and appears in Affirmed / Non-affirmed / Dismissed according to the decision. |
| A2.7 | **Letters awaiting approval** (in a closed folder) | Only decided cases whose letters have not been sent yet (PA-00000005 in *Non-affirmed*). |
| A2.8 | **All facilities** → *Desert Sun*; then **All physicians** → *Dr. Naomi Hartwell* | The list narrows each time; the folder counts narrow with it. |
| A2.9 | Click **PA-00000004** | The details page with **Created by**, **Reviewed by**, **Final decision**, UTN, the PDF, the timeline, the letters sent, **Audit trail** and **Eligibility evidence**. **All cases** goes back. |

**List columns:** Case, Patient, Physician, Procedures, Service date, Status, UTN, **Submitted by** (provider user + facility), **Reviewer**, **Letters** (— / Awaiting approval / Sent).

More list checks (any folder, any filters):

| # | Try this | Expected |
|---|---|---|
| A2.10 | **All cases**: look at the UTN column | Filled for PA-4 and PA-5 only; PA-6 (dismissal) shows `—`. |
| A2.11 | **All cases**, search `Okafor` | The three Robert Okafor cases (PA-3, PA-4, PA-5): patient names are matched too, not only case IDs. |
| A2.12 | Copy PA-4's UTN into the search box | Exactly that case (admins may search by UTN). |
| A2.13 | **Submitted by** column | e.g. *Pine Tree front desk · Pine Tree Regional Medical Center*: the provider who created each case. |

### 5.3 Case detail and assignment

**Detail shows:** submitted by, physician, requester, patient, diagnosis, service date, assigned reviewer, **Open PDF**, procedure table (with decisions and reasons), then (if decided) the letter panel, both letters and the audit trail.

**Assign / Reassign** (undecided cases only): choose a reviewer (each shows their open count), type a **reason**, click the button. Backend `POST /v1/admin/cases/{id}/assign`: lock the case; reject if decided;
reviewer must be an active reviewer; reject if already theirs; **reject if that reviewer treats the patient**; update `case_metadata.assigned_reviewer_id/assigned_by/assigned_at`; audit `assigned`
(first time) or `reassigned` (with from/to reviewer and your reason).

| # | Try this | Expected |
|---|---|---|
| A3.1 | PA-00000002 → Assign to **Dr. Rossi**, reason "balance load" | Reviewer column shows Dr. Elena Rossi; Rossi's *My cases* now has it; it left everyone's Queue. Audit trail: `assigned`. |
| A3.2 | PA-00000003 → **Reassign** to Rossi, reason "Lee out" | Lee loses it (his My cases no longer lists it); Rossi gets it. Audit: `reassigned` with from/to. |
| A3.3 | PA-00000001 → assign to **Dr. Nair** | Red: *This reviewer treats the patient and may not review the case.* (conflict of interest) |
| A3.4 | Assign a case to the reviewer it already has | Red: *The case is already assigned to this reviewer.* |
| A3.5 | Leave the reason empty | Button disabled. (API returns 422 if forced.) |
| A3.6 | Open a decided case (PA-4) | No assign controls (decisions are final; reassignment is only allowed before a decision). |

### 5.4 Sending the letters (the approval step)

On a **decided** case you see one of two panels:

* **Yellow, "Letters are ready and on hold."** Nothing has been sent. The provider and member cannot see the outcome or letters. Read both letters below the panel, type an optional note, click **Send letters**.
* **Green, "Letters sent by … on …".** Already done; the button is gone.

**Backend** (`POST /v1/admin/cases/{id}/letters/release`), one transaction:

```mermaid
flowchart TD
  CLICK["Admin clicks Send letters"] --> CHK{"Case decided?<br/>Not already released?"}
  CHK -->|"not decided"| E1["409 CASE_NOT_DECIDED"]
  CHK -->|"already sent"| E2["409 LETTERS_ALREADY_RELEASED"]
  CHK -->|"ok"| R["insert letter_releases<br/>(who, when, note)"]
  R --> Q["insert letter_deliveries for the PROVIDER letter<br/>channel = fax, to the physician's fax number + NPI"]
  Q --> N{"Physician has a fax number?"}
  N -->|"yes"| QD["status = queued"]
  N -->|"no"| FL["status = failed, error NO_FAX_NUMBER"]
  Q --> A["insert audit_events (letters_released)<br/>with both letter tracking IDs"]
  QD --> CM["COMMIT"]
  FL --> CM
  A --> CM
  CM --> BG["right after the commit: background dispatcher sends queued faxes"]
  CM --> VIS["Provider + member now see outcome and letters"]
```

**Stored:** `letter_releases` (`case_id`, `released_by`, `released_at`, `note`), `letter_deliveries` (`letter_id`, `channel='fax'`, `recipient_npi`, `destination`, `status`, `attempts`, …),
`audit_events` (`letters_released`). The database refuses to create a fax row for a case with no release, and refuses a release for an undecided case.

| # | Try this | Expected |
|---|---|---|
| A4.1 | Open **PA-00000005** | Yellow panel *Letters are ready and on hold*. Provider letter and Member letter shown (tracking IDs differ). |
| A4.2 | **Before** sending: sign in as *Pine Tree front desk* and open PA-00000005 (the member API, with `backend/scripts/mint_token`, behaves the same) | The provider sees **Ready for review**, no UTN, no letter. Letter download is 404. |
| A4.3 | Type note "Reviewed wording" → **Send letters** | Panel turns green: *Letters sent by Ops Admin on …*. The provider letter's fax badge starts as *Fax queued* and flips to **Faxed to 207-555-0140** within a second or two (the send runs right after the click; re-open the case or reload the *Letter faxes* card to see it). |
| A4.4 | Sign in as Pine Tree front desk | PA-00000005 now shows **Non-affirm**, UTN, per-line reasons, the letter, **Download PDF**. |
| A4.5 | Member API as Robert Okafor (`GET /v1/member/cases`) | PA-00000005 shows **Non-affirm**, UTN; lines Affirm / Non-affirm **without reasons**; the member letter has no clinical reasoning and mentions appeal rights. |
| A4.6 | Check `backend/storage/outbox/fax/` | A `LTR-26….pdf` (cover sheet addressed to Dr. Naomi Hartwell, NPI `2000000010`, fax `207-555-0140`, then the letter) and a `.json` receipt. |
| A4.7 | Audit trail of PA-00000005 | Last row `letters_released` by Ops Admin with the note and both tracking IDs. |
| A4.8 | Try releasing again (Swagger) | 409 *The letters for this case were already sent.* |
| A4.9 | Try releasing an undecided case (Swagger, PA-1) | 409 *The case has not been decided yet, so there are no letters to send.* |
| A4.10 | Sign in as **Marcus Lee**, try the release endpoint in Swagger | 403. Reviewers cannot approve their own decisions. |

### 5.5 Audit trail (bottom of the case detail)

Every state change writes one row: **when, who (name and role), what, details**. Backend: `GET /v1/admin/cases/{id}/audit-trail`. The table is **append-only**: the database blocks update,
delete and truncate.

| Action | Written when | Details include |
|---|---|---|
| `created` | provider creates the case | case number, number of procedures |
| `claimed` | reviewer claims | assigned to |
| `assigned` / `reassigned` | admin assigns | from, to, reason |
| `decided` | reviewer decides | decision, UTN, per-line results, dismissal reason code, both letter tracking IDs |
| `letters_released` | admin sends letters | both letter tracking IDs, note |

| # | Try this | Expected |
|---|---|---|
| A5.1 | Open PA-00000004 | `created` (Pine Tree front desk, provider_office) → `claimed` (Dr. Elena Rossi, reviewer) → `decided` (Dr. Elena Rossi) → `letters_released` (Ops Admin), in time order. For PA-00000005 the second row is `assigned` by Ops Admin instead of `claimed`. |
| A5.2 | Try `update audit_events set actor_role='admin'` in psql | Fails: *audit_events is append-only*. |

### 5.6 Letter faxes to physicians

**Table:** Letter (tracking ID), Case, Physician (NPI), Fax number, Status (sent / queued / failed), Detail (sent time, error or attempts). Button **Send pending faxes now**.
Backend: `GET /v1/admin/deliveries`, `POST /v1/admin/deliveries/dispatch`.

**How sending works:** the release *queues* the fax in `letter_deliveries`. A dispatcher then sends it (automatically right after the release commits, or whenever you click the button, or
`make dispatch`). It claims rows with `FOR UPDATE SKIP LOCKED` so two dispatchers never send the same fax twice. Failures are recorded (`attempts`, `last_error`) and retried up to 5 times. A
`sent` row can never change. **The fax sender is simulated** (writes the PDF to `backend/storage/outbox/fax/`); a real provider would replace one class.

| # | Try this | Expected |
|---|---|---|
| A6.1 | Open the card after seeding | PA-4 **sent** (Dr. Hartwell, 207-555-0140); PA-6 **failed**: *NO_FAX_NUMBER: the physician has no fax number on file* (Dr. Akana). |
| A6.2 | Click **Send pending faxes now** | *Attempted 0: 0 sent, 0 failed.* (PA-6 is not retried until a fax number exists; sent faxes are never resent). |
| A6.3 | After A4.3 | PA-5 appears as **sent** with Dr. Hartwell's number. |
| A6.4 | Give Dr. Akana a number: `update physicians set fax_number='808-555-0150' where last_name='Akana'` then click **Send pending faxes now** | PA-6 stays failed: a missing-number delivery has no destination stored (it is immutable). This documents a known limit: resending needs a new delivery (see section 12). |
| A6.5 | Stop the fax by making the sender fail (automated tests `test_failures_are_recorded_and_retried_until_the_limit`) | Failed with attempts counted; later success after the line "recovers"; stops after 5 attempts. |

### 5.7 Support panel

Answers the support-desk scenario *"my submission didn't go through"*. Backend: `GET /v1/admin/submission-attempts` and `GET /v1/admin/eligibility-checks`.

| # | Try this | Expected |
|---|---|---|
| A8.1 | Provider causes a rejection (P3.7) and copies the **Tracking id** from the red box. Admin → Support → paste → **Find** | A row: red **Rejected**, the tracking id, time, and **every error code, field and message** the provider saw. The clinical note is **not** stored. |
| A8.2 | Click **Recent rejections** | List of recent rejected attempts across all facilities. |
| A8.3 | Scroll to **Recent failed eligibility checks** | The failed step-1 / step-2 checks from section 3 (e.g. `NO_APPROVED_ENROLLMENT`), so support can say what the provider saw before they even reached submit. |
| A8.4 | A *successful* creation's tracking id (from the response header `X-Tracking-Id`) | Shows **Accepted** with the case link. |

---

### 5.8 The Registry tab: facility requests, physician approvals, facilities, enrollment

The approval hierarchy is: **a facility needs the admin's permission; a physician needs the facility's and then the admin's; a member needs the facility's or one of its physicians' (no admin).** The admin also sees everything.

| Sub-tab | What you can do |
|---|---|
| **Facility requests** | Requests to join that came from the provider portal's *Request a new facility*. Each card shows the details and the Medicare Part A / B IDs submitted. **Approve facility** creates the facility, its first staff sign-in and its enrollments (they appear in the provider picker at once). **Reject** needs a reason; nothing is created. |
| **Physician approvals** | Physician requests that a facility has already approved. Each card shows the Medicare details submitted, who requested and who approved at the facility. **Approve physician** approves the physician *and* their pending enrollments. **Reject** needs a reason, which the facility sees. |
| **Facilities** | Every approved facility. **Click a row** to open its detail: Medicare parts, logins, case count, **all its physicians** (approval status, enrollments) and **all its members** (coverage, who approved). **+ Enrollment** records another. Below: **Register a new provider** directly (admin is the permission). |
| **Physicians** | Search; see parts and any pending/expired enrollment; **+ Enrollment**; **Add a physician** to any facility (approved at once, optionally with verified enrollment); **Link an existing physician** (by NPI) to another facility. |
| **Needs verification** | Approved physicians / facilities with no approved enrollment in force and members with no coverage in force (for example the seeded Dr. Boateng and Grace Delacroix). **Record enrollment / Record coverage**. |
| **Activity** | Append-only registry audit: when, who, what, which facility. No patient names. Public applicants show as *Applicant (public form)*. |

**Backend:** `POST /v1/public/facility-requests` (the only call that needs no sign-in; it only creates a request), `GET /v1/admin/facility-requests`, `POST .../facility-requests/{id}/approve|reject`, `GET /v1/admin/facilities/{id}` (everything about one facility), `GET /v1/admin/physician-approvals`, `POST /v1/admin/facilities/{fid}/physicians/{pid}/approve` and `/reject` (reason), `GET/POST /v1/admin/facilities`, `POST .../facilities/{id}/physicians` (+ `/link`), `POST .../facilities/{id}/members`,
`POST /v1/admin/enrollments`, `POST .../members/{id}/coverages`, `GET /v1/admin/verification-queue`, `GET /v1/admin/registry-events`, `GET /v1/admin/physicians`, `GET /v1/admin/members`.
Admin cannot approve before the facility has (the server answers `INVALID_APPROVAL_STATE`).

| # | Try this | Expected |
|---|---|---|
| A9.1 | After P6.3: sign in as **Ops Admin** → **Registry** → **Physician approvals** | The tab badge shows 1. A card *Dr. Ana Delgado · Pine Tree Regional Medical Center* with a table of Part A and Part B (Medicare IDs, status **pending**) and *approved by facility: Pine Tree front desk*. |
| A9.2 | Click **Approve physician** | Toast; the card disappears. Her enrollments become *approved* (see the **Physicians** sub-tab: Part A, Part B badges). Now do P6.5. |
| A9.3 | Make another request from the provider portal (P6.1 with a different NPI, then Approve), then **Reject** → type `Medicare ID does not match` → **Confirm rejection** | Toast. As Pine Tree: the row shows **Rejected** with the reason, and the physician is refused in New request. |
| A9.4 | **Needs verification** | Seeded Dr. Boateng (enrollment pending), Dr. Lindqvist, Grace Delacroix, Elena Santos, Dmitri Volkov and Lakeshore Home Health. A physician still moving through approval is **not** listed here. *Ingrid Solberg (added with coverage by staff) is not listed either.* |
| A9.5 | Click **Record enrollment** on Dr. Boateng → Medicare ID `PB900002`, status approved → **Record enrollment** | Toast; he leaves the queue; Pine Tree can now use him for a Part B case (the original "not verified" demo). |
| A9.6 | **Facilities** → *Register a new provider* (direct): *Provider name* `Maple Grove Orthopedics`, **Test NPI**, *First staff login* `Maple front desk`, username `maple.frontdesk`, a password, Part B ticked → **Register provider** | Toast *…registered. Maple front desk can sign in with the username "maple.frontdesk".* The provider is in the table with **Part B**. The facility appears in the provider portal's picker; its staff sign in with that username and password. |
| A9.7 | Register the same NPI again; an NPI like `1234567890` | `NPI_ALREADY_REGISTERED` (409) / *not a valid NPI*; messages appear under the field. |
| A9.8 | **Physicians** → *Add a physician* to **Aloha Surgery Center**, tick *Also record a verified Medicare enrollment* | The physician is approved at once (admin skips the approval chain) and shows **Part B** and `Practises at: Aloha Surgery Center`. |
| A9.9 | **Link an existing physician by NPI**: Pine Tree + `2000000036` (Dr. Akana) | Toast; he practises at Aloha **and** Pine Tree; Pine Tree can now use him (before: *is not part of Pine Tree…*). |
| A9.10 | **Members tab** → *Add a member*: Carol (`3QR2ST6UV58`, Carol, Nakamura, `1944-11-30`) to **Pine Tree** | 200: linked, not duplicated. With date of birth `1944-11-29` it is refused: *exists but the name or date of birth does not match our record*. |
| A9.11 | **Activity** | Newest first: *physician added*, *physician facility approved*, *physician approved* / *rejected*, *member added*, *facility registered*, *enrollment added*, *coverage added*, each with the actor and facility, no patient names. |
| A9.12 | Try `UPDATE registry_events SET actor_role='x'` in psql | Fails: *registry_events is append-only*. |
| A10.1 | After P0.4: **Registry → Facility requests** | The tab badge shows 1. A card *Maple Grove Orthopedics* with NPI, type, state, time zone, first login `Maple front desk` and a table with *Part B · FB900001*. Click **Approve facility** → toast *… Maple front desk can now sign in as "maple.frontdesk".* The card disappears and **Facilities** now lists it with **Part B**. |
| A10.2 | Make another request (P0.4 with a new NPI), then **Reject** → `NPI not found` → **Confirm rejection** | Toast. The facility never appears anywhere; the **Activity** tab shows *facility requested* then *facility request rejected*. |
| A10.3 | Submit the same NPI twice, or an existing facility's NPI (`1000000012`) | *A provider or an open request with this NPI already exists…* (deliberately vague: the form is public). A bad NPI or no Medicare ID is refused with messages under the fields. |
| A10.4 | **Facilities** → click **Pine Tree Regional Medical Center** | A detail card: 3 physicians (Boateng *Awaiting verification*, Brennan *Part A*, Hartwell *Part B*) and 4 members with coverage and **Approved by**. Click **Aloha** instead: only its people. Admin is the only role that can read this (facility staff get **403** from `GET /v1/admin/facilities/{id}`). |

---

## 6. Members (inside the admin portal)

There is **no separate member portal**. Admins hold the cumulative picture, so the member details live in the admin portal: **Admin → Members**.

```mermaid
flowchart TD
  M["Admin: Members tab"] --> L["All members, every facility<br/>search by name or member number"]
  L -->|"click a row"| D["Member detail"]
  D --> C["Coverage periods"]
  D --> F["Facilities that have this member<br/>+ who approved them (facility or physician) + when"]
  D --> K["All their cases and statuses"]
  M --> AD["Add a member to any facility<br/>(or link an existing one if name + DOB match)"]
  D --> CV["+ Coverage"]
```

**Backend:** `GET /v1/admin/members?q=`, `GET /v1/admin/members/{id}`, `POST /v1/admin/facilities/{id}/members`, `POST /v1/admin/members/{id}/coverages`. The older member API (`GET /v1/member/cases`, scoped to the member and free of clinical fields) still exists and is tested,
so a member-facing app could be added later without server changes; only the UI was removed.

| # | Try this | Expected |
|---|---|---|
| M1 | **Admin → Members** | *All members, across every facility*: Alice M Whitaker, Robert Okafor, Carol Nakamura, Franklin Brooks … each with their facilities and coverage badge. Search `oka` narrows it to Robert. |
| M2 | Click **Alice M Whitaker** | A card with her **Coverage** (plan and dates), **Facilities that have this member** (Pine Tree, approved by the facility, with the time) and **Cases (1)**: PA-00000001, *ready for review*. |
| M3 | Click **Robert Okafor** | Two facilities (Pine Tree, Desert Sun) and his three cases PA-3, PA-4, PA-5. Admin always sees the true status (PA-5 *non-affirm*); the member API would still show *ready for review* until the letters are sent (A4.2). |
| M4 | Click **+ Coverage** on a member without coverage (Grace Delacroix), plan + start date → **Record coverage** | Toast; the badge becomes **Coverage verified**; she leaves **Registry → Needs verification**. |
| M5 | **Add a member** (right-hand form): facility **Aloha**, **Test ID**, a name and date of birth, *Also record verified coverage* ticked | Created; she appears in the list with `Aloha Surgery Center` under Facilities. Entering an existing number with the **same name and DOB** links instead (200); a different DOB is refused. |
| M6 | Sign in as any facility's staff and look for Members across facilities | Not possible: a facility sees only its own members; the admin endpoints answer **403**. |

---

## 7. Letters, tracking IDs and fax

```mermaid
flowchart LR
  D["Reviewer decides"] --> G["2 letters generated<br/>provider: includes per-line reasons<br/>member: NO clinical reasons<br/>each with its own LTR- tracking ID"]
  G --> H["HELD<br/>admin sees them,<br/>provider and member do not"]
  H -->|"admin: Send letters"| R["released"]
  R --> P["Portal: provider and member see the letter + Download PDF"]
  R --> F["Provider letter queued for fax"]
  F --> X{"Fax number on file?"}
  X -->|"yes"| S["dispatcher sends:<br/>cover sheet (name, NPI, fax number, tracking ID) + letter"]
  X -->|"no"| FAIL["failed: NO_FAX_NUMBER (visible to admin)"]
  S -->|"ok"| SENT["sent (final)"]
  S -->|"error"| RETRY["failed, retried up to 5 times"]
```

| Identifier | Format | Issued | Where it appears |
|---|---|---|---|
| Case number | `PA-00000001` | case creation | everywhere |
| **UTN** (Unique Tracking Number) | `UT26` + 10 digits (14 chars) | affirm / non-affirm only | provider + member letters, case tables |
| **Letter tracking ID** | `LTR-26` + 8 digits (14 chars) | each letter, at decision | top of the letter, PDF, fax cover sheet, audit |
| UI/API **tracking id** (UUID) | `X-Tracking-Id` header | every API call | error boxes, `submission_attempts`, audit rows |

Letter wording (generated text, from the actual seed). Provider letter for a non-affirm:

```
Letter tracking ID: LTR-2600000003
To: Dana Whitfield, Pine Tree Regional Medical Center
Re: Prior authorization case PA-00000005 for Robert Okafor (member 2AB7CD9XY41)
Rendering physician: Dr. Naomi Hartwell    Date of service: 2026-12-07
Your prior authorization request has been NON-AFFIRMED.
Unique Tracking Number (UTN): UT260000000002
Decision by procedure:
  1. 62323 - Epidural injection between the vertebrae, lumbar/sacral, with imaging (units: 1): AFFIRMED
  2. 64484 - Epidural steroid injection through the nerve opening, lumbar/sacral, each added level (units: 2): NON-AFFIRMED
       Reason: The medical necessity of an additional level is not documented.
```

The member's version has the same procedure lines but **no `Reason:` lines** and ends with appeal-rights text. A dismissal letter (both recipients) says the request was not reviewed and prints the dismissal reason; it has no UTN.

---

## 8. Cross-cutting behaviour and how to demo it

| Topic | What it means | How to see it |
|---|---|---|
| **One error format** | Every error is `{error: {code, message, tracking_id, details[]}}`; `details` lists every problem with `field` and `fix` | Any red box in the UI; or Swagger |
| **Tracking id** | Every response carries `X-Tracking-Id`; rejected submissions are stored under it | P3.7 then A8.1 |
| **404 not 403** for things you may not see | Nobody can discover other people's cases, documents or members | R1.3, M5; provider A opening provider B's case id |
| **Same message for unknown / wrong / not-yours member** | No probing for patient numbers | P2.2-P2.5 |
| **Time zones** | "Date of service not in the past" uses *today in the facility's own time zone*, so a Honolulu office is not judged by Eastern or UTC time | Automated test `test_today_is_judged_in_the_facilitys_own_timezone` fixes a moment where Hawaii is still on Nov 25 while Maine is already Nov 26 |
| **The diagnosis must suit the primary CPT** | UI dropdown shows only paired ICD-10s; the server refuses any other (`DIAGNOSIS_NOT_VALID_FOR_PROCEDURE`) | P3.12-P3.17 |
| **No duplicate or overlapping cases** | Same facility + physician + member + CPT: refused while an earlier case is ready for review; after a decision refused from today through its date of service; dismissals never block; a per-combination database lock makes it race-proof | P5.x; `backend/tests/test_concurrency.py` |
| **A physician must be part of the facility, and both must hold the chosen Medicare part** | Checked in step 1 on the server; the database repeats the check when a case is inserted (a Part B enrollment cannot back a Part A case) | P1.3-P1.9; `backend/tests/test_parts_and_affiliation.py`; `backend/tests/test_db_integrity` style raw-SQL attempt in the last test of that file |
| **Wizard cannot be skipped** | `POST /cases` needs two passing, fresh, unused check ids | P3.10; or call the endpoint in Swagger with made-up ids → *No provider eligibility check with this id was run by you.* |
| **Retries are safe (idempotency)** | The same `Idempotency-Key` + same body returns the original case (HTTP 200, header `Idempotent-Replayed: true`); same key + different body is 409 | Swagger (the UI sends a fresh key per click); automated tests |
| **Decisions are final** | Database triggers block any change to a decided case, its lines, letters, eligibility checks, documents and audit rows | R3.7, R3.11, A5.2; `backend/tests/test_db_integrity.py` |
| **"Affirmed by nobody" is impossible** | A case can only become affirm / non-affirm / dismissal if `case_metadata` records who decided it; checked by the database | R3.11 |
| **Held means held** | The database will not create a fax row for an unreleased case | `backend/tests/test_release.py::test_the_database_refuses…` |
| **Role in the token is checked against our records** | A token claiming `admin` for a reviewer's user id is rejected (401) | `test_token_role_must_match_our_records` / `test_unauthenticated_forged…` |
| **No PHI in logs or errors** | The access log has user id, method, path, status and duration only; payloads are never logged | watch the terminal running `make run` while you click around |
| **Limits are configuration** | 30 units, 12 months, 60-minute check life, 5 fax attempts live in `backend/app/config.py` (env `PA_…`) | change `PA_MAX_UNITS_PER_PROCEDURE=10`, restart, units 11 now fails |

---

## 9. Master test checklist

Tick each box while testing. IDs match the sections above. Start from the **clean demo state** (section 0).

### Provider portal
- [ ] **P4.9-P4.11** Provider list filtered by physician; full details page; held case reveals nothing
- [ ] **R0.1-R0.2** Reviewer filters and details page
- [ ] **P3.19-P3.24** Extended fields: priority + SLA, resubmission link, end date, unit limit, modifier, internal-only review fields
- [ ] **A2.1-A2.2** Admin folders and counts (Unassigned, Open, Affirmed, Non-affirmed, Dismissed, All)
- [ ] **A2.3-A2.4** Search by case ID and filter by CPT code
- [ ] **A2.5-A2.7** Cases move between folders; letters-awaiting filter
- [ ] **A2.8-A2.9** Admin filters (facility, physician) and the full details page
- [ ] **S1-S3** Credentials required; wrong portal refused; session stored
- [ ] **S4-S6** Back cannot switch accounts; sign-out clears and revokes
- [ ] **S7-S8** Facility isolation at sign-in; reviewer accounts; lockout
- [ ] **P0.1-P0.3** Facility picker; only that facility is visible; no switching, only Sign out
- [ ] **P0.4-P0.5** Request a new facility: nothing exists until the admin approves
- [ ] **P1.1** Happy path: Part B case with Dr. Hartwell
- [ ] **P1.2** Happy path: Part A case with Dr. Brennan (hospital outpatient)
- [ ] **P1.3-P1.4** Part A case with a Part B-only physician refused; Part B case with a Part A-only physician refused
- [ ] **P1.5-P1.6** A physician of another facility is refused in both directions (Akana at Pine Tree, Hartwell at Aloha), nothing revealed
- [ ] **P1.7-P1.9** Part A-only facility (Harbor) and Part B-only facility (Aloha): each refuses the other part
- [ ] **P1.10-P1.11** Pending enrollment; physician who works nowhere
- [ ] **P1.12-P1.15** Bad physician NPI, unknown physician, another facility's NPI, bad facility NPI
- [ ] **P1.16-P1.17** Date picker blocks back dates and dates beyond 12 months; typed back date disables the check; today accepted
- [ ] **P1.18** Place of service list follows the Medicare part
- [ ] **P1.19** Editing anything after a passing check voids it (Next disabled until re-checked)
- [ ] **P1.20-P1.21** Revoked facility enrollment; expired physician enrollment
- [ ] **P1.22** Failed checks are stored with their part
- [ ] **P2.1** Happy-path member (Alice)
- [ ] **P2.2-P2.5** Wrong DOB / unknown number / other facility's patient / unlinked: identical message
- [ ] **P2.6-P2.7** Expired coverage / no coverage
- [ ] **P2.8-P2.9** Coverage end date inclusive (2027-01-25 yes, 2027-01-26 no)
- [ ] **P2.10** Coverage not yet started, then started
- [ ] **P2.11** Re-running step 1 clears step 2
- [ ] **P2.12** Editing any member field after a passing check voids it (Next disabled until re-checked)
- [ ] **P3.1** Create a case (additional CPT + PDF); lands as Ready for review
- [ ] **P3.2-P3.6** Units, not-required code, unknown code, duplicate code, bad ICD-10
- [ ] **P3.7** Many mistakes at once: all listed with fixes + tracking id
- [ ] **P3.8-P3.9** Non-PDF and oversize file rejected
- [ ] **P3.10** A check cannot open two cases
- [ ] **P3.11** PDF stored on disk with hash
- [ ] **P3.12-P3.14** The diagnosis dropdown follows the CPT (17 for 64483, only E11.621 for 15271, only G47.33 for 64582)
- [ ] **P3.15-P3.16** A diagnosis that no longer fits is cleared; unknown / not-required CPT offers none
- [ ] **P3.17-P3.18** Server refuses an unpaired diagnosis; only the primary CPT decides
- [ ] **P5.1-P5.3** Same patient + physician + CPT while a case is ready for review: refused whatever the date; any shared CPT counts
- [ ] **P5.4-P5.6** After a decision: refused from today through that case's date of service (inclusive), allowed the day after
- [ ] **P5.7** A decided case with held letters blocks but does not reveal its outcome
- [ ] **P5.8-P5.10** Different member / different facility+physician are not blocked
- [ ] **P5.11** A dismissed case does not block
- [ ] **P5.12-P5.14** Precheck endpoint, server enforcement without the UI, the window after your own decision
- [ ] **P4.1-P4.6** Cases list, detail, held vs released view, letter + PDF download, facility-level sharing, isolation between facilities

- [ ] **P6.1-P6.5** Physician request: Part A/B details, facility approval, admin approval, then usable in the wizard
- [ ] **P6.6-P6.7** Member added with coverage, approved by the facility or a physician, usable at once (no admin)
- [ ] **P6.8-P6.10** Duplicates refused without leaking; field-level validation
- [ ] **P6.11-P6.12** Own facility only; members and reviewers cannot add or approve anyone

### Reviewer portal
- [ ] **R1.1** Lee: Queue 2, My cases 3
- [ ] **R1.2-R1.3** Dr. Nair never sees Alice's case (UI and API 404)
- [ ] **R1.4-R1.6** Rossi's lists; PDF opens; others' work is private
- [ ] **R2.1** Claim moves a case to My cases
- [ ] **R2.2** Two reviewers race: exactly one wins
- [ ] **R2.3-R2.4** Re-claim is a no-op; audit row written
- [ ] **R3.1** Affirm: UTN + two held letters
- [ ] **R3.2-R3.4** Non-affirm validations and success; reasons on provider letter only
- [ ] **R3.5-R3.6** Dismissal validations and success; no UTN
- [ ] **R3.7-R3.8** Final decisions; must claim first
- [ ] **R3.9-R3.11** Audit row, conflict re-check at decision time, DB refuses forged status

### Admin portal
- [ ] **A1.1** Workload numbers
- [ ] **A2.1-A2.7** Table, filters, search, UTN search, Submitted by
- [ ] **A3.1-A3.6** Assign, reassign, conflict refused, same reviewer refused, reason required, decided cases not reassignable
- [ ] **A4.1-A4.2** Held panel; provider and member see nothing yet
- [ ] **A4.3-A4.7** Send letters; fax queued then sent; provider and member now see outcome; fax PDF on disk; audit row
- [ ] **A4.8-A4.10** No second release; no release before decision; reviewer cannot release
- [ ] **A5.1-A5.2** Audit trail order; append-only
- [ ] **A6.1-A6.5** Deliveries card, idempotent dispatch, failed delivery visibility
- [ ] **A8.1-A8.4** Support: find by tracking id, rejections, failed eligibility checks

- [ ] **A9.1-A9.3** Physician approvals: approve (enrollments become approved) and reject with a reason
- [ ] **A9.4-A9.5** Needs verification queue; record enrollment for an already-approved physician
- [ ] **A9.6-A9.7** Register a provider with a staff username and password; invalid or duplicate NPI refused
- [ ] **A9.8-A9.10** Admin adds physicians and members to any facility, links existing ones, mismatch refused
- [ ] **A9.11-A9.12** Registry activity log; append-only
- [ ] **A10.1-A10.3** Facility requests: approve (creates facility + login), reject, duplicates
- [ ] **A10.4** Facility detail: all its physicians and members (admin only)

### Members (admin)
- [ ] **M1-M3** All members with coverage, approvers and cases
- [ ] **M4-M5** Record coverage; add or link a member at any facility
- [ ] **M6** Facilities never see other facilities' members

### Cross-cutting
- [ ] Error boxes always show message + fix + tracking id
- [ ] A reviewer cannot use admin endpoints; a provider cannot use reviewer endpoints (403 in Swagger)
- [ ] `make test` passes (section 12)

---

## 10. Data dictionary

| Table | Kind | Purpose | Written by (when) |
|---|---|---|---|
| `users` | identity | Everyone who can sign in (role: member / provider_office / reviewer / admin) | seed |
| `facilities` | dimension | Provider organisation: name, NPI, type, state, **time zone** | seed |
| `office_staff` | link | Which facility a provider user belongs to | seed |
| `physicians` | dimension | Name, NPI, specialty, state, **fax number** | seed |
| `facility_physicians` | link | Which physicians practise at which facility | seed |
| `provider_enrollments` | dimension | Medicare **Part A / Part B** enrollment of a facility or a physician: status, MAC, dates | seed |
| `requesters` | dimension | Staff contacts at a facility ("who is requesting") | seed |
| `members` | dimension | Patient: member number, name, date of birth, **gender and address** | seed |
| `coverages` | dimension | Coverage periods per member (plan, start, end) | seed |
| `facility_patients` | link | Which patients a facility may submit for | seed |
| `reviewer_patient_relationships` | link | Reviewer treats patient, so **may not review** | seed |
| `procedure_codes` | dimension | CPT/HCPCS: description, requires prior auth?, **own unit limit and LCD guideline id** (where known) | seed |
| `diagnosis_codes` | dimension | ICD-10 and description | seed |
| `procedure_diagnosis_pairs` | dimension | Which diagnoses are accepted for which CPT/HCPCS: drives the dropdown **and** a server rule | seed |
| `eligibility_checks` | evidence | Result of wizard step 1 (with the chosen **Medicare part**) and step 2 (kept even when failed); usable by exactly one case | steps 1, 2 |
| `documents` | evidence | Uploaded PDF metadata (hash, size, storage key) | step 4 |
| **`cases`** | **fact (thin)** | Unique id, **case number, case name, status, UTN**, plus the extended case fields: **case type, request type (Initial / Resubmission, linked to the dismissed case), priority, due date (SLA), claim id, created via, service end date** | create, decision |
| **`case_metadata`** | **fact** | **One FK to every dimension**, **Medicare part**, evidence, assignment, decision, UTN, who/when, plus the extended metadata fields: **place-of-service code (generated), in-review time, updated at / by, version** | create, claim/assign, decision |
| `case_procedures` | fact lines | Primary + additional CPT/HCPCS, units, **modifier**, per-line decision, reason and **decision date** | create, decision |
| `letters` | output | Provider and member letter text + **tracking ID**; immutable | decision |
| `letter_releases` | control | Admin approval to send a case's letters (who, when, note); append-only | Send letters |
| `letter_deliveries` | outbox | Fax delivery of the provider letter: NPI, fax number, status, attempts, error | Send letters, dispatcher |
| `audit_events` | audit | Append-only history: created / claimed / assigned / reassigned / decided / letters_released | every state change |
| `facility_physicians` (approval columns) | dimension link | `approval_status` (`awaiting_facility`, `awaiting_admin`, `approved`, `rejected`), who requested, who approved at the facility, who decided, when, rejection reason. Only `approved` links may be used on a case (DB-enforced) | physician requests |
| `facility_patients` (approval columns) | dimension link | `approved_by_kind` (`facility` / `physician`), `approved_by_physician_id` (must be a physician of the same facility), `approved_by_user_id`, `approved_at` | member adds |
| `users` (sign-in columns) | identity | `username` (unique), `password_hash` (scrypt, never returned by any endpoint), `failed_logins`, `locked_until`, `token_version` (sign-out increments it) | sign-in / sign-out |
| `facility_requests` | request | A public request to join: name, NPI, type, state, time zone, first staff name, submitted Part A/B details (`jsonb`), `status` (`awaiting_admin`, `approved`, `rejected`), who decided, reason, and the `facility_id` created on approval. One open request per NPI | public form |
| `registry_events` | audit | Append-only record of registry changes: facility registered, physician / member added or linked, enrollment or coverage recorded (who, when, which facility; no patient names) | registry changes |
| `submission_attempts` | support | Every create attempt (accepted or rejected) keyed by tracking id; no clinical note | create |

Handy queries:

```bash
Q="docker exec prior-auth-api-challenge-db-1 psql -U postgres -d prior_auth -P pager=off -c"
$Q "select c.case_number, c.status, c.utn, (lr.case_id is not null) as letters_sent from cases c left join letter_releases lr on lr.case_id=c.id order by c.case_number"
$Q "select l.tracking_id, l.recipient, d.status, d.destination, d.recipient_npi, d.attempts, d.last_error from letters l left join letter_deliveries d on d.letter_id=l.id order by l.created_at"
$Q "select a.occurred_at, u.display_name, a.actor_role, a.action, a.to_status from audit_events a join users u on u.id=a.actor_user_id order by a.id"
$Q "select tracking_id, outcome, errors->0->>'code' first_error from submission_attempts order by created_at desc limit 5"
```

---

## 11. API cheat sheet

Open http://localhost:8100/docs to try any of these (use **Authorize** with a token from `.venv/bin/cd backend && .venv/bin/python -m scripts.mint_token <user>`; `--list` shows users).
Every route requires one named permission; anything else returns 403.

| Portal | Endpoint | Does |
|---|---|---|
| Provider | `GET /v1/provider/context` | Facility, its physicians and requesters |
| | `GET /v1/provider/reference/procedure-codes?q=` · `.../diagnosis-codes?procedure_code=64483` | Code search; diagnoses accepted for a CPT |
| | `POST /v1/provider/cases/precheck` | Early duplicate warning (changes nothing) |
| | `POST /v1/provider/eligibility/provider` | Step 1 (body: `facility_npi`, `physician_npi`, **`part_type` A/B**, `place_of_service`, `date_of_service`) |
| | `POST /v1/provider/eligibility/member` | Step 2 |
| | `POST /v1/provider/documents` | Step 4 upload (multipart `file`) |
| | `POST /v1/provider/cases` | Create the case (`Idempotency-Key` header supported) |
| | `GET /v1/provider/cases` · `/cases/{id}` · `/cases/{id}/letter/download` | List, detail, letter PDF (after release) |
| Reviewer | `GET /v1/reviewer/queue` · `/cases` · `/cases/{id}` | Lists and detail |
| | `POST /v1/reviewer/cases/{id}/claim` | Atomic claim |
| | `POST /v1/reviewer/cases/{id}/decision` | Affirm / non-affirm / dismissal |
| Admin | `GET /v1/admin/cases` (filters `status, reviewer_id, facility_id, unassigned, letters_pending, q`) · `/cases/{id}` | Everything |
| | `POST /v1/admin/cases/{id}/assign` | Assign / reassign (reason required) |
| | `POST /v1/admin/cases/{id}/letters/release` | **Send letters** |
| | `GET /v1/admin/cases/{id}/audit-trail` | Who/what/when |
| | `GET /v1/admin/cases/{id}/letters/{provider\|member}/download` | Either letter as PDF |
| | `GET /v1/admin/deliveries` · `POST /v1/admin/deliveries/dispatch` | Fax status; send now |
| | `GET /v1/admin/submission-attempts` · `/eligibility-checks` · `/reviewers/workload` | Support + workload |
| Provider (registry) | `GET/POST /v1/provider/members` · `GET/POST /v1/provider/physicians` · `POST /v1/provider/physicians/{id}/approve` | Your facility's people. A physician request carries Part A/B details and needs facility then admin approval; a member carries coverage and an approver (facility or physician) |
| Admin (registry) | `GET /v1/admin/facility-requests` · `POST .../facility-requests/{id}/approve\|reject` · `GET /v1/admin/facilities/{id}` · `GET /v1/admin/members/{id}` · `GET /v1/admin/physician-approvals` · `POST .../facilities/{fid}/physicians/{pid}/approve\|reject` · `GET/POST /v1/admin/facilities` · `POST .../facilities/{id}/physicians` (+ `/link`) · `POST .../facilities/{id}/members` · `POST /v1/admin/enrollments` · `POST .../members/{id}/coverages` · `GET /v1/admin/verification-queue` · `GET /v1/admin/registry-events` · `GET /v1/admin/physicians` · `GET /v1/admin/members` | Register providers; add / link people anywhere; record enrollment and coverage; the verification queue and audit |
| Member | `GET /v1/member/cases` · `/cases/{id}` · `/cases/{id}/letter/download` | Own cases and letter |
| Shared | `GET /v1/documents/{id}/content` | PDF (only if you may see its case) |
| Sign in | `POST /v1/auth/login` (username, password, portal, facility) · `GET /v1/auth/me` · `POST /v1/auth/logout` | Real sign-in; logout revokes every token of that account |
| Public | `POST /v1/public/facility-requests` · `GET /v1/public/facilities` | Ask to join as a facility (creates a request only); the facility picker (names only) |
| Dev only | `GET /dev/demo-accounts` | Local installs: lists the demo usernames and shared password. It cannot mint a token |

All error codes and their fixes: [ERROR_CODES.md](ERROR_CODES.md).

---

## 12. Automated tests, reset and troubleshooting

`make test` runs **353 tests** in about 15 seconds against a throwaway database built by the real migrations (so triggers and CHECKs are tested too).

| File | Tests | What it proves |
|---|---|---|
| `test_eligibility.py` | 25 | Step 1 and 2: NPIs, enrollment status, coverage boundaries, time zones, stored checks |
| `test_parts_and_affiliation.py` | 26 | **Physician must be part of the facility** (both directions, nothing leaked), **Part A / Part B specific providers**, place must suit the part, part stored on the case, database refuses a mismatched case |
| `test_case_creation.py` | 29 | Wizard enforced by the server, all validation, documents, tracking ids, idempotency, authorisation |
| `test_review.py` | 19 | Queue, atomic claim, assign/reassign, affirm/non-affirm/dismissal, UTNs, finality, conflict rules, audit, workload |
| `test_release.py` | 12 | Letters held, outcome hidden from provider/member, release, audit, one-time, DB rules |
| `test_letters.py` | 16 | Tracking ids, fax outbox, dispatch, retries, no-fax-number, PDF downloads |
| `test_visibility.py` | 13 | Who sees what, notes never reach members, document access, pagination |
| `test_db_integrity.py` | 8 | Raw-SQL attacks on the guarantees ("affirmed by nobody", append-only tables) |
| `test_diagnosis_and_duplicates.py` | 25 | Diagnosis list follows the CPT (UI endpoint + server rule), duplicate rule while ready for review, decided-case date window, dismissals, held letters not leaked, precheck |
| `test_case_fields.py` | 23 | Extended fields: priority and SLA due date, resubmission linking, service end date, place-of-service code, version / in-review stamps, per-code unit limit, modifiers, database guards, demographic fields |
| `test_case_details.py` | 13 | Admin folders (unassigned → open → affirmed / non-affirmed / dismissed), CPT filter, case-ID search, physician / facility / status filters in every portal, search never confirms a held UTN, filter options never include patients a reviewer treats, detail pages carry creator, facility, place and date of service, reviewer and timeline (and hide the review from providers until release) |
| `test_auth.py` | 18 | Each portal accepts only its own accounts, wrong facility / portal / user / password look identical, five failures lock an account, sign-out revokes every token, tokens cannot cross portals, API responses are never cached, no way to mint a token without a password |
| `test_registry.py` | 58 | A facility request that creates nothing until an admin approves (public endpoint, validation, duplicates, reject), admin drill-downs, facilities never seeing each other, physician request → facility approval → admin approval (and rejection with reason, no jumping the queue, only your own facility), member approved by facility or a physician with no admin, validation, duplicates without leaks, verification queue, a brand-new provider + physician + member completing the whole wizard, DB guards, append-only audit |
| `test_concurrency.py` | 4 | Real simultaneous requests: one claim wins; one decision wins; **two submissions for the same patient + CPT cannot both succeed** |
| `test_contract.py` | 35 | Every route has a permission; error catalogue matches the code; OpenAPI shape |

**Troubleshooting**

| Symptom | Fix |
|---|---|
| Sign-in says *Incorrect username or password* for a demo account | Database not seeded (`make seed`), or the account is locked after 5 failures (wait 15 minutes or re-seed). The password is `oXbRiDgEhEaLtH@26` |
| UI is stuck on the sign-in or portal screens | API not running on :8100 → `make run`; clear `pa.session` from Local Storage |
| `make seed` fails with duplicate key | Seed only runs on an empty database → `make reset` (or `make reset SEED=seed-showcase`) |
| Fax stays *queued* | Click **Send pending faxes now**, or `make dispatch` |
| Walkthrough numbers differ from this guide | You created extra cases, physicians or members; reset (section 0) |
| *"That case is no longer available to you"*, or a raw *Case not found*, on a reviewer screen | The page was open while the data changed: another person claimed or was assigned the case, it was decided, **or the database was reset** (a reset gives every case a new internal id). The screen now says so, closes the stale card and refreshes the lists. Reload the browser page after any reset. |
| `address already in use` on 8000 | Another app uses 8000; this project uses **8100** |
| Docker errors | `colima start` |

**Known limits (deliberate for a POC, listed so nobody is surprised)**
* The fax sender is **simulated**; email/SMS are not built.
* A delivery with no fax number is recorded as failed and **not retried automatically**, even after you add a number (needs a "resend" feature).
* Letters cannot be edited before sending; the admin approves or does not.
* Eligibility is checked against this system's own tables, not an external payer or CMS service.
* The clinical note is not field-encrypted; there is no virus scan on uploads; access (read) auditing is limited to the access log.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **Prior authorization (PA)** | Approval a plan gives before a procedure is performed |
| **CPT / HCPCS** | Codes for procedures and supplies (5 digits, or one letter + 4 digits) |
| **ICD-10** | Diagnosis code (e.g. `M54.16`) |
| **NPI** | National Provider Identifier, 10 digits with a check digit |
| **Medicare Part A / Part B** | Hospital / outpatient-and-physician coverage. In this POC a case is opened for ONE part and both the facility and the physician must be enrolled in it |
| **MAC** | Medicare Administrative Contractor (the regional processor named on an enrollment) |
| **Affirm / Non-affirm / Dismissal** | Approved / not approved / closed without a clinical decision |
| **UTN** | Unique Tracking Number issued for an affirm or non-affirm decision |
| **Dimension / fact table** | Reference data describing who/what vs the central record (`case_metadata`) that points to it |
| **Facility request** | A public ask to join as a facility. Creates nothing until an admin approves; approval creates the facility, its first login and its enrollments |
| **Physician approval chain** | A physician added by staff must be approved by the facility, then by admin; only then are their Medicare details approved and can they be the rendering physician |
| **Member approval** | A member added by staff is approved by the facility or one of its physicians; no admin step |
| **Held / released letters** | Generated but invisible vs approved by an admin and delivered |
| **Outbox** | A database row recording "this must be sent", processed later, so nothing is lost |
| **Idempotency key** | A client-chosen id that makes a retried request safe |
| **Conflict of interest** | A reviewer who treats the patient may never review that patient's case |
| **PHI** | Protected health information (HIPAA) |
