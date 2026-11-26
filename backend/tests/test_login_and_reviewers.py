"""Sign-in with a username OR an email address (same password), and admins adding reviewers."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.constants import DEMO_PASSWORD
from app.models import RegistryEvent
from tests.helpers import BOB, created
from tests.test_auth import bearer, login

NEW = {
    "display_name": "Dana Whitfield, RN",
    "username": "dana.whitfield",
    "email": "dana@demo.com",
    "password": "Welcome#2027",
}


def add(client, auth, body=None, user="admin"):
    return client.post("/v1/admin/reviewers", json=body or NEW, headers=auth(user))


# ============================================================================ sign-in by username or email
@pytest.mark.parametrize(
    ("who", "portal"),
    [
        ("admin@demo.com", "admin"),
        ("marcus.lee@demo.com", "reviewer"),
        ("pinetree.frontdesk@demo.com", "provider"),
    ],
)
def test_every_portal_accepts_the_demo_email_as_well_as_the_username(client, who, portal):
    r = login(client, who, portal)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == who  # the session says which email the account has


def test_the_email_is_not_case_sensitive_and_the_username_still_works(client):
    assert login(client, "Marcus.Lee@Demo.com", "reviewer").status_code == 200
    assert login(client, "  MARCUS.LEE ", "reviewer").status_code == 200


def test_an_email_is_refused_exactly_like_a_username_when_something_is_wrong(client):
    wrong_password = login(client, "marcus.lee@demo.com", "reviewer", password="Wrong#12345")
    wrong_portal = login(client, "marcus.lee@demo.com", "admin")
    unknown = login(client, "nobody@demo.com", "reviewer")
    assert {r.status_code for r in (wrong_password, wrong_portal, unknown)} == {401}
    assert {r.json()["error"]["message"] for r in (wrong_password, wrong_portal, unknown)} == {
        "Incorrect username, email or password."
    }


def test_wrong_passwords_lock_the_account_whether_the_email_or_the_username_is_used(client):
    for who in ("priya.nair@demo.com", "priya.nair", "priya.nair@demo.com", "priya.nair", "priya.nair@demo.com"):
        assert login(client, who, "reviewer", password="Wrong#12345").status_code == 401
    assert login(client, "priya.nair", "reviewer").status_code == 429  # locked, even with the right password


def test_the_demo_account_list_shows_the_emails(client):
    accounts = client.get("/dev/demo-accounts").json()["accounts"]
    assert all(a["email"] == f"{a['username']}@demo.com" for a in accounts) and accounts


# ============================================================================ the database rules for emails
def test_an_email_must_be_unique_and_well_formed(db, seeded):
    def update(email, who="marcus.lee"):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text("UPDATE users SET email = :e WHERE username = :u"), {"e": email, "u": who})

    update("admin@demo.com")  # already taken by another login
    update("not-an-email")
    update("Upper@Demo.com")  # stored in lower case only


# ============================================================================ admin adds a reviewer
def test_an_admin_adds_a_reviewer_who_can_sign_in_and_be_assigned_cases(client, auth, seeded):
    r = add(client, auth)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["display_name"] == NEW["display_name"] and body["username"] == "dana.whitfield"
    assert body["email"] == "dana@demo.com" and body["is_active"] is True and body["open_cases"] == 0
    assert "password" not in str(body)

    for who in ("dana.whitfield", "dana@demo.com"):  # username and email both sign in, to the reviewer portal only
        assert login(client, who, "reviewer", password=NEW["password"]).status_code == 200
    assert login(client, "dana@demo.com", "admin", password=NEW["password"]).status_code == 401

    case = created(client, auth, member=BOB)
    assign = client.post(
        f"/v1/admin/cases/{case['id']}/assign",
        json={"reviewer_id": body["id"], "reason": "new reviewer"},
        headers=auth("admin"),
    )
    assert assign.status_code == 200 and assign.json()["assigned_reviewer_name"] == NEW["display_name"]
    me = login(client, "dana@demo.com", "reviewer", password=NEW["password"])
    mine = client.get("/v1/reviewer/cases", headers=bearer(me)).json()
    assert [c["id"] for c in mine["items"]] == [case["id"]]

    listed = {x["username"]: x for x in client.get("/v1/admin/reviewers", headers=auth("admin")).json()}
    assert listed["dana.whitfield"]["open_cases"] == 1 and {"marcus.lee", "priya.nair", "elena.rossi"} <= set(listed)
    workload = client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()["reviewers"]
    assert NEW["display_name"] in [w["name"] for w in workload]


def test_the_email_is_optional(client, auth):
    r = add(client, auth, {k: v for k, v in NEW.items() if k != "email"})
    assert r.status_code == 201 and r.json()["email"] is None
    assert login(client, "dana.whitfield", "reviewer", password=NEW["password"]).status_code == 200


def test_a_username_or_email_that_is_already_used_is_refused(client, auth):
    assert add(client, auth).status_code == 201
    same_username = add(client, auth, NEW | {"email": "other@demo.com"})
    assert same_username.status_code == 409 and same_username.json()["error"]["code"] == "USERNAME_UNAVAILABLE"
    same_email = add(client, auth, NEW | {"username": "dana.two"})
    assert same_email.status_code == 409 and same_email.json()["error"]["code"] == "EMAIL_UNAVAILABLE"
    someone_elses = add(client, auth, NEW | {"username": "dana.three", "email": "Admin@Demo.com"})  # an admin's email
    assert someone_elses.status_code == 409 and someone_elses.json()["error"]["code"] == "EMAIL_UNAVAILABLE"
    taken_name = add(client, auth, NEW | {"username": "marcus.lee", "email": None})  # an existing reviewer
    assert taken_name.status_code == 409


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"password": "short1"}, "password"),
        ({"password": "onlyletters"}, "password"),
        ({"username": "Bad Name!"}, "username"),
        ({"email": "no-at-sign"}, "email"),
        ({"display_name": "x"}, "display_name"),
    ],
)
def test_reviewer_fields_are_validated_with_field_level_messages(client, auth, change, field):
    r = add(client, auth, NEW | change)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == field


@pytest.mark.parametrize("user", ["reviewer_lee", "office_pine_tree"])
def test_only_admins_can_add_or_list_reviewers(client, auth, user):
    assert add(client, auth, user=user).status_code == 403
    assert client.get("/v1/admin/reviewers", headers=auth(user)).status_code == 403


def test_adding_a_reviewer_is_written_to_the_registry_log_without_the_password(client, auth, db):
    add(client, auth)
    event = db.scalars(select(RegistryEvent).where(RegistryEvent.action == "reviewer_added")).one()
    assert event.actor_role == "admin" and event.details == {"username": "dana.whitfield"}
    assert DEMO_PASSWORD not in str(event.details) and NEW["password"] not in str(event.details)
