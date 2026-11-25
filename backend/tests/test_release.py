"""Decision letters are drafts until an admin approves sending them."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.helpers import BOB, claim, created, decide, non_affirm_body, release

SECRET = "REVIEWER-CLINICAL-REASONING"


@pytest.fixture
def held(client, auth):
    """A non-affirmed case: decided by the reviewer, letters generated, NOT yet released."""
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    out = decide(client, auth, case, non_affirm_body(case, "affirm", "non_affirm", reason=SECRET)).json()
    return out


# ----------------------------------------------------------------------------- the hold
def test_the_admin_sees_both_letters_ready_but_unsent(client, auth, held):
    detail = client.get(f"/v1/admin/cases/{held['id']}", headers=auth("admin")).json()
    assert detail["status"] == "non_affirm" and detail["utn"] and detail["letters_released"] is False
    assert detail["provider_letter"]["subject"] and detail["member_letter"]["subject"]
    assert detail["provider_letter"]["delivery"] is None  # nothing queued yet
    assert (
        client.get(f"/v1/admin/cases/{held['id']}/letters/provider/download", headers=auth("admin")).status_code == 200
    )
    pending = client.get("/v1/admin/cases?letters_pending=true", headers=auth("admin")).json()
    assert [c["id"] for c in pending["items"]] == [held["id"]]
    assert client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()["letters_awaiting_release"] == 1


def test_provider_and_member_cannot_see_the_outcome_or_the_letter_before_release(client, auth, held):
    for url, user in (
        (f"/v1/provider/cases/{held['id']}", "office_pine_tree"),
        (f"/v1/member/cases/{held['id']}", "member_bob"),
    ):
        body = client.get(url, headers=auth(user)).json()
        assert body["status"] == "ready_for_review" and body["utn"] is None and body["letter"] is None
        assert body["decided_at"] is None
        assert {p.get("decision") or p.get("status") for p in body["procedures"]} <= {None, "pending"}
        raw = client.get(url, headers=auth(user)).text
        assert held["utn"] not in raw and SECRET not in raw
    listing = client.get("/v1/member/cases", headers=auth("member_bob")).text
    assert held["utn"] not in listing
    # the letter downloads are 404 too, so the existence of a decision is not even hinted at
    assert (
        client.get(f"/v1/provider/cases/{held['id']}/letter/download", headers=auth("office_pine_tree")).status_code
        == 404
    )
    assert client.get(f"/v1/member/cases/{held['id']}/letter/download", headers=auth("member_bob")).status_code == 404


def test_nothing_is_faxed_before_release_even_if_dispatch_runs(client, auth, held):
    r = client.post("/v1/admin/deliveries/dispatch", headers=auth("admin")).json()
    assert r["attempted"] == 0
    assert client.get("/v1/admin/deliveries", headers=auth("admin")).json()["total"] == 0


# ----------------------------------------------------------------------------- the release
def test_release_makes_the_outcome_and_letters_visible_and_queues_the_fax(client, auth, held):
    r = release(client, auth, held, note="Reviewed wording; OK to send.")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        body["letters_released"] is True and body["letters_released_by"] == "Ops Admin" and body["letters_released_at"]
    )
    assert body["provider_letter"]["delivery"]["status"] == "queued"

    provider = client.get(f"/v1/provider/cases/{held['id']}", headers=auth("office_pine_tree")).json()
    member = client.get(f"/v1/member/cases/{held['id']}", headers=auth("member_bob")).json()
    assert (
        provider["status"] == "non_affirm"
        and provider["utn"] == held["utn"]
        and provider["letter"]["recipient"] == "provider"
    )
    assert member["status"] == "non_affirm" and member["letter"]["recipient"] == "member"
    assert [p["status"] for p in member["procedures"]] == ["affirm", "non_affirm"]
    assert (
        SECRET in provider["letter"]["body"]
        and SECRET not in client.get(f"/v1/member/cases/{held['id']}", headers=auth("member_bob")).text
    )
    assert (
        client.get(f"/v1/provider/cases/{held['id']}/letter/download", headers=auth("office_pine_tree")).status_code
        == 200
    )
    assert client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()["letters_awaiting_release"] == 0
    assert client.get("/v1/admin/cases?letters_pending=true", headers=auth("admin")).json()["total"] == 0


def test_release_is_audited_with_who_when_and_which_letters(client, auth, held):
    release(client, auth, held, note="ok to send")
    trail = client.get(f"/v1/admin/cases/{held['id']}/audit-trail", headers=auth("admin")).json()
    assert [(e["action"], e["actor_name"]) for e in trail][-2:] == [
        ("decided", "Marcus Lee, RN"),
        ("letters_released", "Ops Admin"),
    ]
    details = trail[-1]["details"]
    assert details["note"] == "ok to send"
    assert details["letters"] == {
        "provider": held["provider_letter"]["tracking_id"],
        "member": held["member_letter"]["tracking_id"],
    }


def test_a_case_can_be_released_only_once(client, auth, held):
    assert release(client, auth, held).status_code == 200
    again = release(client, auth, held)
    assert again.status_code == 409 and again.json()["error"]["code"] == "LETTERS_ALREADY_RELEASED"


def test_an_undecided_case_has_no_letters_to_release(client, auth):
    case = created(client, auth, member=BOB)
    r = release(client, auth, case)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CASE_NOT_DECIDED"


@pytest.mark.parametrize("user", ["reviewer_lee", "office_pine_tree", "member_bob"])
def test_only_admins_release_letters_so_a_reviewer_cannot_approve_their_own_decision(client, auth, held, user):
    assert release(client, auth, held, user=user).status_code == 403
    assert client.get(f"/v1/admin/cases/{held['id']}", headers=auth("admin")).json()["letters_released"] is False


def test_dismissal_letters_are_held_and_released_the_same_way(client, auth):
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    decide(
        client, auth, case, {"decision": "dismissal", "dismissal_reason_code": "other", "reason": "Duplicate of PA-1."}
    )
    assert (
        client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree")).json()["dismissal_detail"]
        is None
    )
    release(client, auth, case)
    shown = client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree")).json()
    assert shown["status"] == "dismissal" and shown["dismissal_detail"] == "Duplicate of PA-1." and shown["utn"] is None


# ----------------------------------------------------------------------------- database guarantees
def test_the_database_refuses_deliveries_and_releases_that_skip_the_rules(client, auth, db, held):
    def must_fail(sql, **params):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql), params)

    letter_id = db.execute(text("SELECT id FROM letters WHERE recipient='provider'")).scalar_one()
    must_fail(  # a fax row for an unreleased case
        "INSERT INTO letter_deliveries (letter_id, channel, recipient_npi, destination, status, created_at) "
        "VALUES (:l, 'fax', '2000000010', '207-555-0140', 'queued', now())",
        l=letter_id,
    )
    undecided = created(client, auth, member=BOB, primary=("62323", 1), additional=())  # a different CPT than `held`
    must_fail(  # a release for a case nobody has decided
        "INSERT INTO letter_releases (case_id, released_by, released_at) "
        "SELECT :c, id, now() FROM users WHERE role='admin' LIMIT 1",
        c=undecided["id"],
    )
    release(client, auth, held)
    must_fail("UPDATE letter_releases SET note='edited'")
    must_fail("DELETE FROM letter_releases")
