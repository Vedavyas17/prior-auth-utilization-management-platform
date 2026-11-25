from datetime import UTC, datetime

import pytest

from app.api.deps import get_clock
from tests.conftest import FixedClock
from tests.helpers import (
    ALICE,
    BOB,
    CAROL,
    FACILITY_NPI,
    member_check,
    provider_check,
)


def reason_codes(entity) -> list[str]:
    return [r["code"] for r in entity["reasons"]]


# ----------------------------------------------------------------------------- step 1: provider + facility
def test_provider_and_facility_eligible_with_part_b_enrollments(client, auth):
    r = provider_check(client, auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["eligible"] is True and body["check_id"]
    assert body["facility"]["enrollment"]["part_type"] == "B" and body["facility"]["required_part_type"] == "B"
    assert body["physician"]["name"] == "Dr. Naomi Hartwell" and body["physician"]["enrollment"]["part_type"] == "B"


def test_a_part_a_case_works_with_a_part_a_physician_at_a_part_a_facility(client, auth):
    r = provider_check(client, auth, physician="brennan", part_type="A", place_of_service="hospital_outpatient")
    body = r.json()
    assert body["eligible"] is True and body["part_type"] == "A"
    assert body["facility"]["enrollment"]["part_type"] == "A" and body["physician"]["enrollment"]["part_type"] == "A"


def test_revoked_facility_enrollment_is_ineligible(client, auth):
    r = provider_check(client, auth, user="office_lakeshore", facility="lakeshore", physician="zhang")
    assert r.json()["eligible"] is False
    assert reason_codes(r.json()["facility"]) == ["NO_APPROVED_ENROLLMENT"]
    assert "revoked" in r.json()["facility"]["reasons"][0]["message"]


@pytest.mark.parametrize(
    ("physician", "expected"),
    [
        ("boateng", ["NO_APPROVED_ENROLLMENT"]),  # enrollment still pending
        ("lindqvist", ["NO_APPROVED_ENROLLMENT"]),  # enrollment ended a year ago (also not at Pine Tree)
    ],
)
def test_physician_enrollment_must_be_approved_and_cover_the_date(client, auth, physician, expected):
    user, facility = (
        ("office_pine_tree", "pine_tree") if physician == "boateng" else ("office_desert_sun", "desert_sun")
    )
    r = provider_check(client, auth, user=user, facility=facility, physician=physician)
    assert r.json()["eligible"] is False and reason_codes(r.json()["physician"]) == expected


def test_physician_must_be_affiliated_with_the_facility(client, auth):
    r = provider_check(client, auth, physician="penn")  # Dr. Penn practices nowhere we know of
    assert "PHYSICIAN_NOT_AFFILIATED" in reason_codes(r.json()["physician"])
    other = provider_check(client, auth, physician="akana")  # real physician, but at the Hawaii facility
    assert "PHYSICIAN_NOT_AFFILIATED" in reason_codes(other.json()["physician"])


def test_bad_npis_are_reported_per_entity(client, auth):
    r = provider_check(client, auth, facility_npi="1234567890", physician_npi="1000000012")  # bad check digit / unknown
    body = r.json()
    assert reason_codes(body["facility"]) == ["INVALID_NPI"]
    assert reason_codes(body["physician"]) == ["PROVIDER_NOT_FOUND"] or reason_codes(body["physician"]) == [
        "INVALID_NPI"
    ]
    assert body["eligible"] is False


def test_you_can_only_check_your_own_facility_and_nothing_leaks_about_others(client, auth):
    r = provider_check(client, auth, facility_npi=FACILITY_NPI["aloha"])  # a real, different facility
    fac = r.json()["facility"]
    assert reason_codes(fac) == ["FACILITY_NPI_MISMATCH"] and fac["name"] is None and fac["found"] is False


def test_date_of_service_problems_fail_step_1_early(client, auth):
    past = provider_check(client, auth, date_of_service="2026-11-24")
    far = provider_check(client, auth, date_of_service="2027-11-26")
    assert past.json()["eligible"] is False and past.json()["reasons"][0]["code"] == "DATE_OF_SERVICE_IN_PAST"
    assert far.json()["reasons"][0]["code"] == "DATE_OF_SERVICE_TOO_FAR_AHEAD"
    assert provider_check(client, auth, date_of_service="2026-11-25").json()["eligible"] is True  # today is fine
    assert provider_check(client, auth, date_of_service="2027-11-25").json()["eligible"] is True


def test_today_is_judged_in_the_facilitys_own_timezone(client, auth):
    # 2026-11-26 08:00 UTC is still Nov 25 evening in Honolulu, but already Nov 26 in Maine.
    client.app.dependency_overrides[get_clock] = lambda: FixedClock(datetime(2026, 11, 26, 8, 0, tzinfo=UTC))
    hi = provider_check(
        client, auth, user="office_aloha", facility="aloha", physician="akana", date_of_service="2026-11-25"
    )
    me = provider_check(client, auth, date_of_service="2026-11-25")
    assert hi.json()["eligible"] is True
    assert me.json()["eligible"] is False and me.json()["reasons"][0]["code"] == "DATE_OF_SERVICE_IN_PAST"


def test_malformed_step_1_input_is_a_422_with_the_standard_envelope(client, auth):
    r = client.post("/v1/provider/eligibility/provider", json={"facility_npi": "x"}, headers=auth("office_pine_tree"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_FAILED"
    bad_place = provider_check(client, auth, place_of_service="spaceship")
    assert bad_place.status_code == 422


# ----------------------------------------------------------------------------- step 2: member
def test_member_eligible_returns_plan_and_coverage_details(client, auth):
    body = member_check(client, auth).json()
    assert body["eligible"] is True and body["plan_status"] == "active"
    assert body["member"]["name"] == "Alice M Whitaker" and body["plan_name"].startswith("Oxbridge")


@pytest.mark.parametrize(
    "tamper",
    [
        {"date_of_birth": "1948-03-15"},  # wrong DOB
        {"last_name": "Whitaker-Smith"},  # wrong name
        {"member_number": "DOES-NOT-EXIST"},
        {
            "member_number": "8XY1ZA6BC35",
            "first_name": "Henry",
            "last_name": "Aldridge",
            "date_of_birth": "1950-12-03",
        },  # linked to nobody
        CAROL,  # real member, linked to a different facility
    ],
)
def test_wrong_details_unknown_and_unlinked_members_are_indistinguishable(client, auth, tamper):
    body = (
        member_check(client, auth, member=ALICE | tamper).json()
        if tamper is not CAROL
        else member_check(client, auth, member=CAROL).json()
    )
    assert body["eligible"] is False and body["member"] is None
    assert [r["code"] for r in body["reasons"]] == ["MEMBER_NOT_FOUND_FOR_FACILITY"]


@pytest.mark.parametrize(
    ("member", "user", "dos", "eligible"),
    [
        (BOB, "office_pine_tree", "2027-01-25", True),  # Bob's coverage ends 2027-01-25: inclusive
        (BOB, "office_pine_tree", "2027-01-26", False),
        (
            {
                "member_number": "4WX9YZ1AB22",
                "first_name": "Dmitri",
                "last_name": "Volkov",
                "date_of_birth": "1957-06-21",
            },
            "office_pine_tree",
            "2026-12-15",
            False,
        ),  # expired
        (
            {
                "member_number": "7RS8TU4VW63",
                "first_name": "Grace",
                "last_name": "Delacroix",
                "date_of_birth": "1946-08-25",
            },
            "office_pine_tree",
            "2026-12-15",
            False,
        ),  # never covered
        (
            {
                "member_number": "5CD3EF8GH96",
                "first_name": "Elena",
                "last_name": "Santos",
                "date_of_birth": "1949-01-08",
            },
            "office_desert_sun",
            "2026-12-15",
            False,
        ),  # not started
        (
            {
                "member_number": "5CD3EF8GH96",
                "first_name": "Elena",
                "last_name": "Santos",
                "date_of_birth": "1949-01-08",
            },
            "office_desert_sun",
            "2027-04-01",
            True,
        ),
    ],
)
def test_coverage_must_be_active_on_the_date_of_service(client, auth, member, user, dos, eligible):
    r = member_check(client, auth, user=user, member=member, date_of_service=dos).json()
    assert r["eligible"] is eligible
    if not eligible:
        assert [x["code"] for x in r["reasons"]] == ["NO_ACTIVE_COVERAGE"] and r["plan_status"] == "inactive"


def test_every_check_is_stored_for_support_and_stores_no_date_of_birth(client, auth, db):
    from sqlalchemy import select

    from app.models import EligibilityCheck

    member_check(client, auth, member=ALICE | {"date_of_birth": "1948-03-15"})  # failing check
    provider_check(client, auth)
    rows = db.scalars(select(EligibilityCheck)).all()
    assert sorted((r.kind, r.eligible) for r in rows) == [("member", False), ("provider", True)]
    assert all("date_of_birth" not in r.request for r in rows if r.kind == "member")

    listing = client.get("/v1/admin/eligibility-checks?eligible=false", headers=auth("admin")).json()
    assert listing["total"] == 1 and listing["items"][0]["kind"] == "member"


def test_only_provider_users_can_run_the_wizard(client, auth):
    for user in ("reviewer_lee", "member_alice", "admin"):
        assert provider_check(client, auth, user=user).status_code == 403, user
        assert member_check(client, auth, user=user).status_code == 403, user
