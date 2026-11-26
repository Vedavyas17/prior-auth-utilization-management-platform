"""The guarantees the audit cares about must hold even for code that bypasses the service layer (a script, psql)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.helpers import BOB, claim, created, decide, non_affirm_body


@pytest.fixture
def decided(client, auth):
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    decide(client, auth, case, non_affirm_body(case, "affirm", "non_affirm"))
    return case


@pytest.fixture
def undecided(client, auth):
    return created(client, auth, member=BOB)


def must_fail(db, sql, **params):
    with pytest.raises(DBAPIError), db.begin_nested():
        db.execute(text(sql), params)


def test_a_case_cannot_be_marked_affirmed_unless_case_metadata_records_who_decided(db, undecided):
    # the "approved with no record of who approved it" audit finding, attempted straight in SQL
    must_fail(db, "UPDATE cases SET status='dismissal' WHERE id=:i", i=undecided["id"])
    must_fail(db, "UPDATE cases SET status='affirm', utn='UT2600000001' WHERE id=:i", i=undecided["id"])


def test_case_metadata_decision_needs_a_decider_assignee_and_the_right_utn(db, client, auth, seeded):
    case = created(client, auth, member=BOB)
    claim(client, auth, case)
    me = seeded.users["reviewer_lee"].id
    # no decided_by / decided_at
    must_fail(db, "UPDATE case_metadata SET decision='affirm', utn='UT2600000001' WHERE case_id=:i", i=case["id"])
    # affirm without a UTN
    must_fail(
        db,
        "UPDATE case_metadata SET decision='affirm', decided_by=:u, decided_at=now() WHERE case_id=:i",
        u=me,
        i=case["id"],
    )
    # decided by someone other than the assigned reviewer
    must_fail(
        db,
        "UPDATE case_metadata SET decision='affirm', utn='UT2600000001', decided_by=:u, decided_at=now() "
        "WHERE case_id=:i",
        u=seeded.users["reviewer_rossi"].id,
        i=case["id"],
    )
    # dismissal with a UTN, or without a reason
    must_fail(
        db,
        "UPDATE case_metadata SET decision='dismissal', utn='UT2600000001', dismissal_reason_code='other', "
        "decision_reason='x', decided_by=:u, decided_at=now() WHERE case_id=:i",
        u=me,
        i=case["id"],
    )
    must_fail(
        db,
        "UPDATE case_metadata SET decision='dismissal', dismissal_reason_code='other', decision_reason=' ', "
        "decided_by=:u, decided_at=now() WHERE case_id=:i",
        u=me,
        i=case["id"],
    )


def test_decided_cases_and_line_decisions_are_immutable(db, decided):
    must_fail(db, "UPDATE cases SET status='dismissal', utn=NULL WHERE id=:i", i=decided["id"])
    must_fail(db, "UPDATE cases SET status='ready_for_review' WHERE id=:i", i=decided["id"])
    must_fail(db, "DELETE FROM cases WHERE id=:i", i=decided["id"])
    must_fail(
        db,
        "UPDATE case_metadata SET assigned_reviewer_id=NULL, assigned_by=NULL, assigned_at=NULL WHERE case_id=:i",
        i=decided["id"],
    )
    must_fail(db, "DELETE FROM case_metadata WHERE case_id=:i", i=decided["id"])
    must_fail(
        db, "UPDATE case_procedures SET decision='affirm', decision_reason=NULL WHERE case_id=:i", i=decided["id"]
    )
    must_fail(db, "DELETE FROM case_procedures WHERE case_id=:i", i=decided["id"])


def test_submitted_content_is_immutable_even_before_a_decision(db, undecided):
    must_fail(db, "UPDATE case_metadata SET date_of_service = date_of_service + 1 WHERE case_id=:i", i=undecided["id"])
    must_fail(db, "UPDATE case_metadata SET diagnosis_code = 'E11.621' WHERE case_id=:i", i=undecided["id"])
    must_fail(db, "UPDATE case_procedures SET units = 9 WHERE case_id=:i", i=undecided["id"])
    must_fail(db, "UPDATE cases SET case_name = 'renamed' WHERE id=:i", i=undecided["id"])


def test_a_non_affirmed_line_without_a_reason_is_rejected_by_the_database(db, undecided):
    must_fail(
        db, "UPDATE case_procedures SET decision='non_affirm', decision_reason='  ' WHERE case_id=:i", i=undecided["id"]
    )


def test_a_utn_exists_exactly_when_the_case_is_affirmed_or_non_affirmed(db):
    # CHECK on cases itself, independent of any trigger
    must_fail(db, "INSERT INTO cases (case_name, status, utn) VALUES ('x', 'affirm', NULL)")
    must_fail(db, "INSERT INTO cases (case_name, status, utn) VALUES ('x', 'dismissal', 'UT2600000009')")
    must_fail(db, "INSERT INTO cases (case_name, status, utn) VALUES ('x', 'ready_for_review', 'UT2600000009')")


def test_evidence_tables_are_append_only(db, decided):
    must_fail(db, "UPDATE audit_events SET actor_role='admin'")
    must_fail(db, "DELETE FROM audit_events")
    must_fail(db, "TRUNCATE audit_events")
    must_fail(db, "UPDATE letters SET body='edited'")
    must_fail(db, "DELETE FROM letters")
    must_fail(db, "UPDATE eligibility_checks SET eligible = NOT eligible")
    must_fail(db, "UPDATE documents SET original_filename='x.pdf'")


def test_every_decided_case_has_a_decided_audit_row_naming_the_decider(db, decided):
    rows = db.execute(
        text(
            """
        SELECT m.decided_by, a.actor_user_id FROM case_metadata m
        JOIN audit_events a ON a.case_id = m.case_id AND a.action = 'decided' WHERE m.decision IS NOT NULL
    """
        )
    ).all()
    assert len(rows) == 1 and rows[0].decided_by == rows[0].actor_user_id


# ============================================================================ readable values stored on the case
def test_case_metadata_stores_the_readable_values_not_only_the_ids(client, auth, db):
    from tests.helpers import FACILITY_NPI, PHYSICIAN_NPI

    case = created(client, auth)
    row = (
        db.execute(
            text(
                "SELECT case_number, facility_npi, facility_name, physician_npi, physician_name, member_number, "
                "member_name, requester_name, submitted_by_name, document_name, part_type, place_of_service, "
                "date_of_service::text AS dos, facility_medicare_id, physician_medicare_id "
                "FROM case_metadata WHERE case_id = :c"
            ),
            {"c": case["id"]},
        )
        .mappings()
        .one()
    )
    assert row["case_number"] == case["case_number"]
    assert row["facility_npi"] == FACILITY_NPI["pine_tree"] and row["physician_npi"] == PHYSICIAN_NPI["hartwell"]
    assert row["facility_name"] == "Pine Tree Regional Medical Center" and row["physician_name"] == "Dr. Naomi Hartwell"
    assert row["member_number"] == "1EG4TE5MK73" and row["member_name"] == "Alice M Whitaker"
    assert row["document_name"] == "clinical-records.pdf" and row["submitted_by_name"] == "Pine Tree front desk"
    assert (row["part_type"], row["place_of_service"], row["dos"]) == ("B", "physician_office", "2026-12-15")
    assert row["facility_medicare_id"] and row["physician_medicare_id"] and row["requester_name"]


def test_the_readable_values_cannot_be_changed_afterwards(db, undecided):
    for column in ("facility_npi", "physician_npi", "member_number", "case_number", "member_name"):
        must_fail(db, f"UPDATE case_metadata SET {column} = 'X' WHERE case_id = :c", c=undecided["id"])


def test_the_case_overview_view_reads_like_a_report(client, auth, db):
    case = created(client, auth)
    row = (
        db.execute(text("SELECT * FROM case_overview WHERE case_number = :n"), {"n": case["case_number"]})
        .mappings()
        .one()
    )
    assert row["status"] == "ready_for_review" and row["request_type"] == "Initial" and row["challenges_case"] is None
    assert row["facility_name"] == "Pine Tree Regional Medical Center" and row["mbi"] == "1EG4TE5MK73"
    assert row["physician_name"] == "Dr. Naomi Hartwell" and str(row["date_of_service"]) == "2026-12-15"
    assert list(row.keys())[0] == "case_number"  # readable values first
