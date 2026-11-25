"""Sign-in and role-based access: each account works only in its own portal, sign-out really signs out, and
nothing about which accounts exist can be probed."""

import pytest

from app.constants import DEMO_PASSWORD

PW = DEMO_PASSWORD


def login(client, username, portal, password=PW, **extra):
    return client.post("/v1/auth/login", json={"username": username, "password": password, "portal": portal} | extra)


def bearer(r):
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ============================================================================ the right account in the right portal
@pytest.mark.parametrize(
    ("username", "portal", "role"),
    [
        ("admin", "admin", "admin"),
        ("marcus.lee", "reviewer", "reviewer"),
        ("pinetree.frontdesk", "provider", "provider_office"),
    ],
)
def test_each_portal_accepts_its_own_accounts(client, username, portal, role):
    r = login(client, username, portal)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == role and r.json()["user"]["username"] == username
    me = client.get("/v1/auth/me", headers=bearer(r)).json()
    assert me["id"] == r.json()["user"]["id"]


def test_usernames_are_not_case_sensitive_but_passwords_are(client):
    assert login(client, "Marcus.Lee", "reviewer").status_code == 200
    assert login(client, "marcus.lee", "reviewer", password=PW.lower()).status_code == 401


@pytest.mark.parametrize(
    ("username", "portal"),
    [
        ("pinetree.frontdesk", "admin"),  # a provider cannot enter the admin portal
        ("pinetree.frontdesk", "reviewer"),
        ("marcus.lee", "admin"),  # nor can a reviewer
        ("marcus.lee", "provider"),
        ("admin", "reviewer"),  # and the admin does not slip into the others
        ("admin", "provider"),
    ],
)
def test_an_account_cannot_enter_another_portal_even_with_the_right_password(client, username, portal):
    r = login(client, username, portal)
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert "token" not in r.text


def test_a_provider_must_sign_in_to_their_own_facility(client):
    fac = {f["name"]: f["id"] for f in client.get("/v1/public/facilities").json()}
    ok = login(client, "pinetree.frontdesk", "provider", facility_id=fac["Pine Tree Regional Medical Center"])
    assert ok.status_code == 200 and ok.json()["user"]["facility_name"] == "Pine Tree Regional Medical Center"
    wrong = login(client, "pinetree.frontdesk", "provider", facility_id=fac["Aloha Surgery Center"])
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_wrong_username_wrong_password_and_wrong_portal_are_indistinguishable(client):
    bodies = {
        login(client, "nobody.here", "admin").text.split('"tracking_id"')[0],
        login(client, "admin", "admin", password="Wrong#pass1").text.split('"tracking_id"')[0],
        login(client, "marcus.lee", "admin").text.split('"tracking_id"')[0],
    }
    assert len(bodies) == 1


def test_member_accounts_have_no_portal_login(client):
    for portal in ("provider", "reviewer", "admin"):
        assert login(client, "alice.whitaker", portal).status_code == 401


# ============================================================================ brute force
def test_five_wrong_passwords_lock_the_account_for_fifteen_minutes(client):
    for _ in range(5):
        assert login(client, "marcus.lee", "reviewer", password="Wrong#pass1").status_code == 401
    locked = login(client, "marcus.lee", "reviewer")  # even the CORRECT password is refused now
    assert locked.status_code == 429 and locked.json()["error"]["code"] == "ACCOUNT_LOCKED"
    assert login(client, "admin", "admin").status_code == 200  # other accounts are unaffected


def test_a_good_sign_in_resets_the_failure_count(client):
    for _ in range(4):
        login(client, "marcus.lee", "reviewer", password="Wrong#pass1")
    assert login(client, "marcus.lee", "reviewer").status_code == 200
    for _ in range(4):
        login(client, "marcus.lee", "reviewer", password="Wrong#pass1")
    assert login(client, "marcus.lee", "reviewer").status_code == 200  # 4 + 4 failures, never 5 in a row


# ============================================================================ sign out really signs out
def test_signing_out_kills_the_token_so_it_cannot_be_replayed(client):
    r = login(client, "admin", "admin")
    h = bearer(r)
    assert client.get("/v1/admin/cases", headers=h).status_code == 200
    assert client.post("/v1/auth/logout", headers=h).status_code == 204
    assert client.get("/v1/admin/cases", headers=h).status_code == 401  # the old token is dead
    assert client.get("/v1/auth/me", headers=h).status_code == 401
    assert client.post("/v1/auth/logout", headers=h).status_code == 401
    assert login(client, "admin", "admin").status_code == 200  # and signing in again works, with a new token


def test_signing_out_ends_every_session_of_that_account(client):
    a, b = login(client, "marcus.lee", "reviewer"), login(client, "marcus.lee", "reviewer")
    client.post("/v1/auth/logout", headers=bearer(a))
    assert client.get("/v1/reviewer/cases", headers=bearer(b)).status_code == 401


def test_a_session_cannot_be_used_to_become_someone_else(client):
    lee = login(client, "marcus.lee", "reviewer")
    assert client.get("/v1/reviewer/cases", headers=bearer(lee)).status_code == 200
    for path in ("/v1/admin/cases", "/v1/provider/cases", "/v1/admin/facility-requests"):
        assert client.get(path, headers=bearer(lee)).status_code == 403  # reviewer token: no admin, no provider
    pine = login(client, "pinetree.frontdesk", "provider")
    for path in ("/v1/admin/cases", "/v1/reviewer/queue", "/v1/admin/members"):
        assert client.get(path, headers=bearer(pine)).status_code == 403


def test_sign_in_requires_nothing_and_everything_else_requires_a_session(client):
    assert client.get("/v1/auth/me").status_code == 401
    assert client.get("/v1/admin/cases").status_code == 401
    assert client.post("/v1/auth/logout").status_code == 401


def test_api_responses_are_never_cached(client):
    r = login(client, "admin", "admin")
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/v1/admin/cases", headers=bearer(r)).headers["cache-control"] == "no-store"


# ============================================================================ the demo helper
def test_there_is_no_way_to_mint_a_token_without_a_password(client):
    assert client.post("/dev/token/00000000-0000-0000-0000-000000000000").status_code in (404, 405)
    assert client.get("/dev/users").status_code == 404


def test_the_demo_accounts_list_has_usernames_but_never_a_hash(client):
    d = client.get("/dev/demo-accounts").json()
    assert d["password"] == PW
    names = {a["username"]: a for a in d["accounts"]}
    assert names["admin"]["portal"] == "admin" and names["pinetree.frontdesk"]["facility_name"].startswith("Pine Tree")
    assert "hash" not in str(d).lower() and "alice.whitaker" not in names
