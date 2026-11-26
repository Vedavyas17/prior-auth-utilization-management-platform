# Manual test scenarios

Every scenario discussed while building this project, as one checklist you can run by hand before the demo. Each row says **what to do** and **what you should see**. Tick the box when it matches.

* Open **http://localhost:5173** (the API's Swagger page is http://localhost:8100/docs).
* Start from a clean database: `make reset` (drops everything, migrates, seeds the **demo dataset**, **no cases**). After a reset, reload the browser.
* Case numbers start at **PA-1000** and count up (PA-1001, PA-1002 ...). Every case also gets a 15-character **Submission ID** (for example `2TRRYO8ZWK4WJIX`).
* Run section 7 in order and your cases will be numbered exactly as written here. If you create extra cases first, the numbers shift but nothing else changes.

---

## 0. The cast (demo dataset)

Password for **every** account: `oXbRiDgEhEaLtH@26`. Every demo account's **email** is its username plus `@demo.com` (for example `admin1@demo.com`, `reviewer1@demo.com`, `facility1.frontdesk@demo.com`); sign-in accepts the username or the email.

| Portal | Username (email) | Name | What it is for |
|---|---|---|---|
| Admin | `admin1`, `admin2` (`admin1@demo.com`, `admin2@demo.com`) | ADMIN-1, ADMIN-2 | Two admins who see the same data |
| Reviewer | `reviewer1` (`reviewer1@demo.com`) | REVIEWER-1 | Any reviewer: no link to patients, physicians or facilities |
| Reviewer | `reviewer2` (`reviewer2@demo.com`) | REVIEWER-2 | Same as REVIEWER-1; used as the "other reviewer" in the view-only and reassign tests |
| Reviewer | `reviewer3` (`reviewer3@demo.com`) | REVIEWER-3 | Same as REVIEWER-1 |
| Provider (FACILITY-1) | `facility1.frontdesk`, `facility1.billing` (`facility1.frontdesk@demo.com`, `facility1.billing@demo.com`) | FACILITY-1 front desk / billing | Two logins of one facility see the same data |
| Provider (FACILITY-2) | `facility2.frontdesk` (`facility2.frontdesk@demo.com`) | FACILITY-2 front desk | |

| Facility | Where / Medicare | Physician (NPI printed in the app) | Behaviour |
|---|---|---|---|
| **FACILITY-1** | New York, **Part A and Part B** | PHYSICIAN-1A | Part A **and** B approved: the "everything works" physician |
| | | PHYSICIAN-1B | **Part A only** |
| | | PHYSICIAN-1C | Part B enrollment still **pending** (not usable) |
| **FACILITY-2** | Hawaii time zone, **Part B only** | PHYSICIAN-2A | Part B approved |
| | | PHYSICIAN-2B | Part B enrollment **expired** a year ago |
| | | PHYSICIAN-2C | Part B approved but **no fax number** (letter fax fails on purpose) |

| Member (type number, first name, last name, date of birth) | Facility | Coverage |
|---|---|---|
| `1C34A56EH78`, MEMBER, 1A, 1948-03-14 | FACILITY-1 | Active |
| `2K45M67NP89`, MEMBER, 1B, 1951-09-02 | FACILITY-1 | Ends in **two months** |
| `3T56V78WX90`, MEMBER, 1C, 1944-11-30 | FACILITY-1 | **None on file** |
| `4F67G89HJ01`, MEMBER, 2A, 1953-04-17 | FACILITY-2 | Active |
| `5Y78A90CD12`, MEMBER, 2B, 1957-06-21 | FACILITY-2 | **Expired** three months ago |
| `6N89P01QR23`, MEMBER, 2C, 1949-01-08 | FACILITY-2 | **Starts in four months** |

In the app these appear as **FACILITY-1**, **Dr. PHYSICIAN 1A**, **MEMBER 1A** (physicians always get a "Dr." prefix, members have first name MEMBER and last name 1A). Requesters: REQUESTER-1A, REQUESTER-1B (FACILITY-1), REQUESTER-2A (FACILITY-2). To see physician NPIs: provider portal > **Physicians** tab (or the chips in the request form's step 1).

Handy codes (all in the dropdowns): **CPT 64483** with diagnosis **M54.16** (a normal case), **22514** with **M80.08XA** (Part A, hospital outpatient), **64484** (add-on), **15271** with **E11.621** (limited to **3 units**), **99213** (does *not* need prior authorization).

---

## 1. Signing in, roles and sessions

| # | Do this | You should see | ✔ |
|---|---|---|---|
| S1 | Home screen | Three cards only: Provider, Reviewer, Admin. No member portal. No "sign in as" dropdown anywhere | ☐ |
| S2 | **Admin portal** (the box is labelled "Username or email"), username `admin1`, a wrong password | "Incorrect username, email or password." Nothing saved (DevTools > Application > Local Storage has no `pa.session`) | ☐ |
| S3 | **Admin portal**, `facility1.frontdesk` / `oXbRiDgEhEaLtH@26` | The **same** "Incorrect username, email or password." A provider cannot enter the admin portal | ☐ |
| S4 | **Admin portal**, `reviewer1` / `oXbRiDgEhEaLtH@26` | Same message: a reviewer cannot enter the admin portal | ☐ |
| S5 | **Reviewer portal**, `admin1` | Same message. **Provider portal > FACILITY-2**, `facility1.frontdesk` also gives the same message (right password, wrong facility) | ☐ |
| S6 | **Admin portal**, `admin1` / `oXbRiDgEhEaLtH@26` | You are in *Operations*; the top bar shows ADMIN-1 and **Sign out**; Local Storage now has `pa.session` | ☐ |
| S7 | Reload the page (F5) | Still signed in | ☐ |
| S8 | Press the browser **Back** button while signed in | You stay in the admin portal (no login screen, no portal picker): you cannot switch to another account without signing out | ☐ |
| S9 | **Sign out**, then press **Back**, then **Forward** | Public screens only; **not** signed in; `pa.session` is gone | ☐ |
| S10 | Before signing out copy the `pa.session` value. After signing out run in the console `fetch('/api/v1/admin/cases',{headers:{authorization:'Bearer <value>'}}).then(r=>r.status)` | **401**: the old token is dead on the server | ☐ |
| S11 | Paste the dead token back into Local Storage and reload | You are NOT signed in and the stale token is removed | ☐ |
| S12 | Sign in as `admin2` | Works. Both admins see exactly the same data | ☐ |
| S13 | Open the app in two tabs, sign in in one, sign out in the other | The first tab returns to the home screen | ☐ |
| S14 | **Run this last in the section** (S24 also locks an account). **Admin portal**, `admin2`, a wrong password five times, then the right one | After the 5th failure: "Too many failed attempts"; even the right password is refused for 15 minutes. Other accounts (including `admin1`) still work. To undo: `make reset` | ☐ |
| S15 | **Reviewer portal** `reviewer1`, press Back, then **Sign out**, then sign in as `reviewer2` | Back keeps you as REVIEWER-1; only after signing out can another reviewer sign in | ☐ |
| S16 | **Provider portal** | "Which facility are you working for?": FACILITY-1 and FACILITY-2 cards plus **Request a new facility**. Nothing else about any facility is shown | ☐ |
| S17 | **FACILITY-1** > `facility1.frontdesk` | The whole page is FACILITY-1: physicians 1A-1C, members 1A-1C. **No sign of FACILITY-2 anywhere**, no facility switcher | ☐ |
| S18 | Sign out, **FACILITY-2** > `facility2.frontdesk` | Only 2A-2C and 4F67G89HJ01-2C | ☐ |
| S19 | Sign in as `facility1.billing` (FACILITY-1) | Same facility, same data as the front desk login | ☐ |
| S20 | The sign-in page's demo-account list (local install) | Each account is shown with its email (`admin1@demo.com` ...); the sign-in box is labelled "Username or email" | ☐ |
| S21 | Sign in with the **email** on each portal: **Admin** `admin1@demo.com`, **Reviewer** `reviewer1@demo.com`, **Provider > FACILITY-1** `facility1.frontdesk@demo.com` (same password, signing out between) | Each signs in as the same person as with the username; the top bar shows the same name | ☐ |
| S22 | **Admin portal**, `ADMIN1@Demo.COM` / `oXbRiDgEhEaLtH@26` | Signs in: the email is not case sensitive | ☐ |
| S23 | **Reviewer portal**, `reviewer1@demo.com` with a wrong password | "Incorrect username, email or password." (the same message as for a wrong username). Wrong portal with a right email (`reviewer1@demo.com` on the Admin portal) gives it too | ☐ |
| S24 | **Run last.** **Reviewer portal**, `reviewer3` with a wrong password three times, then `reviewer3@demo.com` with a wrong password twice, then the right password with either | The 5th failure shows "Too many failed attempts": failures are counted together. The right password is refused with either form for 15 minutes. Undo: `make reset` | ☐ |

---

## 2. New facility (needs the admin's permission)

| # | Do this | You should see | ✔ |
|---|---|---|---|
| F1 | **Provider portal > Request a new facility**. **Test NPI**, name `FACILITY-3`, first staff `FACILITY-3 front desk`, username `facility3.frontdesk`, password `Passw0rd!x`, tick **Part B** with Medicare ID `FB300001` > **Send request for approval** | "Request received. Nothing is set up until an admin approves it." | ☐ |
| F2 | **Back to facilities** | FACILITY-3 is **not** listed | ☐ |
| F3 | Try to sign in as `facility3.frontdesk` anywhere | Refused: the login does not exist yet | ☐ |
| F4 | Submit the request form again with the same NPI (or an existing facility's NPI, e.g. FACILITY-1's) | A vague "already exists" message (deliberately does not say which) | ☐ |
| F5 | Request form with a bad NPI (`1234567890`), a short password (`abc`) or no Medicare ID | Messages under the fields; **Send** stays disabled until each ticked part has a Medicare ID | ☐ |
| F6 | **Admin portal > Registry > Facility requests** | Badge 1. The card shows name, NPI, type, time zone, first login and the Part B row (`FB300001`, pending) | ☐ |
| F7 | Make a second request (new NPI, username `facility4.frontdesk`), then **Reject** it with the reason `NPI not found` | Toast; nothing is created; the Activity tab shows *facility requested* then *facility request rejected* | ☐ |
| F8 | **Approve facility** on FACILITY-3 | Toast "FACILITY-3 front desk can now sign in as facility3.frontdesk". Card disappears | ☐ |
| F9 | Sign out. **Provider portal** | FACILITY-3 is now in the list. Sign in with `facility3.frontdesk` / `Passw0rd!x`: header shows *Medicare Part B*, empty physicians and members | ☐ |
| F10 | **Admin > Registry > Facilities**, click **FACILITY-1** | Detail card: Medicare parts, logins, case count, **all its physicians** (with approval status and enrollments) and **all its members** (coverage, who approved). Click FACILITY-2 for its own people | ☐ |
| F11 | **Facilities > Register a new provider** (admin registers one directly: name, NPI, first login with username and password, Part B) | Created at once; it appears in the provider picker; its staff can sign in | ☐ |
| F12 | In Swagger, call `GET /v1/admin/facilities/{id}` with a FACILITY-1 token (`cd backend && .venv/bin/python -m scripts.mint_token facility1.frontdesk`) | **403**: only an admin can read another facility's details | ☐ |

---

## 3. Physicians and members (who may add whom)

Physicians need **FACILITY approval, then ADMIN approval**. Members need **the facility OR one of its physicians**, no admin.

| # | Do this | You should see | ✔ |
|---|---|---|---|
| R1 | FACILITY-1 front desk > **Physicians** tab. **Test NPI**, first name `Ana`, last name `Delgado`, fax `2125550199`, tick **Part A** and **Part B** with Medicare IDs `PA900001` / `PB900001` > **Request physician** | Row appears with **Needs your approval** and *Requested: Part A + Part B*; fax shown as `212-555-0199` | ☐ |
| R2 | **New request** > step 1, type her NPI > **Check eligibility** | Physician red: "waiting for your facility to approve". She is not in the physician chips | ☐ |
| R3 | **Physicians** tab > **Approve** on her row | Badge becomes **Awaiting operations approval**; step 1 now says "waiting for approval by the plan's operations team" | ☐ |
| R4 | **Admin > Registry > Physician approvals** | One card: *Ana Delgado · FACILITY-1* with the Part A and B Medicare details (status *pending*) and who requested and approved at the facility | ☐ |
| R5 | **Approve physician** | Toast. Back as FACILITY-1: step 1 for her NPI is now **Eligible** (Part A and B) and she is in the chips | ☐ |
| R6 | Request another physician, approve at the facility, then **Reject** in admin with a reason | The facility sees **Rejected** and the reason; the physician is refused in step 1 | ☐ |
| R7 | Admin cannot skip the facility step: in Swagger `POST /v1/admin/facilities/{fid}/physicians/{pid}/approve` on a request still *awaiting facility* | 409 `INVALID_APPROVAL_STATE` | ☐ |
| R8 | Add a physician with an NPI that already exists (e.g. PHYSICIAN-2A's) | "A physician with this NPI is already registered. Ask operations..." and **no name** from the other facility is revealed. A bad NPI (`1234567890`) says it is not a valid NPI | ☐ |
| R9 | FACILITY-1 front desk > **Members** tab. **Test ID**, first `Ingrid`, last `Solberg`, DOB `1955-02-11`, plan and start date pre-filled, **Approved by: The facility** > **Add and approve member** | Added, **Coverage verified**, "Approved by FACILITY-1". **No admin step.** In New request step 2 she is Eligible straight away | ☐ |
| R10 | Add a member and choose **Approved by: PHYSICIAN-1A** (the list offers only approved physicians of your facility) | Added; the table shows "Approved by PHYSICIAN 1A". A pending physician or another facility's physician is not in the list | ☐ |
| R10b | **Members** tab as FACILITY-1: **MEMBER 1C** > **Add coverage** > **Record coverage** | Badge becomes *Coverage verified*, the button goes away, and MEMBER 1C can now be used in a request. Entering dates that overlap existing coverage is refused ("already has coverage on file") | ☐ |
| R11 | Add a member with an existing number (`4F67G89HJ01`) from FACILITY-1 | "That member number is already registered ..." with nothing about MEMBER-2A revealed | ☐ |
| R12 | Member form: number `ab`, first name `R2D2`, a future date of birth, an end date before the start date | A message under each field | ☐ |
| R13 | **Admin > Members tab** > right-hand form: add a member to FACILITY-2 with the number `4F67G89HJ01`, name MEMBER 2A, DOB `1953-04-17` | Linked (not duplicated). With DOB `1953-04-18` it is refused: "name or date of birth does not match" | ☐ |
| R14 | **Admin > Registry > Physicians** > **Link an existing physician by NPI**: FACILITY-1 + PHYSICIAN-2A's NPI | PHYSICIAN-2A now practises at both; FACILITY-1 can use them in step 1 | ☐ |
| R15 | **Admin > Registry > Needs verification** | Lists PHYSICIAN-1C (pending) and PHYSICIAN-2B (expired), each with a **Record enrollment** button. No members are listed: admins only see members who have a case | ☐ |
| R16 | **Record enrollment** for PHYSICIAN-1C (Part B, status approved, a Medicare ID) | Toast; she leaves the queue; step 1 with 1C and Part B is now Eligible | ☐ |
| R17 | **Record coverage** for MEMBER-1C (plan, start date today) | Toast; step 2 for 3T56V78WX90 is now Eligible | ☐ |
| R18 | **Admin > Registry > Activity** | Every action above, newest first: who, what, which facility. **No patient names** | ☐ |
| R19 | Sign in as `reviewer1` and open Swagger `POST /v1/provider/members` | 403: reviewers cannot add anyone | ☐ |
| R20 | FACILITY-2 front desk > Physicians / Members | Never shows Ana Delgado, Ingrid Solberg or anything added by FACILITY-1 | ☐ |

---

## 4. Request wizard, step 1: provider and facility eligibility

Sign in as `facility1.frontdesk` unless stated. Default date of service is today.

| # | Do this | You should see | ✔ |
|---|---|---|---|
| W1 | PHYSICIAN-1A's NPI, **Part B**, Physician office, default date > **Check eligibility** | Facility **and** physician green: Eligible. **Next** enabled | ☐ |
| W2 | Same with **Part A**, place **Hospital outpatient** | Eligible (1A holds Part A) | ☐ |
| W3 | PHYSICIAN-1B, **Part B** | Physician red: "enrolled in Part A only". With **Part A** it is Eligible | ☐ |
| W4 | PHYSICIAN-1C, Part B | Physician red: "status is 'pending'"; the chip says "enrollment not verified". **Next** disabled | ☐ |
| W5 | PHYSICIAN-2A's NPI (belongs to FACILITY-2) | "...is not part of FACILITY-1 and cannot be the rendering physician"; nothing else about that physician is revealed | ☐ |
| W6 | Type `1234567890` as the physician NPI | "not a valid NPI (10 digits with a valid check digit)" | ☐ |
| W7 | Change the facility NPI to FACILITY-2's | "This NPI is not your facility's NPI" | ☐ |
| W8 | Part **A** with place **Physician office** (mismatch) | "A Part A case cannot be performed at 'physician office'" with the allowed place | ☐ |
| W9 | Pass a check, then change the date or the physician | Yellow note "You changed the details after the last check. Check eligibility again"; **Next** is disabled until you re-check | ☐ |
| W10 | Date of service **yesterday** (the date picker blocks it; also try Swagger) | Refused: the date "has already passed" | ☐ |
| W11 | Date **more than 12 months ahead** (Swagger) | Refused: "more than 12 months away" | ☐ |
| W12 | Date of service **today** | Allowed (today counts, in the facility's own time zone) | ☐ |
| W13 | Sign in as `facility2.frontdesk`: PHYSICIAN-2A, **Part A**, hospital outpatient | Facility red: FACILITY-2 is Part B only. With Part B: Eligible | ☐ |
| W14 | FACILITY-2: PHYSICIAN-2B, Part B | Physician red: "it does not cover the date of service" (expired) | ☐ |
| W15 | FACILITY-2: PHYSICIAN-2C, Part B | Eligible (the missing fax matters later) | ☐ |
| W16 | FACILITY-2's "today": compare the date picker's minimum with your own clock late in the evening | It is Hawaii's calendar date, not yours | ☐ |
| W17 | Step 1 starts with **Request type**: Initial or Resubmission. Pick Resubmission | A "UTN of the non-affirmed case" box and a **Look up** button appear; after a lookup the date picker starts at the earliest allowed date, which is pre-filled (rows RS1 to RS10 in section 14) | ☐ |

---

## 5. Request wizard, step 2: member eligibility

| # | Do this | You should see | ✔ |
|---|---|---|---|
| M1 | FACILITY-1, passing step 1. `1C34A56EH78`, MEMBER, 1A, `1948-03-14` > **Check member** | Eligible, plan name and coverage dates shown | ☐ |
| M2 | `2K45M67NP89`, 1951-09-02 | Eligible now. Go **Back**, set the date of service **after** the coverage end (about 2 months out, check the dates shown), re-check step 1 and 2 | ☐ |
| M3 | ...the coverage end date itself | Eligible: the end date is **inclusive**. The day after: "no active coverage" | ☐ |
| M4 | `3T56V78WX90` (before R17) | "The member has no active coverage on <date>" | ☐ |
| M5 | `1C34A56EH78` with a wrong date of birth | "No member matching this member number, name and date of birth is linked to your facility" (same message as a non-existent member: nothing to probe) | ☐ |
| M6 | FACILITY-1 types `4F67G89HJ01` with the right details | Same "No member matching ..." message: FACILITY-2's patient is invisible to FACILITY-1 | ☐ |
| M7 | FACILITY-2: `5Y78A90CD12` | "no active coverage" (expired) | ☐ |
| M8 | FACILITY-2: `6N89P01QR23` | "no active coverage" now; with a date of service after the coverage start (about 4 months out) it is Eligible | ☐ |
| M9 | FACILITY-2: `4F67G89HJ01`, 1953-04-17 | Eligible | ☐ |
| M10 | Pass step 2, go **Back** to step 1, change anything, come forward | Step 2 must be re-checked if the date of service changed | ☐ |

---

## 6. Request wizard, steps 3 and 4: clinical details and PDF

| # | Do this | You should see | ✔ |
|---|---|---|---|
| C1 | Type **64483** as the primary CPT | The diagnosis dropdown lists 17 codes including `M54.16`; `E11.621` is not there | ☐ |
| C2 | CPT **15271** | The dropdown offers only `E11.621`. A CPT with no pairs (or `99213`) leaves the dropdown disabled: "No diagnoses on file" | ☐ |
| C3 | Pick a diagnosis, then change the CPT to one that does not accept it | The diagnosis resets; you must pick again | ☐ |
| C4 | Swagger: CPT `64483` with diagnosis `E11.621` | 422 `DIAGNOSIS_NOT_VALID_FOR_PROCEDURE` ("E11.621 is not an accepted diagnosis for CPT 64483") | ☐ |
| C5 | Add **additional CPT** `64484` with units 1; add `99213` as an additional code | `64484` fine; `99213` refused: "does not require prior authorization". (Only the *primary* CPT decides the diagnosis) | ☐ |
| C6 | Units **31** on 64483 | "units is 31; it must be between 1 and 30" | ☐ |
| C7 | CPT **15271**, units **4** | "it must be between 1 and 3 (15271 allows at most 3 per case under its guideline)". Units 3 is accepted | ☐ |
| C8 | The same CPT twice | "appears more than once"; unknown CPT `99999`: "not in the plan's procedure list" | ☐ |
| C9 | Several mistakes at once (31 units + `99213` + a bad code) | **All** problems listed together, each with a fix, plus a **Tracking id** | ☐ |
| C10 | Swagger: add `"modifier": "L4/L5"` to a procedure; then `"modifier": "L"` | The first is stored and shown on the details page; the second is refused under `...modifier` | ☐ |
| C11 | Requested by: pick REQUESTER-1A (FACILITY-1) | FACILITY-1 sees only its own requesters | ☐ |
| C12 | Step 4, choose a non-PDF file | Refused: "The file is not a PDF" | ☐ |
| C13 | An empty file; a file over 10 MB | "The file is empty" / "larger than 10 MB" | ☐ |
| C14 | Priority **Standard** vs **Expedited**; an optional service end date before the date of service | Summary shows the priority; an end date before the date of service is refused ("must be from the date of service to 12 months after it") | ☐ |
| C15 | **Create case** with valid data | Green box "Case **PA-xxxx** created. Status: Ready for review." The Cases tab count goes up | ☐ |
| C16 | Open the new case | Details page: facility, physician, patient, **Created by**, date and place of service, Part, **Submission ID**, procedures, the PDF (Open PDF works), timeline "Case submitted", **Priority / Review due** (standard = 3 days, expedited = 2 days; the wizard shows "Standard (review due in 3 days)" and "Expedited (review due in 2 days)") | ☐ |
| C17 | Double-click **Create case** quickly (or in Swagger send the same body with the same `Idempotency-Key` twice) | Only **one** case; the replay returns the original (header `Idempotent-Replayed: true`). Same key with a different body gives 409 | ☐ |
| C18 | Use the same eligibility checks twice (Swagger) | "That eligibility check was already used to create a case" | ☐ |
| C19 | Swagger: skip the wizard and `POST /v1/provider/cases` with made-up check ids | Refused: "No provider eligibility check with this id was run by you" | ☐ |

---

## 7. A recommended end-to-end run (creates PA-1000 ... PA-1003)

Do these in order after a fresh `make reset`. The later sections assume these four cases exist.

| Case | Created by | Physician / Member | CPT / Dx | Notes | Final outcome (steps in sections 8-10) |
|---|---|---|---|---|---|
| **PA-1000** | `facility1.frontdesk` | PHYSICIAN-1A / MEMBER-1A | 64483 + additional 64484, `M54.16` | Standard | **Affirm** (REVIEWER-1) |
| **PA-1001** | `facility2.frontdesk` | PHYSICIAN-2A / MEMBER-2A | 64483, `M54.16` | **Expedited** | **Non-affirm** (REVIEWER-1) |
| **PA-1002** | `facility1.frontdesk` | PHYSICIAN-1B / MEMBER-1B | **Part A**, hospital outpatient, 22514, `M80.08XA` | Standard | **Dismissal** (REVIEWER-1) |
| **PA-1003** | `facility2.frontdesk` | PHYSICIAN-2C / MEMBER-2A | 62323, `M54.16` | The physician has no fax | **Affirm**, fax fails |

| # | Do this | You should see | ✔ |
|---|---|---|---|
| E1 | Create PA-1000 as above | Case number **PA-1000**, Submission ID shown, status Ready for review | ☐ |
| E2 | Create PA-1001, PA-1002, PA-1003 | Numbers count up: PA-1001, PA-1002, PA-1003. Each has a different Submission ID | ☐ |
| E3 | Admin > Cases | Opens on **Unassigned (4)**; **All cases (4)** | ☐ |

---

## 8. Duplicate and overlapping cases

With PA-1000 open (ready for review): FACILITY-1, PHYSICIAN-1A, MEMBER-1A, CPT 64483.

| # | Do this | You should see | ✔ |
|---|---|---|---|
| D1 | Create another case for exactly that combination (any date of service) | Refused: "Case PA-1000 for the same patient, physician and CPT ... is still ready for review". Step 3's early warning shows it **before** you reach step 4 | ☐ |
| D2 | A **different CPT** (e.g. 62323) for the same patient and physician | Allowed | ☐ |
| D3 | Same CPT and physician, **different member** (2K45M67NP89) | Allowed: a different member is not a duplicate | ☐ |
| D4 | Same CPT and member, **different physician**: PHYSICIAN-1B, **Part A**, Hospital outpatient, 1C34A56EH78, CPT 64483 | Allowed (the physician is part of the combination) | ☐ |
| D5 | The **additional** CPT 64484 of PA-1000 as the new case's primary | Refused: any CPT in common counts, so a case cannot be split to dodge the rule | ☐ |
| D6 | After PA-1000 is **affirmed**: try the same combination again (Initial) with **any** date of service, e.g. the default and one far in the future | Refused both times: "Case PA-1000 (status affirm) was created on <day> ... A new request is not accepted until <creation day + 16>". The window counts from the day PA-1000 was **created**, not from a date of service. Code `DUPLICATE_CASE_WITHIN_WINDOW` | ☐ |
| D7 | Day 16: set the computer's date to PA-1000's creation day + 15 (still refused), then + 16 | Refused on day 15, allowed on day 16. By hand this needs the clock moved (restore it afterwards); otherwise rely on the automated test `test_after_a_decision_no_new_initial_case_for_15_days_from_its_creation` (covers affirm and non-affirm) | ☐ |
| D8 | **Dismissed** case (PA-1002 after step 10): create a new case for the same facility, physician, patient and CPT | Allowed (a dismissal never blocks); the new case is a fresh **Initial** case, not linked to PA-1002 | ☐ |
| D11 | As FACILITY-2, PA-1001 non-affirm with letters sent: same combination again (Initial) | Refused with `DUPLICATE_CASE_WITHIN_WINDOW`; the message says the case is non-affirm and tells you to file a resubmission with its UTN | ☐ |
| D9 | Admin > Members > add 1C34A56EH78 (MEMBER, 1A, 1948-03-14) to **FACILITY-2** (links the existing patient). Then FACILITY-2 creates a 64483 case for MEMBER 1A with PHYSICIAN-2A | Allowed: FACILITY-1's case for the same patient does not block another facility | ☐ |
| D10 | A decided case whose letters are **still held** | The refusal message shows it as "ready for review" (the outcome is not leaked) | ☐ |

---

## 9. Admin: case folders, search and assignment

Sign in as `admin1`, **Cases** tab. (Do not assign PA-1000 here: section 10 uses it while it is still unassigned.)

| # | Do this | You should see | ✔ |
|---|---|---|---|
| A1 | Open the tab | Folder tabs with counts: **Unassigned**, **Open**, **Affirmed**, **Non-affirmed**, **Dismissed**, **All cases** | ☐ |
| A2 | Look at Unassigned (before anything is reviewed) | PA-1000 to PA-1003 (ready for review, no reviewer). Open is empty | ☐ |
| A3 | Search `1001`, `PA-1001`, `PA1001`, `pa-1001` | Exactly PA-1001 each time | ☐ |
| A3b | Search `100` | Every case number that contains `100` (PA-1000, PA-1001, PA-1002 ...): a number search matches part of the number | ☐ |
| A4 | Copy PA-1000's **Submission ID** into the search | Finds PA-1000 (also works lower case and as a prefix) | ☐ |
| A5 | **CPT code** dropdown > 64483 | Only cases with a 64483 line (PA-1000, PA-1001). Tab counts follow the filter. Choose 64484: PA-1000 (an *additional* line counts) | ☐ |
| A6 | **Physician** and **Facility** filters, and *Clear filters* | The list and the tab counts narrow and widen | ☐ |
| A7 | The **Priority / due** column | PA-1001 shows *expedited* due in about 2 days; the others *standard* in about 3 days | ☐ |
| A8 | Open **PA-1002** > assign to REVIEWER-1 with the reason `balance load` | Back in the list (**All cases** link): PA-1002 left **Unassigned** (now 3) and is in **Open** with REVIEWER-1; version goes up; the timeline shows "Assigned to reviewer" | ☐ |
| A9 | Assign without a reason | Button stays disabled | ☐ |
| A10 | In the **assign** card of PA-1002 pick **REVIEWER-2** (any reviewer is in the list) with a reason | Allowed: there is no reviewer-patient restriction. The audit trail shows *reassigned* from REVIEWER-1 to REVIEWER-2 | ☐ |
| A11 | **Reassign** PA-1002 to REVIEWER-3 with a reason, then back to REVIEWER-1 (end state: REVIEWER-1) | Allowed (before a decision); the audit trail shows *reassigned* with from and to | ☐ |
| A12 | Overview tab | Counters: waiting for assignment, letters ready, items to verify, total; the reviewer workload table; "Needs your attention" rows jump to the right place | ☐ |
| A13 | Admin's own details page for PA-1000 | Everything in the provider view plus *assigned by*, the assign card, **Audit trail**, **Eligibility evidence** | ☐ |

---

## 10. Reviewer: claim, who can decide, and decisions

| # | Do this | You should see | ✔ |
|---|---|---|---|
| V1 | `reviewer2` > **Queue**, then `reviewer3` > **Queue** | **Every** unassigned, undecided case is listed for each of them: PA-1000, PA-1001, PA-1003 (PA-1002 is assigned to REVIEWER-1 so it is not in a Queue). No reviewer is hidden from any patient | ☐ |
| V2 | `reviewer2` > **All cases** tab > open **PA-1002** (assigned to REVIEWER-1) | The case opens read-only (details, PDF). There is no decision panel; the page says "Assigned to REVIEWER-1; you can view it but only they can decide it" | ☐ |
| V3 | In Swagger, REVIEWER-2's token: `POST /v1/reviewer/cases/{PA-1002 id}/decision` (any valid body), then `POST .../claim` on the same case | The decision is refused with **403 `CASE_ASSIGNED_TO_ANOTHER_REVIEWER`** ("This case is assigned to another reviewer. Only they can decide it; ask an admin to reassign it."). The claim is refused with **409 `CASE_NOT_AVAILABLE`** | ☐ |
| V4 | `reviewer1` > **Queue** > use the **physician**, **facility** and search filters | The list narrows. **My cases** shows only cases assigned to REVIEWER-1 (PA-1002 so far) | ☐ |
| V5 | REVIEWER-1: open PA-1001 > **Claim this case** | The case moves to **My cases**; the decision panel appears. In admin it is now **Open** | ☐ |
| V6 | Two browsers: REVIEWER-1 and REVIEWER-3 both open the same unclaimed case; both click Claim | Exactly **one** wins; the other sees "That case is no longer available to you" and the lists refresh | ☐ |
| V7 | Admin reassigns **PA-1002** to REVIEWER-2 (with a reason). Then check both reviewers | REVIEWER-2 now sees PA-1002 under **My cases** with the decision panel. REVIEWER-1 can still open it (via **All cases**) but sees no decision panel, and a decision attempt returns **403 `CASE_ASSIGNED_TO_ANOTHER_REVIEWER`**. Reassign it back to REVIEWER-1 before V10 | ☐ |
| V8 | REVIEWER-1: **Queue** > PA-1000 > **Claim this case** > **Affirm** > Submit final decision | Status **Affirm** with a **UTN**; both letters are generated but **held**; the page says "Letters are on hold until an admin approves sending them" | ☐ |
| V9 | PA-1001 (claimed) > **Non-affirm**: mark a line Non-affirm and leave its reason empty | Refused: every non-affirmed line needs a reason | ☐ |
| V9b | Same case: set every line to Affirm and choose Non-affirm | Refused: at least one line must be non-affirmed. Then non-affirm a line **with** a reason and submit: status **Non-affirm**, a UTN, per-line decisions | ☐ |
| V10 | REVIEWER-1 > **Dismiss** PA-1002: choose a reason, leave the details empty | Refused: details are required. Fill them and submit: status **Dismissal**, **no UTN** | ☐ |
| V11 | Try to decide an already decided case again (a second tab with a stale panel) | "That case is no longer available to you" (decisions are final) | ☐ |
| V12 | REVIEWER-1 claims PA-1003 from the Queue and **Affirms** it | Same as V8 | ☐ |
| V13 | REVIEWER-1's detail page for a decided case | Clinical note, assignment (who/when), decided by, both letters, timeline: submitted, claimed, decision | ☐ |
| V14 | Admin > Cases now | Folders: Unassigned (0), Open (0), **Affirmed (2)**, **Non-affirmed (1)**, **Dismissed (1)**, All (4). Each decided case is in exactly one folder | ☐ |
| V15 | In Swagger, REVIEWER-2's token on **PA-1003** while it is still unclaimed (do this before V12): `POST /v1/reviewer/cases/{id}/decision` | **409 `CASE_NOT_ASSIGNED`** (claim it first) | ☐ |
| V16 | `reviewer1` > **All cases** tab | Every case of every reviewer, including decided ones, read-only. Only cases assigned to REVIEWER-1 show a decision panel when opened; `GET /v1/reviewer/cases?scope=all` returns the same list and `GET /v1/reviewer/cases` only REVIEWER-1's own | ☐ |

---

## 11. Letters, release and faxes

| # | Do this | You should see | ✔ |
|---|---|---|---|
| L1 | As FACILITY-1: open **PA-1000** (affirmed, letters held) | Still **Ready for review**: **no** outcome, UTN, reviewer, letter or decision in the timeline. The letter download answers "not found" | ☐ |
| L2 | In the provider case list, search PA-1000's **UTN** (copy it from admin) | Finds nothing: providers cannot search by a UTN they should not see yet | ☐ |
| L3 | Admin > open PA-1000 | Yellow panel **"Letters are ready and on hold"**; both letters are readable (provider letter and member letter); the provider letter has per-line wording, the member letter has **no clinical reasoning** | ☐ |
| L4 | Admin > **Letters & faxes** tab | PA-1000 (and the other decided cases) listed under "Decision letters awaiting your approval" | ☐ |
| L5 | A reviewer tries `POST /v1/admin/cases/{id}/letters/release` (Swagger, REVIEWER-1's token) | 403: reviewers cannot approve letters (not even their own decisions) | ☐ |
| L6 | Admin: **Send letters** on PA-1000 with the note `Reviewed; OK to send` | Green panel "Letters sent by ADMIN-1". The case drops out of "awaiting approval". A second click answers "already sent" | ☐ |
| L7 | FACILITY-1 > PA-1000 | Now **Affirm** with the UTN, **Reviewed by REVIEWER-1**, the per-procedure result, the **letter** (with its tracking ID `LTR-...`), **Download PDF**; timeline ends "Letters sent to provider and member" | ☐ |
| L8 | **Download PDF** of the provider letter | A PDF whose header names the physician, case number and UTN | ☐ |
| L9 | Admin > Letters & faxes > fax table | PA-1000's provider letter is **sent** (addressed to PHYSICIAN-1A's NPI and fax number) | ☐ |
| L10 | `backend/storage/outbox/fax/` | A PDF and a JSON receipt per fax: cover sheet addressed by NPI and fax number, then the letter | ☐ |
| L11 | Release PA-1003 (physician **2C, no fax number**) and PA-1002 and PA-1001 | PA-1003's delivery shows **failed** with a reason ("no fax number"), visibly, not silently. PA-1001 and PA-1002 deliveries are sent | ☐ |
| L12 | **Send pending faxes now** | Retries; the failure stays failed with attempts counted (it stops after 5 attempts); fixed numbers would go through | ☐ |
| L13 | FACILITY-2 > PA-1001 after release | **Non-affirm** with per-line reasons visible to the provider. Compare with the member letter in admin: it states the outcome per procedure but **not** the reasons | ☐ |
| L14 | PA-1002 (dismissal) letters | Both letters state the **dismissal reason** and tell the provider to resubmit; no UTN | ☐ |
| L15 | Letters are immutable: there is no edit button anywhere | ☐ |

---

## 12. Details pages, lists and filters (all portals)

| # | Do this | You should see | ✔ |
|---|---|---|---|
| P1 | FACILITY-1 > **Cases** | A list at the top: case, patient, physician, procedures, service date, status, priority/due, UTN, with a **search** and **All physicians** filter | ☐ |
| P2 | Filter by PHYSICIAN-1A; then 1B | The list narrows to that physician's cases | ☐ |
| P3 | Click a case | A **details page** (list is replaced; **All cases** link goes back): Request, Case, Procedures, Review and decision, Attached document, Timeline, letter | ☐ |
| P4 | Provider page vs admin/reviewer page for the same case | Provider: no *in review since*, *record version*, *claim id*; no patient address/gender. Admin/reviewer: those are present | ☐ |
| P5 | "Review due" colour | A past-due undecided case shows **overdue** in red; decided cases show no overdue note | ☐ |
| P6 | Reviewer lists (My cases / Queue) | Search, physician and facility filters; **status** filter on My cases; details page with the decision panel | ☐ |
| P7 | FACILITY-1 billing login | Sees exactly the same cases as the front desk login | ☐ |
| P8 | FACILITY-2 logins | Never see a FACILITY-1 case, even by guessing its id (Swagger: **404**, not 403) | ☐ |

---

## 13. Admin: members, registry and support

| # | Do this | You should see | ✔ |
|---|---|---|---|
| X1 | **Admin > Members** | Only members who **have a case** are listed (empty on a fresh demo database), with facilities and a coverage badge; search by name or MBI. A member a facility added is not shown until a case exists for them | ☐ |
| X2 | Click MEMBER 1A | Card: coverage periods, the facilities that have this member and **who approved them (facility or physician) and when**, and all their cases | ☐ |
| X3 | Search for a member with no case (MEMBER 1C) | Not listed anywhere in the admin portal (Members, Registry, facility pages, support lookups) | ☐ |
| X4 | **Admin > Support** > paste a **Tracking id** from a rejected submission (C9) | Shows the rejected attempt with every error and field | ☐ |
| X5 | Support > **Recent rejections** and recent failed eligibility checks | Lists them with codes | ☐ |
| X6 | Admin > Letters & faxes | Fax delivery table with status sent / queued / failed | ☐ |
| X7 | **Admin > Reviewers** | Table of REVIEWER-1 to 3: name, username, email, open cases, Active. Tab sits between Members and Support | ☐ |
| X8 | **Add a reviewer**: Name `REVIEWER-4`, Username `reviewer4`, Email `reviewer4@demo.com`, Password `Passw0rd1` | Toast; REVIEWER-4 appears in the table, 0 open cases, Active | ☐ |
| X9 | Add another reviewer with the username `reviewer4` | Refused under Username (409 `USERNAME_UNAVAILABLE`); nothing created | ☐ |
| X10 | Add one with the email `Reviewer4@Demo.com` and a new username | Refused under Email (409 `EMAIL_UNAVAILABLE`); letter case is ignored | ☐ |
| X11 | Add one with the password `password`, then `abc1`; and the username `Bad Name` | Refused with a message under the field (422) each time | ☐ |
| X12 | Sign out. **Reviewer portal**, `reviewer4@demo.com` / `Passw0rd1`, then `reviewer4` | Signs in at once with either; the Queue lists the unassigned cases | ☐ |
| X13 | As admin, assign a case to **REVIEWER-4** (it is in the "Assign to" list); open **Overview** | Reviewer workload shows REVIEWER-4 with 1 open case | ☐ |
| X14 | **Registry > Activity**; and Swagger `GET /v1/admin/reviewers` with a provider or reviewer token | A `reviewer_added` row (no password). The API call gives 403 | ☐ |
| X15 | Run X7-X14 last or reset afterwards | The extra reviewer shifts the workload and "Assign to" lists used by other sections | ☐ |

---

## 14. Resubmission, SLA and the extended case fields

| # | Do this | You should see | ✔ |
|---|---|---|---|
| U1 | After PA-1002 is dismissed (V10) create a new case for FACILITY-1, PHYSICIAN-1B, MEMBER-1B, CPT 22514 | Allowed, and it is a fresh **Initial** case (no link to PA-1002) | ☐ |
| U2 | Case card on any case | Case type *Prior authorization*, request type, priority, review due, created via *portal*, **Submission ID** | ☐ |
| U3 | Place of service **code**: office 11, hospital outpatient 22 | Shown on the details page (PA-1000: 11; PA-1002: 22) | ☐ |
| U4 | Admin details: "Record version" | `v1` at submission, `v2` after assign/claim, `v3` after the decision; "In review since" appears once a reviewer holds it | ☐ |
| U5 | Procedure table | Modifier column (blank unless set); per-line **decision date** after the decision | ☐ |
| RS1 | FACILITY-2, PA-1001 non-affirm with **letters sent**: new request, step 1, **Request type: Resubmission**, paste PA-1001's UTN, **Look up** | Physician NPI filled in; date of service pre-filled with the **day after PA-1001 was created** (the earliest allowed date; editable, picker starts there); PA-1001 and a "valid until" date (creation day + 15) shown | ☐ |
| RS2 | Finish it: step 2 MEMBER 2A again, step 3 CPT 64483, step 4 PDF, **Create case** | Created, with no duplicate warning. Case page: Request type **Resubmission**, "resubmission of PA-1001" | ☐ |
| RS3 | A resubmission whose earliest date of service has already passed (move the clock a few days forward, still within 15 days) | Accepted: the not-in-the-past rule is waived. Not testable without moving the clock; see `test_a_resubmission_may_be_filed_after_its_date_of_service_has_passed` | ☐ |
| RS4 | Swagger, step 1 with `previous_utn` and a date of service **before** the day after PA-1001 was created | 422 `RESUBMISSION_DATE_OF_SERVICE`, naming the earliest allowed day | ☐ |
| RS4b | Same call with a **later** date of service (for example 10 days after the earliest, within 12 months) | Accepted; the case keeps the chosen date | ☐ |
| RS5 | Step 1 with another physician of FACILITY-2 (PHYSICIAN-2C); or step 2 with another member (MEMBER 2B) | `RESUBMISSION_DETAILS_MISMATCH` (physician_npi / member_number) | ☐ |
| RS6 | Look up an unknown UTN, an affirmed case's UTN (PA-1003), another facility's UTN, an unsent non-affirm UTN | Always the same `RESUBMISSION_UTN_NOT_FOUND`; nothing is revealed | ☐ |
| RS7 | Look up PA-1001's UTN again after RS2 | `RESUBMISSION_ALREADY_FILED`: use the UTN of the resubmission | ☐ |
| RS8 | Chain: have the resubmission non-affirmed and its letters sent; look up PA-1001's UTN, then the resubmission's UTN | The first is refused (`RESUBMISSION_ALREADY_FILED`); the resubmission's UTN is accepted, with the day after the resubmission was created as the earliest date of service | ☐ |
| RS9 | UTN age: creation day + 15 still works, + 16 gives `RESUBMISSION_WINDOW_CLOSED` | Needs the clock moved; otherwise `test_the_utn_expires_15_days_after_the_case_was_created` | ☐ |
| RS10 | Swagger `POST /v1/provider/cases` with request type Resubmission and no UTN (or Initial with a UTN) | 422 `RESUBMISSION_UTN_REQUIRED` | ☐ |
| U6 | Priority **expedited** on a new case | Due in about 2 days (red "overdue" appears if you wait or change the clock) | ☐ |
| U7 | Priority **standard** on a new case | Due in about 3 days | ☐ |

---

## 15. Database guarantees (psql or Adminer at http://localhost:8081)

`docker exec -it prior-auth-api-challenge-db-1 psql -U postgres -d prior_auth`

| # | Run | You should see | ✔ |
|---|---|---|---|
| DB1 | `select case_number, status from cases order by 1;` | `PA-1000`, `PA-1001` ... no zero padding | ☐ |
| DB2 | `select unique_id from case_metadata;` | 15 characters, upper-case letters and digits, all different | ☐ |
| DB3 | `update case_metadata set unique_id='ZZZZZZZZZZZZZZZ';` | Refused (a submission's id is immutable) | ☐ |
| DB4 | `update cases set status='ready_for_review' where status='affirm';` | Refused: "decided and final" | ☐ |
| DB5 | `update audit_events set actor_role='x';` and `delete from audit_events;` | Refused: append-only | ☐ |
| DB6 | `update registry_events set actor_role='x';` | Refused: append-only | ☐ |
| DB7 | `update cases set priority='low' where case_number='PA-1000';` | Refused: what the submitter chose is immutable | ☐ |
| DB8 | `update cases set claim_id='X1';` | Refused: a claim id only belongs to prepayment cases | ☐ |
| DB9 | `select role, username, left(password_hash, 7) from users;` | Hashes start with `scrypt$`; there are no plain-text passwords | ☐ |
| DB10 | `select count(*) from case_metadata m join physicians p on p.id=m.physician_id;` after creating a case; then try inserting a case for a physician whose enrollment is not approved (the app refuses first; the database trigger would too) | The database enforces "approved physician, enrolled in that Medicare part" | ☐ |

---

## 16. API checks in Swagger (http://localhost:8100/docs)

Get a token: `cd backend && .venv/bin/python -m scripts.mint_token admin1` (list users with `--list`). Click **Authorize** and paste it.

| # | Do this | You should see | ✔ |
|---|---|---|---|
| I1 | Any `/v1/...` call without a token | 401 `UNAUTHENTICATED` | ☐ |
| I2 | A FACILITY-1 token on `/v1/admin/cases`, a reviewer token on `/v1/provider/cases` | 403 each: roles map to portals | ☐ |
| I3 | A FACILITY-2 token on a FACILITY-1 case id (`GET /v1/provider/cases/{id}`) | **404** (out of scope looks like "not found") | ☐ |
| I4 | A malformed body | 422 with the standard error envelope: `code`, `message`, `tracking_id`, `details[]` | ☐ |
| I5 | `POST /v1/auth/login` with a wrong password | 401 `INVALID_CREDENTIALS` (the same body for a wrong user or email, password, portal or facility; the `username` field takes either). For the locked `admin2` (S14) even the right password gives 429 `ACCOUNT_LOCKED` | ☐ |
| I6 | `POST /v1/auth/logout`, then reuse the same token | 401: sign-out revokes the token on the server | ☐ |
| I7 | `GET /health` | `{"status": "ok"}` | ☐ |

---

## 17. Before the demo: automated checks

| # | Run | You should see | ✔ |
|---|---|---|---|
| T1 | `make test` | **430 passed** (each run builds its own throwaway databases) | ☐ |
| T2 | `make lint` | ruff, ESLint, Prettier and the TypeScript check all clean | ☐ |
| T3 | `make reset` | A clean database with the demo dataset and **zero cases**; the next case you create is **PA-1000** | ☐ |
| T4 | `make er-diagram` | `docs/ER_DIAGRAM.md` regenerated from the live schema | ☐ |

> **Start fresh again at any time:** `make reset`, then reload the browser.
> **Want the larger original cast and six pre-made cases** (Pine Tree, Aloha, ...)? `make reset SEED=seed-showcase`.
