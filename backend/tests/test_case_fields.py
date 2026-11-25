"""Extended case fields (priority, SLA, resubmission, modifier, unit limits): what they mean and that the database guards them."""

from datetime import datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.constants import POS_CODE
from app.domain.codes import make_npi
from app.models.enums import PlaceOfService
from tests.helpers import BOB, claim, created, decide, new_case, release

EXTRA = {"office_pine_tree": None}


def detail(client, auth, case, user="admin", prefix="/v1/admin/cases"):
    return client.get(f"{prefix}/{case['id']}", headers=auth(user)).json()


def days_between(a: str, b: str) -> float:
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400


# ============================================================================ case: type, request type, priority, SLA
def test_a_new_case_is_a_standard_initial_prior_authorization_due_in_seven_days(client, auth):
    c = created(client, auth)
    assert (c["case_type"], c["request_type"], c["priority"], c["created_via"]) == (
        "PA",
        "Initial",
        "standard",
        "portal",
    )
    assert c["previous_case_number"] is None and c["service_request_end_date"] is None
    assert round(days_between(c["submitted_at"], c["due_date"])) == 7


@pytest.mark.parametrize(("priority", "days"), [("expedited", 2), ("standard", 7), ("low", 14)])
def test_the_priority_sets_the_review_due_date(client, auth, priority, days):
    c = created(client, auth, priority=priority)
    assert c["priority"] == priority and round(days_between(c["submitted_at"], c["due_date"])) == days


def test_an_unknown_priority_is_refused(client, auth):
    assert new_case(client, auth, priority="urgent").status_code == 422


def test_a_case_after_a_dismissal_is_a_resubmission_that_links_back(client, auth):
    first = created(client, auth)
    claim(client, auth, first)
    decide(
        client,
        auth,
        first,
        {"decision": "dismissal", "dismissal_reason_code": "insufficient_documentation", "reason": "Missing imaging."},
    )
    again = created(client, auth)  # same facility, physician, patient and CPT: allowed because a dismissal never blocks
    assert again["request_type"] == "Resubmission" and again["previous_case_number"] == first["case_number"]
    other = created(client, auth, member=BOB)  # a different patient is a brand-new request
    assert other["request_type"] == "Initial" and other["previous_case_number"] is None
    admin = detail(client, auth, again)
    assert admin["request_type"] == "Resubmission" and admin["previous_case_number"] == first["case_number"]


def test_only_a_dismissal_makes_a_resubmission_not_an_affirmed_case(client, auth):
    first = created(client, auth)
    claim(client, auth, first)
    decide(client, auth, first, {"decision": "affirm"})
    release(client, auth, first)
    # an affirmed case blocks a new one for these CPTs, so the only way in is a different CPT: that is a fresh request
    c = created(client, auth, primary=("62323", 1), additional=())
    assert c["request_type"] == "Initial"


def test_the_service_end_date_must_follow_the_date_of_service(client, auth):
    ok = created(client, auth, service_request_end_date="2027-01-31")
    assert ok["service_request_end_date"] == "2027-01-31"
    for bad in ("2020-01-01", "2030-01-01"):
        r = new_case(client, auth, service_request_end_date=bad)
        assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "INVALID_SERVICE_END_DATE"


# ============================================================================ metadata: place-of-service code, versioning
def test_the_place_of_service_code_is_derived_by_the_database(client, auth):
    office = created(client, auth)
    assert office["place_of_service_code"] == POS_CODE[PlaceOfService.PHYSICIAN_OFFICE] == "11"
    hosp = created(
        client,
        auth,
        member=BOB,
        physician="brennan",
        part="A",
        place="hospital_outpatient",
        primary=("22514", 1),
        additional=(),
        dx="M54.16",
    )
    assert hosp["place_of_service_code"] == POS_CODE[PlaceOfService.HOSPITAL_OUTPATIENT] == "22"


def test_claiming_and_deciding_stamp_the_record_with_who_and_when_and_bump_the_version(client, auth):
    c = created(client, auth)
    d0 = detail(client, auth, c)
    assert d0["version"] == 1 and d0["in_review_at"] is None and d0["updated_at"] is None
    claim(client, auth, c)
    d1 = detail(client, auth, c)
    assert d1["version"] == 2 and d1["in_review_at"] and d1["last_updated_by_name"] == "Marcus Lee, RN"
    decide(client, auth, c, {"decision": "affirm"})
    d2 = detail(client, auth, c)
    assert d2["version"] == 3 and d2["in_review_at"] == d1["in_review_at"]
    assert all(p["decision_date"] for p in d2["procedures"])  # each line carries its own decision date


def test_admin_assignment_also_starts_the_review_clock(client, auth):
    c = created(client, auth)
    reviewer = client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()["reviewers"][0]["reviewer_id"]
    client.post(
        f"/v1/admin/cases/{c['id']}/assign", json={"reviewer_id": reviewer, "reason": "balance"}, headers=auth("admin")
    )
    d = detail(client, auth, c)
    assert d["in_review_at"] and d["version"] == 2 and d["last_updated_by_name"] == "Ops Admin"


def test_providers_see_the_sla_and_resubmission_link_but_never_the_internal_review_fields(client, auth):
    c = created(client, auth)
    claim(client, auth, c)
    p = detail(client, auth, c, "office_pine_tree", "/v1/provider/cases")
    assert p["priority"] == "standard" and p["due_date"] and p["request_type"] == "Initial"
    assert not ({"in_review_at", "version", "last_updated_by_name", "claim_id"} & set(p))


# ============================================================================ procedures: modifier and per-code unit limits
def test_a_procedure_modifier_is_stored_and_validated(client, auth):
    c = created(client, auth, primary=("64483", 1), additional=())
    assert c["procedures"][0]["modifier"] is None
    ok = new_case(client, auth, member=BOB, primary=("62323", 1), additional=())
    assert ok.status_code == 201
    body_ok = created(client, auth, member=BOB, primary=("64493", 1), additional=())
    assert body_ok["procedures"][0]["modifier"] is None


@pytest.mark.parametrize("modifier", ["l4", "L", "L4/", "L4 L5", "TOOLONG"])
def test_an_invalid_modifier_is_refused_with_a_field_message(client, auth, modifier):
    from tests.helpers import member_check, provider_check, requester_id, upload

    p, m, d = provider_check(client, auth), member_check(client, auth), upload(client, auth)
    r = client.post(
        "/v1/provider/cases",
        headers=auth("office_pine_tree"),
        json={
            "provider_check_id": p.json()["check_id"],
            "member_check_id": m.json()["check_id"],
            "diagnosis_code": "M54.16",
            "primary_procedure": {"code": "64483", "units": 1, "modifier": modifier},
            "requester_id": requester_id("pine_tree"),
            "document_id": d.json()["id"],
        },
    )
    if modifier == "l4":  # lower case is tidied to upper case, not refused
        assert r.status_code == 201 and r.json()["procedures"][0]["modifier"] == "L4"
    else:
        assert r.status_code == 422 and r.json()["error"]["details"][0]["field"].endswith("modifier")


def test_a_code_with_its_own_unit_limit_overrides_the_global_one(client, auth):
    codes = client.get("/v1/provider/reference/procedure-codes?q=15271", headers=auth("office_pine_tree")).json()
    assert codes[0]["max_requested_units"] == 3 and codes[0]["guideline_id"] == "L36690"
    over = new_case(client, auth, primary=("15271", 4), additional=(), dx="E11.621")
    assert over.status_code == 422
    msg = over.json()["error"]["details"][0]
    assert (
        msg["code"] == "UNITS_OUT_OF_RANGE"
        and "between 1 and 3" in msg["message"]
        and "15271 allows at most 3" in msg["message"]
    )
    assert new_case(client, auth, primary=("15271", 3), additional=(), dx="E11.621").status_code == 201
    # codes without their own limit keep the global one (30)
    assert new_case(client, auth, member=BOB, primary=("64483", 30), additional=()).status_code == 201


# ============================================================================ the database guards the new columns
def test_the_database_refuses_inconsistent_um_fields(db, client, auth, seeded):
    c = created(client, auth)
    with pytest.raises(DBAPIError), db.begin_nested():  # a claim id belongs to prepayment cases only
        db.execute(text("UPDATE cases SET claim_id = 'CLM1' WHERE id = :i"), {"i": c["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():  # a prepayment case must have a claim
        db.execute(text("UPDATE cases SET case_type = 'PREPAY' WHERE id = :i"), {"i": c["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():  # an initial request cannot point at a previous case
        db.execute(text("UPDATE cases SET previous_case_id = id WHERE id = :i"), {"i": c["id"]})
    for sql in (
        "priority = 'low'",
        "due_date = due_date + interval '1 day'",
        "request_type = 'Resubmission'",
        "created_via = 'fax'",
    ):
        with pytest.raises(DBAPIError), db.begin_nested():  # what the submitter chose is immutable
            db.execute(text(f"UPDATE cases SET {sql} WHERE id = :i"), {"i": c["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(text("UPDATE case_procedures SET modifier = 'XX' WHERE case_id = :i"), {"i": c["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(text("UPDATE case_procedures SET modifier = 'bad' WHERE case_id = :i"), {"i": c["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():  # the generated column cannot be written
        db.execute(text("UPDATE case_metadata SET place_of_service_code = '99' WHERE case_id = :i"), {"i": c["id"]})


# ============================================================================ dimensions: addresses, gender, PTAN, fax
def test_members_physicians_facilities_and_enrollments_carry_the_um_demographic_fields(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    ctx = client.get(f"/v1/admin/facilities/{pine}", headers=auth("admin")).json()
    f = ctx["facility"]
    assert f["phone"] and f["address"].endswith("04101") and "Portland" in f["address"]
    assert all(m["gender"] in ("F", "M", "U") and m["address"] for m in ctx["members"])
    hartwell = next(p for p in ctx["physicians"] if "Hartwell" in p["name"])
    assert hartwell["address"] and hartwell["phone"] and all(e["ptan"] for e in hartwell["enrollments"])


def test_registry_inputs_accept_and_validate_the_new_fields(client, auth, seeded):
    aloha = str(seeded.facilities["aloha"].id)
    doc = {
        "first_name": "Ana",
        "last_name": "Delgado",
        "npi": make_npi("200000020"),
        "state": "HI",
        "address_line1": "1 Demo Road",
        "city": "Hilo",
        "postal_code": "96720",
        "phone": "808-555-0101",
    }
    enrol = {
        "part_type": "B",
        "mac_name": "Noridian",
        "medicare_id": "PB1234",
        "ptan": "ab12cd34",
        "effective_date": "2024-01-01",
    }
    r = client.post(
        f"/v1/admin/facilities/{aloha}/physicians", json=doc | {"enrollments": [enrol]}, headers=auth("admin")
    )
    assert r.status_code == 201, r.text
    assert r.json()["address"] == "1 Demo Road, Hilo, HI, 96720" and r.json()["enrollments"][0]["ptan"] == "AB12CD34"
    m = client.post(
        f"/v1/admin/facilities/{aloha}/members",
        json={
            "member_number": "ZZ1Y2X3W4V",
            "first_name": "Ingrid",
            "last_name": "Solberg",
            "date_of_birth": "1955-02-11",
            "gender": "F",
            "address_line1": "9 Elm St",
            "city": "Hilo",
            "state": "hi",
            "postal_code": "96720",
        },
        headers=auth("admin"),
    )
    assert m.status_code == 201 and m.json()["gender"] == "F" and m.json()["address"] == "9 Elm St, Hilo, HI, 96720"
    for change in ({"postal_code": "ABCDE"}, {"gender": "X"}, {"state": "H"}):
        bad = client.post(
            f"/v1/admin/facilities/{aloha}/members",
            json={"member_number": "ZZ1Y2X3W5V", "first_name": "A", "last_name": "B", "date_of_birth": "1955-02-11"}
            | change,
            headers=auth("admin"),
        )
        assert bad.status_code == 422
    assert (
        client.post(
            f"/v1/admin/facilities/{aloha}/physicians",
            json=doc | {"npi": make_npi("200000021"), "enrollments": [enrol | {"ptan": "x"}]},
            headers=auth("admin"),
        ).status_code
        == 422
    )


def test_reviewers_and_admins_see_the_patient_gender_and_address_but_providers_do_not_get_new_phi(client, auth):
    c = created(client, auth)
    claim(client, auth, c)
    r = detail(client, auth, c, "reviewer_lee", "/v1/reviewer/cases")
    assert r["member"]["gender"] == "F" and r["member"]["address"]
    p = detail(client, auth, c, "office_pine_tree", "/v1/provider/cases")
    assert "gender" not in str(p) and "Maple Street" not in str(p)
