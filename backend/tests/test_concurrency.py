"""Real concurrency needs real, separately committed connections, so this uses its own database instead of the
rollback fixtures (the audit log is append-only, so committed rows can't be cleaned up)."""

import tempfile
import threading
from datetime import UTC, datetime

import pytest
from dateutil.relativedelta import relativedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.main import create_app
from app.models.enums import Role
from app.security.tokens import issue_token
from app.seed.reference import sid
from app.seed.showcase import seed_reference_data
from tests.conftest import ADMIN_URL, create_migrated_database
from tests.helpers import ALICE, BOB, FACILITY_NPI, PDF, PHYSICIAN_NPI, requester_id


@pytest.fixture
def world():
    engine = create_migrated_database("prior_auth_test_race")
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as s:
        seeded = seed_reference_data(s, datetime.now(UTC).date())
        s.commit()
    settings = Settings(database_url=ADMIN_URL, storage_dir=tempfile.mkdtemp(prefix="pa-race-docs-"))
    yield create_app(settings, factory), seeded, settings
    engine.dispose()


def _headers(settings, seeded, key):
    user = seeded.users[key]
    return {"Authorization": f"Bearer {issue_token(settings, user.id, Role(user.role))}"}


def _create_case(client, h, member):
    dos = (datetime.now(UTC).date() + relativedelta(days=2)).isoformat()
    p = client.post(
        "/v1/provider/eligibility/provider",
        headers=h,
        json={
            "facility_npi": FACILITY_NPI["pine_tree"],
            "physician_npi": PHYSICIAN_NPI["hartwell"],
            "part_type": "B",
            "place_of_service": "physician_office",
            "date_of_service": dos,
        },
    )
    m = client.post("/v1/provider/eligibility/member", headers=h, json=member | {"date_of_service": dos})
    d = client.post("/v1/provider/documents", headers=h, files={"file": ("a.pdf", PDF, "application/pdf")})
    r = client.post(
        "/v1/provider/cases",
        headers=h,
        json={
            "provider_check_id": p.json()["check_id"],
            "member_check_id": m.json()["check_id"],
            "diagnosis_code": "M54.16",
            "primary_procedure": {"code": "64483", "units": 1},
            "requester_id": requester_id(),
            "document_id": d.json()["id"],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _race(client, calls):
    barrier, results = threading.Barrier(len(calls)), {}

    def run(name, fn):
        barrier.wait()
        results[name] = fn().status_code

    threads = [threading.Thread(target=run, args=c) for c in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_two_reviewers_racing_for_one_case_exactly_one_wins(world):
    app, seeded, settings = world
    h = lambda key: _headers(settings, seeded, key)  # noqa: E731
    with TestClient(app) as client:
        case_id = _create_case(client, h("office_pine_tree"), BOB)
        url = f"/v1/reviewer/cases/{case_id}/claim"
        results = _race(
            client, [(k, lambda k=k: client.post(url, headers=h(k))) for k in ("reviewer_lee", "reviewer_rossi")]
        )
        assert sorted(results.values()) == [200, 409], results


def test_a_claim_racing_an_admin_assignment_leaves_exactly_one_owner(world):
    app, seeded, settings = world
    h = lambda key: _headers(settings, seeded, key)  # noqa: E731
    with TestClient(app) as client:
        case_id = _create_case(client, h("office_pine_tree"), BOB)
        results = _race(
            client,
            [
                ("claim", lambda: client.post(f"/v1/reviewer/cases/{case_id}/claim", headers=h("reviewer_lee"))),
                (
                    "assign",
                    lambda: client.post(
                        f"/v1/admin/cases/{case_id}/assign",
                        headers=h("admin"),
                        json={"reviewer_id": str(sid("user:reviewer_rossi")), "reason": "race"},
                    ),
                ),
            ],
        )
        # whichever ran first, the case has ONE assignee and the audit trail explains how it got there
        detail = client.get(f"/v1/admin/cases/{case_id}", headers=h("admin")).json()
        trail = client.get(f"/v1/admin/cases/{case_id}/audit-trail", headers=h("admin")).json()
        assert detail["assigned_reviewer_id"] is not None
        assert results["claim"] in (200, 409) and results["assign"] in (200, 409)
        assert len([e for e in trail if e["action"] in ("claimed", "assigned", "reassigned")]) >= 1


def test_two_reviewers_deciding_the_same_case_cannot_both_win(world):
    app, seeded, settings = world
    h = lambda key: _headers(settings, seeded, key)  # noqa: E731
    with TestClient(app) as client:
        case_id = _create_case(client, h("office_pine_tree"), ALICE | {})  # Alice: Dr. Nair treats her, Lee does not
        client.post(f"/v1/reviewer/cases/{case_id}/claim", headers=h("reviewer_lee"))
        url = f"/v1/reviewer/cases/{case_id}/decision"
        results = _race(
            client,
            [
                ("a", lambda: client.post(url, headers=h("reviewer_lee"), json={"decision": "affirm"})),
                (
                    "b",
                    lambda: client.post(
                        url,
                        headers=h("reviewer_lee"),
                        json={"decision": "dismissal", "dismissal_reason_code": "other", "reason": "x"},
                    ),
                ),
            ],
        )
        assert sorted(results.values()) == [200, 409], results  # one final decision, one UTN-or-not, never both


def _prepared_case_body(client, h, member, dos):
    """Everything a create needs (both eligibility checks + an uploaded PDF), but not yet submitted."""
    p = client.post(
        "/v1/provider/eligibility/provider",
        headers=h,
        json={
            "facility_npi": FACILITY_NPI["pine_tree"],
            "physician_npi": PHYSICIAN_NPI["hartwell"],
            "part_type": "B",
            "place_of_service": "physician_office",
            "date_of_service": dos,
        },
    )
    m = client.post("/v1/provider/eligibility/member", headers=h, json=member | {"date_of_service": dos})
    d = client.post("/v1/provider/documents", headers=h, files={"file": ("a.pdf", PDF, "application/pdf")})
    return {
        "provider_check_id": p.json()["check_id"],
        "member_check_id": m.json()["check_id"],
        "diagnosis_code": "M54.16",
        "primary_procedure": {"code": "64483", "units": 1},
        "requester_id": requester_id(),
        "document_id": d.json()["id"],
    }


def test_two_simultaneous_submissions_for_the_same_patient_and_cpt_cannot_both_succeed(world):
    app, seeded, settings = world
    h = _headers(settings, seeded, "office_pine_tree")
    with TestClient(app) as client:
        day = lambda n: (datetime.now(UTC).date() + relativedelta(days=n)).isoformat()  # noqa: E731
        bodies = [_prepared_case_body(client, h, BOB, day(5)), _prepared_case_body(client, h, BOB, day(9))]
        results = _race(
            client,
            [(i, lambda b=b: client.post("/v1/provider/cases", headers=h, json=b)) for i, b in enumerate(bodies)],
        )
        assert sorted(results.values()) == [201, 422], results  # the advisory lock serialises them: one wins
        mine = client.get("/v1/provider/cases", headers=h).json()
        assert mine["total"] == 1
