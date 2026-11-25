"""Medicare Part A / Part B specific providers, and 'the physician must be part of THIS facility'."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.helpers import ALICE, PHYSICIAN_NPI, claim, created, decide, member_check, new_case, provider_check


def codes(entity) -> list[str]:
    return [r["code"] for r in entity["reasons"]]


# ----------------------------------------------------------------------------- physician must be part of the facility
@pytest.mark.parametrize(
    ("user", "facility", "physician_of_another_facility"),
    [
        ("office_pine_tree", "pine_tree", "akana"),  # F1 = Pine Tree, P3 works at Aloha (F2)
        ("office_aloha", "aloha", "hartwell"),  # and the other way round
        ("office_pine_tree", "pine_tree", "penn"),  # a real physician who works nowhere we know of
        ("office_desert_sun", "desert_sun", "marlowe"),  # works at Harbor
    ],
)
def test_a_physician_of_another_facility_is_refused_with_a_clear_message(
    user, facility, physician_of_another_facility, client, auth
):
    r = provider_check(client, auth, user=user, facility=facility, physician=physician_of_another_facility).json()
    assert r["eligible"] is False and r["physician"]["eligible"] is False
    assert codes(r["physician"]) == ["PHYSICIAN_NOT_AFFILIATED"]
    msg = r["physician"]["reasons"][0]["message"]
    assert PHYSICIAN_NPI[physician_of_another_facility] in msg and "is not part of" in msg
    assert r["facility"]["eligible"] is True  # the facility itself is fine; only the physician is the problem


def test_nothing_about_a_physician_of_another_facility_is_revealed(client, auth):
    r = provider_check(client, auth, physician="akana").json()
    phys = r["physician"]
    assert phys["name"] is None and phys["enrollment"] is None and phys["eligible"] is False
    assert "Aloha" not in str(r) and "Akana" not in str(r) and "Pacific" not in str(r)  # no name, workplace or MAC


def test_a_physician_who_is_part_of_two_facilities_would_work_for_each_but_not_for_a_third(client, auth, db, seeded):
    from app.models import FacilityPhysician

    # P3 (Akana) also joins Pine Tree: now Pine Tree may use him, Desert Sun still may not
    db.add(FacilityPhysician(facility_id=seeded.facilities["pine_tree"].id, physician_id=seeded.physicians["akana"].id))
    db.commit()
    assert provider_check(client, auth, physician="akana").json()["physician"]["eligible"] is True
    assert codes(
        provider_check(client, auth, user="office_desert_sun", facility="desert_sun", physician="akana").json()[
            "physician"
        ]
    ) == ["PHYSICIAN_NOT_AFFILIATED"]


def test_a_refused_physician_cannot_be_smuggled_into_a_case(client, auth):
    bad = provider_check(client, auth, physician="akana").json()
    ok_member = member_check(client, auth).json()
    r = new_case(client, auth, provider_check_id=bad["check_id"], member_check_id=ok_member["check_id"])
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "provider_check_id"
    assert "did not pass" in r.json()["error"]["details"][0]["message"]


# ----------------------------------------------------------------------------- Part A / Part B specific providers
PART_CASES = [
    # (user, facility, physician, part, place, facility_ok, physician_ok)
    ("office_pine_tree", "pine_tree", "brennan", "A", "hospital_outpatient", True, True),  # A facility + A physician
    (
        "office_pine_tree",
        "pine_tree",
        "hartwell",
        "B",
        "physician_office",
        True,
        True,
    ),  # B physician at a dual facility
    ("office_pine_tree", "pine_tree", "hartwell", "A", "hospital_outpatient", True, False),  # A case, B-only physician
    ("office_pine_tree", "pine_tree", "brennan", "B", "physician_office", True, False),  # B case, A-only physician
    (
        "office_aloha",
        "aloha",
        "akana",
        "A",
        "hospital_outpatient",
        False,
        False,
    ),  # A case, B-only facility AND physician
    (
        "office_harbor",
        "harbor",
        "marlowe",
        "A",
        "hospital_outpatient",
        True,
        True,
    ),  # A-only facility + A-only physician
    ("office_harbor", "harbor", "marlowe", "B", "physician_office", False, False),  # B case at an A-only facility
]


@pytest.mark.parametrize(("user", "facility", "physician", "part", "place", "fac_ok", "phys_ok"), PART_CASES)
def test_the_facility_and_the_physician_must_both_hold_the_chosen_part(
    client, auth, user, facility, physician, part, place, fac_ok, phys_ok
):
    r = provider_check(
        client, auth, user=user, facility=facility, physician=physician, part_type=part, place_of_service=place
    ).json()
    assert (r["facility"]["eligible"], r["physician"]["eligible"]) == (fac_ok, phys_ok)
    assert r["eligible"] is (fac_ok and phys_ok) and r["part_type"] == part
    for entity, ok in ((r["facility"], fac_ok), (r["physician"], phys_ok)):
        if ok:
            assert entity["enrollment"]["part_type"] == part
        else:
            assert codes(entity) == ["NO_APPROVED_ENROLLMENT"]


def test_the_message_says_which_part_they_do_hold(client, auth):
    r = provider_check(client, auth, physician="hartwell", part_type="A", place_of_service="hospital_outpatient").json()
    msg = r["physician"]["reasons"][0]["message"]
    assert "Part A enrollment" in msg and "enrolled in Part B only" in msg
    assert "Choose the other Medicare part" in r["physician"]["reasons"][0]["fix"]
    aloha = provider_check(
        client,
        auth,
        user="office_aloha",
        facility="aloha",
        physician="akana",
        part_type="A",
        place_of_service="hospital_outpatient",
    ).json()
    assert "enrolled in Part B only" in aloha["facility"]["reasons"][0]["message"]
    harbor = provider_check(client, auth, user="office_harbor", facility="harbor", physician="marlowe").json()
    assert "enrolled in Part A only" in harbor["facility"]["reasons"][0]["message"]


@pytest.mark.parametrize(
    ("part", "place", "ok"),
    [
        ("A", "hospital_outpatient", True),
        ("A", "physician_office", False),
        ("A", "home", False),
        ("B", "hospital_outpatient", False),
        ("B", "physician_office", True),
        ("B", "ambulatory_surgery_center", True),
        ("B", "home", True),
    ],
)
def test_the_place_of_service_must_suit_the_part(client, auth, part, place, ok):
    r = provider_check(client, auth, physician="brennan", part_type=part, place_of_service=place).json()
    mismatch = [x["code"] for x in r["reasons"]]
    assert (mismatch == []) is ok and (mismatch == ["PLACE_PART_MISMATCH"]) is (not ok)
    if not ok:
        assert r["eligible"] is False and "cannot be performed at" in r["reasons"][0]["message"]


def test_the_part_is_required_and_must_be_a_or_b(client, auth):
    body = {
        "facility_npi": "1000000012",
        "physician_npi": PHYSICIAN_NPI["hartwell"],
        "place_of_service": "physician_office",
        "date_of_service": "2026-12-15",
    }
    assert (
        client.post("/v1/provider/eligibility/provider", json=body, headers=auth("office_pine_tree")).status_code == 422
    )
    r = client.post(
        "/v1/provider/eligibility/provider", json=body | {"part_type": "C"}, headers=auth("office_pine_tree")
    )
    assert r.status_code == 422


# ----------------------------------------------------------------------------- the part follows the case
def test_the_part_is_stored_on_the_case_and_shown_to_everyone_who_may_see_it(client, auth, db):
    from sqlalchemy import select

    from app.models import CaseMetadata, EligibilityCheck

    case = created(client, auth, physician="brennan", part="A", place="hospital_outpatient")
    assert case["part_type"] == "A" and case["place_of_service"] == "hospital_outpatient"
    assert db.scalar(select(CaseMetadata.part_type)) == "A"
    assert db.scalars(select(EligibilityCheck.part_type).where(EligibilityCheck.kind == "provider")).all() == ["A"]
    claim(client, auth, case, "reviewer_lee")
    assert client.get(f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_lee")).json()["part_type"] == "A"
    assert client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()["part_type"] == "A"
    decide(client, auth, case, {"decision": "affirm"}, "reviewer_lee")


def test_the_part_a_happy_path_end_to_end_at_a_part_a_only_facility(client, auth):
    case = created(
        client,
        auth,
        user="office_harbor",
        facility="harbor",
        physician="marlowe",
        member=ALICE,
        part="A",
        place="hospital_outpatient",
    )
    assert case["part_type"] == "A" and case["physician_name"] == "Dr. Elias Marlowe"


# ----------------------------------------------------------------------------- the database refuses it too
def test_the_database_itself_refuses_a_case_whose_enrollments_do_not_match_its_part(client, auth, db, seeded):
    ok = created(client, auth)  # Part B case with Hartwell: the real, valid one
    row = db.execute(text("SELECT * FROM case_metadata WHERE case_id=:c"), {"c": ok["id"]}).mappings().one()
    part_b_enrollment = row["facility_enrollment_id"]

    def must_fail(sql, **params):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql), params)

    # make a second shell case, then try to attach this (Part B) metadata to it claiming Part A
    shell = db.execute(
        text("INSERT INTO cases (case_name, status) VALUES ('shell', 'ready_for_review') RETURNING id")
    ).scalar_one()
    insert = (
        "INSERT INTO case_metadata (case_id, facility_id, physician_id, facility_enrollment_id, physician_enrollment_id,"
        " member_id, requester_id, diagnosis_code, document_id, provider_check_id, member_check_id, date_of_service,"
        " place_of_service, part_type, submitted_by, created_at)"
        " SELECT :shell, facility_id, physician_id, facility_enrollment_id, physician_enrollment_id, member_id, requester_id,"
        " diagnosis_code, document_id, provider_check_id, member_check_id, date_of_service, place_of_service, :part,"
        " submitted_by, created_at FROM case_metadata WHERE case_id = :src"
    )
    must_fail(insert, shell=shell, part="A", src=ok["id"])  # Part A claimed, but both enrollments are Part B
    assert part_b_enrollment  # (kept so the intent is explicit)
    must_fail("UPDATE case_metadata SET part_type='A' WHERE case_id=:c", c=ok["id"])  # and a case's part is immutable
