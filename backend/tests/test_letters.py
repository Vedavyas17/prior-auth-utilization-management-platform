"""Letter tracking ids, fax delivery (outbox + dispatcher) and PDF downloads."""

import re
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.services.delivery import FaxMessage, SimulatedFaxSender
from tests.helpers import BOB, CAROL, CPTS, PHYSICIAN_NPI, claim, created, decide, non_affirm_body, release

TRACKING = re.compile(r"^LTR-26\d{8}$")


class FailingSender:
    def send(self, message: FaxMessage) -> str:
        raise RuntimeError("fax line busy")


def decided(client, auth, body=None, **case_kw) -> dict:
    case = created(client, auth, member=BOB, **case_kw)
    claim(client, auth, case)
    r = decide(client, auth, case, body or {"decision": "affirm"})
    assert r.status_code == 200, r.text
    return r.json()


def released(client, auth, body=None, **case_kw) -> dict:
    """Decide, then have the admin approve the letters. Returns the reviewer's view of the case."""
    out = decided(client, auth, body, **case_kw)
    r = release(client, auth, out)
    assert r.status_code == 200, r.text
    return client.get(f"/v1/admin/cases/{out['id']}", headers=auth("admin")).json()


def dispatch(client, auth):
    r = client.post("/v1/admin/deliveries/dispatch", headers=auth("admin"))
    assert r.status_code == 200, r.text
    return r.json()


def outbox(settings) -> Path:
    return Path(settings.storage_dir) / "outbox" / "fax"


# ----------------------------------------------------------------------------- tracking ids
def test_every_letter_has_its_own_tracking_id_printed_on_it(client, auth, db):
    out = decided(client, auth)
    p, m = out["provider_letter"], out["member_letter"]
    assert (
        TRACKING.match(p["tracking_id"]) and TRACKING.match(m["tracking_id"]) and p["tracking_id"] != m["tracking_id"]
    )
    assert f"Letter tracking ID: {p['tracking_id']}" in p["body"]
    assert f"Letter tracking ID: {m['tracking_id']}" in m["body"]

    from sqlalchemy import select

    from app.models import AuditEvent

    decided_event = db.scalars(select(AuditEvent).where(AuditEvent.action == "decided")).one()
    assert decided_event.details["letters"] == {"provider": p["tracking_id"], "member": m["tracking_id"]}


def test_tracking_ids_are_unique_across_cases(client, auth):
    ids = set()
    for cpt in CPTS[:3]:
        out = decided(client, auth, primary=(cpt, 1), additional=())
        ids |= {out["provider_letter"]["tracking_id"], out["member_letter"]["tracking_id"]}
    assert len(ids) == 6


# ----------------------------------------------------------------------------- the outbox
def test_a_decision_alone_queues_and_sends_nothing(client, auth):
    out = decided(client, auth)
    assert out["provider_letter"]["delivery"] is None and out["letters_released"] is False
    assert client.get("/v1/admin/deliveries", headers=auth("admin")).json()["total"] == 0
    assert dispatch(client, auth)["attempted"] == 0 and not outbox_exists(client)


def test_releasing_queues_the_provider_letter_for_fax_to_the_physician(client, auth):
    out = released(client, auth)
    d = out["provider_letter"]["delivery"]
    assert (d["channel"], d["status"], d["attempts"]) == ("fax", "queued", 0)
    assert d["destination"] == "207-555-0140" and d["recipient_npi"] == PHYSICIAN_NPI["hartwell"]
    assert out["member_letter"]["delivery"] is None  # members read theirs in the portal
    assert not outbox_exists(client)  # queued, not transmitted inside the release transaction


def outbox_exists(client) -> bool:
    return any(Path(client.app.state.settings.storage_dir, "outbox", "fax").glob("*.pdf"))


def test_dispatch_sends_the_cover_sheet_and_letter_once(client, auth, settings):
    out = released(client, auth)
    tracking = out["provider_letter"]["tracking_id"]
    assert dispatch(client, auth) == {"attempted": 1, "sent": 1, "failed": 0}

    fax = (outbox(settings) / f"{tracking}.pdf").read_bytes()
    assert fax.startswith(b"%PDF")
    for must_contain in (
        b"FAX",
        PHYSICIAN_NPI["hartwell"].encode(),
        b"207-555-0140",
        tracking.encode(),
        out["utn"].encode(),
    ):
        assert must_contain in fax, must_contain
    assert b"Dr. Naomi Hartwell" in fax and out["case_number"].encode() in fax
    receipt = (outbox(settings) / f"{tracking}.json").read_text()
    assert PHYSICIAN_NPI["hartwell"] in receipt and "207-555-0140" in receipt

    after = client.get(f"/v1/provider/cases/{out['id']}", headers=auth("office_pine_tree")).json()["letter"]["delivery"]
    assert after["status"] == "sent" and after["attempts"] == 1 and after["sent_at"]
    assert dispatch(client, auth)["attempted"] == 0  # idempotent: a sent letter is never faxed again


def test_failures_are_recorded_and_retried_until_the_limit(client, auth, settings):
    out = released(client, auth)
    good = client.app.state.fax_sender
    client.app.state.fax_sender = FailingSender()
    assert dispatch(client, auth) == {"attempted": 1, "sent": 0, "failed": 1}
    row = client.get("/v1/admin/deliveries?status=failed", headers=auth("admin")).json()["items"][0]
    assert row["attempts"] == 1 and "fax line busy" in row["last_error"] and row["sent_at"] is None
    assert (
        row["letter_tracking_id"] == out["provider_letter"]["tracking_id"]
        and row["recipient_npi"] == PHYSICIAN_NPI["hartwell"]
    )

    client.app.state.fax_sender = good  # the line comes back: the retry delivers it
    assert dispatch(client, auth) == {"attempted": 1, "sent": 1, "failed": 0}
    assert client.get("/v1/admin/deliveries?status=sent", headers=auth("admin")).json()["items"][0]["attempts"] == 2

    # and a permanently failing line stops being retried after fax_max_attempts
    out2 = released(client, auth, primary=(CPTS[1], 1), additional=())
    client.app.state.fax_sender = FailingSender()
    original = settings.fax_max_attempts
    settings.fax_max_attempts = 2
    try:
        assert dispatch(client, auth)["failed"] == 1
        assert dispatch(client, auth)["failed"] == 1
        assert dispatch(client, auth)["attempted"] == 0
    finally:
        settings.fax_max_attempts = original
        client.app.state.fax_sender = good
    assert out2["id"]


def test_a_physician_with_no_fax_number_is_a_visible_failure_not_a_silent_one(client, auth):
    case = created(client, auth, user="office_aloha", facility="aloha", physician="akana", member=CAROL)
    claim(client, auth, case)
    decide(client, auth, case, {"decision": "affirm"})
    assert release(client, auth, case).status_code == 200
    out = client.get(f"/v1/admin/cases/{case['id']}", headers=auth("admin")).json()
    d = out["provider_letter"]["delivery"]
    assert d["status"] == "failed" and d["destination"] is None and d["last_error"].startswith("NO_FAX_NUMBER")
    assert dispatch(client, auth)["attempted"] == 0  # nothing to retry until a fax number is on file


def test_auto_dispatch_sends_right_after_the_release_commits(client, auth, settings):
    out = decided(client, auth)
    settings.fax_auto_dispatch = True
    try:
        assert release(client, auth, out).status_code == 200
    finally:
        settings.fax_auto_dispatch = False
    sent = client.get(f"/v1/provider/cases/{out['id']}", headers=auth("office_pine_tree")).json()["letter"]["delivery"]
    assert sent["status"] == "sent" and (outbox(settings) / f"{out['provider_letter']['tracking_id']}.pdf").exists()


def test_a_broken_fax_line_never_fails_the_release(client, auth):
    out = decided(client, auth)
    client.app.state.fax_sender = FailingSender()
    client.app.state.settings.fax_auto_dispatch = True
    try:
        assert release(client, auth, out).status_code == 200  # the failure stays in the outbox, retried later
    finally:
        client.app.state.settings.fax_auto_dispatch = False
    row = client.get("/v1/admin/deliveries", headers=auth("admin")).json()["items"][0]
    assert row["status"] == "failed" and row["attempts"] == 1
    client.app.state.fax_sender = SimulatedFaxSender(client.app.state.settings.storage_dir)


def test_only_admins_see_deliveries_or_trigger_dispatch(client, auth):
    for user in ("office_pine_tree", "reviewer_lee", "member_bob"):
        assert client.get("/v1/admin/deliveries", headers=auth(user)).status_code == 403
        assert client.post("/v1/admin/deliveries/dispatch", headers=auth(user)).status_code == 403


# ----------------------------------------------------------------------------- portal: view + download
def test_provider_downloads_its_letter_as_pdf_with_reasons(client, auth):
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    body = non_affirm_body(case, "affirm", "non_affirm", reason="REVIEWER-CLINICAL-REASONING")
    decided_case = decide(client, auth, case, body).json()
    assert release(client, auth, case).status_code == 200
    r = client.get(f"/v1/provider/cases/{case['id']}/letter/download", headers=auth("office_pine_tree_2"))
    tracking = decided_case["provider_letter"]["tracking_id"]
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert f"letter-{tracking}.pdf" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    assert (
        r.content.startswith(b"%PDF") and tracking.encode() in r.content and decided_case["utn"].encode() in r.content
    )
    assert b"REVIEWER-CLINICAL-REASONING" in r.content


def test_member_downloads_their_own_letter_and_it_has_no_clinical_reasoning(client, auth):
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    out = decide(
        client, auth, case, non_affirm_body(case, "affirm", "non_affirm", reason="REVIEWER-CLINICAL-REASONING")
    ).json()
    assert client.get(f"/v1/member/cases/{case['id']}/letter/download", headers=auth("member_bob")).status_code == 404
    release(client, auth, case)  # the admin approves; now the member can download it
    r = client.get(f"/v1/member/cases/{case['id']}/letter/download", headers=auth("member_bob"))
    assert r.status_code == 200 and out["member_letter"]["tracking_id"].encode() in r.content
    assert b"REVIEWER-CLINICAL-REASONING" not in r.content and b"appeal" in r.content
    assert client.get(f"/v1/member/cases/{case['id']}/letter/download", headers=auth("member_alice")).status_code == 404


def test_the_portal_shows_the_letter_with_its_tracking_id_when_the_case_is_opened(client, auth):
    out = released(client, auth)
    provider_view = client.get(f"/v1/provider/cases/{out['id']}", headers=auth("office_pine_tree")).json()
    member_view = client.get(f"/v1/member/cases/{out['id']}", headers=auth("member_bob")).json()
    assert (
        provider_view["letter"]["recipient"] == "provider" and provider_view["letter"]["delivery"]["channel"] == "fax"
    )
    assert (
        member_view["letter"]["recipient"] == "member"
        and member_view["letter"]["tracking_id"] != provider_view["letter"]["tracking_id"]
    )


def test_no_letter_before_a_decision_and_none_across_facilities(client, auth):
    case = created(client, auth, member=BOB)
    assert (
        client.get(f"/v1/provider/cases/{case['id']}/letter/download", headers=auth("office_pine_tree")).status_code
        == 404
    )
    assert client.get(f"/v1/member/cases/{case['id']}/letter/download", headers=auth("member_bob")).status_code == 404
    claim(client, auth, case)
    decide(client, auth, case, {"decision": "affirm"})
    assert (
        client.get(f"/v1/provider/cases/{case['id']}/letter/download", headers=auth("office_desert_sun")).status_code
        == 404
    )


def test_admin_can_download_either_letter_and_other_roles_cannot_use_these_routes(client, auth):
    out = decided(client, auth)
    base = f"/v1/admin/cases/{out['id']}/letters"
    for recipient in ("provider", "member"):
        r = client.get(f"{base}/{recipient}/download", headers=auth("admin"))
        assert r.status_code == 200 and out[f"{recipient}_letter"]["tracking_id"].encode() in r.content
    assert client.get(f"{base}/nobody/download", headers=auth("admin")).status_code == 404
    assert client.get(f"{base}/provider/download", headers=auth("reviewer_lee")).status_code == 403
    assert (
        client.get(f"/v1/provider/cases/{out['id']}/letter/download", headers=auth("reviewer_lee")).status_code == 403
    )
    assert client.get(f"/v1/member/cases/{out['id']}/letter/download").status_code == 401


# ----------------------------------------------------------------------------- database guarantees
def test_deliveries_cannot_be_deleted_retargeted_or_unsent(client, auth, db):
    out = released(client, auth)
    dispatch(client, auth)
    tracking = out["provider_letter"]["tracking_id"]

    def must_fail(sql):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql), {"t": tracking})

    must_fail("DELETE FROM letter_deliveries")
    must_fail("UPDATE letter_deliveries SET status='queued', sent_at=NULL")  # sent is final
    must_fail("UPDATE letters SET body='edited' WHERE tracking_id=:t")  # the letter itself stays immutable
    must_fail(
        "INSERT INTO letters (case_id, tracking_id, recipient, kind, subject, body, created_at) "
        "SELECT case_id, :t, 'provider', kind, subject, body, created_at FROM letters LIMIT 1"
    )  # duplicate tracking id
