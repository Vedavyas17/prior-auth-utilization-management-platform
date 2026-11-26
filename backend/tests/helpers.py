"""Scenario helpers: drive the wizard through the real HTTP API, exactly as the UI does."""

from app.domain.codes import make_npi
from app.seed.reference import sid
from app.seed.showcase import FACILITIES, PHYSICIANS, REQUESTERS

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"

FACILITY_NPI = {k: make_npi(v[1]) for k, v in FACILITIES.items()}
PHYSICIAN_NPI = {k: make_npi(v[2]) for k, v in PHYSICIANS.items()}
ALICE = {"member_number": "1EG4TE5MK73", "first_name": "Alice", "last_name": "Whitaker", "date_of_birth": "1948-03-14"}
BOB = {"member_number": "2AB7CD9XY41", "first_name": "Robert", "last_name": "Okafor", "date_of_birth": "1951-09-02"}
CAROL = {"member_number": "3QR2ST6UV58", "first_name": "Carol", "last_name": "Nakamura", "date_of_birth": "1944-11-30"}
CPTS = [
    "64483",
    "62323",
    "62321",
    "64479",
    "64493",
    "22514",
]  # all accepted with M54.16; distinct, so they never overlap
DOS = "2026-12-15"  # the test clock is fixed at 2026-11-25


def requester_id(facility: str = "pine_tree", n: int = 0) -> str:
    assert n < len(REQUESTERS[facility])
    return str(sid(f"requester:{facility}:{n}"))


def provider_check(client, auth, user="office_pine_tree", facility="pine_tree", physician="hartwell", **overrides):
    body = {
        "facility_npi": FACILITY_NPI[facility],
        "physician_npi": PHYSICIAN_NPI[physician],
        "part_type": "B",
        "place_of_service": "physician_office",
        "date_of_service": DOS,
    } | overrides
    return client.post("/v1/provider/eligibility/provider", json=body, headers=auth(user))


def member_check(client, auth, user="office_pine_tree", member=ALICE, **overrides):
    body = member | {"date_of_service": DOS} | overrides
    return client.post("/v1/provider/eligibility/member", json=body, headers=auth(user))


def upload(client, auth, user="office_pine_tree", data=PDF, name="clinical-records.pdf"):
    return client.post("/v1/provider/documents", files={"file": (name, data, "application/pdf")}, headers=auth(user))


def new_case(
    client,
    auth,
    *,
    user="office_pine_tree",
    facility="pine_tree",
    physician="hartwell",
    member=ALICE,
    dos=DOS,
    place="physician_office",
    part="B",
    primary=("64483", 1),
    additional=(("64484", 1),),
    dx="M54.16",
    note="Failed conservative therapy; imaging confirms tear.",
    headers=None,
    **body_overrides,
):
    """Runs steps 1-4 and POSTs the case. Returns the final response (so failures can be asserted too)."""
    utn = {"previous_utn": body_overrides["previous_utn"]} if body_overrides.get("previous_utn") else {}
    p = provider_check(
        client, auth, user, facility, physician, place_of_service=place, part_type=part, date_of_service=dos, **utn
    )
    m = member_check(client, auth, user, member, date_of_service=dos, **utn)
    d = upload(client, auth, user)
    body = {
        "provider_check_id": p.json()["check_id"],
        "member_check_id": m.json()["check_id"],
        "diagnosis_code": dx,
        "primary_procedure": {"code": primary[0], "units": primary[1]},
        "additional_procedures": [{"code": c, "units": u} for c, u in additional],
        "requester_id": requester_id(facility),
        "document_id": d.json()["id"],
        "clinical_note": note,
    } | body_overrides
    return client.post("/v1/provider/cases", json=body, headers={**auth(user), **(headers or {})})


def created(client, auth, **kw) -> dict:
    r = new_case(client, auth, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def claim(client, auth, case, user="reviewer_lee"):
    return client.post(f"/v1/reviewer/cases/{case['id']}/claim", headers=auth(user))


def decide(client, auth, case, body, user="reviewer_lee"):
    return client.post(f"/v1/reviewer/cases/{case['id']}/decision", json=body, headers=auth(user))


def non_affirm_body(case, *decisions, reason="Does not meet criteria."):
    """non_affirm_body(case, 'affirm', 'non_affirm'): one entry per procedure line, in order."""
    return {
        "decision": "non_affirm",
        "lines": [
            {"procedure_id": p["id"], "decision": d, **({"reason": reason} if d == "non_affirm" else {})}
            for p, d in zip(case["procedures"], decisions, strict=True)
        ],
    }


def affirmed(client, auth, case_user="office_pine_tree", **kw) -> dict:
    """A case created, claimed by Marcus Lee and affirmed. Returns the reviewer's view of the decided case."""
    case = created(client, auth, user=case_user, **kw)
    assert claim(client, auth, case).status_code == 200
    r = decide(client, auth, case, {"decision": "affirm"})
    assert r.status_code == 200, r.text
    return r.json()


def release(client, auth, case, note=None, user="admin"):
    """The admin approves sending the decision letters."""
    return client.post(
        f"/v1/admin/cases/{case['id']}/letters/release", json={"note": note} if note else None, headers=auth(user)
    )
