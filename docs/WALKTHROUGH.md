# Prior Authorization POC: portal-by-portal walkthrough and test guide

**Who this is for:** someone who has never seen this project and needs to click through every screen, understand what each action does in the
backend and the database, and confirm that every feature works. Every section has the same shape:
**what you see → what you do → what the backend does → what is stored → how to check it → what should happen when it goes wrong.**

> **Which dataset?** This guide describes the **demo** dataset that `make seed` loads: FACILITY-1 / FACILITY-2, PHYSICIAN-1A ... 2C, MEMBER-1A ... 2C, ADMIN-1/2 and REVIEWER-1/2/3. It has **no cases**: the first case you create is **PA-1000**, and the scenarios below build the cases they need in the wizard (section 2.6 lists the four to create). `make seed-showcase` loads a different, larger cast; this guide does not describe it.
> Case numbers count up from PA-1000 in the order you create cases. If you create extra cases, the numbers in the examples shift but nothing else changes.

> Diagrams are [Mermaid](https://mermaid.js.org/). They render on GitHub, in VS Code (Markdown Preview Mermaid Support extension) and in
> `WALKTHROUGH.html` (open it in a browser; needs internet for the diagram library).

## Contents
- [0. Quick start](#0-quick-start)
- [1. The big picture](#1-the-big-picture): portals, case lifecycle, end-to-end sequence, data model, who can do what
- [2. Test data cheat sheet](#2-test-data-cheat-sheet): who to sign in as, facilities, physicians, members, codes, and the four cases the scenarios create
- [3. Provider portal](#3-provider-portal): the 4-step wizard and the cases list
- [4. Reviewer portal](#4-reviewer-portal): queue, my cases, all cases (read-only), claim, affirm / non-affirm / dismiss
- [5. Admin portal](#5-admin-portal): workload, assign, send letters, audit trail, faxes, support, adding reviewers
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
make seed   # the demo cast: 2 facilities, 6 physicians, 6 members, 2 admins, 3 reviewers; no cases
make run       # API  -> terminal 1
make ui        # UI   -> terminal 2   (run `make ui-install` once first)
```

**Reset to the clean demo state** (do this before a full walkthrough; the checklist in section 9 assumes it):

```bash
make reset    # drops the database, migrates, loads the demo dataset (zero cases; the next case is PA-1000)
make run
```

**Signing in.** Every portal needs a **username or email address, and a password**. The box is labelled *Username or email*. The home screen has three cards:

* **Provider portal** first asks **which facility you are working for**, then asks for that facility's username and password. A **Request a new facility** card lets anyone ask to join (an admin must approve it, section 5.8; the applicant chooses their own username and password in the request).
* **Reviewer portal** asks for a reviewer's username or email and password.
* **Admin portal** asks for the admin's username or email and password.

Each account works **only in its own portal**: a provider's correct password does not open the admin or reviewer portal (and a facility's account does not open another facility). Wrong username or email, wrong password, wrong portal and wrong facility all give the same message, *Incorrect username, email or password.*, and **five wrong passwords lock the account for 15 minutes**, counted together whether the username or the email was typed. The email is not case sensitive; a username can never contain `@`, so the two cannot be confused. The password is the same either way.

The session is kept in the browser's `localStorage`, so reloading keeps you signed in. **Sign out** (top right) removes it **and revokes it on the server** (every token issued for that account stops working), so the Back button, a copied token or an old tab cannot sign you in again.
While signed in there is no way to switch accounts: the browser's Back button stays inside your portal, and you must sign out first. There is no member portal; admins see all member details (section 6).

**Demo accounts** (every seeded account has the password `oXbRiDgEhEaLtH@26`; on a local install the sign-in page also lists them and fills them in for you):

| Portal | Username | Email | Person |
|---|---|---|---|
| Admin | `admin1` · `admin2` | `admin1@demo.com` · `admin2@demo.com` | ADMIN-1 · ADMIN-2 (both see the same data) |
| Reviewer | `reviewer1` · `reviewer2` · `reviewer3` | `reviewer1@demo.com` · `reviewer2@demo.com` · `reviewer3@demo.com` | REVIEWER-1 · REVIEWER-2 · REVIEWER-3 (three reviewers, none linked to any patient, physician or facility) |
| Provider: FACILITY-1 | `facility1.frontdesk` · `facility1.billing` | `facility1.frontdesk@demo.com` · `facility1.billing@demo.com` | FACILITY-1 front desk · FACILITY-1 billing |
| Provider: FACILITY-2 | `facility2.frontdesk` | `facility2.frontdesk@demo.com` | FACILITY-2 front desk |

Wherever this guide says **"Sign in as X"**, that means: *Sign out → pick the portal (→ the facility) → enter X's username (or email) and the password.*

*Sign-in tests (any browser):*

| # | Try this | Expected |
|---|---|---|
| S1 | **Admin portal** → username `admin1`, a wrong password | *Incorrect username, email or password.* Nothing is stored (DevTools → Application → Local Storage shows no `pa.session`). |
| S2 | **Admin portal** → `facility1.frontdesk` / `oXbRiDgEhEaLtH@26`; then `reviewer1` | The same message each time: provider and reviewer accounts cannot enter the admin portal even with the right password. |
| S3 | **Admin portal** → `admin1` / `oXbRiDgEhEaLtH@26` | You are in *Operations*. Local Storage now has `pa.session`. Reload: still signed in. The top bar has your name (ADMIN-1) and **Sign out** only (no account switcher). |
| S4 | Press the browser **Back** button while signed in | You stay in the admin portal; you cannot reach a login or portal picker to switch accounts. |
| S5 | **Sign out**, then press **Back** and **Forward** | You are on the public screens and **not** signed in; `pa.session` is gone. |
| S6 | Before signing out, copy the value of `pa.session`; after signing out run `fetch('/api/v1/admin/cases',{headers:{authorization:'Bearer <value>'}})` in the console | **401**: the server revoked it. Pasting the old value back into Local Storage and reloading removes it again. |
| S7 | **Provider portal** → *FACILITY-1* → username `facility2.frontdesk` | Refused. With `facility1.frontdesk` you enter FACILITY-1 and see only FACILITY-1. Back does not offer another facility. |
| S8 | **Reviewer portal** → `reviewer1` → Back → **Sign out** → `reviewer2` | Back keeps you as REVIEWER-1; only after Sign out can REVIEWER-2 sign in. Five wrong passwords for any account (e.g. `admin2`) show *Too many failed attempts*; run this last, then `make reset` to undo. |
| S9 | **Admin portal** → `admin1@demo.com` / `oXbRiDgEhEaLtH@26`; then Sign out and repeat on the **Reviewer portal** with `reviewer1@demo.com` and on the **Provider portal** → *FACILITY-1* with `facility1.frontdesk@demo.com` | Each signs in exactly as with the username, with the same password and the same name in the top bar. |
| S10 | **Admin portal** → `ADMIN1@Demo.COM` (different letter case) | Signs in: the email is not case sensitive. (A username is still typed in its own lower case.) |
| S11 | **Reviewer portal** → `reviewer1@demo.com`, a wrong password | *Incorrect username, email or password.*, the same message as for a wrong username. |
| S12 | Mixed lock: **Reviewer portal**, three wrong passwords with `reviewer3`, then two with `reviewer3@demo.com`, then the right password with either | The 5th failure shows *Too many failed attempts*: failures count together. Even the right password is refused for 15 minutes with either form. Run this last, then `make reset`. |

**About dates.** Seeded dates are relative to the day you seed. Examples in this guide use **today = 2026-11-25**. Adjust accordingly.
The wizard's default date of service is today (in the facility's time zone).

---

## 1. The big picture

### 1.1 Three portals, one API, one database

```mermaid
flowchart LR
  subgraph Browser["Browser: React UI on :5173"]
    P["Provider portal<br/>4-step wizard + my cases"]
    R["Reviewer portal<br/>queue, claim, decide"]
    A["Admin portal<br/>assign, send letters, audit, support,<br/>approve facilities + physicians, members who have a case"]
  end
  Browser -->|"/api/* (proxied)"| API["FastAPI :8100<br/>thin routers per portal<br/>services + pure rules"]
  API --> DB[("PostgreSQL<br/>dimensions + fact tables<br/>CHECKs and triggers")]
  API --> FS["File storage<br/>PDFs and fax outbox"]
  API -.->|"later: real fax provider"| FAX["Fax"]
```

### 1.2 Case lifecycle

A case has exactly four statuses. Assignment and letter release are *not* statuses; they are extra facts about a `ready_for_review` or decided case. The admin and reviewer screens show a `ready_for_review` case that a reviewer holds as **In review**; providers keep seeing *Ready for review* until the letters are sent.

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
| See cases | Own facility's | Every unassigned case (Queue), their own, and every other case **read-only** | **All** | Own only |
| See clinical note, diagnosis, PDF | Own (note not re-shown) | **Yes** | **Yes** | **Never** |
| Claim | | **Yes** (any unassigned case) | | |
| Decide | | **Only the assigned reviewer** (others get 403) | | |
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
| Provider | **FACILITY-1 front desk** (`facility1.frontdesk`) | Main test user. Facility: FACILITY-1 (New York, Part A and Part B) |
| Provider | FACILITY-1 billing | Same facility, so sees the same data |
| Provider | **FACILITY-2 front desk** (`facility2.frontdesk`) | Hawaii; a **Part B-only** facility |
| Reviewer | **REVIEWER-1** | Any reviewer: no link to patients, physicians or facilities |
| Reviewer | **REVIEWER-2** | Same as REVIEWER-1; the "other reviewer" in the view-only and reassign tests |
| Reviewer | REVIEWER-3 | Same as REVIEWER-1 |
| Admin | **ADMIN-1**, ADMIN-2 | Two admins who see exactly the same data |
| *(Member)* | MEMBER-1A ... MEMBER-2C | No portal and no password; admins see all member details (section 6) |

### 2.2 Facilities (each is enrolled in specific Medicare parts)

| Facility | NPI | Medicare enrollment | State / time zone | Requesters |
|---|---|---|---|---|
| FACILITY-1 | `1000000012` | **Part A and Part B** (dual) | NY / New York | REQUESTER-1A, REQUESTER-1B |
| FACILITY-2 | `1000000020` | **Part B only** | HI / Honolulu | REQUESTER-2A |

### 2.3 Physicians and what each one demonstrates

In the app a physician always appears with a "Dr." prefix (**Dr. PHYSICIAN 1A**). The NPIs below are the ones printed in the provider portal's **Physicians** tab.

| Physician | NPI | Part of (facility) | Fax | Medicare enrollment | Use it to demonstrate |
|---|---|---|---|---|---|
| PHYSICIAN-1A | `2000000119` | FACILITY-1 | 212-555-0111 | **Part A and Part B** approved | Happy path for **either** part |
| PHYSICIAN-1B | `2000000127` | FACILITY-1 | 212-555-0112 | **Part A only** | Part A happy path; refused for a Part B case |
| PHYSICIAN-1C | `2000000135` | FACILITY-1 | 212-555-0113 | Part B **pending** | Physician not eligible (not verified yet) |
| PHYSICIAN-2A | `2000000218` | FACILITY-2 | 808-555-0221 | Part B approved | Happy path at the Part B-only facility; also "a physician of another facility" when used at FACILITY-1 |
| PHYSICIAN-2B | `2000000226` | FACILITY-2 | 808-555-0222 | Part B **ended a year ago** | Enrollment expired |
| PHYSICIAN-2C | `2000000234` | FACILITY-2 | **(none)** | Part B approved | Fax **fails**: no fax number |

**The rule (one sentence):** you choose the Medicare **part** for the case; then **both the facility and the physician must hold an approved enrollment in that part**
on the date of service, **and the physician must be part of your facility**. Part A cases use *hospital outpatient*; Part B cases use *physician office, ambulatory surgery center or home*.

Which combinations work (try them in the wizard; section 3.1 has the exact expected messages):

| You sign in as (facility) | Physician | Part A case | Part B case |
|---|---|---|---|
| FACILITY-1 front desk | 1A `2000000119` | **✓** | **✓** |
| FACILITY-1 front desk | 1B `2000000127` | **✓** | ✗ physician is Part A only |
| FACILITY-1 front desk | 1C `2000000135` | ✗ | ✗ enrollment pending |
| FACILITY-1 front desk | **2A `2000000218`** (works at FACILITY-2) | ✗ **not part of FACILITY-1** | ✗ **not part of FACILITY-1** |
| FACILITY-2 front desk | 2A `2000000218` | ✗ facility **and** physician are Part B only | **✓** |
| FACILITY-2 front desk | 2B `2000000226` | ✗ | ✗ enrollment expired |
| FACILITY-2 front desk | 2C `2000000234` | ✗ | **✓** (the missing fax matters later) |
| FACILITY-2 front desk | **1A** (works at FACILITY-1) | ✗ **not part of FACILITY-2** | ✗ **not part of FACILITY-2** |

### 2.4 Members (patients)

In the app a member appears as **MEMBER 1A** (first name MEMBER, last name 1A); you type the member's MBI (11 characters, no spaces) (`1C34A56EH78`). Coverage dates are relative to the day you seed; the dates below assume you seeded today (2026-11-25).

| MBI | Name | Date of birth | Coverage | Linked to | Demonstrates |
|---|---|---|---|---|---|
| `1C34A56EH78` | MEMBER 1A | 1948-03-14 | open-ended (started 2 years ago) | FACILITY-1 | Happy path |
| `2K45M67NP89` | MEMBER 1B | 1951-09-02 | ends **2027-01-25** (two months out) | FACILITY-1 | Coverage end date (inclusive) |
| `3T56V78WX90` | MEMBER 1C | 1944-11-30 | none | FACILITY-1 | Never covered |
| `4F67G89HJ01` | MEMBER 2A | 1953-04-17 | open-ended | FACILITY-2 | Happy path |
| `5Y78A90CD12` | MEMBER 2B | 1957-06-21 | ended **2026-08-25** (three months ago) | FACILITY-2 | Coverage expired |
| `6N89P01QR23` | MEMBER 2C | 1949-01-08 | starts **2027-03-25** (four months out) | FACILITY-2 | Coverage not started yet |

Each member is linked to exactly one facility, so FACILITY-1 cannot see 4F67G89HJ01 ... 6N89P01QR23 and FACILITY-2 cannot see 1C34A56EH78 ... 3T56V78WX90.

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

### 2.6 No pre-made cases: the four cases the scenarios create

`make seed` creates **no cases**. The first case you create is **PA-1000**, then PA-1001, PA-1002 ... (each case also gets a 15-character Submission ID). Sections 3.5 to 5 and 7 use the four cases below. After a fresh `make reset`, create them in this order with the wizard (section 3.1 to 3.4; the case in P3.1 is the first one):

| Case | Created by | Physician / member | Codes · diagnosis | Notes | Final outcome (steps in sections 4 and 5) |
|---|---|---|---|---|---|
| **PA-1000** | `facility1.frontdesk` | PHYSICIAN-1A / MEMBER-1A | `64483` + additional `64484` · `M54.16`, Part B, physician office | Standard priority | **Affirm** (REVIEWER-1), letters then sent |
| **PA-1001** | `facility2.frontdesk` | PHYSICIAN-2A / MEMBER-2A | `64483` · `M54.16`, Part B | **Expedited** priority | **Non-affirm** (REVIEWER-1) |
| **PA-1002** | `facility1.frontdesk` | PHYSICIAN-1B / MEMBER-1B | `22514` · `M80.08XA`, **Part A**, hospital outpatient | Standard priority | **Dismissal** (REVIEWER-1) |
| **PA-1003** | `facility2.frontdesk` | PHYSICIAN-2C / MEMBER-2A | `62323` · `M54.16`, Part B | The physician has **no fax number** | **Affirm**, then the fax fails |

Then, **before section 4**, sign in as `admin1`, open **PA-1002** and assign it to REVIEWER-1 (A2.5). Leave the other three unassigned (do not assign PA-1000: section 4 uses it while it is unassigned). The reviewer tests depend on this: Every reviewer sees PA-1000, PA-1001 and PA-1003 in their Queue; PA-1002 is REVIEWER-1's, so REVIEWER-2 and REVIEWER-3 can view it but not decide it.

---

## 3. Provider portal

Choose **Provider portal**, then the facility **FACILITY-1** (as **FACILITY-1 front desk**). The top bar shows *Provider portal* and the facility's name; the page header shows its NPI and Medicare parts. Four tabs: **New request** (the wizard), **Cases**, **Physicians** and **Members**.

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
| P0.1 | Click **Provider portal** | *Which facility are you working for?* with a card for each facility (FACILITY-1, FACILITY-2) and a dashed **Request a new facility** card. Nothing is shown about any facility beyond its name and state. |
| P0.2 | Click **FACILITY-2**, sign in as `facility2.frontdesk` | You are in FACILITY-2's portal. The top bar shows *FACILITY-2*. **Nothing from FACILITY-1 appears anywhere** (physicians: only PHYSICIAN 2A-2C; members: only MEMBER 2A-2C). There is no facility switcher. |
| P0.3 | Click **Sign out** | Back to the three portal cards. To work for another facility you choose it and sign in with *its* account. |
| P0.4 | **Provider portal → Request a new facility**: **Test NPI**, name `Maple Grove Orthopedics`, first staff `Maple front desk`, username `maple.frontdesk`, password `Passw0rd!x`, Part B with Medicare ID `FB900001` → **Send request for approval** | *Request received. … Nothing is set up until an admin approves.* **Back to facilities**: Maple Grove is **not** in the list, and `maple.frontdesk` cannot sign in anywhere yet. |
| P0.5 | After the admin approves it (A10.1): **Provider portal** → *Maple Grove Orthopedics* → `maple.frontdesk` / `Passw0rd!x` | You are in; the page shows *Medicare Part B* and empty Physicians / Members tabs. |

---

### 3.1 Step 1: provider and facility eligibility

**You see:** a line telling you which Medicare parts your facility is enrolled in, then a **Request type** choice (*Initial* or *Resubmission*; section 3.6b) and six fields:
*Facility NPI* (pre-filled, editable), *Rendering physician NPI* (type any NPI; the list suggests your facility's physicians and their parts),
*Medicare part for this case* (Part B / Part A), *Place of service* (choices depend on the part), *Planned date of service*, and **Check eligibility**.

**Safeguards you can feel in this step**

| Safeguard | What happens |
|---|---|
| **No back dates** | The date picker will not offer days before today (in the **facility's** time zone) or after today + 12 months. If you type a past date anyway, a red message appears and **Check eligibility** is disabled. The server enforces the same rule. |
| **Typed details are really checked** | You may type any facility NPI or physician NPI. Wrong ones come back red with a reason, and **Next stays disabled**. |
| **A physician must be part of YOUR facility** | A physician of another facility is refused: *The physician with NPI … is not part of FACILITY-1 and cannot be the rendering physician for this case.* Nothing else is revealed about them (no name, workplace or enrollments), even though they are a real physician. |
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

*Sign in as **FACILITY-1 front desk** unless stated. Today = 2026-11-25. Default date of service is today.*

| # | Try this | Expected |
|---|---|---|
| P1.1 | Physician NPI `2000000119` (PHYSICIAN-1A), part **B**, *Physician office*, default date → **Check eligibility** | Two green **Eligible** cards. Facility *Part B · Northeast MAC*; physician *Part B*. **Next** enabled. |
| P1.2 | Same physician, part **A** (place becomes *Hospital outpatient*) | Eligible; both cards show **Part A** (PHYSICIAN-1A holds both parts). |
| P1.3 | Physician `2000000127` (PHYSICIAN-1B), part **B** | Physician red: *No approved Medicare Part B enrollment … (enrolled in Part A only)*; facility stays green. **Next disabled.** With part **A** it is Eligible. |
| P1.4 | Physician `2000000135` (PHYSICIAN-1C), part B | Physician red: *… (status is 'pending')*; the physician chip says *enrollment not verified*. Next disabled. |
| P1.5 | **Affiliation test.** Physician `2000000218` (PHYSICIAN-2A, who works at *FACILITY-2*) | Physician red: *The physician with NPI 2000000218 is not part of FACILITY-1 and cannot be the rendering physician for this case.* No name, no enrollment shown. Facility green. **Next disabled.** |
| P1.6 | Sign in as **FACILITY-2 front desk**, physician `2000000119` (PHYSICIAN-1A, who works at FACILITY-1) | *… is not part of FACILITY-2 …* (the reverse direction). Next disabled. |
| P1.7 | Still as **FACILITY-2 front desk** (a Part B-only facility), part **A** with `2000000218` (PHYSICIAN-2A) | Facility red *(enrolled in Part B only)* **and** physician red. A Part B facility cannot open a Part A case. Switch to part **B**: Eligible. |
| P1.8 | FACILITY-2, physician `2000000226` (PHYSICIAN-2B), part B | Physician red: *… (it does not cover the date of service)* (the enrollment expired a year ago). |
| P1.9 | FACILITY-2, physician `2000000234` (PHYSICIAN-2C), part B | Eligible. (The missing fax number only matters when the letter is sent, section 5.6.) |
| P1.10 | Physician `1234567890` or `2000000119x` | *'…' is not a valid NPI (10 digits with a valid check digit).* Next disabled. |
| P1.11 | A valid NPI that is not a physician of ours, e.g. `1000000012` in the physician box | *No physician with NPI … was found in our records.* |
| P1.12 | As FACILITY-1 front desk, facility NPI `1000000020` (FACILITY-2's) | Facility red: *This NPI is not your facility's NPI.* (no hint it belongs to FACILITY-2) |
| P1.13 | Facility NPI `1234567890` | *'1234567890' is not a valid NPI (10 digits with a valid check digit).* |
| P1.14 | **Back dates.** Open the date picker | Days before **2026-11-25** are greyed out; nothing after **2027-11-25** can be chosen. (At FACILITY-2 "today" is Hawaii's calendar date, which late in the evening can differ from yours.) |
| P1.15 | Type `2020-01-01` into the date box | Red *Back dates are not allowed. Today at your facility is 2026-11-25; choose today or later.* **Check eligibility** disabled. Typing **today's date** is accepted. |
| P1.16 | Switch the **Medicare part** and look at *Place of service* | Part **A** offers only *Hospital outpatient*; Part **B** offers *Physician office / Ambulatory surgery center / Home*. (Via Swagger, Part A with `physician_office` returns `PLACE_PART_MISMATCH`: *A Part A case cannot be performed at 'physician office'*.) |
| P1.17 | Pass a check (P1.1), then change **anything** (physician NPI, part, place or date) | Yellow *You changed the details after the last check*, green cards disappear, **Next disabled** until you check again. Change it back and re-check to continue. |
| P1.18 | Look at `eligibility_checks` after the above | Every check is stored, failed ones too (`eligible = false`), each with its `part_type`. This is what support uses later. |

### 3.2 Step 2: member eligibility

**You see:** *MBI, First name, Last name, Date of birth*, a hint with demo members, button **Check member**. The date of service is the one from step 1.

**You do:** `1C34A56EH78`, MEMBER, 1A, 1948-03-14 → **Check member**.

**Backend** (`POST /v1/provider/eligibility/member`): find the member by number **among patients linked to your facility**; require first name, last name and
date of birth to match; then look for a coverage period containing the date of service (start and end both inclusive).

**Stored:** one `eligibility_checks` row, `kind='member'`, `member_id`, `eligible`, `result` (member summary, plan, dates, reasons). The **date of birth is
deliberately not saved** in `request` (less PHI at rest).

| # | Try this | Expected |
|---|---|---|
| P2.1 | MEMBER 1A's details (above) | Green **Eligible**: *MEMBER 1A · 1C34A56EH78 · DOB 1948-03-14*; the plan name, *active*, and the coverage dates (started two years ago, no end date). |
| P2.2 | Same but DOB 1948-03-15 | Red: *No member matching this member number, name and date of birth is linked to your facility.* |
| P2.3 | Number `DOES-NOT-EXIST` | **Same message** as P2.2 (nobody can probe which numbers exist). |
| P2.4 | `4F67G89HJ01`, MEMBER, 2A, 1953-04-17 (FACILITY-2's patient, with the right details) | **Same message** (not your patient). |
| P2.5 | `3T56V78WX90`, MEMBER, 1C, 1944-11-30 | *The member has no active coverage on …* (none on file). |
| P2.6 | Sign in as **FACILITY-2 front desk**, `5Y78A90CD12`, MEMBER, 2B, 1957-06-21 | *The member has no active coverage on …* (his coverage ended three months ago). `4F67G89HJ01`, 1953-04-17 is Eligible. |
| P2.7 | As FACILITY-1: go **Back**, set the date of service to MEMBER-1B's coverage end date (2027-01-25 if you seeded today; the dates are shown after a check), re-check step 1; then `2K45M67NP89`, MEMBER, 1B, 1951-09-02 | **Eligible**: the coverage end date is inclusive. |
| P2.8 | Same, but the day after (2027-01-26) | **Not eligible**: no coverage on that date. |
| P2.9 | FACILITY-2, `6N89P01QR23`, MEMBER, 2C, 1949-01-08, default date | No active coverage (starts 2027-03-25). With a date of service after the start (e.g. **2027-04-01**) → eligible. |
| P2.10 | Re-run step 1 after a good step 2 | The step-2 result is cleared; you must re-check the member (the two checks must share one date of service). |
| P2.11 | After a green member result, change the first name, date of birth or any member field | Yellow *You changed the details after the last check*; **Next disabled** until you click **Check member** again. |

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

**You see:** a file chooser (PDF, max 10 MB), **Priority** (*Standard (review due in 3 days)* or *Expedited (review due in 2 days)*) and an optional **Service end date**, a **Summary** box, **Create case**. The case also records its type (`PA`), its request type (`Initial`, or `Resubmission` when it challenges a non-affirmed case by its UTN, linked back to that case; section 3.6b) and that it was created via the portal.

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
| `cases` | `id`, `case_number` (from a sequence), `case_name`, `status='ready_for_review'`, `utn=NULL` | `PA-1000`, *1A, MEMBER \| 64483 \| DOS 2026-12-16* |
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
| P3.1 | MEMBER 1A with PHYSICIAN-1A (steps 1-2 as before), primary `64483`, diagnosis `M54.16`, **+ Add additional CPT** `64484`, requester, any PDF → **Create case** | Green banner *Case PA-… created. Status: Ready for review.* In a freshly reset database this is **PA-1000** (section 2.6). The case appears in the list below. |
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
| P3.19 | Create a case with **Standard** priority, then another with **Expedited** | The Cases list's *Priority / due* column shows *standard* due in 3 days and *expedited* due in 2 days. The details page has a **Case** card: *Prior authorization*, request type *Initial*, priority, review due, created via *portal*. |
| P3.20 | Admin: have a reviewer decide a case as **Dismissal**; then, as the same facility, create a new case for the same physician, patient and CPT | The new case is a fresh **Initial** case with no link to the dismissed one. Only a non-affirmed case can be challenged, by a **Resubmission** with its UTN (section 3.6b; P7.x). |
| P3.21 | Enter service end date **before** the date of service (Swagger or the wizard) | Refused: *The service end date … must be from the date of service … to 12 months after it.* |
| P3.22 | Step 3, CPT **15271**, units **4** | Refused: *units is 4; it must be between 1 and 3 (15271 allows at most 3 per case under its guideline).* Units 3 is accepted. Other codes still allow up to 30. (15271's limit and guideline `L36690` are example reference data.) |
| P3.23 | In Swagger add `"modifier": "L4/L5"` to a procedure; then try `"L"` | The details page shows the modifier. `L` is refused with a message under `…modifier`. Modifiers cannot be changed after submission. |
| P3.24 | In an admin or reviewer details page look at **Case**, **Request** and **Procedures** | *Place of service code* (11 office, 22 hospital outpatient, 24 surgery center, 12 home), *In review since*, *Record version* (v1 on submission, +1 on assignment/claim and again on the decision), per-line *decision date*, and the patient's gender and address. The provider's page shows none of the internal review fields or the address. |

### 3.5 The Cases tab: your facility's cases and the case details page

The tab opens on a **list** (case, patient, **physician**, procedures, date of service, status, UTN) with a **search box** (case number, patient name or code) and an **All physicians** filter. Click any row: the list is replaced by a **details page** (back link *All cases*) with
sections **Request** (facility and NPI, rendering physician and NPI, patient, **created by** and when, requester, **date of service**, **place of service**, Medicare part, diagnosis), **Procedures** (with each decision once the letters are sent), **Review and decision** (status, final decision and UTN,
**reviewed by**, letters), **Attached document** (the PDF, **Open PDF**), **Timeline** (submitted → every assignment and reassignment, with who it moved from and to → decision → letters sent; providers never see the assignment steps) and the provider letter. Until an admin sends the letters the page shows *Ready for review* with no outcome, UTN, reviewer or decision step, and searching by a UTN finds nothing.

*These tests need the four cases from section 2.6, decided and (where stated) with letters sent: do sections 4 and 5 first, or come back here afterwards.*

| # | Try this | Expected |
|---|---|---|
| P4.9 | **Cases** tab: **All physicians** → *Dr. PHYSICIAN 1A* | Only PA-1000. *Dr. PHYSICIAN 1B* shows only PA-1002. Clearing it shows both. Typing `1A, MEMBER` in the search narrows to MEMBER 1A's cases. |
| P4.10 | Click **PA-1000** (after its letters are sent) | A details page: FACILITY-1 (NPI), Dr. PHYSICIAN 1A (NPI), MEMBER 1A (member number, date of birth), *Created by FACILITY-1 front desk*, place of service *physician office*, date of service, Part B, diagnosis `M54.16`; the procedures with **Affirm**; *Reviewed by REVIEWER-1*; the PDF with **Open PDF**; a timeline ending in *Letters sent to provider and member*; the letter. **All cases** returns to the list. |
| P4.11 | Open **PA-1002** while its letters are still held | *Ready for review*; no UTN, no reviewer, no decision in the timeline (only *Case submitted*). |


**You see:** table (*Case, Patient, Procedures, Service date, Status, UTN*). Click a row for the detail: case name, physician, requester, procedure table (code, description,
units, decision, reason), **Open PDF**, and the **Letter** once released.

**Backend:** `GET /v1/provider/cases` and `/cases/{id}`, filtered by *your facility* (colleagues share a view). Letter download: `/cases/{id}/letter/download`.

**Important rule: held decisions are invisible here.** If a reviewer has decided a case but the admin has not sent the letters, the provider still sees
**Ready for review**, no UTN, no per-procedure result, no reason and no letter.

| # | Try this | Expected |
|---|---|---|
| P4.1 | Open PA-1000 (affirmed and sent) | Status **Affirm**, a UTN (`UT26…`), both procedure rows (`64483`, `64484`) **Affirm**, a letter with tracking ID and a green **Faxed to 212-555-0111** badge, **Download PDF** button. |
| P4.2 | Sign in as **FACILITY-2 front desk** and open PA-1001 (non-affirmed but **held**) | Status shows **Ready for review**, UTN `—`, no letter. After the admin sends the letters (A4.x), refresh: **Non-affirm**, UTN, the line's reason, letter. |
| P4.3 | Click **Download PDF** on a letter | A file `letter-LTR-26….pdf` downloads; it contains the tracking ID and UTN. |
| P4.4 | Sign in as **FACILITY-1 billing** | Same list as *FACILITY-1 front desk* (facility-level visibility). |
| P4.5 | Sign in as **FACILITY-2 front desk** | Sees only FACILITY-2's cases (PA-1001 and PA-1003); never FACILITY-1's. |
| P4.6 | **Open PDF** on a case | The uploaded PDF opens in a new tab. |

---

### 3.6 Duplicate and overlapping cases (same facility, physician, member and CPT)

Two rules stop a provider from submitting the same service twice. Both look for earlier cases with the **same facility, same physician, same member**
and **at least one CPT/HCPCS code in common** with the new case (so adding a second code to dodge the rule does not work). They apply to a new **Initial** request; a resubmission is covered in section 3.6b.

```mermaid
flowchart TD
  NEW["New Initial case: facility + physician + member<br/>+ CPT codes"] --> FIND["Find earlier cases with the same facility,<br/>physician and member that share a CPT code<br/>(dismissals are ignored)"]
  FIND --> R{"Status of the earlier case"}
  R -->|"ready for review"| B1["REFUSED: DUPLICATE_CASE_IN_REVIEW<br/>whatever its age and whatever the new date of service"]
  R -->|"decided: affirm or non-affirm"| W{"Is TODAY within 15 days of the day<br/>the earlier case was CREATED?<br/>(creation day through creation day + 15)"}
  W -->|"yes"| B2["REFUSED: DUPLICATE_CASE_WITHIN_WINDOW<br/>fix: submit again from day 16<br/>(or file a resubmission if it was non-affirm)"]
  W -->|"no, day 16 or later"| OK["allowed"]
  R -->|"no overlapping case"| OK
```

Where it is enforced: the wizard warns at **step 3** (`POST /v1/provider/cases/precheck`, Next disabled); the server refuses again at **create** (the real guarantee), and a database lock per
facility + physician + member means two simultaneous submissions cannot both slip through (proved by an automated test with real parallel requests).

**Choices worth knowing**
* *Dismissed* cases never block: no clinical decision was made and the dismissal letter tells the provider to submit a new request. That new case is a fresh Initial case; it is not linked to the dismissed one.
* A case that is decided but whose letters are **still held** blocks too, but the message calls it *ready for review* and never reveals the outcome before the admin sends the letters.
* The 15 days count from the day the earlier case was **created** (in the facility's own calendar), **not** from any date of service. A case created on 2026-11-25 blocks from 2026-11-25 through 2026-12-10 and a new request is accepted again on 2026-12-11 (day 16). The date of service you type for the new case does not matter.
* A case that is still *ready for review* blocks for as long as it stays undecided, however old it is.
* If the visible outcome is non-affirm, the message tells the provider to file a **resubmission** with the UTN instead (section 3.6b).

*Sign in as **FACILITY-1 front desk** unless stated. Today = 2026-11-25. These tests use the cases from section 2.6; they assume the cases were created today, so a decided case blocks through 2026-12-10 and allows a new request from 2026-12-11.*

| # | Try this | Expected |
|---|---|---|
| P5.1 | With PA-1000 ready for review (FACILITY-1, PHYSICIAN-1A, MEMBER-1A, `64483`), start another wizard run for **MEMBER 1A**, same physician, primary `64483`, **any** date | At step 3 a red box: *Case PA-1000 for the same patient, physician and CPT 64483 is still ready for review (created 2026-11-25). A second case cannot be created until it is decided.* **Next disabled.** The date does not matter. |
| P5.2 | In that second run change the primary CPT to `62323` | The warning disappears (no CPT in common). |
| P5.3 | Same run: keep `62323` as primary but add `64483` as an **additional** code; or use PA-1000's additional code `64484` as the new primary | Warning again: any shared CPT counts, so a case cannot be split to dodge the rule. |
| P5.4 | After PA-1000 is **affirmed and its letters sent**: MEMBER 1A, PHYSICIAN-1A, primary `64483`, any date | Red box: *Case PA-1000 (status affirm) was created on 2026-11-25 for the same patient, physician and CPT 64483. A new request is not accepted until 2026-12-11.* Fix: *Submit again on or after 2026-12-11.* Next disabled. Code `DUPLICATE_CASE_WITHIN_WINDOW`. |
| P5.5 | Same run, try a date of service far in the future (e.g. 2027-06-01) and then a near one | Blocked both times: the window counts from the day PA-1000 was **created**, not from any date of service. |
| P5.6 | Day 16: set the computer's date (the machine running the API) to **2026-12-10**, repeat P5.4; then to **2026-12-11** | 2026-12-10 is still blocked (the last blocked day). 2026-12-11 is **allowed**. A hand test cannot move the clock otherwise; the automated test `test_after_a_decision_no_new_initial_case_for_15_days_from_its_creation` checks days 15 and 16 for both affirm and non-affirm. Restore the date afterwards. |
| P5.7 | Sign in as **FACILITY-2 front desk**: MEMBER 2A, PHYSICIAN-2A, primary `64483`, with PA-1001 decided (non-affirm) but its letters still **held** | Blocked by **PA-1001**: the message says *status ready for review*, **not** non-affirm (the outcome is not leaked before the admin sends the letters). |
| P5.8 | FACILITY-1: **MEMBER 1B**, PHYSICIAN-1A, primary `64483` | Not blocked by PA-1000: a different member. |
| P5.9 | FACILITY-1: MEMBER 1A, **PHYSICIAN-1B**, part A, hospital outpatient, primary `64483` | Not blocked: the physician is part of the combination. |
| P5.10 | Admin → Members → add `1C34A56EH78` (MEMBER, 1A, 1948-03-14) to **FACILITY-2** (links the existing patient). Then FACILITY-2 creates a `64483` case for MEMBER 1A with PHYSICIAN-2A | Not blocked: FACILITY-1's case for the same patient does not block another facility. |
| P5.11 | After PA-1002 is **dismissed**: FACILITY-1, PHYSICIAN-1B (part A), MEMBER 1B, primary `22514`, any date | **Not blocked**: a dismissal never blocks. The new case is a fresh **Initial** case; its Case card does not link to PA-1002. |
| P5.12 | In Swagger call `POST /v1/provider/cases/precheck` with the two check ids and `procedure_codes` | `{"ok": false, "problems": [...]}` listing the same conflicts; nothing is created or used up. |
| P5.13 | In Swagger, try to create the duplicate anyway (skip the UI) | 422 with the same `DUPLICATE_CASE_IN_REVIEW` / `DUPLICATE_CASE_WITHIN_WINDOW` error: the rule is enforced by the server, not just the UI. |
| P5.14 | After the admin and reviewer decide your new case as affirm | The window rule now applies instead: no new Initial case for those CPTs from that case's creation day through creation day + 15 days. |
| P5.15 | As **FACILITY-2 front desk**, after PA-1001's letters are **sent** (non-affirm), repeat P5.7 | Blocked with `DUPLICATE_CASE_WITHIN_WINDOW`; this time the message says *status non affirm* and ends *If you disagree with its decision, file a resubmission with its UTN instead.* |

---

### 3.6b Resubmission: challenging a non-affirm decision

A provider who disagrees with a **non-affirm** decision creates a new case with request type **Resubmission** and the **UTN** of the non-affirmed case (the UTN is on the letter). The rules:

* **Same facility, same physician, same member** as the challenged case.
* The **date of service cannot be before the day after the challenged case was created** (not its date of service). That day is the earliest allowed date and is pre-filled; the provider may choose any later date up to the normal 12 months ahead. A date before it is refused (`RESUBMISSION_DATE_OF_SERVICE`). The earliest day may already have passed, so the "not in the past" rule is waived for resubmissions.
* The UTN can be used until **15 days after the challenged case was created**, inclusive (setting `resubmission_window_days`).
* Each UTN can be challenged **once**. If the resubmission is non-affirmed too, the next challenge must use **that resubmission's UTN**; the first UTN is then refused (`RESUBMISSION_ALREADY_FILED`).
* The UTN only works once the admin has **sent the letters**. An unknown UTN, an unsent one, an affirmed case's UTN and another facility's UTN all give the same answer, `RESUBMISSION_UTN_NOT_FOUND`, so nothing is revealed.
* The duplicate rule of section 3.6 does not apply to a resubmission (it would otherwise be blocked by the case it challenges).
* The database backs this up: a Resubmission must name its previous case (check constraint) and a case can have only one resubmission (unique index).

In the wizard, **step 1** starts with **Request type**: *Initial* or *Resubmission*. Choosing Resubmission shows a **UTN of the non-affirmed case** box and a **Look up** button. After the lookup the physician NPI is filled in and the date of service is pre-filled with the earliest allowed day (the day after the challenged case was created); the date picker starts at that day and a later date can be chosen. The challenged case number and a **valid until** date are shown, with the challenged case number and a **valid until** date shown. The member is entered again in step 2 and must match. Priority is chosen in step 3 as for any case. The case page shows *Request type* and, for a resubmission, *resubmission of PA-…*.

*Sign in as **FACILITY-2 front desk**. These tests need PA-1001 decided **non-affirm with its letters sent** (section 2.6; do the admin step A4 for it first). Today = 2026-11-25 and PA-1001 was created today, so the earliest date of service of its resubmission is **2026-11-26** and its UTN works until **2026-12-10**. Copy PA-1001's UTN (`UT26…`) from its details page.*

| # | Try this | Expected |
|---|---|---|
| P7.1 | New request → step 1 → **Request type: Resubmission**, paste PA-1001's UTN → **Look up** | The physician NPI is filled in (PHYSICIAN-2A, `2000000218`), the date of service is pre-filled with **2026-11-26** (editable; the date picker starts at that day, earlier days cannot be picked), and the box shows *PA-1001* and *valid until 2026-12-10*. |
| P7.2 | Happy path: **Check eligibility** → step 2: MEMBER 2A (`4F67G89HJ01`, 1953-04-17) → step 3: `64483`, `M54.16`, a requester → step 4: PDF → **Create case** | Created (no duplicate warning at step 3 although PA-1001 has the same physician, member and CPT). The case page shows *Request type: Resubmission* and *resubmission of PA-1001*; date of service 2026-11-26. |
| P7.3 | Past date of service: set the computer's date to **2026-11-30** (before 2026-12-10) and repeat P7.1-P7.2 with another non-affirmed case, or read the automated test | Accepted although the earliest day, 2026-11-26, is in the past. Automated: `test_a_resubmission_may_be_filed_after_its_date_of_service_has_passed`. |
| P7.4 | Date before the earliest (Swagger): `POST /v1/provider/eligibility/provider` with `previous_utn` = PA-1001's UTN and `date_of_service` **2026-11-25** | 422 `RESUBMISSION_DATE_OF_SERVICE`: *The date of service of a resubmission cannot be before the day after case PA-1001 was created: 2026-11-26.* Hint: use 2026-11-26 or a later date. |
| P7.4b | Later date (Swagger or wizard): same call with `date_of_service` **2026-12-15** | Accepted: the earliest day is only a minimum. The case keeps 2026-12-15 as its date of service. |
| P7.5 | Wrong physician: same call, physician `2000000234` (PHYSICIAN-2C, also approved for Part B) | 422 `RESUBMISSION_DETAILS_MISMATCH` on `physician_npi`: *must have the same physician as case PA-1001*. |
| P7.6 | Wrong member: in step 2 of a resubmission enter **MEMBER 2B** (`5Y78A90CD12`, 1957-06-21) | `RESUBMISSION_DETAILS_MISMATCH` on `member_number` (*must have the same member as case PA-1001*). MEMBER 2B's expired coverage is reported too, in the same list. |
| P7.7 | Unknown UTN: Look up `UT0000000000`; then PA-1003's UTN (affirmed, sent); then a FACILITY-1 UTN (as FACILITY-2); then the UTN of a non-affirmed case whose letters are still held | Every time the same red message and `RESUBMISSION_UTN_NOT_FOUND`: nothing tells you whether the case exists, who owns it or what was decided. |
| P7.8 | Expired: set the computer's date to **2026-12-10**, Look up PA-1001's UTN (before P7.2 is done, or with another non-affirmed case); then **2026-12-11** | 2026-12-10 still works (inclusive). 2026-12-11: `RESUBMISSION_WINDOW_CLOSED`, *could be used until 2026-12-10*; a new Initial request is needed. Automated: `test_the_utn_expires_15_days_after_the_case_was_created`. |
| P7.9 | After P7.2, Look up PA-1001's UTN again | `RESUBMISSION_ALREADY_FILED`: *Case PA-1001 was already challenged by resubmission PA-1004 ... use the UTN of PA-1004*. (Case numbers shift if you made extra cases.) |
| P7.10 | Chain: as admin, have the resubmission (PA-1004) decided **non-affirm** and send its letters. Then as FACILITY-2 Look up **PA-1001's** UTN, then **PA-1004's** UTN | PA-1001's UTN: `RESUBMISSION_ALREADY_FILED`. PA-1004's UTN: accepted, with the earliest date of service **the day after PA-1004 was created** and a valid-until date 15 days after PA-1004's creation. Creating it gives a second resubmission (*resubmission of PA-1004*). |
| P7.11 | Request type **Initial** with a UTN, or **Resubmission** with the UTN box empty (Swagger `POST /v1/provider/cases`) | 422 `RESUBMISSION_UTN_REQUIRED` in both cases: a resubmission needs a UTN, and a UTN is only accepted together with request type Resubmission. |
| P7.12 | Swagger `POST /v1/provider/resubmission/lookup` `{"utn": "<PA-1001's UTN>"}` | 200 with previous case number, physician, member, `earliest_date_of_service`, `valid_until` and `problems: []`. A UTN that cannot be resubmitted gives 422. |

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

*Sign in as **FACILITY-1 front desk**. **Test NPI** fills in a valid-looking NPI and **Test ID** a correctly shaped MBI (11 characters: digit, letter, letter or digit, digit, letter, letter or digit, digit, letter, letter, digit, digit). Names may contain letters, digits, spaces, apostrophes, periods and hyphens, so `MEMBER 1D` is fine. A member's coverage badge reads **Coverage verified** (coverage in force today at the facility), **Coverage starts <date>** (recorded, but not started yet) or **No coverage on file**; it is not an approval step. Facility staff add or complete coverage themselves with **Add coverage** on a member row; admins are not involved (and only see a member once a case exists).*

| # | Try this | Expected |
|---|---|---|
| P6.1 | **Physicians** tab → **Test NPI**, first name `Ana`, last name `Delgado`, fax `2125550199`; tick **Part A** and **Part B**, enter Medicare IDs `PA900001` and `PB900001` → **Request physician** | A toast. The row shows a yellow **Needs your approval** badge and *Requested: Part A + Part B*, with an **Approve** button. Fax is normalised to `212-555-0199`. |
| P6.2 | **New request** tab → type her NPI → **Check eligibility** | Physician red: *Dr. Ana Delgado … is waiting for your facility to approve them, so cannot be the rendering physician yet.* She is also not among the physician chips. |
| P6.3 | **Physicians** tab → **Approve** on her row | Toast; the badge becomes **Awaiting operations approval**. The Approve button is gone. Step 1 now says *waiting for approval by the plan's operations team*. |
| P6.4 | Sign in as **ADMIN-1** → Registry → **Physician approvals** (section 5.8, A9.1-A9.2) → **Approve physician** | Toast *…Their Medicare enrollment is now verified*. |
| P6.5 | Back as **FACILITY-1 front desk** → New request → her NPI → **Check eligibility** | Physician **Eligible** (Part A and B). She is now in the chips and the dropdown. |
| P6.6 | **Members** tab → **Test ID**, first name `Ingrid`, last name `Solberg`, date of birth `1955-02-11`. Plan and start date are pre-filled. **Approved by**: leave *The facility (me)*, or pick a physician. → **Add and approve member** | Toast *…approved by …*. The row shows **Coverage verified** and the **Approved by** name. No admin step. In New request step 2 she is **Eligible** straight away (use her number, name and date of birth). |
| P6.7 | In **Approved by** open the list | *The facility (me)* plus your facility's **approved** physicians only. A physician who is still waiting for approval, or a physician of another facility, is not offered (and the server refuses them too, with a message under the field). |
| P6.7b | Still on the **Members** tab: find **MEMBER 1C** (no coverage on file). Click **Add coverage**, keep the pre-filled plan and start date (today), click **Record coverage** | The badge changes from *No coverage on file* to **Coverage verified** and the button disappears. A member who already has coverage has no button. Automated: `test_member_coverage.py` (coverage that overlaps what is on file is refused with `COVERAGE_ALREADY_ON_FILE`; another facility's member is 404; admins and reviewers get 403; the change is written to the registry log). |
| P6.8 | Add another member with the **same member number** | Red message *That member number is already registered. If this patient is yours, ask the plan's operations team to link them to your facility.* Nothing about the other member is shown. Try `4F67G89HJ01` (another facility's patient) for the same message. |
| P6.9 | Member number `ab`; first name `R2D2`; date of birth in the future; an end date before the start date | A red message **under the field** each time. |
| P6.10 | Physician NPI `1234567890`, or an existing one such as `2000000218` (PHYSICIAN-2A, FACILITY-2's); or no Part ticked / no Medicare ID | `1234567890`: *not a valid NPI…*; `2000000218`: *A physician with this NPI is already registered. Ask the plan's operations team to add them to your facility.* (no name leaked); the button stays disabled until a Medicare ID is given for each ticked part. |
| P6.11 | Sign in as **FACILITY-2 front desk** → Physicians / Members | FACILITY-2 never sees FACILITY-1's people or requests (own facility only). **FACILITY-1 billing** (same facility) does see them and may approve a request. |
| P6.12 | Use a reviewer or member token (`backend/scripts/mint_token`) in Swagger on `POST /v1/provider/members` or `.../physicians/{id}/approve` | **403**. Reviewers and members cannot add or approve anyone. |

---

## 4. Reviewer portal

Sign in as **REVIEWER-1**. Header shows *Reviewer portal*. Three tabs: **My cases (n)**, **Queue (n)** and **All cases** (read-only), a table, and a detail card when you click a row. (The tests below use the four cases from section 2.6, with PA-1002 assigned to REVIEWER-1.)

```mermaid
flowchart TD
  S["Sign in as reviewer"] --> TABS{"Tab"}
  TABS --> Q["Queue: every unassigned, undecided case<br/>(oldest first, same for all reviewers)"]
  TABS --> MY["My cases: assigned to you<br/>(by you or by an admin)"]
  TABS --> ALL["All cases: everyone's cases, read-only"]
  ALL -->|"not yours"| RO["Detail only, no decision panel:<br/>Assigned to NAME; only they can decide it"]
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

All three lists (**My cases**, **Queue**, **All cases**) have a search box and **All physicians / All facilities** filters (**My cases** and **All cases** also have a status filter). Reviewers have no link to any patient, physician or facility, so every reviewer gets the same filter choices.
Clicking a case opens the same **details page** as the provider portal plus the clinical note, assignment (who assigned it and when), the decision panel for the reviewer who owns it, and both letters.

| # | Try this | Expected |
|---|---|---|
| R0.1 | As `reviewer1`: **Queue** → **All physicians** → *Dr. PHYSICIAN 1A* | Only that physician's unassigned cases. `reviewer2` gets the same result and the same filter choices. |
| R0.2 | **My cases** → click a case | *Back to the list*, Request / Procedures / Review and decision / Attached document / Timeline, then the decision panel (if it is yours and undecided). |

### 4.1 Lists and detail

**Queue** = every case with no reviewer and no decision, the same list for every reviewer. **My cases** = cases assigned to you (including ones you already decided). **All cases** = every case of every reviewer, read-only. Only the reviewer a case is assigned to can decide it; everyone else can view it (detail, PDF, letters once decided).
Backend: `GET /v1/reviewer/queue`, `GET /v1/reviewer/cases` (add `?scope=all` for every case, read-only), `GET /v1/reviewer/cases/{id}` (works for any case).

**Detail card shows:** patient (name, member number, DOB), facility, physician, requester, diagnosis with description, date, **Medicare part** and place of service, **clinical note**,
**Open PDF**, procedure table. For decided cases also the decision, any reasons, the letters and whether the admin has sent them.

| # | Try this (sign in as…) | Expected |
|---|---|---|
| R1.1 | **REVIEWER-1** | **Queue (3)**: PA-1000, PA-1001, PA-1003. **My cases (1)**: PA-1002 (assigned by the admin). |
| R1.2 | **REVIEWER-2** | **Queue (3)**: PA-1000, PA-1001, PA-1003, the same as REVIEWER-1. **My cases (0)**. Nothing is hidden because of a patient. |
| R1.3 | In Swagger (`/docs`, Authorize with REVIEWER-2's token from `cd backend && .venv/bin/python -m scripts.mint_token reviewer2`) call `GET /v1/reviewer/cases/{PA-1002 id}` and then `POST …/claim` | The GET returns **200** (read-only view of REVIEWER-1's case). The claim is **409 CASE_NOT_AVAILABLE**. |
| R1.4 | **REVIEWER-3** | **Queue (3)**: PA-1000, PA-1001, PA-1003 again. Every reviewer sees every unassigned case. |
| R1.5 | REVIEWER-1 → open PA-1000 → **Open PDF** | The PDF opens (any reviewer may read any case's PDF). |
| R1.6 | REVIEWER-3 tries to open PA-1002 (assigned to REVIEWER-1, via API) | 404. Assigned work is private to its reviewer (admins excepted). |
| R1.6 | REVIEWER-3 → **All cases** → open PA-1002 (assigned to REVIEWER-1) | The details and PDF open, but there is **no decision panel**; the page says *Assigned to REVIEWER-1; you can view it but only they can decide it.* |
| R1.7 | REVIEWER-1 → **All cases** tab | All four cases of every reviewer, with their status, read-only. Opening PA-1002 shows the decision panel (it is REVIEWER-1's); opening any other case does not. `GET /v1/reviewer/cases?scope=all` returns the same list, `GET /v1/reviewer/cases` only your own. |

### 4.2 Claim

**Click:** *Claim this case* on an unassigned case. **Backend:** `POST /v1/reviewer/cases/{id}/claim` runs **one conditional UPDATE**:
`… WHERE assigned_reviewer_id IS NULL AND decision IS NULL`. If two reviewers click at the same instant, the database lets exactly one
row change, so only one wins.

**Stored:** `case_metadata.assigned_reviewer_id = you`, `assigned_by = you`, `assigned_at = now`; `audit_events` row `claimed`. Status stays `ready_for_review` in the database; the screens show it as **In review**.

| # | Try this | Expected |
|---|---|---|
| R2.1 | REVIEWER-1 claims PA-1001 | Case moves from Queue to **My cases**; the Decision panel appears. Admin portal now shows REVIEWER-1 as its reviewer. |
| R2.2 | Open two browser windows (normal + private), REVIEWER-1 in one and REVIEWER-2 in the other, both open PA-1003, click **Claim** one after the other | The first succeeds. The second shows **This case is no longer in the queue.** (409 CASE_NOT_AVAILABLE) (automated test `test_two_reviewers_racing…` proves it with real simultaneous requests). Only whoever won can decide PA-1003 later; the other reviewer can still view it. |
| R2.3 | REVIEWER-1 clicks *Claim* again on a case they already own, via API | Succeeds, no change, no second audit row (idempotent). |
| R2.4 | In the DB: `select action, actor_role from audit_events order by id desc limit 3` | A `claimed` row for REVIEWER-1. |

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

1. Lock the case row. Must be assigned to you; if not assigned at all → *Claim this case from the queue (or get it assigned) before deciding it.*; if it is assigned to **another reviewer** → 403 `CASE_ASSIGNED_TO_ANOTHER_REVIEWER` (*This case is assigned to another reviewer. Only they can decide it; ask an admin to reassign it.*). Other reviewers can still view the case, just not decide it.
2. Must be undecided; otherwise → *This case has already been decided; decisions are final.*
3. There is no patient, physician or facility check: being the assigned reviewer is the only requirement.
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
| R3.1 | REVIEWER-1: PA-1000 (claim it first) → **Affirm** → *Submit final decision*. Do the same for PA-1003 (as the reviewer who won the claim in R2.2) | Status **Affirm**, UTN shown (`UT26…`), both lines **Affirm**. Decision panel disappears. Line: *Letters are on hold until an admin approves sending them.* Both letters shown below, each with a tracking ID (`LTR-26…`). |
| R3.2 | REVIEWER-1: PA-1001 (claimed in R2.1) → **Non-affirm**: leave the line on Affirm → submit | Red: *decision=non_affirm but every procedure is affirmed. Use decision=affirm, or non-affirm at least one procedure.* |
| R3.3 | Same, set the line to **Non-affirm** and leave its reason empty | Red: *A non-affirmed procedure needs a reason.* (names the line) |
| R3.4 | Same with a reason | Status **Non-affirm**, UTN issued, the line **Non-affirm** with its reason. **Provider letter shows the reason; member letter does not.** |
| R3.5 | **Dismiss** PA-1002 (assigned to REVIEWER-1): pick *Insufficient documentation*, leave details empty | Red: *A dismissal needs a written reason; it is printed in the letters.* |
| R3.6 | Dismiss with details | Status **Dismissal**, **UTN —** (none), both letters contain the reason; no per-line decisions. |
| R3.7 | Try to decide an already-decided case (via Swagger, or a second tab with a stale panel) | 409 *This case has already been decided; decisions are final.* |
| R3.8 | Try to decide an unclaimed case via Swagger as REVIEWER-1 (do this before R2.2, while PA-1003 is still in the Queue) | 409 *Claim this case…* |
| R3.9 | Look at the audit trail in the DB: `select action, details from audit_events order by id desc limit 1` | `decided` with decision, UTN, per-line results, and both `letters` tracking IDs. |
| R3.10 | REVIEWER-2 (Swagger) calls `POST /v1/reviewer/cases/{PA-1002 id}/decision` on PA-1002, which is assigned to REVIEWER-1 (automated test `test_other_reviewers_can_view_an_assigned_case_but_only_the_owner_decides`) | **403 CASE_ASSIGNED_TO_ANOTHER_REVIEWER**; nothing changes. REVIEWER-2 can still open the case read-only. |
| R3.11 | Try in SQL: `update cases set status='affirm' where status='ready_for_review'` | Rejected by the database: *case status must match the decision recorded in case_metadata*. |
| R3.12 | Do this before R3.5. As `admin1` reassign PA-1002 to REVIEWER-2 (reason required). Then try to decide it as REVIEWER-2 and as REVIEWER-1 | REVIEWER-2 now has it under **My cases** and can decide it. REVIEWER-1 can still view it (**All cases**) but the decision panel is gone and the API returns **403 CASE_ASSIGNED_TO_ANOTHER_REVIEWER**. Reassign it back to REVIEWER-1 afterwards. |

---

## 5. Admin portal

Sign in as **ADMIN-1**. The page header says *Operations*. Seven tabs:

| Tab | What is in it |
|---|---|
| **Overview** | Four counters (waiting for assignment, letters awaiting approval, registry items to verify, total cases), reviewer workload, and a "Needs your attention" list whose rows jump to the right place |
| **Cases** | Folders (Unassigned · Open · Affirmed · Non-affirmed · Dismissed · All cases) with search by case ID, CPT code, physician and facility; click a row for the case detail (assign, send letters, audit trail) |
| **Letters & faxes** | Cases whose letters await your approval, plus the fax delivery table |
| **Registry** | Sub-tabs: Facility requests · Physician approvals · Facilities · Physicians · Needs verification · Activity (section 5.8) |
| **Members** | Every member who has a case, across every facility, with coverage, who approved them and their cases (section 6). A member with no case is not shown. |
| **Reviewers** | Every reviewer with name, username, email, open cases and Active / Inactive, plus an **Add a reviewer** form (section 5.9) |
| **Support** | Find a submission by tracking id; recent rejections; failed eligibility checks |

```mermaid
flowchart TD
  S["Sign in as an admin"] --> OV["Overview: counters, workload, attention list"]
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
  S --> MB["Members tab: members with a case, coverage, cases"]
  S --> RV["Reviewers tab: reviewer table +<br/>Add a reviewer form"]
  S --> SUP["Support tab: find by tracking id, rejections,<br/>failed eligibility checks"]
```

### 5.1 Overview: counters and reviewer workload

**Shows (Overview tab):** four counters, then each reviewer with their number of **open cases** (assigned, undecided), how many cases are **waiting for assignment**, and how many
**decision letters are awaiting your approval**. Backend: `GET /v1/admin/reviewers/workload` (counts from `case_metadata` and `letter_releases`).

| # | Expected |
|---|---|
| A1.1 | Right after `make seed` (no cases): **0** waiting for assignment, **0** letters awaiting approval, **5** registry items to verify (PHYSICIAN-1C, PHYSICIAN-2B, MEMBER-1C, MEMBER-2B, MEMBER-2C), **0** cases. After the four cases of section 2.6 are created: **4** waiting for assignment, **4** cases. Workload: every reviewer **0 open** until you assign PA-1002 to REVIEWER-1 (then REVIEWER-1 **1 open**). Clicking a row in *Needs your attention* jumps to the filtered Cases tab or the Registry. |

### 5.2 Cases: folders, search, CPT filter and the details page

The **Cases** tab is organised into **folders** (sub-tabs, each with a live count):

| Folder | What is in it |
|---|---|
| **Unassigned** | *Ready for review* and no reviewer yet. This is where every new case starts. |
| **Open** | Shown as **In review**: a reviewer has it (assigned by you, or claimed from the queue) and has not decided it yet. |
| **Affirmed** · **Non-affirmed** · **Dismissed** | The closed cases, one folder per final decision. |
| **All cases** | The superset of the five folders above. |

A case moves **Unassigned → Open → (Affirmed | Non-affirmed | Dismissed)** by itself as it is assigned and decided. Above the table: **search by case number** (`PA-1001`, `pa-1001`, `PA1001`, just `1001`, or part of it such as `100`, which finds every case number containing it), a **CPT code** dropdown (every code on any case, with how many cases use it; a case matches if *any* of its lines has the code), **physician**, **facility**, and (on closed folders) *Letters awaiting approval*.
The tab counts follow the filters, so they always match the list.
Clicking a case replaces the list with the **details page**: everything in the provider view plus *assigned by*, the assign / reassign card, the letters panel, both letters, the **audit trail** and the **eligibility evidence** from the wizard.

| # | Try this | Expected |
|---|---|---|
| A2.1 | **Cases** right after the four cases of section 2.6 are created | Opens on **Unassigned (4)**: PA-1000 to PA-1003. Open, Affirmed, Non-affirmed and Dismissed show **0**; All cases **4**. |
| A2.2 | Open each folder | Each lists exactly its cases. *All cases* shows all four. |
| A2.3 | Search `1001`, `PA-1001`, `PA1001`, then `pa-1001` | Exactly PA-1001 each time. Now search `100`: every case number that contains it (PA-1000, PA-1001, PA-1002 ...). Case number search matches part of the number; names and submission IDs are only searched by text. Clear the box to return. |
| A2.4 | **CPT code** → `64483` (in *All cases*) | Only the cases with a 64483 line (PA-1000 and PA-1001). The tab counts change to match. Choose `64484`: PA-1000 (an *additional* line counts too). Clear the filter. |
| A2.5 | **Unassigned** → click PA-1002 → assign to *REVIEWER-1* with a reason (`balance load`) → **All cases** (back link) | PA-1002 is no longer in **Unassigned** (now 3) and is in **Open** (1) with REVIEWER-1 as reviewer. |
| A2.6 | Have the reviewer decide the open cases (R3.x), then look at the folders | Each case leaves **Open** / **Unassigned** and appears in Affirmed / Non-affirmed / Dismissed according to the decision. When all four are decided: **Affirmed (2)**, **Non-affirmed (1)**, **Dismissed (1)**, All cases **4**. |
| A2.7 | **Letters awaiting approval** (in a closed folder) | Only decided cases whose letters have not been sent yet (for example PA-1001 in *Non-affirmed* until you send it). |
| A2.8 | **All facilities** → *FACILITY-2*; then **All physicians** → *Dr. PHYSICIAN 1A* | The list narrows each time; the folder counts narrow with it. |
| A2.9 | Click **PA-1000** | The details page with **Created by**, **Reviewed by**, **Final decision**, UTN, the PDF, the timeline, the letters sent, **Audit trail** and **Eligibility evidence**. **All cases** goes back. |

**List columns:** Case, Patient, Physician, Procedures, Service date, Status, UTN, **Submitted by** (provider user + facility), **Reviewer**, **Letters** (— / Awaiting approval / Sent).

More list checks (any folder, any filters):

| # | Try this | Expected |
|---|---|---|
| A2.10 | **All cases**: look at the UTN column | Filled for the affirmed and non-affirmed cases only; PA-1002 (dismissal) shows `—`. |
| A2.11 | **All cases**, search `2A, MEMBER` | The cases of MEMBER 2A (PA-1001, PA-1003): patient names are matched too, not only case IDs. |
| A2.12 | Copy PA-1000's UTN into the search box | Exactly that case (admins may search by UTN). |
| A2.13 | **Submitted by** column | e.g. *FACILITY-1 front desk · FACILITY-1*: the provider who created each case. |

### 5.3 Case detail and assignment

**Detail shows:** submitted by, physician, requester, patient, diagnosis, service date, assigned reviewer, **Open PDF**, procedure table (with decisions and reasons), then (if decided) the letter panel, both letters and the audit trail.

**Assign / Reassign** (undecided cases only): choose a reviewer (each shows their open count), type a **reason**, click the button. Backend `POST /v1/admin/cases/{id}/assign`: lock the case; reject if decided;
reviewer must be an active reviewer; reject if already theirs (any other active reviewer is allowed, with no patient check); update `case_metadata.assigned_reviewer_id/assigned_by/assigned_at`; audit `assigned`
(first time) or `reassigned` (with from/to reviewer and your reason).

| # | Try this | Expected |
|---|---|---|
| A3.1 | PA-1002 → Assign to **REVIEWER-1**, reason "balance load" (skip if done in A2.5) | Reviewer column shows REVIEWER-1; REVIEWER-1's *My cases* now has it; it left everyone's Queue. Audit trail: `assigned`. |
| A3.2 | PA-1002 → **Reassign** to REVIEWER-3 with a reason, then back to REVIEWER-1 | Allowed (before a decision); each move leaves the previous reviewer's list. Audit: `reassigned` with from/to. |
| A3.3 | PA-1002 → **Reassign** to **REVIEWER-2** with a reason | Allowed: any active reviewer can be assigned any case. REVIEWER-1 can still view PA-1002 but can no longer decide it; REVIEWER-2 now can (see R3.12). Reassign back to REVIEWER-1 afterwards. |
| A3.4 | Assign a case to the reviewer it already has | Red: *The case is already assigned to this reviewer.* |
| A3.5 | Leave the reason empty | Button disabled. (API returns 422 if forced.) |
| A3.6 | Open a decided case (PA-1000) | No assign controls (decisions are final; reassignment is only allowed before a decision). |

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
| A4.1 | Open **PA-1000** (affirmed by REVIEWER-1) | Yellow panel *Letters are ready and on hold*. Provider letter and Member letter shown (tracking IDs differ). |
| A4.2 | **Before** sending: sign in as *FACILITY-1 front desk* and open PA-1000 | The provider sees **Ready for review**, no UTN, no letter. Letter download is 404. |
| A4.3 | Type note "Reviewed; OK to send" → **Send letters** | Panel turns green: *Letters sent by ADMIN-1 on …*. The provider letter's fax badge starts as *Fax queued* and flips to **Faxed to 212-555-0111** within a second or two (the send runs right after the click; re-open the case or reload the *Letter faxes* card to see it). A second click answers *already sent*. |
| A4.4 | Sign in as FACILITY-1 front desk | PA-1000 now shows **Affirm**, UTN, per-procedure results, the letter, **Download PDF**. |
| A4.5 | Release PA-1001 and look at its letters in the admin case detail | The provider letter shows the per-line reason; the member letter states the outcome per procedure **without** reasons and mentions appeal rights. |
| A4.6 | Check `backend/storage/outbox/fax/` | A `LTR-26….pdf` (cover sheet addressed to Dr. PHYSICIAN 1A, NPI `2000000119`, fax `212-555-0111`, then the letter) and a `.json` receipt. |
| A4.7 | Audit trail of PA-1000 | Last row `letters_released` by ADMIN-1 with the note and both tracking IDs. |
| A4.8 | Try releasing again (Swagger) | 409 *The letters for this case were already sent.* |
| A4.9 | Try releasing an undecided case (Swagger) | 409 *The case has not been decided yet, so there are no letters to send.* |
| A4.10 | Sign in as **REVIEWER-1**, try the release endpoint in Swagger | 403. Reviewers cannot approve their own decisions. |

### 5.5 Audit trail (bottom of the case detail)

Every state change writes one row: **when, who (name and role), what, details**. Backend: `GET /v1/admin/cases/{id}/audit-trail`. The table is **append-only**: the database blocks update,
delete and truncate.

The **What** column shows the action and the status change: `claimed` and `assigned` read *Ready for review → In review*, `reassigned` reads *In review → In review*, and a decision reads *Ready for review → Affirm* (or Non-affirm, Dismissal).

| Action | Written when | Details include |
|---|---|---|
| `created` | provider creates the case | case number, number of procedures |
| `claimed` | reviewer claims | assigned to |
| `assigned` / `reassigned` | admin assigns | from, to, reason |
| `decided` | reviewer decides | decision, UTN, per-line results, dismissal reason code, both letter tracking IDs |
| `letters_released` | admin sends letters | both letter tracking IDs, note |

| # | Try this | Expected |
|---|---|---|
| A5.1 | Open PA-1000 | `created` (FACILITY-1 front desk, provider_office) → `claimed` (REVIEWER-1, reviewer) → `decided` (REVIEWER-1) → `letters_released` (ADMIN-1), in time order. For PA-1002 the second row is `assigned` by ADMIN-1 instead of `claimed`, with `reassigned` rows if you did A3.2. |
| A5.2 | Try `update audit_events set actor_role='admin'` in psql | Fails: *audit_events is append-only*. |

### 5.6 Letter faxes to physicians

**Table:** Letter (tracking ID), Case, Physician (NPI), Fax number, Status (sent / queued / failed), Detail (sent time, error or attempts). Button **Send pending faxes now**.
Backend: `GET /v1/admin/deliveries`, `POST /v1/admin/deliveries/dispatch`.

**How sending works:** the release *queues* the fax in `letter_deliveries`. A dispatcher then sends it (automatically right after the release commits, or whenever you click the button, or
`make dispatch`). It claims rows with `FOR UPDATE SKIP LOCKED` so two dispatchers never send the same fax twice. Failures are recorded (`attempts`, `last_error`) and retried up to 5 times. A
`sent` row can never change. **The fax sender is simulated** (writes the PDF to `backend/storage/outbox/fax/`); a real provider would replace one class.

| # | Try this | Expected |
|---|---|---|
| A6.1 | Open the card after releasing PA-1000, PA-1001, PA-1002 and PA-1003 | PA-1000 **sent** (Dr. PHYSICIAN 1A, 212-555-0111); PA-1002 **sent** (Dr. PHYSICIAN 1B); PA-1001 **sent** (Dr. PHYSICIAN 2A); PA-1003 **failed**: *NO_FAX_NUMBER: the physician has no fax number on file* (Dr. PHYSICIAN 2C). A failure is shown, never silent. |
| A6.2 | Click **Send pending faxes now** | *Attempted 0: 0 sent, 0 failed.* (PA-1003 is not retried until a fax number exists; sent faxes are never resent). |
| A6.3 | Release another decided case after A4.3 | It appears as **sent** with the physician's number. |
| A6.4 | Give Dr. PHYSICIAN 2C a number: `update physicians set fax_number='808-555-0150' where last_name='2C'` then click **Send pending faxes now** | PA-1003 stays failed: a missing-number delivery has no destination stored (it is immutable). This documents a known limit: resending needs a new delivery (see section 12). |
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
| **Needs verification** | Approved physicians / facilities with no approved enrollment in force and members who have a case but no coverage in force (for example the seeded PHYSICIAN-1C). **Record enrollment / Record coverage**. A member with no case is never listed. |
| **Activity** | Append-only registry audit: when, who, what, which facility. No patient names. Public applicants show as *Applicant (public form)*. |

**Backend:** `POST /v1/public/facility-requests` (the only call that needs no sign-in; it only creates a request), `GET /v1/admin/facility-requests`, `POST .../facility-requests/{id}/approve|reject`, `GET /v1/admin/facilities/{id}` (everything about one facility), `GET /v1/admin/physician-approvals`, `POST /v1/admin/facilities/{fid}/physicians/{pid}/approve` and `/reject` (reason), `GET/POST /v1/admin/facilities`, `POST .../facilities/{id}/physicians` (+ `/link`), `POST .../facilities/{id}/members`,
`POST /v1/admin/enrollments`, `POST .../members/{id}/coverages`, `GET /v1/admin/verification-queue`, `GET /v1/admin/registry-events`, `GET /v1/admin/physicians`, `GET /v1/admin/members`.
Admin cannot approve before the facility has (the server answers `INVALID_APPROVAL_STATE`).

| # | Try this | Expected |
|---|---|---|
| A9.1 | After P6.3: sign in as **ADMIN-1** → **Registry** → **Physician approvals** | The tab badge shows 1. A card *Dr. Ana Delgado · FACILITY-1* with a table of Part A and Part B (Medicare IDs, status **pending**) and *approved by facility: FACILITY-1 front desk*. |
| A9.2 | Click **Approve physician** | Toast; the card disappears. Her enrollments become *approved* (see the **Physicians** sub-tab: Part A, Part B badges). Now do P6.5. |
| A9.3 | Make another request from the provider portal (P6.1 with a different NPI, then Approve), then **Reject** → type `Medicare ID does not match` → **Confirm rejection** | Toast. As FACILITY-1: the row shows **Rejected** with the reason, and the physician is refused in New request. |
| A9.4 | **Needs verification** | Seeded PHYSICIAN-1C (enrollment pending) and PHYSICIAN-2B (expired), each with a **Record enrollment** button. A physician still moving through approval is **not** listed here. Members are not listed either unless they have a case: MEMBER-1C, MEMBER-2B and MEMBER-2C have none. |
| A9.5 | Click **Record enrollment** on PHYSICIAN-1C → Part B, Medicare ID `PB900002`, status approved → **Record enrollment** | Toast; the physician leaves the queue; FACILITY-1 can now use PHYSICIAN-1C for a Part B case (the original "not verified" demo). |
| A9.6 | **Facilities** → *Register a new provider* (direct): *Provider name* `Maple Grove Orthopedics`, **Test NPI**, *First staff login* `Maple front desk`, username `maple.frontdesk`, a password, Part B ticked → **Register provider** | Toast *…registered. Maple front desk can sign in with the username "maple.frontdesk".* The provider is in the table with **Part B**. The facility appears in the provider portal's picker; its staff sign in with that username and password. |
| A9.7 | Register the same NPI again; an NPI like `1234567890` | `NPI_ALREADY_REGISTERED` (409) / *not a valid NPI*; messages appear under the field. |
| A9.8 | **Physicians** → *Add a physician* to **FACILITY-2**, tick *Also record a verified Medicare enrollment* | The physician is approved at once (admin skips the approval chain) and shows **Part B** and `Practises at: FACILITY-2`. |
| A9.9 | **Link an existing physician by NPI**: FACILITY-1 + `2000000218` (PHYSICIAN-2A) | Toast; PHYSICIAN-2A practises at FACILITY-2 **and** FACILITY-1; FACILITY-1 can now use them in step 1 (before: *is not part of FACILITY-1…*). |
| A9.10 | **Members tab** → *Add a member*: `1C34A56EH78`, MEMBER, 1A, `1948-03-14` to **FACILITY-2** | 200: linked, not duplicated. With date of birth `1948-03-15` it is refused: *exists but the name or date of birth does not match our record*. |
| A9.11 | **Activity** | Newest first: *physician added*, *physician facility approved*, *physician approved* / *rejected*, *member added*, *facility registered*, *enrollment added*, *coverage added*, each with the actor and facility, no patient names. |
| A9.12 | Try `UPDATE registry_events SET actor_role='x'` in psql | Fails: *registry_events is append-only*. |
| A10.1 | After P0.4: **Registry → Facility requests** | The tab badge shows 1. A card *Maple Grove Orthopedics* with NPI, type, state, time zone, first login `Maple front desk` and a table with *Part B · FB900001*. Click **Approve facility** → toast *… Maple front desk can now sign in as "maple.frontdesk".* The card disappears and **Facilities** now lists it with **Part B**. |
| A10.2 | Make another request (P0.4 with a new NPI), then **Reject** → `NPI not found` → **Confirm rejection** | Toast. The facility never appears anywhere; the **Activity** tab shows *facility requested* then *facility request rejected*. |
| A10.3 | Submit the same NPI twice, or an existing facility's NPI (`1000000012`) | *A provider or an open request with this NPI already exists…* (deliberately vague: the form is public). A bad NPI or no Medicare ID is refused with messages under the fields. |
| A10.4 | **Facilities** → click **FACILITY-1** (before adding anyone to it) | A detail card: 3 physicians (PHYSICIAN-1A *Part A and Part B*, 1B *Part A*, 1C *Awaiting verification*) and no members yet (a member shows here only once they have a case at this facility). Click **FACILITY-2** instead: only its people. Admin is the only role that can read this (facility staff get **403** from `GET /v1/admin/facilities/{id}`). |

### 5.9 The Reviewers tab: adding reviewers

The **Reviewers** tab sits between **Members** and **Support**. It shows a table of every reviewer (**Name**, **Username**, **Email**, **Open cases**, **Active / Inactive**) and an **Add a reviewer** form with **Name**, **Username**, **Email (optional)** and **Password**. The username is 3-30 characters: lower-case letters, digits, dot, dash or underscore. The password needs 8 or more characters with at least one letter and one digit. **Deactivating a reviewer is not built yet.**

**Backend:** `GET /v1/admin/reviewers` and `POST /v1/admin/reviewers` (201), admin only (403 for providers and reviewers). A username already used gives 409 `USERNAME_UNAVAILABLE`, an email already used gives 409 `EMAIL_UNAVAILABLE`, bad fields give 422 with a message per field. The addition is written to the registry log as `reviewer_added` (the password is never logged).

| # | Try this | Expected |
|---|---|---|
| A11.1 | **Admin → Reviewers** | A table with REVIEWER-1, REVIEWER-2 and REVIEWER-3: usernames `reviewer1`..`reviewer3`, emails `reviewer1@demo.com`..`reviewer3@demo.com`, open cases, **Active**. |
| A11.2 | **Add a reviewer**: Name `REVIEWER-4`, Username `reviewer4`, Email `reviewer4@demo.com`, Password `Passw0rd1` → submit | A success toast; REVIEWER-4 appears in the table with 0 open cases and **Active**. The form is cleared. |
| A11.3 | Add another with the same username `reviewer4` and a different email | Refused under the Username field: the username is already used (409 `USERNAME_UNAVAILABLE`). Nothing is created. |
| A11.4 | Add another with a new username `reviewer5` and the email `Reviewer4@Demo.com` | Refused under the Email field (409 `EMAIL_UNAVAILABLE`): the check ignores letter case. |
| A11.5 | Add one with the password `password` (no digit), then `abc1` (too short) | Refused with a message under the Password field (422). A username like `Bad Name` or `ab` is also refused under the Username field. |
| A11.6 | Sign out. **Reviewer portal** → `reviewer4@demo.com` / `Passw0rd1` (then again with `reviewer4`) | Signs in as REVIEWER-4 straight away with either form; the Queue is empty or shows the unassigned cases. |
| A11.7 | As `admin1` open a case's detail and look at the **Assign to** list; assign a case to REVIEWER-4 with a reason | REVIEWER-4 is in the list. After assigning, **Overview → Reviewer workload** shows REVIEWER-4 with **1** open case, and so does the Reviewers tab. |
| A11.8 | **Registry → Activity** | A `reviewer_added` row for `reviewer4` with who added it and when; no password anywhere. |
| A11.9 | A provider or reviewer token on `GET /v1/admin/reviewers` in Swagger | 403. |

Run these last (or `make reset` afterwards): the extra reviewer changes the workload and "Assign to" lists used by other sections.

---

## 6. Members (inside the admin portal)

There is **no separate member portal**. Admins hold the cumulative picture, so the member details live in the admin portal: **Admin → Members**. **Admins only see a member once a case exists for them.** A member a facility adds, or runs an eligibility check on, stays known to that facility alone until a case is created.

```mermaid
flowchart TD
  M["Admin: Members tab"] --> L["Members who have a case, every facility<br/>search by name or MBI"]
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
| M1 | **Admin → Members** (right after `make seed`, before any case exists) | An empty list: the demo members have no case yet, so admins are not shown any of them. |
| M1b | After the cases in section 2.6 exist, open **Admin → Members** again | Only members who have a case are listed (for example MEMBER 1A and MEMBER 2A), each with their facility and coverage badge. Search narrows the list. |
| M2 | Click **MEMBER 1A** | A card with the **Coverage** (plan and dates), **Facilities that have this member** (FACILITY-1) and the **Cases** list: PA-1000. |
| M3 | Click **MEMBER 2A** | FACILITY-2 and the cases PA-1001 and PA-1003. Admin always sees the true status (PA-1001 *non-affirm* even while its letters are held); the provider sees *ready for review* until the letters are sent (A4.2). |
| M4 | Search for **MEMBER 1C** (no coverage, so no case can exist) | Not listed, and **Registry → Needs verification** does not list them either: admins only see a member who has a case. FACILITY-1's own Members tab still shows MEMBER 1C. |
| M5 | **Add a member** (right-hand form): facility **FACILITY-2**, **Test ID**, a name and date of birth, *Also record verified coverage* ticked | Created (201), but the member is **not** in the admin list yet: it appears only once a case exists for them. Entering an existing MBI with the **same name and DOB** links instead (200); a different DOB is refused. |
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
| Case number | `PA-1000` | case creation | everywhere |
| **UTN** (Unique Tracking Number) | `UT26` + 10 digits (14 chars) | affirm / non-affirm only | provider + member letters, case tables |
| **Letter tracking ID** | `LTR-26` + 8 digits (14 chars) | each letter, at decision | top of the letter, PDF, fax cover sheet, audit |
| UI/API **tracking id** (UUID) | `X-Tracking-Id` header | every API call | error boxes, `submission_attempts`, audit rows |

Letter wording (generated text; the names below are the demo cast, the wording is the real template). Provider letter for a non-affirm, such as PA-1001:

```
Letter tracking ID: LTR-26XXXXXXXX
To: REQUESTER-2A, FACILITY-2
Re: Prior authorization case PA-1001 for MEMBER 2A (member 4F67G89HJ01)
Rendering physician: Dr. PHYSICIAN 2A    Date of service: <the date you chose>
Your prior authorization request has been NON-AFFIRMED.
Unique Tracking Number (UTN): UT26XXXXXXXXXX
Decision by procedure:
  1. 64483 - Epidural steroid injection through the nerve opening, lumbar/sacral, first level (units: 1): NON-AFFIRMED
       Reason: <the reason the reviewer typed>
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
| **Time zones** | "Date of service not in the past" uses *today in the facility's own time zone*, so a Honolulu office (FACILITY-2) is not judged by Eastern or UTC time | Automated test `test_today_is_judged_in_the_facilitys_own_timezone` fixes a moment where Hawaii is still on Nov 25 while the US east coast is already Nov 26 |
| **The diagnosis must suit the primary CPT** | UI dropdown shows only paired ICD-10s; the server refuses any other (`DIAGNOSIS_NOT_VALID_FOR_PROCEDURE`) | P3.12-P3.17 |
| **No duplicate or overlapping cases** | Same facility + physician + member + CPT: refused while an earlier case is ready for review; after a decision (affirm or non-affirm) refused for 15 days counted from the day it was created (day 16 is allowed); dismissals never block; a per-combination database lock makes it race-proof | P5.x; `backend/tests/test_concurrency.py` |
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
- [ ] **P3.19-P3.24** Extended fields: priority + SLA (standard 3 days, expedited 2), request type, end date, unit limit, modifier, internal-only review fields
- [ ] **A2.1-A2.2** Admin folders and counts (Unassigned, Open, Affirmed, Non-affirmed, Dismissed, All)
- [ ] **A2.3-A2.4** Search by case ID and filter by CPT code
- [ ] **A2.5-A2.7** Cases move between folders; letters-awaiting filter
- [ ] **A2.8-A2.9** Admin filters (facility, physician) and the full details page
- [ ] **S1-S3** Credentials required; wrong portal refused; session stored
- [ ] **S4-S6** Back cannot switch accounts; sign-out clears and revokes
- [ ] **S7-S8** Facility isolation at sign-in; reviewer accounts; lockout
- [ ] **S9-S12** Sign in with the email on every portal; email letter case ignored; wrong password with the email; lock counted across username and email
- [ ] **P0.1-P0.3** Facility picker; only that facility is visible; no switching, only Sign out
- [ ] **P0.4-P0.5** Request a new facility: nothing exists until the admin approves
- [ ] **P1.1** Happy path: Part B case with PHYSICIAN-1A
- [ ] **P1.2** Happy path: Part A case with PHYSICIAN-1A (hospital outpatient)
- [ ] **P1.3-P1.4** Part B case with a Part A-only physician refused (Part A accepted); pending enrollment refused
- [ ] **P1.5-P1.6** A physician of another facility is refused in both directions (PHYSICIAN-2A at FACILITY-1, PHYSICIAN-1A at FACILITY-2), nothing revealed
- [ ] **P1.7** Part B-only facility (FACILITY-2) refuses a Part A case
- [ ] **P1.8-P1.9** Expired enrollment refused; a physician with no fax number is still eligible
- [ ] **P1.10-P1.13** Bad physician NPI, unknown physician, another facility's NPI, bad facility NPI
- [ ] **P1.14-P1.15** Date picker blocks back dates and dates beyond 12 months; typed back date disables the check; today accepted
- [ ] **P1.16** Place of service list follows the Medicare part
- [ ] **P1.17** Editing anything after a passing check voids it (Next disabled until re-checked)
- [ ] **P1.18** Failed checks are stored with their part
- [ ] **P2.1** Happy-path member (MEMBER 1A)
- [ ] **P2.2-P2.4** Wrong DOB / unknown number / other facility's patient: identical message
- [ ] **P2.5-P2.6** No coverage / expired coverage
- [ ] **P2.7-P2.8** Coverage end date inclusive (the end date yes, the next day no)
- [ ] **P2.9** Coverage not yet started, then started
- [ ] **P2.10** Re-running step 1 clears step 2
- [ ] **P2.11** Editing any member field after a passing check voids it (Next disabled until re-checked)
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
- [ ] **P5.4-P5.6** After a decision: refused from the earlier case's creation day through creation day + 15 (whatever the new date of service), allowed again on day 16
- [ ] **P5.7** A decided case with held letters blocks but does not reveal its outcome
- [ ] **P5.8-P5.10** Different member / different physician / different facility are not blocked
- [ ] **P5.11** A dismissed case does not block (the new case is a fresh Initial case)
- [ ] **P5.12-P5.15** Precheck endpoint, server enforcement without the UI, the window after your own decision, a visible non-affirm points to the resubmission route
- [ ] **P7.1-P7.2** Resubmission happy path: UTN lookup fills physician and a pre-filled, editable date of service (earliest: the day after the challenged case was created; a later date can be chosen); the case shows *resubmission of PA-…*
- [ ] **P7.3** A resubmission may have a date of service in the past
- [ ] **P7.4-P7.6** Wrong date of service, physician or member refused with a specific code
- [ ] **P7.7** Unknown, unsent, affirmed or another facility's UTN all give the same "not found"
- [ ] **P7.8** UTN usable through 15 days after the challenged case was created, refused from day 16
- [ ] **P7.9-P7.10** One challenge per UTN; a second challenge uses the first resubmission's UTN
- [ ] **P7.11-P7.12** Request type and UTN must agree; lookup endpoint
- [ ] **P4.1-P4.6** Cases list, detail, held vs released view, letter + PDF download, facility-level sharing, isolation between facilities

- [ ] **P6.1-P6.5** Physician request: Part A/B details, facility approval, admin approval, then usable in the wizard
- [ ] **P6.6-P6.7b** Member added with coverage, approved by the facility or a physician, usable at once (no admin)
- [ ] **P6.8-P6.10** Duplicates refused without leaking; field-level validation
- [ ] **P6.11-P6.12** Own facility only; members and reviewers cannot add or approve anyone

### Reviewer portal
- [ ] **R1.1** REVIEWER-1: Queue 3, My cases 1
- [ ] **R1.2-R1.4** Every reviewer sees every unassigned case; another reviewer's case is viewable (200) but not claimable (409)
- [ ] **R1.5-R1.7** PDF opens; All cases tab is read-only; decision panel only for the assigned reviewer
- [ ] **R2.1** Claim moves a case to My cases
- [ ] **R2.2** Two reviewers race: exactly one wins
- [ ] **R2.3-R2.4** Re-claim is a no-op; audit row written
- [ ] **R3.1** Affirm: UTN + two held letters
- [ ] **R3.2-R3.4** Non-affirm validations and success; reasons on provider letter only
- [ ] **R3.5-R3.6** Dismissal validations and success; no UTN
- [ ] **R3.7-R3.8** Final decisions; must claim first
- [ ] **R3.9-R3.11** Audit row, other reviewer's decision attempt refused (403), DB refuses forged status
- [ ] **R3.12** Admin reassignment flips who can decide

### Admin portal
- [ ] **A1.1** Workload numbers
- [ ] **A2.1-A2.7** Table, filters, search, UTN search, Submitted by
- [ ] **A3.1-A3.6** Assign, reassign to any reviewer, same reviewer refused, reason required, decided cases not reassignable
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
- [ ] **A11.1-A11.8** Reviewers tab: list, add a reviewer, duplicate username / email refused, weak password refused, new reviewer signs in with the email, is assigned a case, shows in the workload card, registry log

### Members (admin)
- [ ] **M1-M5** Members with a case only: coverage, approvers and cases; none shown before a case exists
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
| `users` | identity | Everyone who can sign in (role: member / provider_office / reviewer / admin). New column `email` (optional, stored lower case, unique, shape-checked; migration 0016) | seed; admin Reviewers tab |
| `facilities` | dimension | Provider organisation: name, NPI, type, state, **time zone** | seed |
| `office_staff` | link | Which facility a provider user belongs to | seed |
| `physicians` | dimension | Name, NPI, specialty, state, **fax number** | seed |
| `facility_physicians` | link | Which physicians practise at which facility | seed |
| `provider_enrollments` | dimension | Medicare **Part A / Part B** enrollment of a facility or a physician: status, MAC, dates | seed |
| `requesters` | dimension | Staff contacts at a facility ("who is requesting") | seed |
| `members` | dimension | Patient: member number, name, date of birth, **gender and address** | seed |
| `coverages` | dimension | Coverage periods per member (plan, start, end) | seed |
| `facility_patients` | link | Which patients a facility may submit for | seed |
| `procedure_codes` | dimension | CPT/HCPCS: description, requires prior auth?, **own unit limit and LCD guideline id** (where known) | seed |
| `diagnosis_codes` | dimension | ICD-10 and description | seed |
| `procedure_diagnosis_pairs` | dimension | Which diagnoses are accepted for which CPT/HCPCS: drives the dropdown **and** a server rule | seed |
| `eligibility_checks` | evidence | Result of wizard step 1 (with the chosen **Medicare part**) and step 2 (kept even when failed); usable by exactly one case | steps 1, 2 |
| `documents` | evidence | Uploaded PDF metadata (hash, size, storage key) | step 4 |
| **`cases`** | **fact (thin)** | Unique id, **case number, case name, status, UTN**, plus the extended case fields: **case type, request type (Initial / Resubmission, a resubmission linked to the non-affirmed case it challenges), priority, due date (SLA: standard 3 days, expedited 2, low 14), claim id, created via, service end date** | create, decision |
| **`case_metadata`** | **fact** | **One FK to every dimension** plus the **readable values behind them, stored on the row** (case number, facility and physician NPI and name, their Medicare IDs, member MBI and name, requester, who submitted it, the PDF's file name; filled in by the database on insert and immutable), **Medicare part**, evidence, assignment, decision, UTN, who/when, plus the extended metadata fields: **place-of-service code (generated), in-review time, updated at / by, version** | create, claim/assign, decision |
| **`case_overview`** | **view (read-only)** | One readable row per case for anyone looking at the database directly: case number, status, request type, the case it challenges, priority, UTN, submission ID, facility and physician NPI and name, the member's MBI and name, diagnosis, Medicare part, place and date of service, requester, who submitted it, the PDF name, assigned reviewer, decided by, decision and the key timestamps. `SELECT * FROM case_overview;` |
| `case_procedures` | fact lines | Primary + additional CPT/HCPCS, units, **modifier**, per-line decision, reason and **decision date** | create, decision |
| `letters` | output | Provider and member letter text + **tracking ID**; immutable | decision |
| `letter_releases` | control | Admin approval to send a case's letters (who, when, note); append-only | Send letters |
| `letter_deliveries` | outbox | Fax delivery of the provider letter: NPI, fax number, status, attempts, error | Send letters, dispatcher |
| `audit_events` | audit | Append-only history: created / claimed / assigned / reassigned / decided / letters_released | every state change |
| `facility_physicians` (approval columns) | dimension link | `approval_status` (`awaiting_facility`, `awaiting_admin`, `approved`, `rejected`), who requested, who approved at the facility, who decided, when, rejection reason. Only `approved` links may be used on a case (DB-enforced) | physician requests |
| `facility_patients` (approval columns) | dimension link | `approved_by_kind` (`facility` / `physician`), `approved_by_physician_id` (must be a physician of the same facility), `approved_by_user_id`, `approved_at` | member adds |
| `users` (sign-in columns) | identity | `username` (unique), `email` (unique, lower case, optional), `password_hash` (scrypt, never returned by any endpoint), `failed_logins`, `locked_until`, `token_version` (sign-out increments it) | sign-in / sign-out |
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
| | `POST /v1/provider/resubmission/lookup` (body: `utn`) | Resubmission: previous case number, physician, member, `earliest_date_of_service`, `valid_until`, `problems` (422 if the UTN cannot be resubmitted) |
| | `POST /v1/provider/eligibility/provider` | Step 1 (body: `facility_npi`, `physician_npi`, **`part_type` A/B**, `place_of_service`, `date_of_service`, optional `previous_utn` for a resubmission) |
| | `POST /v1/provider/eligibility/member` | Step 2 |
| | `POST /v1/provider/documents` | Step 4 upload (multipart `file`) |
| | `POST /v1/provider/cases` | Create the case (`Idempotency-Key` header supported; `request_type` `Initial` (default) or `Resubmission` with `previous_utn`) |
| | `GET /v1/provider/cases` · `/cases/{id}` · `/cases/{id}/letter/download` | List, detail, letter PDF (after release) |
| Reviewer | `GET /v1/reviewer/queue` · `/cases` (`?scope=all` for every case, read-only) · `/cases/{id}` (any case) | Lists and detail |
| | `POST /v1/reviewer/cases/{id}/claim` | Atomic claim |
| | `POST /v1/reviewer/cases/{id}/decision` | Affirm / non-affirm / dismissal |
| Admin | `GET /v1/admin/cases` (filters `status, reviewer_id, facility_id, unassigned, letters_pending, q`) · `/cases/{id}` | Everything |
| | `POST /v1/admin/cases/{id}/assign` | Assign / reassign (reason required) |
| | `POST /v1/admin/cases/{id}/letters/release` | **Send letters** |
| | `GET /v1/admin/cases/{id}/audit-trail` | Who/what/when |
| | `GET /v1/admin/cases/{id}/letters/{provider\|member}/download` | Either letter as PDF |
| | `GET /v1/admin/deliveries` · `POST /v1/admin/deliveries/dispatch` | Fax status; send now |
| | `GET /v1/admin/submission-attempts` · `/eligibility-checks` · `/reviewers/workload` | Support + workload |
| Admin (reviewers) | `GET /v1/admin/reviewers` · `POST /v1/admin/reviewers` (201) | List reviewers (name, username, email, open cases, active); add one. Admin only (403 otherwise). A used username or email gives 409 `USERNAME_UNAVAILABLE` / `EMAIL_UNAVAILABLE`; bad fields give 422 |
| Provider (registry) | `GET/POST /v1/provider/members` · `GET/POST /v1/provider/physicians` · `POST /v1/provider/physicians/{id}/approve` | Your facility's people. A physician request carries Part A/B details and needs facility then admin approval; a member carries coverage and an approver (facility or physician) |
| Admin (registry) | `GET /v1/admin/facility-requests` · `POST .../facility-requests/{id}/approve\|reject` · `GET /v1/admin/facilities/{id}` · `GET /v1/admin/members/{id}` · `GET /v1/admin/physician-approvals` · `POST .../facilities/{fid}/physicians/{pid}/approve\|reject` · `GET/POST /v1/admin/facilities` · `POST .../facilities/{id}/physicians` (+ `/link`) · `POST .../facilities/{id}/members` · `POST /v1/admin/enrollments` · `POST .../members/{id}/coverages` · `GET /v1/admin/verification-queue` · `GET /v1/admin/registry-events` · `GET /v1/admin/physicians` · `GET /v1/admin/members` | Register providers; add / link people anywhere; record enrollment and coverage; the verification queue and audit |
| Member | `GET /v1/member/cases` · `/cases/{id}` · `/cases/{id}/letter/download` | Own cases and letter |
| Shared | `GET /v1/documents/{id}/content` | PDF (only if you may see its case) |
| Sign in | `POST /v1/auth/login` (username, password, portal, facility) · `GET /v1/auth/me` · `POST /v1/auth/logout` | Real sign-in. The `username` field accepts the username **or** the email address (email not case sensitive). `me` returns the user's `email`. Logout revokes every token of that account |
| Public | `POST /v1/public/facility-requests` · `GET /v1/public/facilities` | Ask to join as a facility (creates a request only); the facility picker (names only) |
| Dev only | `GET /dev/demo-accounts` | Local installs: lists the demo usernames and shared password. It cannot mint a token |

Error codes and their fixes appear in the red error boxes in the UI and in every error response (`code`, `message`, `fix`, `tracking_id`).

---

## 12. Automated tests, reset and troubleshooting

`make test` runs **430 tests** in about 15 seconds against a throwaway database built by the real migrations (so triggers and CHECKs are tested too).

| File | Tests | What it proves |
|---|---|---|
| `test_eligibility.py` | 25 | Step 1 and 2: NPIs, enrollment status, coverage boundaries, time zones, stored checks |
| `test_parts_and_affiliation.py` | 26 | **Physician must be part of the facility** (both directions, nothing leaked), **Part A / Part B specific providers**, place must suit the part, part stored on the case, database refuses a mismatched case |
| `test_case_creation.py` | 29 | Wizard enforced by the server, all validation, documents, tracking ids, idempotency, authorisation |
| `test_review.py` | 19 | Queue, atomic claim, assign/reassign, affirm/non-affirm/dismissal, UTNs, finality, view-only access for other reviewers, only the assigned reviewer decides, audit, workload |
| `test_release.py` | 12 | Letters held, outcome hidden from provider/member, release, audit, one-time, DB rules |
| `test_letters.py` | 16 | Tracking ids, fax outbox, dispatch, retries, no-fax-number, PDF downloads |
| `test_visibility.py` | 12 | Who sees what, notes never reach members, document access, pagination |
| `test_db_integrity.py` | 11 | Raw-SQL attacks on the guarantees ("affirmed by nobody", append-only tables) |
| `test_diagnosis_and_duplicates.py` | 25 | Diagnosis list follows the CPT (UI endpoint + server rule), duplicate rule while ready for review, the 15-day window from the creation day after a decision, dismissals, held letters not leaked, precheck |
| `test_case_fields.py` | 23 | Extended fields: priority and SLA due date, a case after a dismissal is a fresh Initial case, service end date, place-of-service code, version / in-review stamps, per-code unit limit, modifiers, database guards, demographic fields |
| `test_resubmission.py` | 12 | Challenging a non-affirm by its UTN: day-after date of service (also in the past), 15-day UTN window, one challenge per UTN, chain through the resubmission's own UTN, same physician and member, unknown / unsent / affirmed / foreign UTNs all "not found", the lookup endpoint |
| `test_case_details.py` | 17 | Admin folders (unassigned → open → affirmed / non-affirmed / dismissed), CPT filter, case-ID search, physician / facility / status filters in every portal, search never confirms a held UTN, detail pages carry creator, facility, place and date of service, reviewer and timeline (and hide the review from providers until release) |
| `test_auth.py` | 22 | Each portal accepts only its own accounts, wrong facility / portal / user / password look identical, five failures lock an account, sign-out revokes every token, tokens cannot cross portals, API responses are never cached, no way to mint a token without a password |
| `test_login_and_reviewers.py` | 19 | Sign-in by username or email (email case-insensitive, same password, one failure message, lock counted across both), `email` on the session user, admin list and add reviewers (409 duplicates, 422 weak fields, 403 for other roles), the new reviewer signs in and is assignable, the `reviewer_added` log row |
| `test_registry.py` | 58 | A facility request that creates nothing until an admin approves (public endpoint, validation, duplicates, reject), admin drill-downs, facilities never seeing each other, physician request → facility approval → admin approval (and rejection with reason, no jumping the queue, only your own facility), member approved by facility or a physician with no admin, validation, duplicates without leaks, verification queue, a brand-new provider + physician + member completing the whole wizard, DB guards, append-only audit |
| `test_concurrency.py` | 4 | Real simultaneous requests: one claim wins; one decision wins; **two submissions for the same patient + CPT cannot both succeed** |
| `test_contract.py` | 66 | Every route has a permission; error catalogue matches the code; OpenAPI shape |
| `test_demo_dataset.py` | 25 | The default `make seed` cast really behaves as the README and walkthrough say: each demo person exercises one rule, through the real API |
| `test_member_coverage.py` | 4 | Facility staff add coverage to their own members: overlap refused, other facilities 404, wrong roles 403, registry log |
| `test_member_visibility.py` | 5 | Admins see a member only once a case exists: lists, detail, facility pages, support lookup, registry log |

**Troubleshooting**

| Symptom | Fix |
|---|---|
| Sign-in says *Incorrect username, email or password.* for a demo account | Database not seeded (`make seed`), or the account is locked after 5 failures (wait 15 minutes or re-seed). The password is `oXbRiDgEhEaLtH@26` |
| UI is stuck on the sign-in or portal screens | API not running on :8100 → `make run`; clear `pa.session` from Local Storage |
| `make seed` fails with duplicate key | Seed only runs on an empty database → `make reset` |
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
| **UTN** | Unique Tracking Number issued for an affirm or non-affirm decision. The UTN of a non-affirmed case is what a provider quotes to resubmit |
| **Resubmission** | A new case of request type Resubmission that challenges a non-affirm decision by its UTN: same facility, physician and member; date of service no earlier than the day after the challenged case was created (later dates allowed); allowed until 15 days after that day; one challenge per UTN (a further challenge uses the resubmission's own UTN) |
| **Review due date (SLA)** | The date a review is due, set from the priority when the case is created: standard 3 days, expedited 2 days (low 14, not offered in the wizard) |
| **Dimension / fact table** | Reference data describing who/what vs the central record (`case_metadata`) that points to it |
| **Facility request** | A public ask to join as a facility. Creates nothing until an admin approves; approval creates the facility, its first login and its enrollments |
| **Physician approval chain** | A physician added by staff must be approved by the facility, then by admin; only then are their Medicare details approved and can they be the rendering physician |
| **Member approval** | A member added by staff is approved by the facility or one of its physicians; no admin step |
| **Reviewer (added by an admin)** | A login with the reviewer role. Admins create them in the Reviewers tab; they sign in with the username or the email address and the new reviewer can be assigned cases at once. Deactivating is not built |
| **Held / released letters** | Generated but invisible vs approved by an admin and delivered |
| **Outbox** | A database row recording "this must be sent", processed later, so nothing is lost |
| **Idempotency key** | A client-chosen id that makes a retried request safe |
| **PHI** | Protected health information (HIPAA) |
