import pytest
from sqlalchemy import select

from app.models import AuditEvent, Case
from app.seed.reference import sid
from tests.helpers import BOB, CPTS, claim, created, decide, non_affirm_body


def assign(client, auth, case, reviewer, reason="balance load", user="admin"):
    return client.post(
        f"/v1/admin/cases/{case['id']}/assign",
        json={"reviewer_id": str(sid(f"user:{reviewer}")), "reason": reason},
        headers=auth(user),
    )


# ----------------------------------------------------------------------------- queue, claim, assign
def test_every_reviewer_sees_every_unassigned_case_in_the_queue(client, auth):
    alice, bob = created(client, auth), created(client, auth, member=BOB)
    for reviewer in ("reviewer_nair", "reviewer_lee", "reviewer_rossi"):
        queue = client.get("/v1/reviewer/queue", headers=auth(reviewer)).json()
        assert {c["id"] for c in queue["items"]} == {alice["id"], bob["id"]}, reviewer


def test_any_reviewer_can_claim_a_case_whoever_the_patient_is(client, auth):
    alice = created(client, auth)
    assert claim(client, auth, alice, "reviewer_nair").status_code == 200


def test_claim_is_exclusive_and_idempotent_for_the_owner(client, auth, db):
    bob = created(client, auth, member=BOB)
    assert claim(client, auth, bob).status_code == 200
    assert claim(client, auth, bob).status_code == 200  # retry: no-op
    other = claim(client, auth, bob, "reviewer_rossi")
    assert other.status_code == 409 and other.json()["error"]["code"] == "CASE_NOT_AVAILABLE"
    assert [e.action for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id))] == ["created", "claimed"]
    assert (
        client.get("/v1/reviewer/queue", headers=auth("reviewer_rossi")).json()["total"] == 0
    )  # left everyone's queue
    mine = client.get("/v1/reviewer/cases", headers=auth("reviewer_lee")).json()
    assert [c["id"] for c in mine["items"]] == [bob["id"]]


def test_admin_assigns_from_the_queue_then_reassigns_and_the_old_owner_loses_access(client, auth):
    bob = created(client, auth, member=BOB)
    first = assign(client, auth, bob, "reviewer_lee")
    assert first.status_code == 200 and first.json()["assigned_reviewer_name"] == "Marcus Lee, RN"
    assert client.get("/v1/reviewer/queue", headers=auth("reviewer_rossi")).json()["total"] == 0  # no longer unassigned
    assert assign(client, auth, bob, "reviewer_rossi", "Lee out sick").status_code == 200
    # the old owner can still read the case, but can no longer decide it
    assert client.get(f"/v1/reviewer/cases/{bob['id']}", headers=auth("reviewer_lee")).status_code == 200
    old = decide(client, auth, bob, {"decision": "affirm"}, "reviewer_lee")
    assert old.status_code == 403 and old.json()["error"]["code"] == "CASE_ASSIGNED_TO_ANOTHER_REVIEWER"
    assert decide(client, auth, bob, {"decision": "affirm"}, "reviewer_rossi").status_code == 200


def test_assignment_rules(client, auth):
    alice = created(client, auth)
    not_a_reviewer = assign(client, auth, alice, "admin")
    assert not_a_reviewer.json()["error"]["details"][0]["code"] == "REVIEWER_NOT_FOUND"
    assert assign(client, auth, alice, "reviewer_lee").status_code == 200
    assert assign(client, auth, alice, "reviewer_lee").json()["error"]["code"] == "ALREADY_ASSIGNED"
    no_reason = client.post(
        f"/v1/admin/cases/{alice['id']}/assign",
        json={"reviewer_id": str(sid("user:reviewer_rossi"))},
        headers=auth("admin"),
    )
    assert no_reason.status_code == 422
    assert assign(client, auth, alice, "reviewer_rossi", user="reviewer_lee").status_code == 403

    decide(client, auth, alice, {"decision": "affirm"})
    late = assign(client, auth, alice, "reviewer_rossi")
    assert late.status_code == 409 and late.json()["error"]["code"] == "CASE_ALREADY_DECIDED"


# ----------------------------------------------------------------------------- affirm
def test_affirm_issues_a_utn_everywhere_and_writes_both_letters(client, auth, db):
    case = created(client, auth)
    claim(client, auth, case)
    r = decide(client, auth, case, {"decision": "affirm"})
    assert r.status_code == 200, r.text
    body = r.json()
    utn = body["utn"]
    assert body["status"] == "affirm" and len(utn) == 14 and utn.startswith("UT26")
    assert [p["decision"] for p in body["procedures"]] == ["affirm", "affirm"]
    assert utn in body["provider_letter"]["body"] and utn in body["member_letter"]["body"]
    assert "AFFIRMED" in body["provider_letter"]["subject"].upper()

    stored = db.scalar(select(Case))  # UTN lives on the case AND the case_metadata fact row
    assert stored.utn == utn and stored.meta.utn == utn and stored.meta.decided_by == stored.meta.assigned_reviewer_id
    assert {x.recipient for x in stored.letters} == {"provider", "member"}


def test_utns_are_unique_per_case(client, auth):
    utns = set()
    for cpt in CPTS[:3]:
        case = created(client, auth, member=BOB, primary=(cpt, 1), additional=())
        claim(client, auth, case)
        utns.add(decide(client, auth, case, {"decision": "affirm"}).json()["utn"])
    assert len(utns) == 3


# ----------------------------------------------------------------------------- non-affirm
def test_non_affirm_can_be_partial_issues_a_utn_and_keeps_reasons_off_the_member_letter(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    body = non_affirm_body(case, "affirm", "non_affirm", reason="REVIEWER-CLINICAL-REASONING")
    r = decide(client, auth, case, body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "non_affirm" and len(out["utn"]) == 14
    assert [p["decision"] for p in out["procedures"]] == ["affirm", "non_affirm"]
    assert "REVIEWER-CLINICAL-REASONING" in out["provider_letter"]["body"]
    assert "REVIEWER-CLINICAL-REASONING" not in out["member_letter"]["body"]
    assert "appeal" in out["member_letter"]["body"].lower()


def test_non_affirm_validation_reports_everything(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    p0 = case["procedures"][0]["id"]
    bad = decide(
        client,
        auth,
        case,
        {
            "decision": "non_affirm",
            "lines": [
                {"procedure_id": p0, "decision": "non_affirm", "reason": "  "},
                {"procedure_id": p0, "decision": "affirm"},
                {"procedure_id": "00000000-0000-0000-0000-000000000000", "decision": "affirm"},
            ],
        },
    )
    assert {d["code"] for d in bad.json()["error"]["details"]} == {
        "NON_AFFIRM_REASON_REQUIRED",
        "DECISION_DUPLICATE_PROCEDURE",
        "DECISION_UNKNOWN_PROCEDURE",
        "DECISION_MISSING_PROCEDURE",
    }
    no_lines = decide(client, auth, case, {"decision": "non_affirm"})
    assert [d["code"] for d in no_lines.json()["error"]["details"]] == ["DECISION_LINES_REQUIRED"]
    all_affirmed = decide(client, auth, case, non_affirm_body(case, "affirm", "affirm"))
    assert [d["code"] for d in all_affirmed.json()["error"]["details"]] == ["NO_NON_AFFIRMED_LINE"]
    affirm_with_lines = decide(
        client, auth, case, {"decision": "affirm", "lines": non_affirm_body(case, "affirm", "affirm")["lines"]}
    )
    assert [d["code"] for d in affirm_with_lines.json()["error"]["details"]] == ["UNEXPECTED_LINES"]
    current = client.get(
        f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_lee")
    ).json()  # nothing half-applied
    assert current["status"] == "ready_for_review" and all(p["decision"] is None for p in current["procedures"])


# ----------------------------------------------------------------------------- dismissal
def test_dismissal_has_no_utn_and_puts_the_reason_in_both_letters(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    r = decide(
        client,
        auth,
        case,
        {
            "decision": "dismissal",
            "dismissal_reason_code": "insufficient_documentation",
            "reason": "The attached PDF is missing the MRI report.",
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "dismissal" and out["utn"] is None
    assert all(p["decision"] is None for p in out["procedures"])
    for letter in (out["provider_letter"], out["member_letter"]):
        assert "not sufficient to review" in letter["body"] and "UTN" not in letter["subject"]
    assert "missing the MRI report" in out["provider_letter"]["body"]


def test_dismissal_requires_a_reason_code_and_text_and_no_lines(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    r = decide(client, auth, case, {"decision": "dismissal"})
    assert [(d["code"], d["field"]) for d in r.json()["error"]["details"]] == [
        ("DISMISSAL_REASON_REQUIRED", "dismissal_reason_code"),
        ("DISMISSAL_REASON_REQUIRED", "reason"),
    ]
    with_lines = decide(
        client,
        auth,
        case,
        {
            "decision": "dismissal",
            "dismissal_reason_code": "other",
            "reason": "x",
            "lines": non_affirm_body(case, "affirm", "non_affirm")["lines"],
        },
    )
    assert [d["code"] for d in with_lines.json()["error"]["details"]] == ["UNEXPECTED_LINES"]


# ----------------------------------------------------------------------------- finality and who may decide
def test_decisions_are_final(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    assert decide(client, auth, case, {"decision": "affirm"}).status_code == 200
    again = decide(
        client, auth, case, {"decision": "dismissal", "dismissal_reason_code": "other", "reason": "changed my mind"}
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "CASE_ALREADY_DECIDED"
    assert client.get(f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_lee")).json()["status"] == "affirm"


def test_cannot_decide_unassigned_or_someone_elses_case(client, auth):
    case = created(client, auth, member=BOB)
    unassigned = decide(client, auth, case, {"decision": "affirm"})
    assert unassigned.status_code == 409 and unassigned.json()["error"]["code"] == "CASE_NOT_ASSIGNED"
    claim(client, auth, case)
    other = decide(client, auth, case, {"decision": "affirm"}, "reviewer_rossi")
    assert other.status_code == 403 and other.json()["error"]["code"] == "CASE_ASSIGNED_TO_ANOTHER_REVIEWER"


def test_other_reviewers_can_view_an_assigned_case_but_only_the_owner_decides(client, auth):
    case = created(client, auth, member=BOB)
    claim(client, auth, case, "reviewer_lee")
    seen = client.get(f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_rossi"))
    assert seen.status_code == 200 and seen.json()["assigned_reviewer_name"] == "Marcus Lee, RN"
    everything = client.get("/v1/reviewer/cases?scope=all", headers=auth("reviewer_rossi")).json()
    assert [c["id"] for c in everything["items"]] == [case["id"]]  # not in "mine", but in "all"
    assert client.get("/v1/reviewer/cases", headers=auth("reviewer_rossi")).json()["total"] == 0
    assert claim(client, auth, case, "reviewer_rossi").status_code == 409  # cannot take it over either
    assert decide(client, auth, case, {"decision": "affirm"}, "reviewer_rossi").status_code == 403
    assert decide(client, auth, case, {"decision": "affirm"}, "reviewer_lee").status_code == 200


@pytest.mark.parametrize("user", ["admin", "office_pine_tree", "member_bob"])
def test_only_reviewers_decide(client, auth, user):
    case = created(client, auth, member=BOB)
    assert decide(client, auth, case, {"decision": "affirm"}, user).status_code == 403


# ----------------------------------------------------------------------------- audit + workload
def test_audit_trail_answers_who_did_what_and_when(client, auth):
    case = created(client, auth, member=BOB)
    assign(client, auth, case, "reviewer_rossi", "specialty match")
    decide(client, auth, case, {"decision": "affirm"}, "reviewer_rossi")
    trail = client.get(f"/v1/admin/cases/{case['id']}/audit-trail", headers=auth("admin")).json()
    assert [(e["action"], e["actor_name"], e["actor_role"]) for e in trail] == [
        ("created", "Pine Tree front desk", "provider_office"),
        ("assigned", "Ops Admin", "admin"),
        ("decided", "Dr. Elena Rossi, MD", "reviewer"),
    ]
    assert trail[1]["details"]["reason"] == "specialty match"
    assert (
        trail[2]["details"]["decision"] == "affirm"
        and trail[2]["details"]["utn"]
        and all(e["occurred_at"] for e in trail)
    )


def test_workload_counts_open_cases_per_reviewer(client, auth):
    c1 = created(client, auth, member=BOB, primary=(CPTS[0], 1), additional=())
    c2 = created(client, auth, member=BOB, primary=(CPTS[1], 1), additional=())
    claim(client, auth, c1)
    claim(client, auth, c2)
    decide(client, auth, c2, {"decision": "affirm"})
    created(client, auth)  # still unassigned
    w = client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()
    assert w["unassigned_in_queue"] == 1
    assert {r["name"]: r["open_cases"] for r in w["reviewers"]}["Marcus Lee, RN"] == 1
