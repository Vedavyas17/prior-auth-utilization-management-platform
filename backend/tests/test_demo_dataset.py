"""The DEMO dataset (FACILITY-1 / FACILITY-2 ...) really behaves the way the README and walkthrough describe it.

Every person in the cast exists to exercise one rule; this file checks each of them through the real API, so the written
scenarios cannot drift away from the data they describe.
"""

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_clock
from app.constants import DEMO_PASSWORD
from app.domain.codes import make_npi
from app.main import create_app
from app.models.enums import Role
from app.security.tokens import issue_token
from app.seed.demo import FACILITIES, MEMBERS, PHYSICIANS, seed_demo_data
from tests.conftest import TODAY, FixedClock
from tests.helpers import PDF

DOS = "2026-12-16"  # three weeks after the test clock's "today"
F_NPI = {k: make_npi(v[1]) for k, v in FACILITIES.items()}
P_NPI = {k: make_npi(v[2]) for k, v in PHYSICIANS.items()}


@pytest.fixture
def demo(db):
    data = seed_demo_data(db, TODAY)
    db.commit()
    return data


@pytest.fixture
def dclient(settings, session_factory, demo):
    app = create_app(settings, session_factory)
    app.dependency_overrides[get_clock] = lambda: FixedClock()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def who(settings, demo):
    def _h(key: str) -> dict[str, str]:
        u = demo.users[key]
        return {"Authorization": f"Bearer {issue_token(settings, u.id, Role(u.role))}"}

    return _h


def step1(c, who, user, facility, physician, part="B", place="physician_office", dos=DOS):
    r = c.post(
        "/v1/provider/eligibility/provider",
        headers=who(user),
        json={
            "facility_npi": F_NPI[facility],
            "physician_npi": P_NPI[physician],
            "part_type": part,
            "place_of_service": place,
            "date_of_service": dos,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def step2(c, who, user, member, dos=DOS):
    num, first, last, dob, *_ = MEMBERS[member]
    r = c.post(
        "/v1/provider/eligibility/member",
        headers=who(user),
        json={
            "member_number": num,
            "first_name": first,
            "last_name": last,
            "date_of_birth": dob.isoformat(),
            "date_of_service": dos,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def codes(check):
    return [d["code"] for e in ("facility", "physician") for d in check[e]["reasons"]]


# ============================================================================ the cast: physicians and facilities
@pytest.mark.parametrize(
    ("facility", "physician", "part", "place", "eligible", "expected_code"),
    [
        ("f1", "1a", "B", "physician_office", True, None),  # Part A and B approved
        ("f1", "1a", "A", "hospital_outpatient", True, None),
        ("f1", "1b", "A", "hospital_outpatient", True, None),  # Part A only
        ("f1", "1b", "B", "physician_office", False, "NO_APPROVED_ENROLLMENT"),
        ("f1", "1c", "B", "physician_office", False, "NO_APPROVED_ENROLLMENT"),  # enrollment pending
        ("f2", "2a", "B", "physician_office", True, None),
        ("f2", "2a", "A", "hospital_outpatient", False, "NO_APPROVED_ENROLLMENT"),  # FACILITY-2 is Part B only
        ("f2", "2b", "B", "physician_office", False, "NO_APPROVED_ENROLLMENT"),  # enrollment expired
        ("f2", "2c", "B", "physician_office", True, None),
        ("f1", "2a", "B", "physician_office", False, "PHYSICIAN_NOT_AFFILIATED"),  # another facility's physician
        ("f2", "1a", "B", "physician_office", False, "PHYSICIAN_NOT_AFFILIATED"),
    ],
)
def test_each_physician_and_facility_behaves_as_documented(
    dclient, who, facility, physician, part, place, eligible, expected_code
):
    user = {"f1": "f1_frontdesk", "f2": "f2_frontdesk"}[facility]
    r = step1(dclient, who, user, facility, physician, part, place)
    assert r["eligible"] is eligible
    if expected_code:
        assert expected_code in codes(r)


# ============================================================================ the cast: members
@pytest.mark.parametrize(
    ("user", "member", "dos", "eligible"),
    [
        ("f1_frontdesk", "1a", DOS, True),  # active
        ("f1_frontdesk", "1b", DOS, True),  # ends in two months...
        ("f1_frontdesk", "1b", "2027-03-01", False),  # ...so a later date of service is not covered
        ("f1_frontdesk", "1c", DOS, False),  # no coverage at all
        ("f2_frontdesk", "2a", DOS, True),
        ("f2_frontdesk", "2b", DOS, False),  # expired three months ago
        ("f2_frontdesk", "2c", DOS, False),  # starts in four months
        ("f2_frontdesk", "2c", "2027-04-15", True),  # ...so a date after the start is covered
    ],
)
def test_each_member_behaves_as_documented(dclient, who, user, member, dos, eligible):
    assert step2(dclient, who, user, member, dos)["eligible"] is eligible


def test_a_facility_cannot_see_the_other_facilitys_members(dclient, who):
    assert step2(dclient, who, "f1_frontdesk", "2a")["eligible"] is False  # MEMBER-2A belongs to FACILITY-2
    assert step2(dclient, who, "f2_frontdesk", "1a")["eligible"] is False
    mine = {m["member_number"] for m in dclient.get("/v1/provider/members", headers=who("f1_frontdesk")).json()}
    assert mine == {"1C34A56EH78", "2K45M67NP89", "3T56V78WX90"}
    theirs = {m["member_number"] for m in dclient.get("/v1/provider/members", headers=who("f2_frontdesk")).json()}
    assert theirs == {"4F67G89HJ01", "5Y78A90CD12", "6N89P01QR23"}


# ============================================================================ a whole case, start to finish
def make_case(
    c, who, user, facility, physician, member, part="B", place="physician_office", cpt=("64483", 1), dx="M54.16"
):
    p, m = step1(c, who, user, facility, physician, part, place), step2(c, who, user, member)
    assert p["eligible"] and m["eligible"], (p, m)
    doc = c.post(
        "/v1/provider/documents", headers=who(user), files={"file": ("records.pdf", PDF, "application/pdf")}
    ).json()
    req = c.get("/v1/provider/context", headers=who(user)).json()["requesters"][0]["id"]
    r = c.post(
        "/v1/provider/cases",
        headers=who(user),
        json={
            "provider_check_id": p["check_id"],
            "member_check_id": m["check_id"],
            "diagnosis_code": dx,
            "primary_procedure": {"code": cpt[0], "units": cpt[1]},
            "requester_id": req,
            "document_id": doc["id"],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_the_first_case_gets_a_pa_number_from_1000_and_a_unique_id(dclient, who):
    case = make_case(dclient, who, "f1_frontdesk", "f1", "1a", "1a")
    assert case["case_number"] == "PA-1000" or case["case_number"].startswith("PA-1")
    assert len(case["unique_id"]) == 15 and case["facility_name"] == "FACILITY-1"
    second = make_case(dclient, who, "f2_frontdesk", "f2", "2a", "2a")
    assert int(second["case_number"][3:]) == int(case["case_number"][3:]) + 1
    assert second["facility_name"] == "FACILITY-2" and second["unique_id"] != case["unique_id"]


def test_every_reviewer_sees_the_queue_but_only_the_assigned_one_decides(dclient, who):
    c1 = make_case(dclient, who, "f1_frontdesk", "f1", "1a", "1a")
    c2 = make_case(dclient, who, "f2_frontdesk", "f2", "2a", "2a")
    q = lambda r: {x["case_number"] for x in dclient.get("/v1/reviewer/queue", headers=who(r)).json()["items"]}  # noqa: E731
    for reviewer in ("reviewer1", "reviewer2", "reviewer3"):
        assert q(reviewer) == {c1["case_number"], c2["case_number"]}
    assert dclient.post(f"/v1/reviewer/cases/{c1['id']}/claim", headers=who("reviewer1")).status_code == 200
    # REVIEWER-2 can open the case REVIEWER-1 holds, but cannot decide it
    assert dclient.get(f"/v1/reviewer/cases/{c1['id']}", headers=who("reviewer2")).status_code == 200
    decision = {"decision": "affirm"}
    assert (
        dclient.post(f"/v1/reviewer/cases/{c1['id']}/decision", headers=who("reviewer2"), json=decision).status_code
        == 403
    )


def test_the_physician_without_a_fax_number_gives_a_failed_delivery(dclient, who, db, settings):
    from app.services.delivery import LetterDispatcher, SimulatedFaxSender

    case = make_case(dclient, who, "f2_frontdesk", "f2", "2c", "2a")
    assert dclient.post(f"/v1/reviewer/cases/{case['id']}/claim", headers=who("reviewer1")).status_code == 200
    assert (
        dclient.post(
            f"/v1/reviewer/cases/{case['id']}/decision", headers=who("reviewer1"), json={"decision": "affirm"}
        ).status_code
        == 200
    )
    assert dclient.post(f"/v1/admin/cases/{case['id']}/letters/release", headers=who("admin1")).status_code == 200
    LetterDispatcher(db, settings, FixedClock(), SimulatedFaxSender(settings.storage_dir)).dispatch_pending()
    rows = dclient.get("/v1/admin/deliveries", headers=who("admin2")).json()["items"]
    assert [r["status"] for r in rows if r["case_number"] == case["case_number"]] == ["failed"]


def test_the_two_admins_see_the_same_data_and_the_dataset_starts_with_no_cases(dclient, who):
    for admin in ("admin1", "admin2"):
        assert dclient.get("/v1/admin/cases", headers=who(admin)).json()["total"] == 0
        assert {f["name"] for f in dclient.get("/v1/admin/facilities", headers=who(admin)).json()["items"]} == {
            "FACILITY-1",
            "FACILITY-2",
        }


def test_every_demo_account_signs_in_to_its_own_portal(dclient):
    accounts = [
        ("admin1", "admin"),
        ("admin2", "admin"),
        ("reviewer1", "reviewer"),
        ("reviewer2", "reviewer"),
        ("reviewer3", "reviewer"),
        ("facility1.frontdesk", "provider"),
        ("facility1.billing", "provider"),
        ("facility2.frontdesk", "provider"),
    ]
    for username, portal in accounts:
        r = dclient.post("/v1/auth/login", json={"username": username, "password": DEMO_PASSWORD, "portal": portal})
        assert r.status_code == 200, (username, r.text)
    wrong = dclient.post(
        "/v1/auth/login", json={"username": "facility1.frontdesk", "password": DEMO_PASSWORD, "portal": "admin"}
    )
    assert wrong.status_code == 401
