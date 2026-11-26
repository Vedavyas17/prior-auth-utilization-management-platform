# Error codes

Every non-2xx response has this shape:

```json
{
  "error": {
    "code": "VALIDATION_FAILED",
    "message": "The case was rejected. See details for exactly what to fix.",
    "tracking_id": "0b6c1d0e-...",
    "details": [
      {
        "code": "UNITS_OUT_OF_RANGE",
        "field": "primary_procedure.units",
        "message": "units is 31; it must be between 1 and 30.",
        "fix": "Enter a whole number from 1 to 30. ..."
      }
    ]
  }
}
```

* `code` values are a **stable contract**. New ones may appear; existing ones are never renamed or reused. Switch on `code`, not on `message`.
* `details[]` is present on 422s. It lists **every** problem found, not just the first, so one round trip is enough.
* `tracking_id` is also returned in the `X-Tracking-Id` header on every response (success too). Quote it to support.
* Eligibility checks (wizard steps 1 and 2) are different: "not eligible" is a normal `200` whose body has `eligible: false` and `reasons[]` using the field-level codes below.
* A test fails if a code in `backend/app/errors.py` is missing from this file.

## Top-level codes (`error.code`)

| HTTP | Code | Meaning |
|---|---|---|
| 401 | `UNAUTHENTICATED` | Token missing, malformed, expired, or its role no longer matches our records. |
| 403 | `FORBIDDEN` | Authenticated, but your role may not do this. |
| 403 | `CASE_ASSIGNED_TO_ANOTHER_REVIEWER` | The case is assigned to a different reviewer. Any reviewer can read it, but only the assigned reviewer decides it. Ask an admin to reassign it. |
| 404 | `NOT_FOUND` | No such resource, **or it exists but you may not see it** (we never confirm existence). |
| 409 | `CASE_NOT_AVAILABLE` | Claim lost: the case is no longer in the queue. |
| 409 | `CASE_NOT_ASSIGNED` | Claim the case (or have an admin assign it) before deciding it. |
| 409 | `CASE_ALREADY_DECIDED` | Decisions are final. |
| 409 | `ALREADY_ASSIGNED` | Assign target already owns the case. |
| 409 | `CASE_NOT_DECIDED` | There are no letters to send: the case has not been decided yet. |
| 409 | `LETTERS_ALREADY_RELEASED` | An admin already approved sending this case's letters. |
| 409 | `IDEMPOTENCY_KEY_REUSED` | Same `Idempotency-Key`, different body. Use a new key. |
| 401 | `INVALID_CREDENTIALS` | Wrong username, email or password, or this account does not belong to the portal (or facility) you chose. One message for all of them, so nothing about accounts can be probed. |
| 429 | `ACCOUNT_LOCKED` | Five wrong passwords in a row: sign-in is blocked for 15 minutes. |
| 409 | `FACILITY_REQUEST_EXISTS` | A provider or an open request with this NPI already exists. Contact the plan's operations team. (Deliberately vague: this endpoint is public.) |
| 409 | `INVALID_APPROVAL_STATE` | The physician request is not in the state this action needs (e.g. approving twice, or admin approving before the facility did). Reload and look at its current status. |
| 409 | `NPI_ALREADY_REGISTERED` | A facility or physician with this NPI already exists. Staff: ask operations to add the affiliation. Admin: use *link existing physician*. |
| 409 | `MEMBER_NUMBER_UNAVAILABLE` | Staff tried to add a member number that is already registered (nobody can attach themselves to someone else's patient). Ask operations to link the patient. |
| 409 | `USERNAME_UNAVAILABLE` | Admin: the sign-in name for a new reviewer is already used by another login. Choose another username. |
| 409 | `EMAIL_UNAVAILABLE` | Admin: the email address for a new reviewer is already used by another login (not case sensitive). Use a different email, or leave it blank. |
| 409 | `MEMBER_DETAILS_MISMATCH` | Admin: that member number exists but the name or date of birth differs from our record. |
| 422 | `VALIDATION_FAILED` | See `details[]`. |
| 500 | `INTERNAL_ERROR` | Our fault. Quote the `tracking_id`. |

## Field-level codes (`details[].code` / `reasons[].code`)

### Step 1 and 2: eligibility

| Code | Raised when | Typical fix |
|---|---|---|
| `MALFORMED_REQUEST` | Wrong type / missing field / unknown field (schema level). | Match the schema in `/docs`. |
| `INVALID_NPI` | Not 10 digits with a valid NPI check digit. | Re-enter the NPI. |
| `FACILITY_NPI_MISMATCH` | The facility NPI isn't the facility you are signed in to. | Use your own facility's NPI. |
| `PROVIDER_NOT_FOUND` | Valid NPI, but no such facility / physician in our records. | Check the NPI; enroll the provider first. |
| `PROVIDER_INACTIVE` | The provider record is inactive. | Contact provider relations. |
| `NO_APPROVED_ENROLLMENT` | The facility or the physician has no *approved* enrollment in **the Medicare part chosen for the case** covering the date of service (e.g. a Part B-only physician on a Part A case). The message says why: pending / revoked / expired / enrolled in the other part only / none. | Choose the other Medicare part or a different facility/physician. |
| `PHYSICIAN_AWAITING_APPROVAL` | The physician was added to your facility but is not approved yet (waiting for your facility's approval, or for the plan's operations team), or the request was rejected. | Approve the request in the Physicians tab, or wait for operations. |
| `PHYSICIAN_NOT_AFFILIATED` | The physician is not part of your facility (even if a real physician who works at another facility). Nothing else about them is revealed. | Use a physician of your facility. |
| `PLACE_PART_MISMATCH` | The place of service doesn't suit the Medicare part (Part A: hospital outpatient; Part B: physician office, ambulatory surgery center, home). | Change the place or the part. |
| `MEMBER_NOT_FOUND_FOR_FACILITY` | Member number, name and date of birth don't match a member linked to your facility. Deliberately identical for "unknown", "wrong name/DOB" and "not your patient". | Check the card; ask your account manager to link the patient. |
| `NO_ACTIVE_COVERAGE` | No coverage period contains the date of service (both ends inclusive). | Pick a date inside the coverage period. |
| `DATE_OF_SERVICE_IN_PAST` | Date is before "today" **in your facility's time zone**. Today itself is allowed. | Use today or later; past procedures go to retro review. |
| `DATE_OF_SERVICE_TOO_FAR_AHEAD` | More than 12 months out. | Use the latest date given in `fix`. |

### Step 3 and 4: creating the case

| Code | Raised when | Typical fix |
|---|---|---|
| `ELIGIBILITY_CHECK_INVALID` | A check id is unknown/not yours, did not pass, is older than 60 minutes, was already used for a case, or the two checks have different dates of service. | Re-run the named wizard step. |
| `REQUESTER_NOT_FOUND` | `requester_id` isn't an active requester at your facility. | Pick one from `GET /v1/provider/context`. |
| `DOCUMENT_NOT_FOUND` | `document_id` isn't an unattached upload from your facility. | Upload the PDF again. |
| `INVALID_DOCUMENT` | The upload is empty or not a PDF (checked by content). | Upload a PDF. |
| `DOCUMENT_TOO_LARGE` | The PDF is over 10 MB. | Compress or split it. |
| `INVALID_PROCEDURE_CODE` | Not a valid CPT (5 digits, or 4 digits + F/T) or HCPCS Level II (letter A-V + 4 digits). | Correct the code. |
| `UNKNOWN_PROCEDURE_CODE` | Valid format but not in the plan's procedure list. | Use the procedure search. |
| `PRIOR_AUTH_NOT_REQUIRED` | The procedure needs no authorization. | Remove it from the case. |
| `INVALID_SERVICE_END_DATE` | `service_request_end_date` is before the date of service, or more than 12 months after it. | Leave it blank for a single-day service, or pick a date from the date of service to 12 months later. |
| `INVALID_MODIFIER` | A procedure modifier is not 2 letters/digits (several may be joined with `/`, e.g. `L4/L5`). | Fix the modifier or leave it blank. |
| `UNITS_OUT_OF_RANGE` | Units not between 1 and 30. | Enter 1-30; contact the plan's operations team if the quantity is genuine. |
| `DUPLICATE_PROCEDURE` | Same code listed twice. | List once, sum the units. |
| `TOO_MANY_PROCEDURES` | More than 25 procedures. | Split into several cases. |
| `INVALID_DIAGNOSIS_CODE` | Not a valid ICD-10-CM code. | e.g. `E11.621`; the dot is optional. |
| `DIAGNOSIS_NOT_VALID_FOR_PROCEDURE` | The ICD-10 is valid, but not one of those accepted for the **primary** CPT/HCPCS (the wizard's diagnosis list shows exactly the accepted ones). | Choose from the list in the `fix`. |
| `DUPLICATE_CASE_IN_REVIEW` | Same facility, physician, member and CPT as a case that is still *ready for review*, whatever the date of service. | Wait for that case to be decided. |
| `DUPLICATE_CASE_WITHIN_WINDOW` | Same facility, physician, member and CPT as a case that was decided (affirm / non-affirm) and created within the last 15 days. The window runs through the 15th day after the case was created. | Submit again on the date in the message. After a non-affirm, file a resubmission with its UTN instead. |
| `RESUBMISSION_UTN_REQUIRED` | A resubmission has no `previous_utn`, or an Initial request carries one. | Add the UTN from the non-affirm letter, or set the request type to match. |
| `RESUBMISSION_UTN_NOT_FOUND` | No non-affirmed case of your facility has this UTN, or its letters have not been sent yet. (The same answer is given for an affirmed case, another facility's case and an unknown UTN, so nothing is revealed.) | Check the UTN on the non-affirm letter. |
| `RESUBMISSION_WINDOW_CLOSED` | The UTN can only be used until the 15th day after the challenged case was created. | File a new initial request. |
| `RESUBMISSION_ALREADY_FILED` | That case was already challenged by a resubmission. | Use the UTN of the resubmission named in the message (a UTN can be challenged once). |
| `RESUBMISSION_DETAILS_MISMATCH` | The physician or member differs from the challenged case. | Use the same rendering physician and member. |
| `RESUBMISSION_DATE_OF_SERVICE` | A resubmission's date of service cannot be before the day after the challenged case was created. | Use the date in the message or a later one. |
| `COVERAGE_ALREADY_ON_FILE` | Facility staff tried to record coverage whose dates overlap coverage already on file for the member. | Use dates that do not overlap the existing period. |
| `CLINICAL_NOTE_TOO_LONG` | Note over 20,000 characters. | Shorten it. |

### Reviewing and assigning

| Code | Raised when | Typical fix |
|---|---|---|
| `DECISION_LINES_REQUIRED` | `non_affirm` without per-procedure `lines`. | Send one entry per procedure. |
| `DECISION_MISSING_PROCEDURE` | A procedure has no decision. | Decide every procedure in one call. |
| `DECISION_UNKNOWN_PROCEDURE` | `procedure_id` isn't on this case. | Use ids from `GET`. |
| `DECISION_DUPLICATE_PROCEDURE` | Same procedure decided twice. | One decision per procedure. |
| `NON_AFFIRM_REASON_REQUIRED` | A non-affirmed procedure has an empty reason. | Add a reason. |
| `NO_NON_AFFIRMED_LINE` | `non_affirm` where every line is affirmed. | Use `affirm`, or non-affirm a line. |
| `UNEXPECTED_LINES` | `lines` sent with `affirm` or `dismissal`. | Omit `lines`. |
| `DISMISSAL_REASON_REQUIRED` | A dismissal without a reason code and/or text. | Provide both. |
| `REVIEWER_NOT_FOUND` | Assign target isn't an active reviewer. | Use `/v1/admin/reviewers/workload`. |
