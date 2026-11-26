"""Who may add facilities, physicians and members, how approvals work, and that it all feeds the wizard.

Physicians: staff request (with Part A/B details) -> the facility approves -> admin approves -> usable.
Members: staff add (with coverage) and the facility or one of its physicians approves -> usable at once."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.domain.codes import make_npi
from app.models import FacilityPatient, FacilityPhysician, Member, RegistryEvent
from app.models.enums import Role
from app.security.tokens import issue_token
from tests.helpers import ALICE, DOS, PDF, created, provider_check

NEW_MEMBER = {
    "member_number": "zz9y8x7w6v",
    "first_name": "Ingrid",
    "last_name": "Solberg",
    "date_of_birth": "1955-02-11",
}
NEW_PHYSICIAN = {
    "first_name": "Ana",
    "last_name": "Delgado",
    "npi": make_npi("200000020"),
    "specialty": "Orthopedic Surgery",
    "state": "ME",
    "fax_number": "2075550199",
}
ENROLLMENT_B = {
    "part_type": "B",
    "mac_name": "Northeast MAC",
    "medicare_id": "PB900001",
    "effective_date": "2024-01-01",
}
COVERAGE = {"plan_name": "Oxbridge Medicare Advantage PPO", "start_date": "2024-01-01"}
STAFF_MEMBER = NEW_MEMBER | {"coverage": COVERAGE, "approved_by": {"kind": "facility"}}
STAFF_PHYSICIAN = NEW_PHYSICIAN | {
    "enrollments": [
        {k: v for k, v in ENROLLMENT_B.items()},
        ENROLLMENT_B | {"part_type": "A", "medicare_id": "PA900001"},
    ]
}


def request_physician(client, auth, user="office_pine_tree", body=None):
    r = post(client, auth, user, "/v1/provider/physicians", body or STAFF_PHYSICIAN)
    assert r.status_code == 201, r.text
    return r.json()


def fully_approve(client, auth, physician_id, facility_id, user="office_pine_tree"):
    assert post(client, auth, user, f"/v1/provider/physicians/{physician_id}/approve").status_code == 200
    r = post(client, auth, "admin", f"/v1/admin/facilities/{facility_id}/physicians/{physician_id}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def post(client, auth, user, path, body=None):
    return client.post(path, json=body, headers=auth(user))


# ============================================================================ facility staff: members
def test_staff_add_a_member_to_their_own_facility_only(client, auth):
    r = post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["member_number"] == "ZZ9Y8X7W6V" and body["name"] == "Ingrid Solberg"  # normalised to upper case
    assert body["coverage_in_force"] is True  # the facility supplies coverage: no admin step for members
    assert body["approved_by"] == "Pine Tree Regional Medical Center"
    mine = client.get("/v1/provider/members", headers=auth("office_pine_tree")).json()
    assert "ZZ9Y8X7W6V" in {m["member_number"] for m in mine}
    theirs = client.get("/v1/provider/members", headers=auth("office_aloha")).json()
    assert "ZZ9Y8X7W6V" not in {m["member_number"] for m in theirs}  # another facility never sees them
    colleague = client.get("/v1/provider/members", headers=auth("office_pine_tree_2")).json()
    assert "ZZ9Y8X7W6V" in {m["member_number"] for m in colleague}  # facility-level sharing


def test_a_member_approved_by_the_facility_is_usable_without_any_admin(client, auth):
    post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER)
    r = client.post(
        "/v1/provider/eligibility/member",
        headers=auth("office_pine_tree"),
        json={
            "member_number": "ZZ9Y8X7W6V",
            "first_name": "Ingrid",
            "last_name": "Solberg",
            "date_of_birth": "1955-02-11",
            "date_of_service": DOS,
        },
    ).json()
    assert r["eligible"] is True


def test_a_member_can_be_approved_by_one_of_the_facilitys_physicians(client, auth, seeded, db):
    hartwell = next(
        p
        for p in client.get("/v1/provider/physicians", headers=auth("office_pine_tree")).json()
        if "Hartwell" in p["name"]
    )
    body = STAFF_MEMBER | {"approved_by": {"kind": "physician", "physician_id": hartwell["id"]}}
    r = post(client, auth, "office_pine_tree", "/v1/provider/members", body)
    assert r.status_code == 201 and r.json()["approved_by"] == "Dr. Naomi Hartwell"
    # ... recorded in the database against the facility and the physician (admins do not see it until a case exists)
    event = db.scalars(select(RegistryEvent).where(RegistryEvent.action == "member_added")).one()
    assert event.details["approved_by"] == "Dr. Naomi Hartwell"


def test_the_approving_physician_must_be_an_approved_physician_of_the_same_facility(client, auth, seeded):
    akana = next(  # Aloha's physician
        p for p in client.get("/v1/provider/physicians", headers=auth("office_aloha")).json() if "Akana" in p["name"]
    )
    r = post(
        client,
        auth,
        "office_pine_tree",
        "/v1/provider/members",
        STAFF_MEMBER | {"approved_by": {"kind": "physician", "physician_id": akana["id"]}},
    )
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "approved_by"
    # a physician whose own request is still pending cannot approve anyone either
    pending = request_physician(client, auth)
    r = post(
        client,
        auth,
        "office_pine_tree",
        "/v1/provider/members",
        STAFF_MEMBER | {"approved_by": {"kind": "physician", "physician_id": pending["id"]}},
    )
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "approved_by"
    assert (
        post(
            client,
            auth,
            "office_pine_tree",
            "/v1/provider/members",
            STAFF_MEMBER | {"approved_by": {"kind": "physician"}},
        ).status_code
        == 422
    )


def test_a_member_needs_coverage_details_from_the_facility(client, auth):
    assert post(client, auth, "office_pine_tree", "/v1/provider/members", NEW_MEMBER).status_code == 422
    bad = STAFF_MEMBER | {"coverage": COVERAGE | {"end_date": "2023-01-01"}}
    assert post(client, auth, "office_pine_tree", "/v1/provider/members", bad).status_code == 422


@pytest.mark.parametrize("number", ["1EG4TE5MK73", "3QR2ST6UV58", "1eg4te5mk73"])
def test_a_member_number_that_exists_is_refused_the_same_way_whoever_owns_it(client, auth, number):
    r = post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER | {"member_number": number})
    assert r.status_code == 409 and r.json()["error"]["code"] == "MEMBER_NUMBER_UNAVAILABLE"
    assert "Alice" not in r.text and "Nakamura" not in r.text  # nothing about the existing member leaks


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"member_number": "AB 12"}, "member_number"),
        ({"member_number": "x"}, "member_number"),
        ({"first_name": "R2@D2"}, "first_name"),
        ({"last_name": ""}, "last_name"),
        ({"date_of_birth": "2999-01-01"}, "date_of_birth"),
        ({"date_of_birth": "1850-01-01"}, "date_of_birth"),
        ({"date_of_birth": "not-a-date"}, "date_of_birth"),
    ],
)
def test_member_fields_are_validated_with_field_level_messages(client, auth, change, field):
    r = post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER | change)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == field
    assert not r.json()["error"]["details"][0]["message"].startswith("Value error")


# ============================================================================ facility staff: physicians
def test_staff_request_a_physician_with_part_a_and_b_details(client, auth):
    body = request_physician(client, auth)
    assert body["name"] == "Dr. Ana Delgado" and body["fax_number"] == "207-555-0199"  # fax normalised
    assert body["approval_status"] == "awaiting_facility"
    assert body["verified"] is False and body["parts"] == []  # nothing counts until BOTH approvals
    assert sorted((e["part_type"], e["status"]) for e in body["enrollments"]) == [("A", "pending"), ("B", "pending")]
    assert "Dr. Ana Delgado" in [
        p["name"] for p in client.get("/v1/provider/physicians", headers=auth("office_pine_tree")).json()
    ]
    assert "Dr. Ana Delgado" not in [
        p["name"] for p in client.get("/v1/provider/physicians", headers=auth("office_aloha")).json()
    ]
    # the wizard's list (and chips) only offer approved physicians
    ctx = client.get("/v1/provider/context", headers=auth("office_pine_tree")).json()
    assert "Dr. Ana Delgado" not in [p["name"] for p in ctx["physicians"]]


def test_staff_cannot_mark_their_own_enrollment_as_approved(client, auth):
    sneaky = STAFF_PHYSICIAN | {"enrollments": [ENROLLMENT_B | {"status": "approved"}]}
    assert (
        post(client, auth, "office_pine_tree", "/v1/provider/physicians", sneaky).status_code == 422
    )  # no 'status' field
    assert (
        post(client, auth, "office_pine_tree", "/v1/provider/physicians", NEW_PHYSICIAN).status_code == 422
    )  # details required
    twice = STAFF_PHYSICIAN | {"enrollments": [ENROLLMENT_B, ENROLLMENT_B]}
    assert post(client, auth, "office_pine_tree", "/v1/provider/physicians", twice).status_code == 422


_VALID = make_npi("200000020")
BAD_CHECK_DIGIT = _VALID[:-1] + str((int(_VALID[-1]) + 1) % 10)  # guaranteed wrong


@pytest.mark.parametrize("npi", ["2000000036", BAD_CHECK_DIGIT])
def test_an_npi_that_is_registered_or_invalid_is_refused(client, auth, npi):
    r = post(client, auth, "office_pine_tree", "/v1/provider/physicians", STAFF_PHYSICIAN | {"npi": npi})
    code = r.json()["error"]["code"]
    assert (r.status_code, code) in {(409, "NPI_ALREADY_REGISTERED"), (422, "VALIDATION_FAILED")}
    if r.status_code == 409:
        assert "Akana" not in r.text  # nothing about the existing physician leaks


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"npi": "1234567890"}, "npi"),
        ({"state": "M1"}, "state"),
        ({"fax_number": "555"}, "fax_number"),
        ({"first_name": "<b>x</b>"}, "first_name"),
    ],
)
def test_physician_fields_are_validated(client, auth, change, field):
    r = post(client, auth, "office_pine_tree", "/v1/provider/physicians", STAFF_PHYSICIAN | change)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == field


def step1(client, auth, user="office_pine_tree", npi=None, facility_npi="1000000012"):
    return provider_check(
        client, auth, user=user, physician_npi=npi or NEW_PHYSICIAN["npi"], facility_npi=facility_npi
    ).json()


def test_a_new_physician_needs_the_facility_then_the_admin_before_a_case_can_be_created(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    doc = request_physician(client, auth)
    # 1) just requested: refused, and the message says what is missing
    r = step1(client, auth)
    reason = r["physician"]["reasons"][0]
    assert r["facility"]["eligible"] is True and r["physician"]["eligible"] is False
    assert (
        reason["code"] == "PHYSICIAN_AWAITING_APPROVAL" and "waiting for your facility to approve" in reason["message"]
    )
    # admin cannot jump the queue: the facility has not approved yet
    early = post(client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians/{doc['id']}/approve")
    assert early.status_code == 409 and early.json()["error"]["code"] == "INVALID_APPROVAL_STATE"
    assert client.get("/v1/admin/physician-approvals", headers=auth("admin")).json() == []

    # 2) the facility approves: now it waits for the admin, and shows in the admin queue
    ok = post(client, auth, "office_pine_tree", f"/v1/provider/physicians/{doc['id']}/approve")
    assert ok.status_code == 200 and ok.json()["approval_status"] == "awaiting_admin"
    assert "operations team" in step1(client, auth)["physician"]["reasons"][0]["message"]
    again = post(client, auth, "office_pine_tree", f"/v1/provider/physicians/{doc['id']}/approve")
    assert again.status_code == 409  # cannot approve twice
    queue = client.get("/v1/admin/physician-approvals", headers=auth("admin")).json()
    assert [(q["facility_name"], q["physician"]["name"], q["facility_approved_by"]) for q in queue] == [
        ("Pine Tree Regional Medical Center", "Dr. Ana Delgado", "Pine Tree front desk")
    ]
    assert sorted(e["part_type"] for e in queue[0]["physician"]["enrollments"]) == ["A", "B"]

    # 3) the admin approves: the pending enrollments become approved and the physician is usable
    done = post(client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians/{doc['id']}/approve").json()
    assert done["approval_status"] == "approved" and done["parts"] == ["A", "B"] and done["verified"] is True
    r = step1(client, auth)
    assert r["physician"]["eligible"] is True
    ctx = client.get("/v1/provider/context", headers=auth("office_pine_tree")).json()
    assert "Dr. Ana Delgado" in [p["name"] for p in ctx["physicians"]]
    assert client.get("/v1/admin/physician-approvals", headers=auth("admin")).json() == []


def test_admin_can_reject_a_request_with_a_reason_the_facility_can_read(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    doc = request_physician(client, auth)
    post(client, auth, "office_pine_tree", f"/v1/provider/physicians/{doc['id']}/approve")
    assert (
        post(
            client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians/{doc['id']}/reject", {"reason": ""}
        ).status_code
        == 422
    )
    r = post(
        client,
        auth,
        "admin",
        f"/v1/admin/facilities/{pine}/physicians/{doc['id']}/reject",
        {"reason": "Medicare ID does not match"},
    )
    assert r.status_code == 200 and r.json()["approval_status"] == "rejected"
    mine = next(
        p
        for p in client.get("/v1/provider/physicians", headers=auth("office_pine_tree")).json()
        if p["id"] == doc["id"]
    )
    assert mine["approval_status"] == "rejected" and mine["rejection_reason"] == "Medicare ID does not match"
    assert all(e["status"] == "revoked" for e in mine["enrollments"])
    assert step1(client, auth)["physician"]["reasons"][0]["code"] == "PHYSICIAN_AWAITING_APPROVAL"
    # decided requests cannot be decided again
    assert post(client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians/{doc['id']}/approve").status_code == 409


def test_only_the_requesting_facility_can_approve_its_request(client, auth):
    doc = request_physician(client, auth)
    assert post(client, auth, "office_aloha", f"/v1/provider/physicians/{doc['id']}/approve").status_code == 404
    assert post(client, auth, "reviewer_lee", f"/v1/provider/physicians/{doc['id']}/approve").status_code == 403
    assert post(client, auth, "member_alice", f"/v1/provider/physicians/{doc['id']}/approve").status_code == 403


def test_the_database_refuses_a_case_for_a_physician_that_is_not_approved(client, auth, db, seeded):
    request_physician(client, auth)
    db.execute(
        text(
            "UPDATE facility_physicians SET approval_status = 'awaiting_admin'"
            ", facility_approved_by_user_id = requested_by_user_id WHERE requested_by_user_id IS NOT NULL"
        )
    )
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text("UPDATE facility_physicians SET approval_status = 'rejected' WHERE requested_by_user_id IS NOT NULL")
        )  # no reason
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text(
                "UPDATE facility_physicians SET approval_status = 'awaiting_admin', facility_approved_by_user_id = NULL "
                "WHERE requested_by_user_id IS NOT NULL"
            )
        )  # admin queue needs a facility approval


# ============================================================================ who is NOT allowed
@pytest.mark.parametrize("user", ["member_alice", "reviewer_lee"])
def test_members_and_reviewers_cannot_add_anything(client, auth, user):
    for path, body in (("/v1/provider/members", STAFF_MEMBER), ("/v1/provider/physicians", STAFF_PHYSICIAN)):
        assert post(client, auth, user, path, body).status_code == 403
    assert client.get("/v1/provider/members", headers=auth(user)).status_code == 403


def test_staff_cannot_use_admin_powers(client, auth, seeded):
    fid = str(seeded.facilities["pine_tree"].id)
    facility = {
        "name": "X Clinic",
        "npi": make_npi("100000090"),
        "facility_type": "physician_office",
        "state": "ME",
        "timezone": "America/New_York",
        "staff_display_name": "Nobody",
        "staff_username": "nobody.user",
        "staff_password": "Passw0rd!x",
    }
    for path, body in (
        ("/v1/admin/facilities", facility),
        (f"/v1/admin/facilities/{fid}/physicians", NEW_PHYSICIAN),
        (f"/v1/admin/facilities/{fid}/members", NEW_MEMBER),
        ("/v1/admin/enrollments", ENROLLMENT_B | {"owner_type": "facility", "owner_id": fid}),
    ):
        assert post(client, auth, "office_pine_tree", path, body).status_code == 403, path
    for path in (
        "/v1/admin/facilities",
        "/v1/admin/verification-queue",
        "/v1/admin/physician-approvals",
        "/v1/admin/registry-events",
        "/v1/admin/members",
        "/v1/admin/physicians",
    ):
        assert client.get(path, headers=auth("office_pine_tree")).status_code == 403, path


# ============================================================================ admin
def test_admin_registers_a_provider_with_a_staff_login_and_verified_enrollments(client, auth, settings, db):
    npi = make_npi("100000090")
    facility = {
        "name": "Maple Grove Orthopedics",
        "npi": npi,
        "facility_type": "physician_office",
        "state": "ME",
        "timezone": "America/New_York",
        "staff_display_name": "Maple front desk",
        "staff_username": "maple.frontdesk",
        "staff_password": "Passw0rd!x",
        "enrollments": [ENROLLMENT_B | {"medicare_id": "FB900001"}],
        "requester": {"name": "Rita Voss", "title": "Coordinator"},
    }
    r = post(client, auth, "admin", "/v1/admin/facilities", facility)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (
        body["name"] == "Maple Grove Orthopedics"
        and body["parts"] == ["B"]
        and body["verified"] is True
        and body["staff"] == ["Maple front desk"]
    )
    # the new staff login really works, and sees only its own (empty) facility
    token = issue_token(settings, body["staff_user_id"], Role.PROVIDER_OFFICE)
    ctx = client.get("/v1/provider/context", headers={"Authorization": f"Bearer {token}"}).json()
    assert (
        ctx["facility"]["npi"] == npi
        and ctx["physicians"] == []
        and [r["name"] for r in ctx["requesters"]] == ["Rita Voss"]
    )
    assert client.get("/v1/provider/cases", headers={"Authorization": f"Bearer {token}"}).json()["total"] == 0
    # audited
    ev = db.scalars(select(RegistryEvent).where(RegistryEvent.action == "facility_registered")).one()
    assert ev.actor_role == "admin" and str(ev.details["staff_user_id"]) == str(body["staff_user_id"])


def test_a_facility_npi_must_be_new_and_valid(client, auth):
    base = {
        "name": "Dup Clinic",
        "npi": "1000000012",
        "facility_type": "home",
        "state": "ME",
        "timezone": "America/New_York",
        "staff_display_name": "Dup staff",
        "staff_username": "dup.staff",
        "staff_password": "Passw0rd!x",
    }
    assert post(client, auth, "admin", "/v1/admin/facilities", base).json()["error"]["code"] == "NPI_ALREADY_REGISTERED"
    for change, field in (
        ({"npi": "1234567890"}, "npi"),
        ({"timezone": "Mars/Base"}, "timezone"),
        ({"facility_type": "spaceship"}, "facility_type"),
    ):
        r = post(client, auth, "admin", "/v1/admin/facilities", base | {"npi": make_npi("100000091")} | change)
        assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == field


def test_admin_can_do_everything_staff_can_for_any_facility(client, auth, seeded):
    fid = str(seeded.facilities["aloha"].id)
    p = post(
        client, auth, "admin", f"/v1/admin/facilities/{fid}/physicians", NEW_PHYSICIAN | {"enrollments": [ENROLLMENT_B]}
    )
    assert (
        p.status_code == 201
        and p.json()["verified"] is True
        and p.json()["parts"] == ["B"]
        and p.json()["facilities"] == ["Aloha Surgery Center"]
    )
    m = post(client, auth, "admin", f"/v1/admin/facilities/{fid}/members", NEW_MEMBER | {"coverage": COVERAGE})
    assert (
        m.status_code == 201
        and m.json()["coverage_in_force"] is True
        and m.json()["facilities"] == ["Aloha Surgery Center"]
    )


def test_admin_links_existing_physicians_and_members_instead_of_duplicating_them(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    link = post(
        client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians/link", {"npi": "2000000036"}
    )  # Dr. Akana (Aloha)
    assert link.status_code == 200 and sorted(link.json()["facilities"]) == [
        "Aloha Surgery Center",
        "Pine Tree Regional Medical Center",
    ]
    assert (
        provider_check(client, auth, physician="akana").json()["physician"]["eligible"] is True
    )  # now part of Pine Tree
    again = post(
        client, auth, "admin", f"/v1/admin/facilities/{pine}/physicians", NEW_PHYSICIAN | {"npi": "2000000036"}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "NPI_ALREADY_REGISTERED"
    carol = {
        "member_number": "3QR2ST6UV58",
        "first_name": "Carol",
        "last_name": "Nakamura",
        "date_of_birth": "1944-11-30",
    }
    assert post(client, auth, "admin", f"/v1/admin/facilities/{pine}/members", carol).status_code == 200  # linked
    wrong = post(client, auth, "admin", f"/v1/admin/facilities/{pine}/members", carol | {"date_of_birth": "1944-11-29"})
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "MEMBER_DETAILS_MISMATCH"
    assert (
        post(
            client, auth, "admin", "/v1/admin/facilities/00000000-0000-0000-0000-000000000000/members", carol
        ).status_code
        == 404
    )


def test_the_verification_queue_lists_what_needs_verifying_and_empties_as_admin_fixes_it(client, auth, seeded):
    # an approved physician with no enrollment is admin's to verify; a member with no coverage and no case is not shown
    aloha = str(seeded.facilities["aloha"].id)
    pid = post(client, auth, "admin", f"/v1/admin/facilities/{aloha}/physicians", NEW_PHYSICIAN).json()["id"]
    mid = post(client, auth, "admin", f"/v1/admin/facilities/{aloha}/members", NEW_MEMBER).json()["id"]
    q = client.get("/v1/admin/verification-queue", headers=auth("admin")).json()
    assert pid in [p["id"] for p in q["physicians"]]
    assert mid not in [m["id"] for m in q["members"]]  # no case yet, so admins do not see this member
    assert "Grace L Delacroix" not in [m["name"] for m in q["members"]]
    # a physician still moving through approval is NOT in this list (it is under physician_approvals)
    pending = request_physician(client, auth, body=STAFF_PHYSICIAN | {"npi": make_npi("200000021")})
    q = client.get("/v1/admin/verification-queue", headers=auth("admin")).json()
    assert pending["id"] not in [p["id"] for p in q["physicians"]]
    assert (
        post(
            client, auth, "admin", "/v1/admin/enrollments", ENROLLMENT_B | {"owner_type": "physician", "owner_id": pid}
        ).status_code
        == 201
    )
    assert post(client, auth, "admin", f"/v1/admin/members/{mid}/coverages", COVERAGE).status_code == 201
    q = client.get("/v1/admin/verification-queue", headers=auth("admin")).json()
    assert pid not in [p["id"] for p in q["physicians"]] and mid not in [m["id"] for m in q["members"]]
    bad = post(
        client,
        auth,
        "admin",
        "/v1/admin/enrollments",
        ENROLLMENT_B | {"owner_type": "physician", "owner_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert bad.status_code == 404
    assert (
        post(
            client,
            auth,
            "admin",
            "/v1/admin/enrollments",
            ENROLLMENT_B | {"owner_type": "physician", "owner_id": pid, "end_date": "2023-01-01"},
        ).status_code
        == 422
    )


# ============================================================================ the whole point: it feeds the wizard
def test_a_brand_new_facility_physician_and_member_complete_the_whole_wizard(client, auth, settings):
    """Admin registers a provider; its staff add a physician and a member; admin verifies; a case is created."""
    npi = make_npi("100000090")
    fac = post(
        client,
        auth,
        "admin",
        "/v1/admin/facilities",
        {
            "name": "Maple Grove Orthopedics",
            "npi": npi,
            "facility_type": "physician_office",
            "state": "ME",
            "timezone": "America/New_York",
            "staff_display_name": "Maple front desk",
            "staff_username": "maple.frontdesk",
            "staff_password": "Passw0rd!x",
            "enrollments": [ENROLLMENT_B | {"medicare_id": "FB900001"}],
            "requester": {"name": "Rita Voss"},
        },
    ).json()
    staff = {"Authorization": "Bearer " + issue_token(settings, fac["staff_user_id"], Role.PROVIDER_OFFICE)}

    doc = client.post("/v1/provider/physicians", json=STAFF_PHYSICIAN, headers=staff).json()
    assert client.post("/v1/provider/members", json=STAFF_MEMBER, headers=staff).status_code == 201

    def step1():
        return client.post(
            "/v1/provider/eligibility/provider",
            headers=staff,
            json={
                "facility_npi": npi,
                "physician_npi": NEW_PHYSICIAN["npi"],
                "part_type": "B",
                "place_of_service": "physician_office",
                "date_of_service": DOS,
            },
        ).json()

    def step2():
        return client.post(
            "/v1/provider/eligibility/member",
            headers=staff,
            json={
                "member_number": NEW_MEMBER["member_number"].upper(),
                "first_name": "Ingrid",
                "last_name": "Solberg",
                "date_of_birth": "1955-02-11",
                "date_of_service": DOS,
            },
        ).json()

    assert step2()["eligible"] is True  # the member needs no admin
    assert step1()["eligible"] is False  # the physician still needs both approvals
    assert client.post(f"/v1/provider/physicians/{doc['id']}/approve", headers=staff).status_code == 200
    assert step1()["eligible"] is False  # facility approved; admin has not
    assert (
        post(client, auth, "admin", f"/v1/admin/facilities/{fac['id']}/physicians/{doc['id']}/approve").status_code
        == 200
    )
    p, m = step1(), step2()
    assert p["eligible"] is True and m["eligible"] is True

    pdf = client.post("/v1/provider/documents", headers=staff, files={"file": ("r.pdf", PDF, "application/pdf")}).json()
    ctx = client.get("/v1/provider/context", headers=staff).json()
    case = client.post(
        "/v1/provider/cases",
        headers=staff,
        json={
            "provider_check_id": p["check_id"],
            "member_check_id": m["check_id"],
            "diagnosis_code": "M54.16",
            "primary_procedure": {"code": "64483", "units": 1},
            "requester_id": ctx["requesters"][0]["id"],
            "document_id": pdf["id"],
        },
    )
    assert case.status_code == 201, case.text
    assert case.json()["physician_name"] == "Dr. Ana Delgado" and case.json()["member_name"] == "Ingrid Solberg"
    assert case.json()["case_name"].startswith("Solberg, Ingrid | 64483")


# ============================================================================ audit
def test_every_registry_change_is_recorded_with_who_and_when_and_cannot_be_edited(client, auth, db, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER)
    doc = request_physician(client, auth)
    fully_approve(client, auth, doc["id"], pine)
    events = client.get("/v1/admin/registry-events", headers=auth("admin")).json()
    assert [(e["action"], e["actor_name"], e["actor_role"], e["facility_name"]) for e in events] == [
        ("physician_approved", "Ops Admin", "admin", "Pine Tree Regional Medical Center"),
        ("physician_facility_approved", "Pine Tree front desk", "provider_office", "Pine Tree Regional Medical Center"),
        ("physician_added", "Pine Tree front desk", "provider_office", "Pine Tree Regional Medical Center"),
    ]  # the member the facility added has no case yet, so that event is not shown to admins
    assert "Ingrid" not in str(events) and "Solberg" not in str(events)  # no patient names in the audit log
    for sql in (
        "UPDATE registry_events SET actor_role='admin'",
        "DELETE FROM registry_events",
        "TRUNCATE registry_events",
    ):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql))


def test_the_database_itself_rejects_a_malformed_member_number(db, seeded):
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text(
                "INSERT INTO members (member_number, first_name, last_name, date_of_birth) VALUES ('ab', 'A', 'B', '1950-01-01')"
            )
        )
    assert db.scalar(select(Member).where(Member.member_number == ALICE["member_number"])) is not None
    assert db.scalar(select(FacilityPatient).limit(1)) and db.scalar(select(FacilityPhysician).limit(1))


# ============================================================================ a new facility needs the admin's permission
def facility_request(npi=None, **change):
    return {
        "name": "Maple Grove Orthopedics",
        "npi": npi or make_npi("100000090"),
        "facility_type": "physician_office",
        "state": "ME",
        "timezone": "America/New_York",
        "staff_display_name": "Maple front desk",
        "username": "maple.frontdesk",
        "password": "Passw0rd!x",
        "requester_name": "Rita Voss",
        "enrollments": [ENROLLMENT_B | {"medicare_id": "FB900001"}],
    } | change


def test_a_facility_request_creates_nothing_until_an_admin_approves(client, auth, db, settings):
    r = client.post("/v1/public/facility-requests", json=facility_request())  # no sign-in needed
    assert r.status_code == 202 and r.json()["status"] == "awaiting_admin"
    assert (
        client.post(
            "/v1/auth/login", json={"username": "maple.frontdesk", "password": "Passw0rd!x", "portal": "provider"}
        ).status_code
        == 401
    )  # no login yet
    assert "Maple Grove Orthopedics" not in [
        f["name"] for f in client.get("/v1/admin/facilities", headers=auth("admin")).json()["items"]
    ]
    queue = client.get("/v1/admin/facility-requests", headers=auth("admin")).json()
    assert [(q["name"], q["status"]) for q in queue] == [("Maple Grove Orthopedics", "awaiting_admin")]
    assert (
        client.get("/v1/admin/verification-queue", headers=auth("admin")).json()["facility_requests"][0]["id"]
        == r.json()["id"]
    )

    ok = post(client, auth, "admin", f"/v1/admin/facility-requests/{r.json()['id']}/approve")
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert (
        body["name"] == "Maple Grove Orthopedics" and body["parts"] == ["B"] and body["staff"] == ["Maple front desk"]
    )
    signed_in = client.post(
        "/v1/auth/login", json={"username": "maple.frontdesk", "password": "Passw0rd!x", "portal": "provider"}
    )
    assert signed_in.status_code == 200, signed_in.text  # the applicant's own username and password now work
    assert signed_in.json()["user"]["facility_name"] == "Maple Grove Orthopedics"
    token = signed_in.json()["token"]
    ctx = client.get("/v1/provider/context", headers={"Authorization": f"Bearer {token}"}).json()
    assert ctx["facility"]["parts"] == ["B"] and [x["name"] for x in ctx["requesters"]] == ["Rita Voss"]
    assert client.get("/v1/admin/facility-requests", headers=auth("admin")).json() == []
    again = post(client, auth, "admin", f"/v1/admin/facility-requests/{r.json()['id']}/approve")
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_APPROVAL_STATE"
    actions = [e["action"] for e in client.get("/v1/admin/registry-events", headers=auth("admin")).json()]
    assert actions[:3] == ["facility_request_approved", "facility_registered", "facility_requested"]


def test_a_rejected_facility_request_keeps_its_reason_and_creates_nothing(client, auth):
    rid = client.post("/v1/public/facility-requests", json=facility_request()).json()["id"]
    assert post(client, auth, "admin", f"/v1/admin/facility-requests/{rid}/reject", {"reason": ""}).status_code == 422
    r = post(client, auth, "admin", f"/v1/admin/facility-requests/{rid}/reject", {"reason": "NPI not found in NPPES"})
    assert (
        r.status_code == 200
        and r.json()["status"] == "rejected"
        and r.json()["rejection_reason"] == "NPI not found in NPPES"
    )
    assert (
        client.post(
            "/v1/auth/login", json={"username": "maple.frontdesk", "password": "Passw0rd!x", "portal": "provider"}
        ).status_code
        == 401
    )
    assert post(client, auth, "admin", f"/v1/admin/facility-requests/{rid}/approve").status_code == 409
    rejected = client.get("/v1/admin/facility-requests?status=rejected", headers=auth("admin")).json()
    assert [q["name"] for q in rejected] == ["Maple Grove Orthopedics"]


def test_only_an_admin_can_decide_a_facility_request(client, auth):
    rid = client.post("/v1/public/facility-requests", json=facility_request()).json()["id"]
    for user in ("office_pine_tree", "reviewer_lee", "member_alice"):
        assert post(client, auth, user, f"/v1/admin/facility-requests/{rid}/approve").status_code == 403
        assert client.get("/v1/admin/facility-requests", headers=auth(user)).status_code == 403
    assert client.get("/v1/admin/facility-requests").status_code == 401  # and not anonymously


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"npi": "1234567890"}, "npi"),
        ({"timezone": "Mars/Base"}, "timezone"),
        ({"facility_type": "spaceship"}, "facility_type"),
        ({"staff_display_name": "x"}, "staff_display_name"),
        ({"username": "Bad Name!"}, "username"),
        ({"password": "short1"}, "password"),
        ({"password": "onlyletters"}, "password"),
        ({"enrollments": []}, "enrollments"),
        ({"enrollments": [ENROLLMENT_B, ENROLLMENT_B]}, "enrollments"),
        ({"enrollments": [ENROLLMENT_B | {"status": "approved"}]}, "status"),  # applicants cannot self-approve
    ],
)
def test_a_facility_request_is_validated(client, change, field):
    r = client.post("/v1/public/facility-requests", json=facility_request(**change))
    assert r.status_code == 422
    if field != "enrollments":  # a rule across the whole list has no single field
        assert r.json()["error"]["details"][0]["field"].split(".")[-1] == field


def test_an_existing_or_already_requested_npi_is_refused_without_saying_which(client, auth):
    existing = client.post("/v1/public/facility-requests", json=facility_request(npi="1000000012"))
    assert existing.status_code == 409 and existing.json()["error"]["code"] == "FACILITY_REQUEST_EXISTS"
    assert client.post("/v1/public/facility-requests", json=facility_request()).status_code == 202
    second = client.post("/v1/public/facility-requests", json=facility_request())
    assert second.status_code == 409 and second.json()["error"]["code"] == "FACILITY_REQUEST_EXISTS"
    assert "Pine Tree" not in existing.text


def test_the_public_endpoint_is_the_only_route_without_a_permission(client):
    from app.api import public
    from app.main import ROUTERS

    assert {r.path for r in public.router.routes} == {"/v1/public/facility-requests", "/v1/public/facilities"}
    assert "/v1/public/facility-requests" not in {r.path for router in ROUTERS for r in router.routes}
    # and it only ever creates a request: the facility itself does not exist afterwards
    client.post("/v1/public/facility-requests", json=facility_request())
    assert "Maple Grove Orthopedics" not in str(client.get("/v1/public/facilities").json())


# ============================================================================ admin sees everything; facilities see only themselves
def test_admin_sees_one_facility_with_all_its_people_and_members_with_their_cases(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    created(client, auth)  # Pine Tree + Dr. Hartwell + Alice
    d = client.get(f"/v1/admin/facilities/{pine}", headers=auth("admin")).json()
    assert d["facility"]["name"] == "Pine Tree Regional Medical Center" and d["case_count"] >= 1
    assert {"Dr. Naomi Hartwell", "Dr. Nadia Brennan"} <= {p["name"] for p in d["physicians"]}
    assert "Alice M Whitaker" in [m["name"] for m in d["members"]] and all(m["approved_by"] for m in d["members"])
    alice = next(m for m in d["members"] if m["name"] == "Alice M Whitaker")
    md = client.get(f"/v1/admin/members/{alice['id']}", headers=auth("admin")).json()
    assert md["member"]["name"] == "Alice M Whitaker" and md["cases"] and md["coverages"] and md["facilities"]
    assert (
        client.get("/v1/admin/members/00000000-0000-0000-0000-000000000000", headers=auth("admin")).status_code == 404
    )
    for user in ("office_pine_tree", "office_aloha"):  # a facility can never read another facility's (or any) detail
        assert client.get(f"/v1/admin/facilities/{pine}", headers=auth(user)).status_code == 403
        assert client.get(f"/v1/admin/members/{alice['id']}", headers=auth(user)).status_code == 403


def test_a_facility_never_sees_another_facilitys_physicians_members_or_requests(client, auth):
    post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER)
    request_physician(client, auth)
    for path in ("/v1/provider/members", "/v1/provider/physicians"):
        aloha = client.get(path, headers=auth("office_aloha")).json()
        assert "Delgado" not in str(aloha) and "Solberg" not in str(aloha)
    ctx = client.get("/v1/provider/context", headers=auth("office_aloha")).json()
    assert "Hartwell" not in str(ctx) and ctx["facility"]["name"] == "Aloha Surgery Center"


def test_the_facility_picker_lists_only_approved_facilities_and_nothing_private(client):
    rows = client.get("/v1/public/facilities").json()
    assert {"Pine Tree Regional Medical Center", "Aloha Surgery Center"} <= {r["name"] for r in rows}
    assert all(set(r) == {"id", "name", "state"} for r in rows)  # no NPI, staff, counts or anything else


def test_a_name_may_contain_digits_like_the_demo_members_but_not_other_symbols(client, auth, seeded):
    ok = post(
        client,
        auth,
        "office_pine_tree",
        "/v1/provider/members",
        STAFF_MEMBER | {"member_number": "1C34A56EH79", "first_name": "MEMBER", "last_name": "1D"},
    )
    assert ok.status_code == 201 and ok.json()["name"] == "MEMBER 1D"
    bad = post(
        client,
        auth,
        "office_pine_tree",
        "/v1/provider/members",
        STAFF_MEMBER | {"member_number": "1C34A56EH80", "last_name": "<b>1D</b>"},
    )
    assert bad.status_code == 422


def test_a_member_whose_coverage_starts_later_says_when_it_starts(client, auth, seeded):
    future = STAFF_MEMBER | {
        "member_number": "1C34A56EH81",
        "coverage": {"plan_name": "Oxbridge Medicare Advantage PPO", "start_date": "2026-11-26"},
    }
    r = post(client, auth, "office_pine_tree", "/v1/provider/members", future)  # the test clock's today is 2026-11-25
    assert r.status_code == 201
    assert r.json()["coverage_in_force"] is False and r.json()["coverage_starts"] == "2026-11-26"
    today_ = post(
        client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER | {"member_number": "1C34A56EH82"}
    )
    assert today_.json()["coverage_in_force"] is True and today_.json()["coverage_starts"] is None
