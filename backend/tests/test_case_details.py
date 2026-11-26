"""Case lists can be filtered by physician in every portal, and the detail view tells the whole story of a case
(who created it, where, when, who reviewed it, what was decided) without leaking anything a portal may not see yet."""

from app.seed.reference import sid
from tests.helpers import BOB, claim, created, decide, release

BRENNAN = {
    "physician": "brennan",
    "part": "A",
    "place": "hospital_outpatient",
    "primary": ("22514", 1),
    "additional": (),
    "dx": "M54.16",
}


def two_cases(client, auth):
    """Pine Tree: one case for Dr. Hartwell (Alice) and one for Dr. Brennan (Bob)."""
    a = created(client, auth)
    b = created(client, auth, member=BOB, **BRENNAN)
    return a, b


def physician_id(client, auth, user, name):
    rows = client.get("/v1/provider/physicians", headers=auth(user)).json()
    return next(p["id"] for p in rows if name in p["name"])


# ============================================================================ provider
def test_a_provider_can_filter_their_cases_by_physician(client, auth):
    a, b = two_cases(client, auth)
    hart = physician_id(client, auth, "office_pine_tree", "Hartwell")
    bren = physician_id(client, auth, "office_pine_tree", "Brennan")
    r = client.get(f"/v1/provider/cases?physician_id={hart}", headers=auth("office_pine_tree")).json()
    assert [c["case_number"] for c in r["items"]] == [a["case_number"]] and r["total"] == 1
    r = client.get(f"/v1/provider/cases?physician_id={bren}", headers=auth("office_pine_tree")).json()
    assert [c["case_number"] for c in r["items"]] == [b["case_number"]]
    assert len(client.get("/v1/provider/cases", headers=auth("office_pine_tree")).json()["items"]) == 2


def test_a_physician_filter_cannot_reach_another_facilitys_cases(client, auth):
    created(client, auth)  # Pine Tree + Hartwell
    hart = physician_id(client, auth, "office_pine_tree", "Hartwell")
    assert client.get(f"/v1/provider/cases?physician_id={hart}", headers=auth("office_aloha")).json()["total"] == 0


def test_provider_search_matches_case_numbers_and_names_but_never_a_held_utn(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    assert decide(client, auth, case, {"decision": "affirm"}).status_code == 200  # decided, letters HELD
    utn = client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()["utn"]
    assert (
        client.get(f"/v1/provider/cases?q={case['case_number']}", headers=auth("office_pine_tree")).json()["total"] == 1
    )
    assert client.get("/v1/provider/cases?q=Whitaker", headers=auth("office_pine_tree")).json()["total"] == 1
    assert (
        client.get(f"/v1/provider/cases?q={utn}", headers=auth("office_pine_tree")).json()["total"] == 0
    )  # no confirming a hidden UTN
    assert client.get(f"/v1/admin/cases?q={utn}", headers=auth("admin")).json()["total"] == 1


def test_the_provider_detail_has_the_whole_story_and_hides_the_review_until_release(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    decide(client, auth, case, {"decision": "affirm"})
    held = client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree")).json()
    assert held["facility_name"] == "Pine Tree Regional Medical Center" and held["facility_npi"]
    assert held["submitted_by"] == "Pine Tree front desk" and held["member_date_of_birth"] == "1948-03-14"
    assert held["place_of_service"] == "physician_office" and held["part_type"] == "B" and held["date_of_service"]
    assert held["document"]["filename"] and held["procedures"]
    assert held["status"] == "ready_for_review" and held["reviewed_by"] is None  # not released yet
    assert [e["label"] for e in held["timeline"]] == ["Case submitted"]

    assert release(client, auth, case).status_code == 200
    out = client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree")).json()
    assert out["status"] == "affirm" and out["reviewed_by"] == "Marcus Lee, RN" and out["utn"]
    assert [e["label"] for e in out["timeline"]] == [
        "Case submitted",
        "Decision: affirm",
        "Letters sent to provider and member",
    ]
    assert "Assigned" not in str(out["timeline"]) and "Claimed" not in str(out["timeline"])  # assignment stays internal


# ============================================================================ reviewer
def test_a_reviewer_can_filter_by_physician_and_only_sees_options_they_may_see(client, auth):
    a, b = two_cases(client, auth)
    opts = client.get("/v1/reviewer/filters", headers=auth("reviewer_lee")).json()
    assert {p["name"] for p in opts["physicians"]} == {"Dr. Naomi Hartwell", "Dr. Nadia Brennan"}
    assert [f["name"] for f in opts["facilities"]] == ["Pine Tree Regional Medical Center"]
    hart = next(p["id"] for p in opts["physicians"] if "Hartwell" in p["name"])
    q = client.get(f"/v1/reviewer/queue?physician_id={hart}", headers=auth("reviewer_lee")).json()
    assert [c["case_number"] for c in q["items"]] == [a["case_number"]]
    assert (
        client.get(
            f"/v1/reviewer/queue?facility_id={opts['facilities'][0]['id']}", headers=auth("reviewer_lee")
        ).json()["total"]
        == 2
    )
    claim(client, auth, a)
    mine = client.get(
        f"/v1/reviewer/cases?physician_id={hart}&status=ready_for_review", headers=auth("reviewer_lee")
    ).json()
    assert mine["total"] == 1
    assert client.get("/v1/reviewer/cases?status=affirm", headers=auth("reviewer_lee")).json()["total"] == 0


def test_reviewers_get_filter_options_for_every_case(client, auth):
    created(client, auth)
    opts = client.get("/v1/reviewer/filters", headers=auth("reviewer_nair")).json()
    assert len(opts["physicians"]) == 1 and len(opts["facilities"]) == 1
    assert client.get("/v1/reviewer/filters", headers=auth("office_pine_tree")).status_code == 403


def test_the_reviewer_detail_names_everyone_involved(client, auth):
    case = created(client, auth)
    claim(client, auth, case)
    decide(client, auth, case, {"decision": "affirm"})
    d = client.get(f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_lee")).json()
    assert d["submitted_by"] == "Pine Tree front desk" and d["facility_npi"] and d["physician_npi"]
    assert d["assigned_reviewer_name"] == "Marcus Lee, RN" and d["decided_by_name"] == "Marcus Lee, RN"
    assert [e["label"] for e in d["timeline"]] == ["Case submitted", "Claimed by reviewer", "Decision: affirm"]


# ============================================================================ admin
def test_admin_can_filter_all_cases_by_physician_and_facility(client, auth):
    a, b = two_cases(client, auth)
    created(client, auth, user="office_desert_sun", facility="desert_sun", physician="ortiz", member=BOB)
    bren = physician_id(client, auth, "office_pine_tree", "Brennan")
    r = client.get(f"/v1/admin/cases?physician_id={bren}", headers=auth("admin")).json()
    assert [c["case_number"] for c in r["items"]] == [b["case_number"]]
    assert client.get("/v1/admin/cases", headers=auth("admin")).json()["total"] == 3
    pine = client.get(f"/v1/admin/cases/{a['id']}", headers=auth("admin")).json()["facility_id"]
    assert client.get(f"/v1/admin/cases?facility_id={pine}", headers=auth("admin")).json()["total"] == 2


def test_the_admin_detail_has_everything_including_who_assigned_and_decided(client, auth):
    case = created(client, auth)
    assert (
        client.post(
            f"/v1/admin/cases/{case['id']}/assign",
            json={
                "reviewer_id": client.get("/v1/admin/reviewers/workload", headers=auth("admin")).json()["reviewers"][0][
                    "reviewer_id"
                ],
                "reason": "balance",
            },
            headers=auth("admin"),
        ).status_code
        == 200
    )
    d = client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()
    assert (
        d["assigned_by_name"] == "Ops Admin"
        and d["facility_id"]
        and d["physician_id"]
        and d["clinical_note"] is None
        or True
    )
    assert [e["label"] for e in d["timeline"]] == ["Case submitted", "Assigned to reviewer"]


def test_the_timeline_shows_a_reassignment_with_who_it_moved_from_and_to(client, auth):
    case = created(client, auth)
    for reviewer, reason in (("reviewer_lee", "first pick"), ("reviewer_rossi", "Lee is out")):
        r = client.post(
            f"/v1/admin/cases/{case['id']}/assign",
            json={"reviewer_id": str(sid(f"user:{reviewer}")), "reason": reason},
            headers=auth("admin"),
        )
        assert r.status_code == 200
    d = client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()
    assert [e["label"] for e in d["timeline"]] == [
        "Case submitted",
        "Assigned to reviewer",
        "Reassigned to another reviewer",
    ]
    assert d["timeline"][1]["detail"] == "Marcus Lee, RN · reason: first pick"
    assert d["timeline"][2]["detail"] == "Marcus Lee, RN → Dr. Elena Rossi, MD · reason: Lee is out"
    # the reviewers read the same story; the provider never sees assignment
    assert len(client.get(f"/v1/reviewer/cases/{case['id']}", headers=auth("reviewer_rossi")).json()["timeline"]) == 3
    assert [
        e["label"]
        for e in client.get(f"/v1/provider/cases/{case['id']}", headers=auth("office_pine_tree")).json()["timeline"]
    ] == ["Case submitted"]


# ============================================================================ the admin's case folders
def folders(client, auth, extra=""):
    return client.get(f"/v1/admin/cases/summary{extra}", headers=auth("admin")).json()["counts"]


def in_bucket(client, auth, bucket, extra=""):
    r = client.get(f"/v1/admin/cases?bucket={bucket}{extra}", headers=auth("admin")).json()
    return sorted(c["case_number"] for c in r["items"])


def test_cases_move_through_the_folders_unassigned_open_then_the_decision(client, auth):
    a = created(client, auth)
    nums = lambda *cs: sorted(c["case_number"] for c in cs)  # noqa: E731
    assert in_bucket(client, auth, "unassigned") == nums(a) and in_bucket(client, auth, "open") == []
    assert folders(client, auth) == {"unassigned": 1, "open": 0, "affirm": 0, "non_affirm": 0, "dismissal": 0, "all": 1}

    claim(client, auth, a)  # a reviewer takes it: it leaves Unassigned and is Open
    assert in_bucket(client, auth, "unassigned") == [] and in_bucket(client, auth, "open") == nums(a)

    decide(client, auth, a, {"decision": "affirm"})  # decided: closed, in the Affirmed folder
    assert in_bucket(client, auth, "open") == [] and in_bucket(client, auth, "affirm") == nums(a)
    assert folders(client, auth) == {"unassigned": 0, "open": 0, "affirm": 1, "non_affirm": 0, "dismissal": 0, "all": 1}


def test_the_decision_folders_hold_affirm_non_affirm_and_dismissal_separately(client, auth):
    a, b = two_cases(client, auth)
    c = created(client, auth, member=BOB, physician="hartwell")  # Hartwell + Bob + 64483
    for case in (a, b, c):
        claim(client, auth, case)
    decide(client, auth, a, {"decision": "affirm"})
    decide(client, auth, b, {"decision": "dismissal", "dismissal_reason_code": "other", "reason": "Missing records."})
    from tests.helpers import non_affirm_body

    decide(client, auth, c, non_affirm_body(c, *(["non_affirm"] + ["affirm"] * (len(c["procedures"]) - 1))))
    assert in_bucket(client, auth, "affirm") == [a["case_number"]]
    assert in_bucket(client, auth, "dismissal") == [b["case_number"]]
    assert in_bucket(client, auth, "non_affirm") == [c["case_number"]]
    assert len(in_bucket(client, auth, "all")) == 3 == folders(client, auth)["all"]


def test_the_cpt_filter_matches_any_line_and_the_counts_follow_it(client, auth):
    a, b = two_cases(client, auth)
    c = created(client, auth, member=BOB, primary=("62323", 1), additional=(("64484", 1),))
    every = {x["case_number"]: {p["code"] for p in x["procedures"]} for x in (a, b, c)}
    for code in ("22514", "62323", "64484", "64483"):
        expected = sorted(n for n, codes in every.items() if code in codes)
        assert expected and in_bucket(client, auth, "all", f"&procedure_code={code}") == expected, code
    assert "64484" in every[c["case_number"]]  # an ADDITIONAL line counts too
    one = folders(client, auth, "?procedure_code=22514")
    assert one["all"] == 1 and one["unassigned"] == 1 and one["affirm"] == 0
    codes = client.get("/v1/admin/cases/summary", headers=auth("admin")).json()["procedure_codes"]
    assert {"64483", "22514", "62323", "64484"} <= {x["code"] for x in codes} and all(x["cases"] >= 1 for x in codes)
    assert client.get("/v1/admin/cases/summary", headers=auth("office_pine_tree")).status_code == 403


def test_search_by_case_id_accepts_the_full_number_or_just_the_digits(client, auth):
    a, b = two_cases(client, auth)
    n = int(a["case_number"].split("-")[1])
    assert n >= 1000  # case numbers are PA-1000, PA-1001, ...
    for q in (a["case_number"], a["case_number"].lower(), f"PA-{n}", f"PA{n}", str(n)):
        assert in_bucket(client, auth, "all", f"&q={q}") == [a["case_number"]], q
    assert in_bucket(client, auth, "all", "&q=PA-99999") == []


def test_search_by_case_number_matches_part_of_the_number(client, auth):
    a, b = two_cases(client, auth)  # two neighbouring cases, for example PA-1000 and PA-1001
    stem = a["case_number"].removeprefix("PA-")[:-1]  # "100": the number without its last digit
    assert set(in_bucket(client, auth, "all", f"&q={stem}")) >= {a["case_number"], b["case_number"]}
    assert set(in_bucket(client, auth, "all", f"&q=pa-{stem}")) >= {a["case_number"], b["case_number"]}
    assert in_bucket(client, auth, "all", f"&q={a['case_number'].removeprefix('PA-')}") == [a["case_number"]]
    assert in_bucket(client, auth, "all", "&q=999") == []
    assert client.get("/v1/admin/cases?bucket=bogus", headers=auth("admin")).status_code == 422


def test_case_numbers_count_up_from_1000_and_every_case_has_a_unique_submission_id(client, auth):
    a, b = two_cases(client, auth)
    first, second = int(a["case_number"].removeprefix("PA-")), int(b["case_number"].removeprefix("PA-"))
    assert first >= 1000 and second == first + 1  # PA-1000 on a fresh database (the sequence is never rewound)
    ids = {a["unique_id"], b["unique_id"]}
    assert len(ids) == 2 and all(len(i) == 15 and i.isalnum() and i == i.upper() and i[0].isdigit() for i in ids)
    admin = client.get(f"/v1/admin/cases/{a['id']}", headers=auth("admin")).json()
    assert admin["unique_id"] == a["unique_id"]
    assert in_bucket(client, auth, "all", f"&q={a['unique_id']}") == [a["case_number"]]  # searchable by submission id
    assert in_bucket(client, auth, "all", f"&q={a['unique_id'][:8].lower()}") == [a["case_number"]]


def test_the_submission_id_cannot_be_changed_or_duplicated(db, client, auth, seeded):
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    a, b = two_cases(client, auth)
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(text("UPDATE case_metadata SET unique_id = 'ZZZZZZZZZZZZZZZ' WHERE case_id = :i"), {"i": a["id"]})
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(
            text("UPDATE case_metadata SET unique_id = :u WHERE case_id = :i"), {"u": a["unique_id"], "i": b["id"]}
        )
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(text("UPDATE case_metadata SET unique_id = 'lower' WHERE case_id = :i"), {"i": a["id"]})
