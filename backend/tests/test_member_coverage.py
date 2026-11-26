"""Facility staff can record coverage for their own members (for example one who was added without any)."""

from tests.test_registry import post

COVERAGE = {"plan_name": "Oxbridge Medicare Advantage PPO", "start_date": "2026-01-01"}


def member_without_coverage(client, auth, user="office_pine_tree") -> dict:
    """Grace Delacroix: a seeded patient of Pine Tree with no coverage on file at all."""
    mine = client.get("/v1/provider/members", headers=auth(user)).json()
    grace = next(m for m in mine if m["name"] == "Grace L Delacroix")
    assert grace["coverage_in_force"] is False and grace["coverage_starts"] is None
    return grace


def test_staff_can_record_coverage_for_a_member_added_without_any(client, auth):
    member = member_without_coverage(client, auth)
    r = post(client, auth, "office_pine_tree", f"/v1/provider/members/{member['id']}/coverages", COVERAGE)
    assert r.status_code == 201, r.text
    assert r.json()["coverage_in_force"] is True and r.json()["plan_name"] == COVERAGE["plan_name"]
    mine = client.get("/v1/provider/members", headers=auth("office_pine_tree")).json()
    assert [m for m in mine if m["id"] == member["id"]][0]["coverage_in_force"] is True


def test_coverage_that_overlaps_what_is_on_file_is_refused(client, auth):
    member = member_without_coverage(client, auth)
    url = f"/v1/provider/members/{member['id']}/coverages"
    assert post(client, auth, "office_pine_tree", url, COVERAGE | {"end_date": "2026-12-31"}).status_code == 201
    for overlap in ({"start_date": "2026-06-01"}, {"start_date": "2025-06-01", "end_date": "2026-01-01"}):
        r = post(client, auth, "office_pine_tree", url, COVERAGE | overlap)
        assert r.status_code == 409 and r.json()["error"]["code"] == "COVERAGE_ALREADY_ON_FILE", overlap
    assert post(client, auth, "office_pine_tree", url, COVERAGE | {"start_date": "2027-01-01"}).status_code == 201


def test_only_the_members_own_facility_can_add_coverage(client, auth):
    member = member_without_coverage(client, auth)
    url = f"/v1/provider/members/{member['id']}/coverages"
    assert post(client, auth, "office_desert_sun", url, COVERAGE).status_code == 404  # another facility
    assert post(client, auth, "reviewer_lee", url, COVERAGE).status_code == 403
    assert post(client, auth, "admin", url, COVERAGE).status_code == 403  # admins use their own endpoint
    bad = post(client, auth, "office_pine_tree", url, COVERAGE | {"end_date": "2025-01-01"})
    assert bad.status_code == 422


def test_the_change_is_recorded_in_the_registry_log(client, auth, db):
    from sqlalchemy import select

    from app.models import RegistryEvent

    member = member_without_coverage(client, auth)
    post(client, auth, "office_pine_tree", f"/v1/provider/members/{member['id']}/coverages", COVERAGE)
    events = db.scalars(select(RegistryEvent).where(RegistryEvent.action == "coverage_added")).all()
    assert len(events) == 1 and events[0].actor_role == "provider_office"
