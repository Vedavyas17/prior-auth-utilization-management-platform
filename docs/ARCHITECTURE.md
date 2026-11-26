# Architecture

![How a request flows through the system](architecture.png)

*Editable source: [architecture.svg](architecture.svg).*

**Reading the diagram**

1. A provider starts a request in the wizard as an **Initial** request, or as a **Resubmission** that quotes a UTN.
2. The facility, physician, member and clinical details are checked against the business rules; the database enforces them again.
3. The case is created (PA-1000 and up). For 15 days no new initial case is accepted for the same facility, physician, member and CPT.
4. An admin assigns the case, or a reviewer claims it. It then shows as **In review**.
5. Only the assigned reviewer decides: affirm, non-affirm or dismiss. Any other reviewer can read the case.
6. The decision letters are held until an admin approves them and sends them (the fax to the physician is simulated).
7. The provider sees the outcome, the UTN and the letter PDF.
8. **Resubmission:** after a non-affirm, the provider can file a new request with that case's UTN: same facility, physician and member, a date of service from the day after the case was created, within 15 days, once per UTN. A further non-affirm is challenged with the resubmission's own UTN, and the loop repeats.

**Also in the system** (the four boxes under the flow)

- **Sign-in and access:** password sign-in gives a signed token with a role; every route checks it. Each facility sees only itself. Admins see a member only once a case exists for them. Members have a read-only API but no portal. Sign-in accepts a username or an email address with the same password; admins add reviewers from the Reviewers tab.
- **Registry approvals:** a facility is requested and approved by an admin; a physician is approved by the facility, then by an admin; a member is approved by the facility or one of its physicians. Facility staff add coverage for their own members.
- **Audit and support:** every step is an append-only audit row; every request has a tracking ID, rejected submissions are kept and searchable, and the `case_overview` view gives one readable row per case.
- **Letters and UTN:** affirm and non-affirm issue a UTN; both letters are written when the decision is made and held until a second person (an admin) sends them; the fax goes out through an outbox (simulated today).


## What shaped the design

Three pressures drive almost every decision:

1. **Audiences evolve independently**: providers, reviewers and admins each get a portal (auditors next). Members have an API but no portal: admins see member details.
2. **Compliance**: every step must be provable, and "affirmed by nobody" must be *impossible*, not merely unlikely.
3. **The business rules change often**; the code will be lived with for years.

## The flow

```
PROVIDER PORTAL (wizard)                                   REVIEWER / ADMIN PORTALS
1 provider + facility eligibility (NPI, Part A/B)  ──┐
2 member eligibility (id + name + DOB, coverage)   ──┤ check_ids (proof the steps ran)
3 diagnosis, primary CPT, additional CPTs, requester │
4 PDF upload ────────────────────────────────────────┴─► POST /cases ──► case: ready_for_review
                                                                          │  admin assigns  /  reviewer claims
                                                                          ▼
                                                    reviewer decides ── affirm      ─► UTN + letters (provider, member)  ┐ held:
                                                                     ├─ non_affirm  ─► UTN + letters (reasons: provider only) ├ invisible to
                                                                     └─ dismissal   ─► no UTN; reason in both letters         ┘ provider/member
                                                                                          │
                                                          admin reviews the letters ──────┘ ──► "Send letters"
                                                                                                  ├─► outcome + letters visible in portals (PDF download)
                                                                                                  └─► provider letter faxed to the physician (NPI + fax)
```

## Data model: dimensions around a fact table

```
                 facilities ─┬─ office_staff ── users
 physicians ─ facility_physicians
 provider_enrollments (Medicare Part A / B, for a facility OR a physician)
 members ── coverages        facility_patients
 requesters (per facility)   procedure_codes          diagnosis_codes
                      │
        eligibility_checks (step 1 / 2 evidence)    documents (step 4)
                      ▼
 cases           id · case_number · case_name · status · utn         <- the thin record
 case_metadata   case_id + ONE FK PER DIMENSION + checks + document  <- the fact table
                 + assigned_reviewer / assigned_by / assigned_at
                 + decision / decision_reason / dismissal_reason_code / utn / decided_by / decided_at
 case_procedures (line, is_primary, code, units, per-line decision + reason)
 letters         (one per recipient, immutable)     audit_events (append-only)     submission_attempts
```

`cases.status` is only `ready_for_review | affirm | non_affirm | dismissal`. Assignment is metadata, not a status:
a case is "in the queue" while `assigned_reviewer_id IS NULL`.

## Shape of the system

```
HTTP ──► api/<portal>.py ──► services/* ──► models (SQLAlchemy) ──► PostgreSQL
          thin routers        business        tables                 CHECKs + triggers
          + require(perm)     logic                                  = last line of defence
               │                 │
               ▼                 ▼
       schemas/<portal>.py   domain/ (pure rules: eligibility, submission, letters; no I/O)
       (per-audience views)
```

One deployable, one database, plus object storage for PDFs behind a two-method interface (`DocumentStorage`). No queue or
cache: nothing in the requirements needs one, and each extra moving part is something a new teammate must learn.

## Key decisions

### 1. Portal-per-router, permission-per-route
Each audience has its own router *and its own response schema*. The member schema has no field for the clinical note,
diagnosis or per-line reasons, so they cannot leak by forgetting a filter. Which case rows a caller may see is decided in
**one** function (`services/visibility.py`); an unknown role sees nothing. Routes declare a *permission*
(`require(Permission.X)`); a test fails for any route without one. Adding **auditors** = one `Role`, one `ROLE_PERMISSIONS`
entry, one router.

### 2. The wizard is enforced by the server, not the UI
Steps 1 and 2 each produce a stored `eligibility_checks` row. `POST /cases` requires both ids and verifies each is the
caller's, passing, no older than 60 minutes, unused, and that both are for the same date of service. A `UNIQUE` constraint
on `case_metadata.provider_check_id / member_check_id` makes "one check, one case" a database fact. A partner calling
the API directly cannot skip eligibility.

### 3. Integrity in the database, not just in Python
* `cases` can only leave `ready_for_review` if `case_metadata` already records *that* decision with a decider (trigger).
* `decision_shape` CHECK: affirm/non_affirm carry a UTN; dismissal carries a reason code + text and never a UTN;
  `decided_by` = the assigned reviewer.
* `cases` CHECK: a UTN exists exactly when status is affirm or non_affirm.
* Decided cases, line decisions, letters, eligibility checks, documents and audit rows are immutable / append-only.

A bug, a script or a late-night `psql` session cannot violate these (`backend/tests/test_db_integrity.py` attacks them in raw SQL).
Production should also grant the app role only `INSERT, SELECT` on the append-only tables.

### 4. Audit row = same transaction as the change
`services/audit.record()` adds to the caller's session, so a state change and its who/when commit or roll back together.
Rejected submissions (no case exists) go to `submission_attempts` with the exact errors and *no clinical note*, keyed by the
`tracking_id` the provider was given. Failed eligibility checks are stored too.

### 5. Races are decided by the database
* **Claim**: one conditional `UPDATE ... WHERE assigned_reviewer_id IS NULL ` (tested with real threads).
* **Decide / assign**: `SELECT ... FOR UPDATE` on the `case_metadata` row serialises them.
* **Idempotent create**: `Idempotency-Key` + a transaction-scoped advisory lock.

### 6. Who can decide a case
1. Reviewers have no link to physicians, facilities or patients. Any reviewer can claim any unassigned case, and an admin can assign any case to any active reviewer. There is no conflict-of-interest check.
2. The Queue shows every unassigned, undecided case to every reviewer.
3. Once a case is assigned, only that reviewer can make the final decision. Every other reviewer can still view it (detail, PDF, letters once decided) read-only; a decision attempt returns `403 CASE_ASSIGNED_TO_ANOTHER_REVIEWER`. Claiming someone else's case is `409 CASE_NOT_AVAILABLE`; deciding an unassigned case is `409 CASE_NOT_ASSIGNED`.
4. An admin can reassign before the decision (reason required, audited). The old reviewer keeps read-only access; only the new one can decide. Decided cases are final and cannot be reassigned.

### 6b. Medicare part and physician affiliation are enforced at three layers
The provider picks Part A or B for a case. The server requires the facility **and** the physician to hold an approved enrollment of that part, and the physician to be part of the
facility (`domain/eligibility_rules.py`, nothing about a foreign physician is revealed). The UI blocks back dates, filters the place of service by part, and voids a passing check
the moment any input changes. The database repeats the rule on insert (`case_metadata_part_consistency`), so even a direct SQL insert cannot attach a Part B enrollment to a Part A case.

### 6c. Clinical-appropriateness and duplicate rules
* **Diagnosis suits the procedure:** `procedure_diagnosis_pairs` drives both the wizard dropdown (`GET .../diagnosis-codes?procedure_code=`) and a pure rule in `domain/submission_rules.py`.
* **No duplicate / overlapping cases** (`services/duplicate_cases.py`): same facility + physician + member and any CPT in common. An earlier *ready for review* case blocks a new one outright;
  an earlier *affirm / non-affirm* case blocks a new Initial case for 15 days counted from the day that case was created (in the facility's calendar; setting `duplicate_window_days`; allowed again on day 16),
  whatever the new date of service; dismissals never block. The same function powers the step-3 early warning
  (`/cases/precheck`) and the create-time refusal, so they cannot disagree. A per-combination `pg_advisory_xact_lock` serialises concurrent submissions (tested with real parallel requests).
  Messages use the *visible* status, so a decided-but-held case never leaks its outcome.

* **Resubmissions** (`services/resubmission.py`): a provider challenges a *non-affirm* decision with a new case of request type `Resubmission` and the UTN of that case. The rules: same facility, physician and member; date of service is no earlier than the day after the challenged case was **created** (the earliest allowed date; the provider may pick any later date up to the normal 12 months ahead, and an earlier one gives `RESUBMISSION_DATE_OF_SERVICE`); the earliest day may already be in the past, so the not-in-the-past rule is waived; the UTN is usable until 15 days after that creation day (`resubmission_window_days`); one resubmission per UTN, so a further challenge uses the resubmission's own UTN. The UTN only counts once the letters are sent, and unknown / unsent / affirmed / foreign UTNs all return the same `RESUBMISSION_UTN_NOT_FOUND`. The duplicate rule is skipped for a resubmission. `POST /v1/provider/resubmission/lookup` returns what the wizard fills in (including `earliest_date_of_service`); the step-1, step-2 and create calls re-check the same rules on the server. Migration 0013 adds a CHECK (a Resubmission names its previous case) and a unique index (one resubmission per challenged case), and the same per-combination lock covers the one-per-UTN check.
* **Review due dates (SLA):** standard 3 days, expedited 2 days, low 14 (`Settings`), set from the priority at creation.

### 7. Rules as small pure functions that report *everything*
`domain/submission_rules.py` and `domain/eligibility_rules.py`: each rule is `(context) -> [errors]`; the evaluator runs them
all so a provider gets every problem, with field path and fix, in one response. Limits live in `Settings`.

### 8. Time is a first-class input
"Not in the past" is judged against *today in the facility's own time zone* (Honolulu ≠ Maine ≠ Arizona, which has no DST)
via an injectable `Clock`; one test pins an instant where two facilities disagree about the date.

### 9. Letters are generated at decision time, in the same transaction
`domain/letters.py` builds provider and member letters from facts. The member template cannot contain per-line clinical
reasoning, so privacy is a property of the template, not of the caller. Delivery (mail/fax/portal) is the next seam.

### 10. Letters are held until an admin approves them (two-person control)
A decision generates both letters but sends nothing. `letter_releases` records "an admin approved this case's letters" (who, when, note);
it is append-only and the database only accepts it for a decided case. Until it exists: providers and members get a masked view
(`ready_for_review`, no UTN, no result, no letter, downloads 404), and a trigger refuses to create any fax delivery row. Reviewers hold no
release permission, so nobody approves their own decision. Release is audited with the tracking ids of both letters.

### 11. Letter delivery: transactional outbox
Each letter gets a tracking id (`LTR-yy########`, from a sequence) printed on the letter and the fax cover sheet. The **release**
transaction inserts a `letter_deliveries` row for the provider letter (physician NPI + fax number). **Nothing is sent inside that
transaction**: a dispatcher (`LetterDispatcher`) claims rows with `FOR UPDATE SKIP LOCKED`, sends via the `FaxSender` interface, and
records `sent` / `failed` + attempts + error. It runs best-effort right after the release commits and from `backend/scripts/dispatch_letters`
(cron or `--loop`), so a crash or fax outage cannot lose a letter, and two dispatchers cannot fax the same letter twice. A `sent` row is
immutable (trigger). A physician with no fax number is recorded as a failed delivery immediately, so it is visible rather than silent.
Providers read their letter in the portal and members get theirs through the API; both can download a PDF (generated on demand from the immutable letter text).

### 12. Postgres specifics
Text + CHECK instead of ENUM types; `timestamptz` everywhere; human case numbers (`PA-1000`, `PA-1001`, ...) and UTNs
(`UT` + yy + 10-digit sequence = 14 chars) from sequences; forward-only Alembic migrations with the integrity logic in plain
SQL; NPIs validated with the real check-digit algorithm.

### Sign-in and role-based access

* **Passwords** are hashed with scrypt (`security/passwords.py`) and never returned by any endpoint. Usernames are unique, and a login may also have a unique, lower-case email address (`users.email`): `POST /v1/auth/login` takes it in the `username` field and matches the username or the email, case-insensitively for the email (a username never contains `@`, so there is no ambiguity). Five wrong passwords lock an account for 15 minutes; unknown user or email, wrong password, wrong portal and wrong facility return the **same** 401 ("Incorrect username, email or password."; the lock counts failures under either form) (and cost the same time), so accounts cannot be probed.
* **One account, one portal:** `POST /v1/auth/login` takes the portal being entered and refuses an account whose role is not that portal's (and, for providers, whose facility is not the chosen one). Every API route then enforces **permissions** server-side from the token's role, so a provider token gets 403 on admin and reviewer routes whatever the UI does.
* **Sessions:** a signed JWT carrying a `ver` claim equal to the user's `token_version`. **Sign-out increments it**, which invalidates every token already issued (copying a token and replaying it after sign-out gives 401). The browser keeps the token in `localStorage` so reloads stay signed in; sign-out removes it, a 401 removes it, and other tabs follow via the `storage` event. API responses are `Cache-Control: no-store`.
* **Reviewers** are added by an admin (`GET/POST /v1/admin/reviewers`, Reviewers tab); the addition is logged as `reviewer_added` without the password. Deactivating a reviewer is not built.
* **Not production yet:** the identity service would normally own passwords (SSO / MFA), tokens would live in an httpOnly cookie rather than `localStorage`, and the public facility-request form and login need a CAPTCHA / rate limit in front of them.

### Registry: the permission ladder

* **Facility:** a public request (`facility_requests`, migration 0008). Nothing (no facility, login, enrollment) exists until an **admin** approves; approval runs the same code as an admin registering one directly. Applicants are not users, so their single audit event has no actor.
* **Physician:** staff request it with Part A / B details (stored as `pending` enrollments), the **facility** approves, then **admin** approves, which also approves the enrollments. State lives on `facility_physicians.approval_status`; only `approved` links can be used on a case (service rule **and** the `case_metadata` trigger).
* **Member:** approved by the **facility or one of its physicians** and usable at once; who approved (and when) is stored on `facility_patients`, with a composite foreign key guaranteeing the approving physician belongs to the same facility.
* **Isolation:** every provider route is scoped to the signed-in user's facility on the server; the UI additionally has no switcher (you choose a facility once, then only Sign out). **Admin** is the only role with cross-facility views (facility detail, all members).

Every change writes an append-only `registry_events` row (migrations 0006-0008). `RegistryService` holds the rules and `backend/app/schemas/registry.py` the strict validation (Luhn NPI, member-number shape, time zones).

## Seams (where growth attaches)

| Future need | Where it plugs in |
|---|---|
| Auditors | New `Role`, `ROLE_PERMISSIONS` entry, `api/auditor.py`, `schemas/auditor.py` |
| A real fax provider | Implement `FaxSender.send` (one method), inject in `create_app`; add webhook/receipt handling to move `sent` -> `delivered` |
| Email / SMS / portal notifications | Another `channel` value on `letter_deliveries` and another sender; the outbox and dispatcher are channel-agnostic |
| Real identity service | Replace `security/tokens.verify_token` (JWKS/RS256); `Principal` and everything downstream is unchanged |
| Real eligibility sources | `EligibilityService` reads our tables today; swap each lookup for a client of the payer/CMS source, keep the stored `eligibility_checks` evidence |
| PDFs on S3 | Implement `DocumentStorage.save/load` over S3 (SSE-KMS); inject in `create_app` |
| Virus scanning | Quarantine prefix + scan before `documents` row becomes visible |
