"""Resubmissions: challenging a non-affirm decision by quoting its UTN.

The challenged case was created on 2026-11-25 (the test clock), so a resubmission must have the date of service
2026-11-26 and can be filed until 2026-12-10.
"""

from datetime import timedelta

from app.api.deps import get_clock
from tests.conftest import NOW, FixedClock
from tests.helpers import (
    BOB,
    claim,
    created,
    decide,
    member_check,
    new_case,
    non_affirm_body,
    provider_check,
    release,
)

DAY_AFTER = "2026-11-26"


def travel(client, days: int) -> None:
    client.app.dependency_overrides[get_clock] = lambda: FixedClock(NOW + timedelta(days=days))


def non_affirmed(client, auth, *, released=True, user="office_pine_tree", **kw) -> tuple[dict, str]:
    """A case decided non-affirm (letters sent unless released=False). Returns (case, its UTN)."""
    case = created(client, auth, user=user, **kw)
    claim(client, auth, case)
    r = decide(client, auth, case, non_affirm_body(case, "affirm", "non_affirm"))
    assert r.status_code == 200, r.text
    if released:
        assert release(client, auth, case).status_code == 200
    return case, r.json()["utn"]


def resubmit(client, auth, utn, dos=DAY_AFTER, **kw):
    return new_case(client, auth, dos=dos, request_type="Resubmission", previous_utn=utn, **kw)


def reason_codes(response) -> list[str]:
    return [r["code"] for r in response.json()["reasons"]]


# ============================================================================ the happy path and the chain
def test_a_non_affirm_can_be_challenged_with_its_utn(client, auth):
    first, utn = non_affirmed(client, auth)
    r = resubmit(client, auth, utn)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["request_type"] == "Resubmission" and body["previous_case_number"] == first["case_number"]
    assert body["date_of_service"] == DAY_AFTER


def test_a_resubmission_may_be_filed_after_its_date_of_service_has_passed(client, auth):
    _, utn = non_affirmed(client, auth)
    travel(client, 3)  # 2026-11-28: the required date of service (11-26) is now in the past
    r = resubmit(client, auth, utn)
    assert r.status_code == 201, r.text
    assert r.json()["date_of_service"] == DAY_AFTER


def test_a_second_challenge_uses_the_first_resubmissions_utn_not_the_initial_one(client, auth):
    initial, utn1 = non_affirmed(client, auth)
    first_resubmission = resubmit(client, auth, utn1).json()
    claim(client, auth, first_resubmission)
    r = decide(client, auth, first_resubmission, non_affirm_body(first_resubmission, "affirm", "non_affirm"))
    assert r.status_code == 200
    utn2 = r.json()["utn"]
    release(client, auth, first_resubmission)

    # the initial case's UTN is spent: it was already challenged
    again = provider_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn1).json()
    assert again["eligible"] is False and "RESUBMISSION_ALREADY_FILED" in [r["code"] for r in again["reasons"]]
    assert first_resubmission["case_number"] in str(again["reasons"])

    # the resubmission's own UTN works; its date of service is the day after the RESUBMISSION was created
    second = resubmit(client, auth, utn2)
    assert second.status_code == 201, second.text
    assert second.json()["previous_case_number"] == first_resubmission["case_number"]
    assert initial["case_number"] != first_resubmission["case_number"]


# ============================================================================ what is refused, and exactly why
def test_the_date_of_service_starts_the_day_after_the_challenged_case_was_created(client, auth):
    _, utn = non_affirmed(client, auth)
    for too_early in ("2026-11-25", "2026-11-20"):
        r = provider_check(client, auth, date_of_service=too_early, previous_utn=utn)
        assert r.json()["eligible"] is False and reason_codes(r) == ["RESUBMISSION_DATE_OF_SERVICE"], too_early
        assert DAY_AFTER in r.json()["reasons"][0]["fix"]
    for fine in (DAY_AFTER, "2026-11-27", "2026-12-15", "2027-06-01"):  # the day after, or any later date
        assert provider_check(client, auth, date_of_service=fine, previous_utn=utn).json()["eligible"] is True, fine
    assert (
        provider_check(client, auth, date_of_service="2028-01-01", previous_utn=utn).json()["eligible"] is False
    )  # >12 months


def test_a_resubmission_can_be_dated_after_the_first_possible_day(client, auth):
    _, utn = non_affirmed(client, auth)
    r = resubmit(client, auth, utn, dos="2026-12-15")
    assert r.status_code == 201, r.text
    assert r.json()["date_of_service"] == "2026-12-15" and r.json()["request_type"] == "Resubmission"


def test_an_unknown_unsent_affirmed_or_foreign_utn_is_simply_not_found(client, auth):
    affirmed_case = created(client, auth, member=BOB)
    claim(client, auth, affirmed_case)
    affirm = decide(client, auth, affirmed_case, {"decision": "affirm"}).json()["utn"]
    release(client, auth, affirmed_case)
    _, unsent = non_affirmed(client, auth, released=False)
    _, real = non_affirmed(client, auth, facility="desert_sun", user="office_desert_sun", physician="ortiz", member=BOB)
    for utn in ("UT0000000000", affirm, unsent, real, " "):
        r = provider_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn)
        expected = "RESUBMISSION_UTN_REQUIRED" if not utn.strip() else "RESUBMISSION_UTN_NOT_FOUND"
        assert reason_codes(r) == [expected], utn  # nothing reveals whose case it is or what its outcome was


def test_the_utn_expires_15_days_after_the_case_was_created(client, auth):
    _, utn = non_affirmed(client, auth)
    travel(client, 15)  # 2026-12-10: the last day
    assert provider_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn).json()["eligible"] is True
    travel(client, 16)
    late = provider_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn).json()
    assert late["eligible"] is False and "RESUBMISSION_WINDOW_CLOSED" in [r["code"] for r in late["reasons"]]
    assert "2026-12-10" in str(late["reasons"])


def test_a_utn_can_be_used_for_one_resubmission_only(client, auth):
    _, utn = non_affirmed(client, auth)
    assert resubmit(client, auth, utn).status_code == 201
    r = provider_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn).json()
    assert "RESUBMISSION_ALREADY_FILED" in [x["code"] for x in r["reasons"]]


def test_it_must_be_the_same_physician_and_the_same_member(client, auth):
    _, utn = non_affirmed(client, auth)
    other_doc = provider_check(
        client, auth, physician="brennan", place_of_service="hospital_outpatient", part_type="A",
        date_of_service=DAY_AFTER, previous_utn=utn,
    ).json()  # fmt: skip
    assert "RESUBMISSION_DETAILS_MISMATCH" in [r["code"] for r in other_doc["reasons"]]
    other_member = member_check(client, auth, member=BOB, date_of_service=DAY_AFTER, previous_utn=utn).json()
    assert "RESUBMISSION_DETAILS_MISMATCH" in [r["code"] for r in other_member["reasons"]]
    assert member_check(client, auth, date_of_service=DAY_AFTER, previous_utn=utn).json()["eligible"] is True


def test_the_request_type_and_the_utn_must_agree(client, auth):
    _, utn = non_affirmed(client, auth)
    no_utn = new_case(client, auth, dos="2026-12-20", request_type="Resubmission")
    assert no_utn.status_code == 422
    assert [d["code"] for d in no_utn.json()["error"]["details"]] == ["RESUBMISSION_UTN_REQUIRED"]
    initial_with_utn = new_case(client, auth, dos="2026-12-20", previous_utn=utn, member=BOB)
    assert initial_with_utn.status_code == 422
    assert "RESUBMISSION_UTN_REQUIRED" in [d["code"] for d in initial_with_utn.json()["error"]["details"]]


def test_a_resubmission_is_not_blocked_by_the_case_it_challenges_but_an_initial_case_is(client, auth):
    _, utn = non_affirmed(client, auth)
    blocked = new_case(client, auth, dos="2027-01-20")
    assert blocked.json()["error"]["details"][0]["code"] == "DUPLICATE_CASE_WITHIN_WINDOW"
    assert "resubmission" in blocked.json()["error"]["details"][0]["message"]
    assert resubmit(client, auth, utn).status_code == 201


# ============================================================================ the lookup the wizard uses
def test_the_lookup_returns_the_details_to_fill_in(client, auth):
    first, utn = non_affirmed(client, auth)
    r = client.post("/v1/provider/resubmission/lookup", json={"utn": utn}, headers=auth("office_pine_tree"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["previous_case_number"] == first["case_number"]
    assert body["earliest_date_of_service"] == DAY_AFTER and body["valid_until"] == "2026-12-10"
    assert body["member_name"] == "Alice M Whitaker" and body["physician_name"].endswith("Hartwell")
    assert body["problems"] == []
    missing = client.post(
        "/v1/provider/resubmission/lookup", json={"utn": "UT0000000000"}, headers=auth("office_pine_tree")
    )
    assert missing.status_code == 422 and missing.json()["error"]["details"][0]["code"] == "RESUBMISSION_UTN_NOT_FOUND"
    foreign = client.post("/v1/provider/resubmission/lookup", json={"utn": utn}, headers=auth("office_desert_sun"))
    assert foreign.status_code == 422
    assert (
        client.post("/v1/provider/resubmission/lookup", json={"utn": utn}, headers=auth("reviewer_lee")).status_code
        == 403
    )
