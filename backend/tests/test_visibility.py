from tests.helpers import BOB, CPTS, PDF, claim, created, decide, non_affirm_body, release, upload

SECRET_NOTE = "CLINICAL-NOTE-SECRET"
SECRET_REASON = "REVIEWER-REASONING-SECRET"


def non_affirmed_bob(client, auth):
    case = created(client, auth, member=BOB, note=SECRET_NOTE)
    claim(client, auth, case)
    decide(client, auth, case, non_affirm_body(case, "affirm", "non_affirm", reason=SECRET_REASON))
    assert release(client, auth, case).status_code == 200  # providers and members see outcomes only after release
    return case


# ----------------------------------------------------------------------------- members
def test_member_sees_per_procedure_outcome_and_own_letter_but_never_notes_or_reasoning(client, auth):
    case = non_affirmed_bob(client, auth)
    listing = client.get("/v1/member/cases", headers=auth("member_bob"))
    detail = client.get(f"/v1/member/cases/{case['id']}", headers=auth("member_bob"))
    for r in (listing, detail):
        assert r.status_code == 200
        assert SECRET_NOTE not in r.text and SECRET_REASON not in r.text
        for forbidden in ("clinical_note", "decision_reason", "diagnosis", "dismissal_detail"):
            assert forbidden not in r.text, forbidden
    body = detail.json()
    assert [p["status"] for p in body["procedures"]] == ["affirm", "non_affirm"] and body["utn"]
    assert body["letter"]["recipient"] == "member" and body["utn"] in body["letter"]["body"]


def test_member_sees_pending_before_decision_and_only_their_own_cases(client, auth):
    alice, bob = created(client, auth), created(client, auth, member=BOB)
    mine = client.get("/v1/member/cases", headers=auth("member_alice")).json()
    assert [c["id"] for c in mine["items"]] == [alice["id"]]
    assert {p["status"] for p in mine["items"][0]["procedures"]} == {"pending"} and mine["items"][0]["letter"] is None
    assert client.get(f"/v1/member/cases/{bob['id']}", headers=auth("member_alice")).status_code == 404


def test_member_cannot_download_the_clinical_pdf(client, auth):
    case = created(client, auth)
    assert (
        client.get(f"/v1/documents/{case['document']['id']}/content", headers=auth("member_alice")).status_code == 403
    )


# ----------------------------------------------------------------------------- providers
def test_provider_sees_its_facility_only_and_gets_reasons_and_its_letter(client, auth):
    case = non_affirmed_bob(client, auth)
    colleague = client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree_2"))  # same facility
    assert colleague.status_code == 200
    body = colleague.json()
    assert body["procedures"][1]["decision_reason"] == SECRET_REASON and body["letter"]["recipient"] == "provider"
    assert SECRET_NOTE not in colleague.text and SECRET_REASON in body["letter"]["body"]
    assert client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_desert_sun")).status_code == 404
    assert client.get("/v1/provider/cases", headers=auth("office_aloha")).json()["total"] == 0


def test_provider_context_lists_only_its_own_physicians_and_requesters(client, auth):
    ctx = client.get("/v1/provider/context", headers=auth("office_pine_tree")).json()
    assert ctx["facility"]["name"] == "Pine Tree Regional Medical Center"
    assert sorted(p["name"] for p in ctx["physicians"]) == [
        "Dr. Nadia Brennan",
        "Dr. Naomi Hartwell",
        "Dr. Samuel Boateng",
    ]
    assert sorted(ctx["facility"]["parts"]) == ["A", "B"] and ctx["facility"]["timezone"] == "America/New_York"
    parts = {p["name"]: p["parts"] for p in ctx["physicians"]}
    assert (
        parts["Dr. Nadia Brennan"] == ["A"]
        and parts["Dr. Naomi Hartwell"] == ["B"]
        and parts["Dr. Samuel Boateng"] == []
    )
    assert [r["name"] for r in ctx["requesters"]] == ["Chris Landry", "Dana Whitfield"]


def test_reference_code_search(client, auth):
    h = auth("office_pine_tree")
    sling = client.get("/v1/provider/reference/procedure-codes?q=sling", headers=h).json()
    assert [c["code"] for c in sling] == ["57288"]
    assert client.get("/v1/provider/reference/diagnosis-codes?q=apnea", headers=h).json()[0]["code"] == "G47.33"


# ----------------------------------------------------------------------------- admins and reviewers
def test_admin_sees_everything_including_utn_and_who_submitted(client, auth):
    case = non_affirmed_bob(client, auth)
    created(client, auth)
    listing = client.get("/v1/admin/cases", headers=auth("admin")).json()
    assert listing["total"] == 2
    row = next(c for c in listing["items"] if c["id"] == case["id"])
    assert row["utn"] and row["submitted_by"] == "Pine Tree front desk" and row["facility_name"].startswith("Pine Tree")
    detail = client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()
    assert detail["clinical_note"] == SECRET_NOTE and detail["eligibility"]["provider"]["eligible"] is True
    assert client.get("/v1/admin/cases?status=non_affirm", headers=auth("admin")).json()["total"] == 1
    assert client.get("/v1/admin/cases?unassigned=true", headers=auth("admin")).json()["total"] == 1
    assert client.get(f"/v1/admin/cases?q={row['utn']}", headers=auth("admin")).json()["total"] == 1
    assert client.get("/v1/admin/cases?q=Okafor", headers=auth("admin")).json()["total"] == 1


def test_reviewers_cannot_read_other_reviewers_assigned_work(client, auth):
    bob = created(client, auth, member=BOB)
    claim(client, auth, bob)
    assert client.get(f"/v1/reviewer/cases/{bob['id']}", headers=auth("reviewer_rossi")).status_code == 404


# ----------------------------------------------------------------------------- documents
def test_documents_follow_the_cases_visibility(client, auth):
    case = created(client, auth, member=BOB)
    url = f"/v1/documents/{case['document']['id']}/content"
    for user in (
        "office_pine_tree",
        "office_pine_tree_2",
        "admin",
        "reviewer_lee",
    ):  # lee may see it: it's in his queue
        r = client.get(url, headers=auth(user))
        assert r.status_code == 200, user
        assert (
            r.content == PDF
            and r.headers["content-type"] == "application/pdf"
            and r.headers["cache-control"] == "no-store"
        )
    assert (
        client.get(url, headers=auth("office_desert_sun")).status_code == 404
    )  # another facility (even with Bob linked)
    claim(client, auth, case)
    assert client.get(url, headers=auth("reviewer_rossi")).status_code == 404  # now someone else's work


def test_a_conflicted_reviewer_cannot_open_the_pdf(client, auth):
    alice = created(client, auth)
    assert (
        client.get(f"/v1/documents/{alice['document']['id']}/content", headers=auth("reviewer_nair")).status_code == 404
    )


def test_an_unattached_upload_is_only_visible_to_its_uploader(client, auth):
    doc = upload(client, auth).json()["id"]
    assert client.get(f"/v1/documents/{doc}/content", headers=auth("office_pine_tree")).status_code == 200
    assert client.get(f"/v1/documents/{doc}/content", headers=auth("office_pine_tree_2")).status_code == 404
    assert client.get(f"/v1/documents/{doc}/content", headers=auth("admin")).status_code == 404


# ----------------------------------------------------------------------------- cross-audience
def test_audiences_cannot_use_each_others_endpoints(client, auth):
    bob = created(client, auth, member=BOB)
    cases = [
        ("member_bob", "/v1/admin/cases"),
        ("member_bob", "/v1/reviewer/queue"),
        ("member_bob", "/v1/provider/cases"),
        ("office_pine_tree", "/v1/member/cases"),
        ("office_pine_tree", "/v1/admin/cases"),
        ("office_pine_tree", "/v1/reviewer/queue"),
        ("reviewer_lee", "/v1/admin/cases"),
        ("reviewer_lee", "/v1/provider/cases"),
        ("admin", "/v1/reviewer/queue"),
        ("admin", "/v1/member/cases"),
        ("admin", "/v1/provider/cases"),
        ("office_pine_tree", f"/v1/admin/cases/{bob['id']}/audit-trail"),
        ("office_pine_tree", "/v1/admin/submission-attempts"),
        ("reviewer_lee", "/v1/provider/context"),
    ]
    for user, path in cases:
        assert client.get(path, headers=auth(user)).status_code == 403, (user, path)


def test_pagination(client, auth):
    for cpt in CPTS[:3]:
        created(client, auth, member=BOB, primary=(cpt, 1), additional=())
    page = client.get("/v1/admin/cases?limit=2&offset=2", headers=auth("admin")).json()
    assert page["total"] == 3 and len(page["items"]) == 1 and page["limit"] == 2
    assert client.get("/v1/admin/cases?limit=500", headers=auth("admin")).status_code == 422
