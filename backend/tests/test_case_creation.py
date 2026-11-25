import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.api.deps import get_clock
from app.models import AuditEvent, Case, CaseMetadata, CaseProcedure, SubmissionAttempt
from tests.conftest import NOW, FixedClock
from tests.helpers import (
    BOB,
    PDF,
    created,
    member_check,
    new_case,
    provider_check,
    requester_id,
    upload,
)


def codes(response) -> list[str]:
    return [d["code"] for d in response.json()["error"]["details"]]


# ----------------------------------------------------------------------------- happy path
def test_case_is_created_ready_for_review_with_every_dimension_linked(client, auth, db):
    body = created(client, auth)
    assert body["status"] == "ready_for_review" and body["utn"] is None
    assert (
        re.fullmatch(r"PA-[1-9]\d{3,}", body["case_number"])
        and body["case_name"] == "Whitaker, Alice | 64483 | DOS 2026-12-15"
    )
    assert body["diagnosis_description"] == "Radiculopathy, lumbar region"
    assert [(p["line_number"], p["code"], p["is_primary"], p["decision"]) for p in body["procedures"]] == [
        (1, "64483", True, None),
        (2, "64484", False, None),
    ]

    meta = db.scalar(select(CaseMetadata))  # the fact table: one FK per dimension
    assert meta.facility.name == "Pine Tree Regional Medical Center" and meta.physician.last_name == "Hartwell"
    assert meta.member.member_number == "1EG4TE5MK73" and meta.requester.name == "Dana Whitfield"
    assert meta.document.original_filename == "clinical-records.pdf" and meta.place_of_service == "physician_office"
    assert (
        meta.provider_check_id and meta.member_check_id and meta.facility_enrollment_id and meta.physician_enrollment_id
    )
    case = db.scalar(select(Case))
    assert case.status == "ready_for_review" and case.utn is None and meta.assigned_reviewer_id is None
    assert [e.action for e in db.scalars(select(AuditEvent))] == ["created"]


def test_codes_are_normalised(client, auth):
    body = created(client, auth, dx="m5416", primary=("64483", 1), additional=(("64484", 2),))
    assert body["diagnosis_code"] == "M54.16" and body["procedures"][1]["code"] == "64484"


# ----------------------------------------------------------------------------- the wizard cannot be skipped
def test_a_check_can_open_only_one_case(client, auth):
    p = provider_check(client, auth).json()["check_id"]
    m = member_check(client, auth).json()["check_id"]
    body = {
        "provider_check_id": p,
        "member_check_id": m,
        "diagnosis_code": "M54.16",
        "primary_procedure": {"code": "64483", "units": 1},
        "requester_id": requester_id(),
    }
    first = client.post(
        "/v1/provider/cases",
        json=body | {"document_id": upload(client, auth).json()["id"]},
        headers=auth("office_pine_tree"),
    )
    second = client.post(
        "/v1/provider/cases",
        json=body | {"document_id": upload(client, auth).json()["id"]},
        headers=auth("office_pine_tree"),
    )
    assert first.status_code == 201
    assert second.status_code == 422 and codes(second) == ["ELIGIBILITY_CHECK_INVALID", "ELIGIBILITY_CHECK_INVALID"]
    assert "already used" in second.json()["error"]["details"][0]["message"]


def test_failing_foreign_and_made_up_checks_are_rejected(client, auth):
    failing = provider_check(client, auth, physician="boateng").json()  # physician enrollment pending
    ok_member = member_check(client, auth).json()["check_id"]
    other_users = provider_check(client, auth, user="office_aloha", facility="aloha", physician="akana").json()[
        "check_id"
    ]
    for provider_check_id in (failing["check_id"], other_users, "00000000-0000-0000-0000-000000000000"):
        r = new_case(client, auth, provider_check_id=provider_check_id, member_check_id=ok_member)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["details"][0]["field"] == "provider_check_id"
    assert (
        "did not pass"
        in new_case(client, auth, provider_check_id=failing["check_id"]).json()["error"]["details"][0]["message"]
    )


def test_a_member_check_cannot_stand_in_for_a_provider_check(client, auth):
    m = member_check(client, auth).json()["check_id"]
    r = new_case(client, auth, provider_check_id=m, member_check_id=m)
    assert r.status_code == 422 and codes(r)[0] == "ELIGIBILITY_CHECK_INVALID"


def test_checks_expire(client, auth):
    p = provider_check(client, auth).json()["check_id"]
    m = member_check(client, auth).json()["check_id"]
    later = NOW + timedelta(minutes=61)
    client.app.dependency_overrides[get_clock] = lambda: FixedClock(later)
    d = upload(client, auth).json()["id"]
    r = client.post(
        "/v1/provider/cases",
        headers=auth("office_pine_tree"),
        json={
            "provider_check_id": p,
            "member_check_id": m,
            "diagnosis_code": "M54.16",
            "primary_procedure": {"code": "64483", "units": 1},
            "requester_id": requester_id(),
            "document_id": d,
        },
    )
    assert r.status_code == 422 and "older than 60 minutes" in r.json()["error"]["details"][0]["message"]


def test_checks_for_different_dates_of_service_do_not_combine(client, auth):
    p = provider_check(client, auth, date_of_service="2026-12-15").json()["check_id"]
    m = member_check(client, auth, date_of_service="2026-12-16").json()["check_id"]
    r = new_case(client, auth, provider_check_id=p, member_check_id=m)
    assert r.status_code == 422 and "different dates of service" in r.json()["error"]["details"][0]["message"]


# ----------------------------------------------------------------------------- requester + document
def test_requester_must_belong_to_your_facility(client, auth):
    r = new_case(client, auth, requester_id=requester_id("aloha"))
    assert r.status_code == 422 and codes(r) == ["REQUESTER_NOT_FOUND"]


def test_document_must_be_yours_and_unattached(client, auth):
    mine = created(client, auth)
    reuse = new_case(client, auth, member=BOB, document_id=mine["document"]["id"])
    assert reuse.status_code == 422 and codes(reuse) == ["DOCUMENT_NOT_FOUND"]
    theirs = upload(client, auth, user="office_aloha").json()["id"]
    assert codes(new_case(client, auth, member=BOB, document_id=theirs)) == ["DOCUMENT_NOT_FOUND"]


@pytest.mark.parametrize(
    ("data", "name", "expected_code"),
    [(b"", "empty.pdf", "INVALID_DOCUMENT"), (b"PK\x03\x04 not a pdf", "evil.pdf", "INVALID_DOCUMENT")],
)
def test_only_real_pdfs_are_accepted_checked_by_content_not_name(client, auth, data, name, expected_code):
    r = upload(client, auth, data=data, name=name)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == expected_code


def test_oversized_pdf_is_rejected(client, auth, settings):
    r = upload(client, auth, data=PDF + b"0" * settings.max_upload_bytes)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "DOCUMENT_TOO_LARGE"


def test_uploaded_filenames_are_sanitised(client, auth):
    r = upload(client, auth, name="../../etc/passwd<script>.pdf")
    assert r.status_code == 201 and "/" not in r.json()["filename"] and "<" not in r.json()["filename"]


# ----------------------------------------------------------------------------- step 3 validation
def test_every_problem_is_reported_at_once_with_field_paths_and_fixes(client, auth):
    r = new_case(
        client,
        auth,
        dx="NOPE",
        primary=("123", 0),
        additional=(("64483", 31), ("64483", 1), ("99213", 1), ("D9999", 1)),
    )
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert {d["code"] for d in details} == {
        "INVALID_DIAGNOSIS_CODE",
        "INVALID_PROCEDURE_CODE",
        "UNITS_OUT_OF_RANGE",
        "DUPLICATE_PROCEDURE",
        "PRIOR_AUTH_NOT_REQUIRED",
        "UNKNOWN_PROCEDURE_CODE",
    }
    by_code = {d["code"]: d for d in details}
    assert by_code["INVALID_PROCEDURE_CODE"]["field"] == "primary_procedure.code"
    assert by_code["PRIOR_AUTH_NOT_REQUIRED"]["field"] == "additional_procedures[2].code"
    assert all(d["fix"] for d in details)


@pytest.mark.parametrize(("units", "ok"), [(1, True), (30, True), (31, False), (0, False), (-1, False)])
def test_units_limit(client, auth, units, ok):
    assert (new_case(client, auth, primary=("64483", units), additional=()).status_code == 201) is ok


def test_malformed_body_uses_the_same_envelope_and_is_recorded(client, auth, db):
    r = new_case(client, auth, primary_procedure={"code": "64483", "units": "lots"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_FAILED" and err["details"][0]["field"] == "primary_procedure.units"
    attempt = db.scalar(select(SubmissionAttempt).where(SubmissionAttempt.tracking_id == err["tracking_id"]))
    assert attempt is not None and attempt.outcome == "rejected"


def test_rejections_are_findable_by_support_and_hold_no_clinical_note(client, auth):
    r = new_case(client, auth, dx="NOPE", note="SENSITIVE-NOTE-TEXT")
    tracking_id = r.json()["error"]["tracking_id"]
    assert r.headers["X-Tracking-Id"] == tracking_id
    found = client.get(f"/v1/admin/submission-attempts?tracking_id={tracking_id}", headers=auth("admin"))
    assert found.status_code == 200 and found.json()["total"] == 1
    assert found.json()["items"][0]["errors"][0]["code"] == "INVALID_DIAGNOSIS_CODE"
    assert "SENSITIVE-NOTE-TEXT" not in found.text


# ----------------------------------------------------------------------------- idempotency
def test_idempotent_replay_returns_the_original_and_creates_nothing_new(client, auth, db):
    first = new_case(client, auth, headers={"Idempotency-Key": "abc-1"})
    # a client retry re-sends the SAME body: build it once and post twice
    body = {
        "provider_check_id": provider_check(client, auth).json()["check_id"],
        "member_check_id": member_check(client, auth).json()["check_id"],
        "diagnosis_code": "M54.16",
        "primary_procedure": {"code": "62323", "units": 1},  # not the 64483 of the first case: no overlap
        "requester_id": requester_id(),
        "document_id": upload(client, auth).json()["id"],
    }
    h = auth("office_pine_tree") | {"Idempotency-Key": "abc-2"}
    a = client.post("/v1/provider/cases", json=body, headers=h)
    b = client.post("/v1/provider/cases", json=body, headers=h)
    assert first.status_code == 201 and a.status_code == 201 and b.status_code == 200
    assert b.headers["Idempotent-Replayed"] == "true" and a.json()["id"] == b.json()["id"]
    assert len(db.scalars(select(Case)).all()) == 2


def test_idempotency_key_with_a_different_body_is_a_conflict(client, auth):
    h = {"Idempotency-Key": "k"}
    first = new_case(client, auth, headers=h)
    # same user + key, different body (new checks/document ids)
    second = new_case(client, auth, headers=h)
    assert first.status_code == 201 and second.status_code == 409
    assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_a_rejected_submission_does_not_burn_the_idempotency_key(client, auth):
    assert new_case(client, auth, headers={"Idempotency-Key": "k"}, dx="NOPE").status_code == 422
    assert new_case(client, auth, headers={"Idempotency-Key": "k"}).status_code == 201


# ----------------------------------------------------------------------------- authorisation
@pytest.mark.parametrize("user", ["reviewer_lee", "member_alice", "admin"])
def test_only_providers_can_create_cases(client, auth, user):
    r = client.post("/v1/provider/cases", json={}, headers=auth(user))
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"


def test_unauthenticated_forged_and_mismatched_tokens_are_rejected(client, auth, settings, seeded):
    from app.models.enums import Role
    from app.security.tokens import issue_token

    assert client.post("/v1/provider/cases", json={}).status_code == 401
    assert client.get("/v1/provider/cases", headers={"Authorization": "Bearer not.a.token"}).status_code == 401
    forged = issue_token(settings, seeded.users["reviewer_lee"].id, Role.ADMIN)  # a reviewer's id claiming admin
    assert client.get("/v1/admin/cases", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_cases_in_the_audit_trail_have_procedure_rows(client, auth, db):
    created(client, auth)
    assert len(db.scalars(select(CaseProcedure)).all()) == 2
