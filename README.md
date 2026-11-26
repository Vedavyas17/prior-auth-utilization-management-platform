# Prior Authorization Platform

A prior-authorization system for a fictional health plan. Three portals sit on one API:

- **Providers** (each facility sees only itself) run a four-step wizard (provider and facility eligibility, member eligibility, clinical details, PDF) that opens a case.
- **Reviewers** decide cases: affirm, non-affirm or dismiss.
- **Admins** see everything, approve new facilities and physicians, assign cases and approve the decision letters before they go out.

Every step is audited, and the rules that matter are enforced by the database as well as the code. All data is synthetic.

**Stack:** Python 3.12+, FastAPI, SQLAlchemy 2, Alembic (database migrations), PostgreSQL 16. React 19, TypeScript, Vite (frontend dev server and build).

## How it works

![How a request flows through the system, and the tech stack behind it](docs/architecture.png)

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

- **Sign-in and access:** password sign-in gives a signed token with a role; every route checks it. Each facility sees only itself. Admins see a member only once a case exists for them. Members have a read-only API but no portal.
- **Registry approvals:** a facility is requested and approved by an admin; a physician is approved by the facility, then by an admin; a member is approved by the facility or one of its physicians. Facility staff add coverage for their own members.
- **Audit and support:** every step is an append-only audit row; every request has a tracking ID, rejected submissions are kept and searchable, and the `case_overview` view gives one readable row per case.
- **Letters and UTN:** affirm and non-affirm issue a UTN; both letters are written when the decision is made and held until a second person (an admin) sends them; the fax goes out through an outbox (simulated today).

More detail is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Layout

```
backend/    app/{api,services,domain,models,schemas,security,seed}, migrations/, scripts/, Dockerfile
frontend/   src/{api,components,features,hooks,lib,styles}
docker-compose.yml   Postgres
Makefile             every command, run from the repository root (make help)
```

Fixed values live in one file per side: `backend/app/constants.py` and `frontend/src/constants.ts`. Anything an operator may tune is in `backend/app/config.py` (`PA_*` environment variables).

## How to run it

**You need:** Python 3.12 or newer, Node 20 or newer, and Docker (for Postgres). Run every command from the repository root.

- **Python 3.12 or newer.** `make setup` uses `python3`; check with `python3 --version`. The project is developed on 3.12 and the full test suite also passes on 3.14. To use a different interpreter, run for example `make setup PYTHON=python3.13`. If your version is older than 3.12, `make setup` stops with a clear message.
- **Docker must be running** before `make db`.
- **Three ports must be free:** 5432 (PostgreSQL), 8100 (API) and 5173 (UI). If another PostgreSQL or a second copy of this project is already using 5432, stop it first (for example `docker compose stop db` in the other copy), or `make db` will fail.

1. **Install both sides.** This creates `backend/.venv` and runs `npm install`.
   ```bash
   make setup
   ```
2. **Start Postgres 16** in Docker on port 5432.
   ```bash
   make db
   ```
3. **Create the schema.**
   ```bash
   make migrate
   ```
4. **Load the demo data.** This adds FACILITY-1 and FACILITY-2, their physicians and members, two admins and three reviewers, but no cases. The first case you create will be PA-1000.
   ```bash
   make seed
   ```
5. **Start the API** at http://localhost:8100 (interactive docs at `/docs`).
   ```bash
   make run
   ```
6. **Start the UI** in a second terminal at http://localhost:5173.
   ```bash
   make ui
   ```

Other commands: `make reset` drops the database and rebuilds it from scratch (`make reset SEED=seed-showcase` loads the larger showcase data with six ready-made cases), `make dispatch` sends queued decision-letter faxes (`ARGS="--loop 15"` keeps it running), `make test` runs the backend test suite (it builds its own throwaway databases from the real migrations, and uses the larger showcase dataset as test data), `make lint` runs ruff, eslint, prettier and tsc, and `make walkthrough` and `make er-diagram` rebuild the generated docs, and `make help` lists the rest.

### Sign in

Every portal needs a username **or an email address**, plus a password. The box is labelled "Username or email", and the email is not case sensitive. All demo accounts share one password, which is `DEMO_PASSWORD` in `backend/app/constants.py` (local installs only). The sign-in page lists the accounts with their emails: `admin1`, `admin2`, `reviewer1`, `reviewer2`, `reviewer3`, `facility1.frontdesk`, `facility1.billing` and `facility2.frontdesk`. Each demo account's email is its username plus `@demo.com`, so `admin1@demo.com`, `reviewer1@demo.com` and `facility1.frontdesk@demo.com` work with the same password. Each account opens only its own portal. Any failure shows the same message, "Incorrect username, email or password.", and five wrong attempts lock the account for 15 minutes, whether the username or the email was used.

### Try the flow

1. **Provider portal**, choose FACILITY-1, sign in as `facility1.frontdesk`.
   - Step 1: use PHYSICIAN-1A's NPI (shown on the Physicians tab), pick Medicare part **B** and check eligibility. PHYSICIAN-1C is refused (enrollment pending) and PHYSICIAN-2A is refused (belongs to another facility).
   - Step 2: MBI `1C34A56EH78`, first name `MEMBER`, last name `1A`, date of birth `1948-03-14`.
   - Step 3: CPT `64483`, a diagnosis from the dropdown, and a requester.
   - Step 4: upload any PDF and create the case (PA-1000).
2. **Admin portal**, sign in as `admin1`. Open Cases, then Unassigned, and assign the case to REVIEWER-1 (or skip this: any reviewer can claim it from their Queue). Reviewers have no link to patients, physicians or facilities, so any reviewer can be assigned any case. Once assigned, other reviewers can open it read-only but only REVIEWER-1 can decide it.
3. **Reviewer portal**, sign in as `reviewer1`. Open the PDF, then affirm, non-affirm or dismiss. Affirm and non-affirm issue a UTN. Both letters are generated but **held**.
4. **Admin again** (`admin2`): open the decided case, read the letters and click Send letters. Until then the provider still sees "ready for review". After that the outcome, UTN and letter appear, and the letter is faxed to the requesting physician. The fax sender is simulated: it writes the cover sheet and PDF to `backend/storage/outbox/fax/`.

To call the API directly from a terminal:

```bash
cd backend
.venv/bin/python -m scripts.mint_token --list
T=$(.venv/bin/python -m scripts.mint_token facility1.frontdesk)
curl -s localhost:8100/v1/provider/context -H "Authorization: Bearer $T"
```

## Documentation

- [Walkthrough and test guide](docs/WALKTHROUGH.md) ([HTML](docs/WALKTHROUGH.html)): every screen, what the backend does, and a tick-box checklist.
- [Manual test scenarios](docs/MANUAL_TEST_SCENARIOS.md): the full checklist for the demo dataset.
- [Architecture](docs/ARCHITECTURE.md): the reasoning behind the design, and how it would run on AWS.
- [Database design](docs/ER_DIAGRAM.md): ER diagrams generated from the live schema.
- [Error codes](docs/ERROR_CODES.md): the stable error contract for API clients.

## Decisions and assumptions

The requirements were loose, and in places contradictory, so these are the calls I made and why.

| Topic | What was unclear | Decision |
|---|---|---|
| **"Already happened" + nationwide** | Which "today"? UTC would wrongly reject a Honolulu office's same-day request in the evening. | **Today in the facility's IANA time zone**; today is allowed. "A year out" = `today + 12 months`, inclusive. Checked at step 1 *and* at case creation. |
| **Eligibility rules** | What makes a provider "eligible", and what about Part A vs Part B? | The provider chooses the **Medicare part** for the case. Then (1) the facility NPI must be the caller's own facility, (2) the physician must be **part of that facility** (a physician of another facility is refused and nothing about them is revealed), and (3) **both** the facility and the physician must hold an **approved** enrollment in **that part** covering the date of service (a Part B-only facility or physician cannot open a Part A case, and the reverse). Part A cases use hospital outpatient; Part B cases use physician office / surgery center / home. The part is stored on the case and the database re-checks it on insert. A POC assumption, isolated in `domain/eligibility_rules.py`. |
| **Diagnosis vs procedure** | Free ICD-10, or tied to the CPT? | Tied. `procedure_diagnosis_pairs` lists the ICD-10 codes accepted for each of the 20 demo CPT/HCPCS codes (108 pairs). The wizard asks for the **primary CPT first** and then shows **only its diagnoses**; the server refuses any other (`DIAGNOSIS_NOT_VALID_FOR_PROCEDURE`). Only the **primary** CPT decides; additional CPTs need not pair. Demo reference data, not a clinical policy. |
| **Duplicate and overlapping cases** | Same facility + physician + member + CPT again? | Two rules for a new *Initial* case (any CPT in common counts). **(1)** While an earlier case is still *ready for review*, a new one is refused, whatever its age. **(2)** If an earlier case was decided (affirm or non-affirm) and **created within the last 15 days**, a new one is refused from the earlier case's creation day through creation day + 15; it is accepted again on day 16. The window counts from the day the earlier case was **created** (in the facility's calendar), not from any date of service (`duplicate_window_days`). **Dismissals never block.** A decided case whose letters are still held blocks too, but is shown as *ready for review* so the outcome is not leaked; for a visible non-affirm the message points to the resubmission route. Error code `DUPLICATE_CASE_WITHIN_WINDOW`. Warned early at wizard step 3 (`/cases/precheck`), refused again by the server at create, and race-proof (a database lock per facility + physician + member). |
| **Resubmission** | How does a provider challenge a non-affirm decision? | By creating a new case with request type **Resubmission** and the **UTN** of the non-affirmed case. Same facility, physician and member as that case. The date of service may be **no earlier than the day after the challenged case was created** (not its date of service); that day is pre-filled and any later date up to 12 months ahead can be chosen. Because that earliest day may already have passed, the not-in-the-past rule is waived for resubmissions. The UTN can be used until **15 days after the challenged case was created**, inclusive (`resubmission_window_days`). Each UTN can be challenged **once**: if the resubmission is non-affirmed too, the next challenge uses *that* resubmission's UTN. The UTN only works after the admin has sent the letters; an unknown, unsent, affirmed or another facility's UTN all give the same "not found" answer. The duplicate rule does not apply to a resubmission. A case created after a dismissal is just a new Initial case. Lookup endpoint: `POST /v1/provider/resubmission/lookup`. The database refuses a Resubmission without a previous case and a second resubmission of the same case. |
| **Review due dates (SLA)** | How long does a reviewer have? | Set from the priority when the case is created: **standard 3 days, expedited 2 days** (low 14, not offered in the wizard). The wizard says "Standard (review due in 3 days)" and "Expedited (review due in 2 days)". Tunable in `Settings`. |
| **What admins see of members** | "Admins see everything," but a member a facility has just added is not the plan's to see yet. | **Admins only see a member once a case exists for them.** Until then the member is known to their facility alone: they are left out of the admin member list and detail page, the facility pages and counts, the verification queue, the registry log, and the member name and number are removed from the support lookup of eligibility checks. |
| **Who approves whom** | Can staff add facilities, physicians, members? Who approves? | **A permission ladder.** **Facility:** anyone may *request* one (public form); nothing exists until an **admin** approves (then its first login and Medicare enrollments are created). **Physician:** staff request one with Part A / B details; the **facility approves, then admin approves** (which also approves the Medicare details); only then can the physician be the rendering physician (re-checked by a database trigger). **Member:** staff add one with coverage and the **facility or one of its approved physicians approves**; no admin step. Admin sees everything and can add or link people anywhere. **Each facility sees only itself** (404 / empty lists, never another facility's data); there is no facility switcher in the provider portal. A registered NPI / member number is refused without revealing who it is. Every step is an append-only `registry_events` row (no patient names). |
| **Skipping the wizard** | Could a partner call `POST /cases` directly? | No: it needs passing step-1 and step-2 `check_id`s that are yours, ≤60 min old, unused and for the same date of service. |
| **">30 units is almost always a typo"** | "Almost always" implies sometimes legitimate. | **Reject** with a clear fix (limit in `Settings`). No override flag; the message tells them to contact the plan's operations team if genuine. |
| **Which codes need prior auth** | Not specified. | Codes come from the `procedure_codes` dimension; unknown codes and codes that don't require prior auth are rejected with distinct errors. |
| **Decision shape** | Challenge: "approve or deny each procedure"; flow: affirm / non-affirm / dismissal per case. | Both: per-line decisions are kept. **affirm** = every line affirmed; **non_affirm** = ≥1 line non-affirmed (others may be affirmed), reason on each; **dismissal** = no line decisions, reason required. Case outcome is derived, never typed twice. |
| **UTN** | When issued? | On affirm and non-affirm only (14 chars, sequence-backed, unique); never for a dismissal. Stored on `cases` and `case_metadata`. |
| **Assignment** | "Admin assigns" vs "reviewers pick from the queue". | Both: a case is in the queue while unassigned. A reviewer can claim atomically, or an admin assigns / reassigns (reason required, audited). Assignment is metadata, not a status. |
| **"Final" vs "admin reassigns"** | Can finality be undone? | Assignment changes only **before** a decision; a decided case is immutable (DB-enforced). Admins can't decide. |
| **Who can decide a case** | Should a reviewer be barred from patients they treat? | No. This **replaces the earlier conflict-of-interest design** (reviewer-patient links, checks at queue, claim, decision and assign), which is removed. Reviewers have no link to patients, physicians or facilities. Every reviewer sees every unassigned case in the Queue; any reviewer can claim one. Once a case is assigned, every reviewer can view it read-only, but only the assigned reviewer can decide (others get 403 `CASE_ASSIGNED_TO_ANOTHER_REVIEWER`). An admin can reassign before the decision. |
| **What members see** | "Reviewer reasoning is internal." | Members never see notes, diagnosis or per-line reasons (the schema has no such fields, and the member letter template omits them). The **dismissal reason** is a *process* reason and appears in both letters, as the business asked. Providers see per-line reasons. |
| **"Offices see requests they submitted"** | The user, or the facility? | **The facility**: colleagues need to see each other's cases when a patient calls. |
| **Existence leaks** | 403 vs 404? | Out of scope is always `404` (cases, documents). Unknown member, wrong name/DOB and not-your-patient are one indistinguishable result. |
| **Sign-in by username or email** | Should a login need to be remembered by a short username only? | Every login can also have an **email address** (stored in lower case, unique). All three portals accept the username **or** the email with the same password. A username can never contain `@`, so the two cannot be confused. One message covers every failure, and the 5-attempt lock counts failures under either form. Demo logins get `<username>@demo.com`. Logins made through the facility request or admin register flows have no email until one is set, and sign in with the username. |
| **Who adds reviewers** | Reviewers were only created by the seed. | **Admins add them** in the Admin portal's **Reviewers** tab (name, username, optional email, password). The new reviewer can sign in straight away, appears in the workload card and the "Assign to" list, and the addition is written to the registry log as `reviewer_added` (never the password). **Deactivating a reviewer is not built.** |
| **Retries from partners** | Not mentioned, but unavoidable. | `Idempotency-Key`; replay returns the original; same key with a different body → 409. A rejected submission doesn't burn the key. |
| **Role in the token** | Token carries user id and role. | Verified against our own user table; mismatch or deactivated user → 401. |
| **Letters: who may send them** | Should a reviewer's decision go straight out? | **No: two-person control.** Letters are generated at decision time and held. A different role (admin) reviews them and approves sending. Reviewers cannot release (not even their own decisions). The admin approves as-is; letters are immutable, there is no edit step. Release is audited (who, when, note, letter ids), one-time, and DB-enforced: no fax row can exist for an unreleased case. |
| **What providers/members see while held** | The status and UTN would reveal the outcome before the letter. | Held cases look like `ready_for_review` to providers and members: no status, UTN, per-procedure result, reasons, letter or download (404). Reviewers and admins see everything. (Easy to relax: it is one flag in two schemas.) |
| **Letters: content and delivery** | Content and delivery. | Templates (my own wording) generated in the decision transaction and stored immutably, each with a unique **tracking ID**. Members and providers read theirs in the portal and download a PDF. The provider letter is **faxed to the requesting physician** (NPI + fax number) via a transactional outbox: the delivery row is written **at release**, a dispatcher sends it (right after commit, or from `make dispatch`), failures are recorded and retried up to 5 times, and a physician with no fax number shows as a visible failed delivery. **The fax sender is simulated** (it writes the exact cover sheet + letter PDF to `backend/storage/outbox/fax/`); a real provider is one class implementing `FaxSender.send`. |

**HIPAA posture (code vs. infrastructure):** minimum-necessary per-audience schemas; no PHI in logs, URLs or error messages (access log =
who/what/status, UUIDs only); stored submission attempts and eligibility requests omit the clinical note and DOB; PDFs served with
`Cache-Control: no-store`, content-sniffing disabled, uploads validated by content; TLS and encryption at rest are infrastructure.
**Not built:** read-access auditing beyond the access log, field-level encryption of the clinical note, virus scanning of uploads, rate
limiting, break-glass access. `case_name` contains the patient's name by design (it is an internal label; treat it as PHI).

**Not built / next:** a real fax provider and delivery receipts (the sender is simulated), email/SMS, real eligibility sources (we query our own
tables), CPT/ICD code sets beyond the seeded list, cancel/withdraw, cursor pagination, deployment IaC. The wishlist item "open
cases per reviewer" **is** built.

## How I used AI

I used Claude Code to write some of the code: parts of the FastAPI backend, the Postgres migrations, the React screens, the tests and the docs. I wrote some of the backend myself.

I started by giving it the architecture and the tech stack I wanted: layers with a router per portal, services, plain domain rules, a Postgres schema with `case_metadata` at the centre, and FastAPI, SQLAlchemy, Alembic and React. Claude Code built on that input. I decided the rules, tested every change by hand in the browser and the database, and sent back what was wrong.

### What I asked it to do

- Build on my architecture and tech stack, and put the important rules in the database too (CHECKs, triggers, append-only audit and letter tables), so a script can't skip them.
- Write tests that build a fresh database from the migrations (430 now), and keep the docs and the diagram in step with the code.

### Where it was wrong, and what I changed

- **Fake member numbers** like `MEMBER1A`. I changed the seed data and the "Test ID" button to real MBI format. Staff type what is on the Medicare card, so the format matters.
- **Admins saw every member a facility added.** Admins now see a member only once a case exists, in every list, the registry log and the support lookup. The plan shouldn't see patient data before a request exists.
- **A rule copied from the brief:** "a reviewer never reviews a patient they treat". In my model, reviewers have no link to patients, so I removed it with its table (migration 0012). Any reviewer can read a case, but only the assigned one can decide it (403 for the rest), and admins can reassign. Each case has one accountable decider.
- **The duplicate rule used the wrong date.** It now blocks a new initial case for 15 days from the creation day of an affirmed or non-affirmed case. I also added Resubmission: a non-affirm is challenged with its UTN, within 15 days, once per UTN (a unique index enforces it).
- **Unreadable data.** `case_metadata` held only IDs. It now stores NPIs, MBI and names too, filled by a trigger and immutable, plus a `case_overview` view. Auditors can read a case without joins.
- **Smaller fixes:** standard review is due in 3 days (it had 7), a UTC date bug made new coverage start "tomorrow", and the timeline missed earlier reassignments.
- **The architecture diagram** didn't show resubmission until I pointed it out. I now update docs in the same change as the code.

### What I missed myself

- I accepted the reviewer rule from the brief until it blocked a normal assignment.
- The 15-day rule and resubmission weren't in my first requirements. They came from testing.
- I had no way to add a reviewer. The three reviewers came from the seed data, so an admin couldn't create one. I added a Reviewers tab to the admin portal, where an admin adds a reviewer with a name, a username, an optional email and a password.
- Accounts had no email, and sign-in took only a username. I added an email to every login (the demo accounts use `name@demo.com`, for example `reviewer1@demo.com`) and made all three portals accept the username or the email, with the same password.

## About me

I'm Vedavyas Chakkirala, a Data Engineer II at Innovaccer with 5+ years in production data systems and an M.S. in Data Science from Indiana University Bloomington.

**The use case I already work on.** CMS selected six technology companies for the WISeR Model (Wasteful and Inappropriate Service Reduction), one for each of six states, and Innovaccer is the one taking care of Ohio. CMS describes the model like this:

> The WISeR Model tests the use of enhanced technology to decrease certain wasteful (low-value) services shown to have little to no clinical, evidence-based benefit. Technology companies participating in the model will help streamline the review of medical necessity for select items and services earlier in the claims process to: (1) reduce inappropriate utilization, (2) lower spending in Original Medicare, (3) expedite decision making and (4) ease provider administrative burden. ([CMS](https://www.cms.gov/priorities/innovation/innovation-models/wiser))

I have been working on this same use case for about a year, building Python and Databricks pipelines and FastAPI services that have handled 66,054 cases. I also designed the data pipeline for our in-house clinical language model (a small language model, SLM).

Our WISeR platform has two use cases: **prior authorization and pre-payment review**. It runs FastAPI services and ARQ asynchronous workers on Kubernetes, backed by MongoDB and Redis, with LLM calls to Gemini and OpenAI. Day to day we use Argo to view session logs, Kloudfuse to investigate older logs, and Grafana alerts to catch failures.

I hope you like my work, and I look forward to your call.

[Email](mailto:vedavyasc.chakkirala@gmail.com) · [LinkedIn](https://www.linkedin.com/in/vedavyasc-chakkirala/) · [GitHub](https://github.com/Vedavyas17) · [Resume](https://drive.google.com/file/d/1eez2jp9P5OFixOdXh12Xf8NjZs9tbh_W/view)
