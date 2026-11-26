"""Admins only see a member once a case exists for them.

A facility can add a member (and run eligibility checks on them) without the plan's admins ever being shown that
person. The member becomes visible to admins when a case is created for them.
"""

from tests.helpers import ALICE, created, member_check
from tests.test_registry import NEW_MEMBER, STAFF_MEMBER, post


def _add_member(client, auth) -> str:
    return post(client, auth, "office_pine_tree", "/v1/provider/members", STAFF_MEMBER).json()["id"]


def test_a_member_a_facility_adds_is_hidden_from_admins_until_a_case_exists(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    mid = _add_member(client, auth)
    admin = auth("admin")
    assert client.get("/v1/admin/members", params={"q": "Solberg"}, headers=admin).json() == []
    assert mid not in [m["id"] for m in client.get("/v1/admin/members", headers=admin).json()]
    assert client.get(f"/v1/admin/members/{mid}", headers=admin).status_code == 404
    detail = client.get(f"/v1/admin/facilities/{pine}", headers=admin).json()
    assert mid not in [m["id"] for m in detail["members"]]
    # the facility itself still sees its own member
    mine = client.get("/v1/provider/members", headers=auth("office_pine_tree")).json()
    assert mid in [m["id"] for m in mine]


def test_the_facility_member_count_shown_to_admins_ignores_members_without_a_case(client, auth, seeded):
    pine = str(seeded.facilities["pine_tree"].id)
    before = client.get(f"/v1/admin/facilities/{pine}", headers=auth("admin")).json()["facility"]["member_count"]
    _add_member(client, auth)
    after = client.get(f"/v1/admin/facilities/{pine}", headers=auth("admin")).json()["facility"]["member_count"]
    assert after == before


def test_a_member_with_a_case_is_visible_to_admins(client, auth, seeded):
    created(client, auth)  # a case for Alice
    admin = auth("admin")
    found = client.get("/v1/admin/members", params={"q": "Whitaker"}, headers=admin).json()
    assert [m["name"] for m in found] == ["Alice M Whitaker"]
    detail = client.get(f"/v1/admin/members/{found[0]['id']}", headers=admin)
    assert detail.status_code == 200 and detail.json()["cases"]
    pine = str(seeded.facilities["pine_tree"].id)
    members = client.get(f"/v1/admin/facilities/{pine}", headers=admin).json()["members"]
    assert found[0]["id"] in [m["id"] for m in members]


def test_eligibility_checks_shown_to_support_drop_the_member_when_there_is_no_case(client, auth, seeded):
    created(client, auth)  # Alice now has a case
    _add_member(client, auth)
    assert member_check(client, auth, member=NEW_MEMBER).status_code == 200
    assert member_check(client, auth, member=ALICE).status_code == 200
    items = client.get("/v1/admin/eligibility-checks", headers=auth("admin")).json()["items"]
    by_member = {
        i["result"]["member"]["name"] if i["result"].get("member") else None: i for i in items if i["kind"] == "member"
    }
    assert "Alice M Whitaker" in by_member  # has cases: shown as before
    assert None in by_member  # the member without a case: name and number are gone
    assert "Ingrid" not in str(items) and "Solberg" not in str(items) and "ZZ9Y8X7W6V" not in str(items)


def test_registry_events_about_a_member_without_a_case_are_not_shown_to_admins(client, auth, seeded):
    mid = _add_member(client, auth)
    events = client.get("/v1/admin/registry-events", headers=auth("admin")).json()
    assert mid not in [e["entity_id"] for e in events]
