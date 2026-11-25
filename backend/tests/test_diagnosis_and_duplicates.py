"""Diagnosis must suit the procedure (the dropdown), and duplicate / overlapping case rules.

Duplicate rules (same facility + physician + member, any CPT in common):
  * an earlier case still ready_for_review blocks a new one, whatever the date of service
  * an earlier case decided affirm / non_affirm blocks every date from today through ITS date of service
  * a dismissal never blocks
"""

import pytest
from sqlalchemy import func, select

from app.models import ProcedureDiagnosisPair
from tests.helpers import (
    ALICE,
    BOB,
    claim,
    created,
    decide,
    member_check,
    new_case,
    non_affirm_body,
    provider_check,
    release,
    requester_id,
    upload,
)

TODAY = "2026-11-25"  # the fixed test clock


def codes(response) -> list[str]:
    return [d["code"] for d in response.json()["error"]["details"]]


def messages(response) -> str:
    return " | ".join(d["message"] for d in response.json()["error"]["details"])


def decided(client, auth, body=None, **kw):
    case = created(client, auth, **kw)
    claim(client, auth, case)
    assert decide(client, auth, case, body or {"decision": "affirm"}).status_code == 200
    return case


# ============================================================================ diagnosis list follows the procedure
def dx_list(client, auth, cpt):
    r = client.get(f"/v1/provider/reference/diagnosis-codes?procedure_code={cpt}", headers=auth("office_pine_tree"))
    assert r.status_code == 200
    return [d["code"] for d in r.json()]


def test_the_dropdown_offers_only_the_diagnoses_paired_with_the_cpt(client, auth):
    assert len(dx_list(client, auth, "64483")) == 17 and "M54.16" in dx_list(client, auth, "64483")
    assert dx_list(client, auth, "15271") == ["E11.621"]  # skin substitute: diabetic foot ulcer only
    assert dx_list(client, auth, "64582") == ["G47.33"]  # hypoglossal nerve stimulator: sleep apnea only
    assert dx_list(client, auth, "57288") == ["N39.3", "N39.41"]
    assert "E11.621" not in dx_list(client, auth, "64483") and "G47.33" in dx_list(client, auth, "64483")
    assert dx_list(client, auth, "64483") != dx_list(client, auth, "64479")  # different CPTs, different lists


def test_an_unknown_or_unpaired_procedure_has_no_diagnoses_and_the_list_is_case_insensitive(client, auth):
    assert dx_list(client, auth, "12345") == [] and dx_list(client, auth, "99213") == []
    assert dx_list(client, auth, "c8007") == ["G47.33"]
    everything = client.get("/v1/provider/reference/diagnosis-codes", headers=auth("office_pine_tree")).json()
    assert len(everything) == 20


def test_every_pair_in_the_reference_data_is_consistent(db, seeded):
    assert db.scalar(select(func.count()).select_from(ProcedureDiagnosisPair)) == 108


def test_a_case_with_a_diagnosis_from_the_list_is_created(client, auth):
    assert new_case(client, auth, primary=("15271", 1), additional=(), dx="E11.621").status_code == 201


@pytest.mark.parametrize(
    ("cpt", "dx"), [("64483", "E11.621"), ("15271", "M54.16"), ("64582", "N39.3"), ("22514", "G47.33")]
)
def test_the_server_refuses_a_diagnosis_that_is_not_paired_with_the_primary_cpt(client, auth, cpt, dx):
    r = new_case(client, auth, primary=(cpt, 1), additional=(), dx=dx)
    assert r.status_code == 422 and codes(r) == ["DIAGNOSIS_NOT_VALID_FOR_PROCEDURE"]
    detail = r.json()["error"]["details"][0]
    assert (
        detail["field"] == "diagnosis_code" and f"{dx} is not an accepted diagnosis for CPT {cpt}" in detail["message"]
    )
    assert all(code in detail["fix"] for code in dx_list(client, auth, cpt))  # the fix lists exactly the dropdown


def test_only_the_primary_procedure_decides_which_diagnoses_are_accepted(client, auth):
    # 64483 + M54.16 is a valid pair; the additional 15271 (diabetic ulcer graft) does not have to pair with it
    assert new_case(client, auth, primary=("64483", 1), additional=(("15271", 1),), dx="M54.16").status_code == 201


def test_a_malformed_diagnosis_is_reported_once_not_twice(client, auth):
    assert codes(new_case(client, auth, dx="XYZ")) == ["INVALID_DIAGNOSIS_CODE"]


def test_the_diagnosis_is_normalised_before_it_is_matched(client, auth):
    assert new_case(client, auth, dx="m5416").status_code == 201  # lower case, no dot


# ============================================================================ rule 1: an earlier case is still ready for review
def test_a_second_case_is_refused_while_the_first_is_ready_for_review_even_with_a_different_date(client, auth):
    first = created(client, auth, dos="2026-11-25")
    for later in ("2026-11-26", "2026-12-21", "2027-03-01"):  # earlier, later, much later: all refused
        r = new_case(client, auth, dos=later)
        assert r.status_code == 422 and codes(r) == ["DUPLICATE_CASE_IN_REVIEW"], later
    msg = messages(r)
    assert first["case_number"] in msg and "still ready for review" in msg and "CPT 64483" in msg
    assert "Wait for case" in r.json()["error"]["details"][0]["fix"]


def test_any_cpt_in_common_counts_so_a_case_cannot_be_split_to_dodge_the_rule(client, auth):
    created(client, auth, primary=("64483", 1), additional=())
    r = new_case(client, auth, primary=("62323", 1), additional=(("64483", 1),), dx="M54.16")  # shares 64483
    assert codes(r) == ["DUPLICATE_CASE_IN_REVIEW"] and "CPT 64483" in messages(r)


def test_the_rule_is_exact_about_who_and_what(client, auth):
    created(client, auth)  # Pine Tree + Hartwell + Alice + 64483, ready for review
    # different CPT: fine
    assert new_case(client, auth, primary=("62323", 1), additional=()).status_code == 201
    # different member (same facility, physician, CPT): fine
    assert new_case(client, auth, member=BOB).status_code == 201
    # different physician at the same facility (Part A with Dr. Brennan): fine
    assert (
        new_case(
            client,
            auth,
            physician="brennan",
            part="A",
            place="hospital_outpatient",
            primary=("22514", 1),
            additional=(),
            dx="M54.16",
        ).status_code
        == 201
    )


def test_a_different_facility_is_not_blocked_by_someone_elses_case(client, auth):
    created(client, auth, member=BOB)  # Pine Tree + Hartwell + Bob + 64483
    other = new_case(client, auth, user="office_desert_sun", facility="desert_sun", physician="ortiz", member=BOB)
    assert other.status_code == 201  # same member and CPT, but another facility and physician


def test_a_dismissed_case_does_not_block_a_new_one_because_the_letter_invites_resubmission(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    decide(
        client,
        auth,
        case,
        {"decision": "dismissal", "dismissal_reason_code": "insufficient_documentation", "reason": "x"},
    )
    assert new_case(client, auth, dos="2026-12-05").status_code == 201


def test_several_problems_come_back_together_with_the_duplicate_one(client, auth):
    created(client, auth)
    r = new_case(client, auth, primary=("64483", 31), dx="E11.621")
    assert set(codes(r)) == {"UNITS_OUT_OF_RANGE", "DIAGNOSIS_NOT_VALID_FOR_PROCEDURE", "DUPLICATE_CASE_IN_REVIEW"}


# ============================================================================ rule 2: an earlier case is decided
@pytest.mark.parametrize("outcome", ["affirm", "non_affirm"])
def test_after_a_decision_no_new_case_from_today_through_the_earlier_date_of_service(client, auth, outcome):
    case = created(client, auth, primary=("64483", 1), additional=(("64484", 1),), dos="2026-12-21")
    claim(client, auth, case)
    body = {"decision": "affirm"} if outcome == "affirm" else non_affirm_body(case, "affirm", "non_affirm")
    assert decide(client, auth, case, body).status_code == 200
    release(client, auth, case)  # letters sent: the provider can see the outcome

    for blocked in ("2026-11-25", "2026-11-30", "2026-12-15", "2026-12-21"):  # today .. the existing date, inclusive
        r = new_case(client, auth, dos=blocked)
        assert r.status_code == 422 and codes(r) == ["DATE_COVERED_BY_EXISTING_CASE"], blocked
    msg = messages(r)
    assert case["case_number"] in msg and f"status {outcome.replace('_', ' ')}" in msg
    assert "from today (2026-11-25) through 2026-12-21" in msg
    assert r.json()["error"]["details"][0]["fix"] == "Choose a date of service after 2026-12-21."

    assert new_case(client, auth, dos="2026-12-22").status_code == 201  # the day after is fine


def test_the_window_runs_from_today_not_from_when_the_first_case_was_created(client, auth):
    decided(client, auth, dos="2026-12-21")
    assert new_case(client, auth, dos="2026-11-25").status_code == 422  # today itself is inside the window
    assert new_case(client, auth, dos="2027-01-15").status_code == 201


def test_the_same_window_applies_if_the_new_case_shares_just_one_cpt(client, auth):
    decided(client, auth, primary=("64483", 1), additional=(("64484", 1),), dos="2026-12-21")
    r = new_case(client, auth, primary=("62323", 1), additional=(("64484", 1),), dos="2026-12-01")
    assert codes(r) == ["DATE_COVERED_BY_EXISTING_CASE"] and "CPT 64484" in messages(r)
    assert (
        new_case(client, auth, primary=("62321", 1), additional=(), dos="2026-12-01").status_code == 201
    )  # no overlap


def test_a_decided_case_with_unreleased_letters_does_not_leak_its_outcome_in_the_message(client, auth):
    decided(client, auth, dos="2026-12-21")  # affirmed, but the admin has NOT sent the letters
    r = new_case(client, auth, dos="2026-12-10")
    assert codes(r) == ["DATE_COVERED_BY_EXISTING_CASE"]
    assert "status ready for review" in messages(r) and "affirm" not in messages(r).lower()


def test_a_decided_case_in_the_past_blocks_nothing(client, auth, db):
    # An affirmed case whose date of service is long past: the window [today, then] is empty.
    from sqlalchemy import text

    case = decided(client, auth, dos="2026-12-21")
    db.execute(text("ALTER TABLE case_metadata DISABLE TRIGGER trg_case_metadata_guard"))
    db.execute(text("UPDATE case_metadata SET date_of_service = '2026-09-01' WHERE case_id = :c"), {"c": case["id"]})
    db.execute(text("ALTER TABLE case_metadata ENABLE TRIGGER trg_case_metadata_guard"))
    assert new_case(client, auth, dos="2026-11-25").status_code == 201


# ============================================================================ the early warning (step 3)
def precheck(client, auth, p, m, cpts, user="office_pine_tree"):
    return client.post(
        "/v1/provider/cases/precheck",
        json={"provider_check_id": p, "member_check_id": m, "procedure_codes": cpts},
        headers=auth(user),
    )


def checks(client, auth, dos="2026-12-15", **kw):
    p = provider_check(client, auth, date_of_service=dos).json()["check_id"]
    m = member_check(client, auth, member=kw.get("member", ALICE), date_of_service=dos).json()["check_id"]
    return p, m


def test_the_precheck_warns_before_the_final_submit_and_changes_nothing(client, auth, db):
    existing = created(client, auth, dos="2026-12-21")
    p, m = checks(client, auth, dos="2026-12-10")
    r = precheck(client, auth, p, m, ["64483"])
    assert r.status_code == 200 and r.json()["ok"] is False
    assert (
        r.json()["problems"][0]["code"] == "DUPLICATE_CASE_IN_REVIEW"
        and existing["case_number"] in r.json()["problems"][0]["message"]
    )
    assert precheck(client, auth, p, m, ["62321"]).json() == {"ok": True, "problems": []}  # another CPT: fine
    # the same checks can still open a real case afterwards: precheck consumed nothing
    d = upload(client, auth).json()["id"]
    ok = client.post(
        "/v1/provider/cases",
        headers=auth("office_pine_tree"),
        json={
            "provider_check_id": p,
            "member_check_id": m,
            "diagnosis_code": "M54.16",
            "primary_procedure": {"code": "62321", "units": 1},
            "requester_id": requester_id(),
            "document_id": d,
        },
    )
    assert ok.status_code == 201


def test_the_precheck_needs_usable_checks_and_belongs_to_the_caller(client, auth):
    p, m = checks(client, auth)
    other = precheck(client, auth, p, m, ["64483"], user="office_aloha")
    assert other.json()["ok"] is False and other.json()["problems"][0]["code"] == "ELIGIBILITY_CHECK_INVALID"
    assert client.post("/v1/provider/cases/precheck", json={}, headers=auth("office_pine_tree")).status_code == 422
    assert precheck(client, auth, p, m, ["64483"], user="reviewer_lee").status_code == 403
