"""DEMO dataset for manual testing: a small, clean, easy-to-remember cast and NO cases.

    FACILITY-1  (New York, Part A and Part B)    physicians PHYSICIAN-1A, 1B, 1C    members MEMBER-1A, 1B, 1C
    FACILITY-2  (Hawaii, Part B only)            physicians PHYSICIAN-2A, 2B, 2C    members MEMBER-2A, 2B, 2C
    ADMIN-1, ADMIN-2 (admins)    REVIEWER-1, 2, 3 (reviewers)    one or two front-desk logins per facility

Each person exists to exercise one rule (see docs/MANUAL_TEST_SCENARIOS.md for the full list):

    PHYSICIAN-1A  Part A and B approved           MEMBER-1A  active coverage (REVIEWER-2 treats this patient)
    PHYSICIAN-1B  Part A only                     MEMBER-1B  coverage ends in two months (inclusive end date)
    PHYSICIAN-1C  Part B enrollment still pending MEMBER-1C  no coverage on file
    PHYSICIAN-2A  Part B approved                 MEMBER-2A  active coverage (REVIEWER-3 treats this patient)
    PHYSICIAN-2B  Part B enrollment expired       MEMBER-2B  coverage expired
    PHYSICIAN-2C  Part B approved, NO fax number  MEMBER-2C  coverage starts in the future

Everything is synthetic. Every account's password is `app.constants.DEMO_PASSWORD`.
"""

from datetime import date

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.constants import DEMO_PASSWORD
from app.domain.codes import make_npi
from app.models import (
    Coverage,
    Facility,
    FacilityPatient,
    FacilityPhysician,
    Member,
    OfficeStaff,
    Physician,
    ProviderEnrollment,
    Requester,
    ReviewerPatientRelationship,
    User,
)
from app.models.enums import Role
from app.security.passwords import demo_hash
from app.seed.reference import seed_codes, sid
from app.seed.showcase import Seeded

# key -> (name, 9-digit NPI stem, facility_type, state, time zone, street, city, ZIP, phone)
FACILITIES = {
    "f1": (
        "FACILITY-1",
        "100000001",
        "hospital_outpatient",
        "NY",
        "America/New_York",
        "100 Demo Plaza",
        "New York",
        "10001",
        "212-555-0100",
    ),
    "f2": (
        "FACILITY-2",
        "100000002",
        "physician_office",
        "HI",
        "Pacific/Honolulu",
        "200 Demo Street",
        "Honolulu",
        "96813",
        "808-555-0200",
    ),
}

# key -> (first name, last name, NPI stem, specialty, facility key, fax number or None)
PHYSICIANS = {
    "1a": ("PHYSICIAN", "1A", "200000011", "Orthopedic Surgery", "f1", "212-555-0111"),
    "1b": ("PHYSICIAN", "1B", "200000012", "Orthopedic Surgery", "f1", "212-555-0112"),
    "1c": ("PHYSICIAN", "1C", "200000013", "Pain Medicine", "f1", "212-555-0113"),
    "2a": ("PHYSICIAN", "2A", "200000021", "Neurology", "f2", "808-555-0221"),
    "2b": ("PHYSICIAN", "2B", "200000022", "Neurology", "f2", "808-555-0222"),
    "2c": ("PHYSICIAN", "2C", "200000023", "Family Medicine", "f2", None),  # no fax number: a failed fax on purpose
}

# (owner kind, key, Medicare part, status, years since effective, years until end or None for open-ended, MAC)
ENROLLMENTS = [
    ("facility", "f1", "A", "approved", 4, None, "Northeast MAC"),
    ("facility", "f1", "B", "approved", 4, None, "Northeast MAC"),
    ("facility", "f2", "B", "approved", 3, None, "Pacific MAC"),
    ("physician", "1a", "A", "approved", 3, None, "Northeast MAC"),
    ("physician", "1a", "B", "approved", 3, None, "Northeast MAC"),
    ("physician", "1b", "A", "approved", 3, None, "Northeast MAC"),  # Part A only
    ("physician", "1c", "B", "pending", 0, None, "Northeast MAC"),  # not approved yet
    ("physician", "2a", "B", "approved", 3, None, "Pacific MAC"),
    ("physician", "2b", "B", "approved", 5, -1, "Pacific MAC"),  # ended a year ago
    ("physician", "2c", "B", "approved", 3, None, "Pacific MAC"),
]

# key -> (member number, first, last, date of birth, gender, coverage kind, facility key)
MEMBERS = {
    "1a": ("1C34A56EH78", "MEMBER", "1A", date(1948, 3, 14), "F", "active", "f1"),
    "1b": ("2K45M67NP89", "MEMBER", "1B", date(1951, 9, 2), "M", "ends_soon", "f1"),
    "1c": ("3T56V78WX90", "MEMBER", "1C", date(1944, 11, 30), "F", "none", "f1"),
    "2a": ("4F67G89HJ01", "MEMBER", "2A", date(1953, 4, 17), "M", "active", "f2"),
    "2b": ("5Y78A90CD12", "MEMBER", "2B", date(1957, 6, 21), "M", "expired", "f2"),
    "2c": ("6N89P01QR23", "MEMBER", "2C", date(1949, 1, 8), "F", "future", "f2"),
}

# facility key -> [(name, title, phone)]
REQUESTERS = {
    "f1": [
        ("REQUESTER-1A", "Prior Authorization Coordinator", "212-555-0121"),
        ("REQUESTER-1B", "Billing Lead", "212-555-0122"),
    ],
    "f2": [("REQUESTER-2A", "Clinic Administrator", "808-555-0231")],
}

# key -> (role, display name, username, facility key for front-desk logins)
USERS = {
    "admin1": (Role.ADMIN, "ADMIN-1", "admin1", None),
    "admin2": (Role.ADMIN, "ADMIN-2", "admin2", None),
    "reviewer1": (Role.REVIEWER, "REVIEWER-1", "reviewer1", None),
    "reviewer2": (Role.REVIEWER, "REVIEWER-2", "reviewer2", None),
    "reviewer3": (Role.REVIEWER, "REVIEWER-3", "reviewer3", None),
    "f1_frontdesk": (Role.PROVIDER_OFFICE, "FACILITY-1 front desk", "facility1.frontdesk", "f1"),
    "f1_billing": (Role.PROVIDER_OFFICE, "FACILITY-1 billing", "facility1.billing", "f1"),
    "f2_frontdesk": (Role.PROVIDER_OFFICE, "FACILITY-2 front desk", "facility2.frontdesk", "f2"),
}

# reviewers who TREAT a patient can never be assigned, claim or decide that patient's cases
TREATS = {"reviewer2": ["1a"], "reviewer3": ["2a"]}


def _coverage(kind: str, today: date) -> list[Coverage]:
    start, plan = today - relativedelta(years=2), "Oxbridge Medicare Advantage PPO"
    match kind:
        case "active":
            return [Coverage(plan_name=plan, start_date=start, end_date=None)]
        case "ends_soon":
            return [Coverage(plan_name=plan, start_date=start, end_date=today + relativedelta(months=2))]
        case "expired":
            return [Coverage(plan_name=plan, start_date=start, end_date=today - relativedelta(months=3))]
        case "future":
            return [Coverage(plan_name=plan, start_date=today + relativedelta(months=4), end_date=None)]
        case _:
            return []


def seed_demo_data(session: Session, today: date) -> Seeded:
    seed_codes(session)

    facilities = {
        key: Facility(
            id=sid(f"demo:facility:{key}"),
            name=name,
            npi=make_npi(stem),
            facility_type=ftype,
            state=state,
            timezone=tz,
            address_line1=street,
            city=city,
            postal_code=zip_,
            phone=phone,
        )
        for key, (name, stem, ftype, state, tz, street, city, zip_, phone) in FACILITIES.items()
    }
    physicians = {
        key: Physician(
            id=sid(f"demo:physician:{key}"),
            first_name=first,
            last_name=last,
            npi=make_npi(stem),
            specialty=spec,
            state=FACILITIES[fkey][3],
            fax_number=fax,
            phone=f"{FACILITIES[fkey][8][:8]}9{n}",
            address_line1=f"{300 + n * 10} Clinic Drive",
            city=FACILITIES[fkey][6],
            postal_code=FACILITIES[fkey][7],
        )
        for n, (key, (first, last, stem, spec, fkey, fax)) in enumerate(PHYSICIANS.items(), start=1)
    }
    session.add_all([*facilities.values(), *physicians.values()])
    session.flush()
    session.add_all(
        FacilityPhysician(facility_id=facilities[p[4]].id, physician_id=physicians[key].id)
        for key, p in PHYSICIANS.items()
    )
    for i, (kind, key, part, status, back, ahead, mac) in enumerate(ENROLLMENTS):
        owner = facilities[key] if kind == "facility" else physicians[key]
        session.add(
            ProviderEnrollment(
                id=sid(f"demo:enrollment:{i}"),
                facility_id=owner.id if kind == "facility" else None,
                physician_id=owner.id if kind == "physician" else None,
                part_type=part,
                enrollment_type="PROVIDER" if kind == "facility" else "PHYSICIAN",
                medicare_id=f"{'F' if kind == 'facility' else 'P'}{part}{i:06d}",
                ptan=f"{'FP' if kind == 'facility' else 'PP'}{i:06d}",
                mac_name=mac,
                status=status,
                effective_date=today - relativedelta(years=back),
                end_date=today + relativedelta(years=ahead) if ahead is not None else None,
            )
        )

    users: dict[str, User] = {}
    for key, (role, display, username, _fkey) in USERS.items():
        users[key] = User(
            id=sid(f"demo:user:{key}"),
            role=role.value,
            display_name=display,
            username=username,
            password_hash=demo_hash(DEMO_PASSWORD),
        )
    session.add_all(users.values())
    session.flush()
    session.add_all(
        OfficeStaff(user_id=users[key].id, facility_id=facilities[fkey].id)
        for key, (_role, _display, _username, fkey) in USERS.items()
        if fkey
    )

    requesters: dict[str, Requester] = {}
    for fkey, rows in REQUESTERS.items():
        for n, (name, title, phone) in enumerate(rows):
            r = Requester(
                id=sid(f"demo:requester:{fkey}:{n}"),
                facility_id=facilities[fkey].id,
                name=name,
                title=title,
                phone=phone,
                email=f"{name.lower()}@example.org",
                fax=f"{phone[:-4]}9{phone[-3:]}",
            )
            session.add(r)
            requesters[f"{fkey}_{n}"] = r

    members: dict[str, Member] = {}
    for key, (number, first, last, dob, gender, kind, fkey) in MEMBERS.items():
        member = Member(
            id=sid(f"demo:member:{key}"),
            member_number=number,
            first_name=first,
            last_name=last,
            date_of_birth=dob,
            gender=gender,
            address_line1=f"{100 + len(members) * 7} Maple Street",
            city=FACILITIES[fkey][6],
            state=FACILITIES[fkey][3],
            postal_code=FACILITIES[fkey][7],
        )
        session.add(member)
        session.flush()
        for cov in _coverage(kind, today):
            cov.member_id = member.id
            session.add(cov)
        session.add(FacilityPatient(facility_id=facilities[fkey].id, member_id=member.id))
        members[key] = member
    session.flush()
    session.add_all(
        ReviewerPatientRelationship(reviewer_id=users[r].id, member_id=members[m].id)
        for r, keys in TREATS.items()
        for m in keys
    )
    session.flush()
    return Seeded(users, facilities, physicians, members, requesters)
