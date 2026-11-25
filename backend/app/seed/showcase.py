"""SHOWCASE dataset: a larger synthetic cast built to demonstrate every rule and failure (the one the automated tests
and docs/WALKTHROUGH.md use). `make seed-showcase` loads it with six demo cases. For a small clean dataset to test by
hand see app/seed/demo.py.

Synthetic reference data: the dimension tables behind the wizard.

Everything here is FAKE: names, NPIs (valid check digit, not real), member numbers, enrollments, codes' short
descriptions (written for this POC). Ids are deterministic (uuid5) so tokens and docs stay valid across re-seeds.

Some rows exist purely to demonstrate failures: a revoked facility enrollment, a pending / expired physician
enrollment, a physician not affiliated with the facility, Part A-only and Part B-only facilities and physicians, an
expired and a not-yet-started coverage.
"""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class Seeded:
    users: dict[str, User]
    facilities: dict[str, Facility]
    physicians: dict[str, Physician]
    members: dict[str, Member]
    requesters: dict[str, Requester]


# key -> (name, 9-digit NPI stem, facility_type, state, tz). Nationwide: Maine, Hawaii, Arizona (no DST), Illinois.
FACILITIES = {
    "pine_tree": ("Pine Tree Regional Medical Center", "100000001", "hospital_outpatient", "ME", "America/New_York"),
    "aloha": ("Aloha Surgery Center", "100000002", "ambulatory_surgery_center", "HI", "Pacific/Honolulu"),
    "desert_sun": ("Desert Sun Neurology Clinic", "100000003", "physician_office", "AZ", "America/Phoenix"),
    "lakeshore": ("Lakeshore Home Health", "100000004", "home", "IL", "America/Chicago"),
    "harbor": ("Harbor Rehabilitation Hospital", "100000005", "hospital_outpatient", "RI", "America/New_York"),
}

# key -> (first, last, NPI stem, specialty, state, facility key | None); fax numbers are in FAX below
PHYSICIANS = {
    "hartwell": ("Naomi", "Hartwell", "200000001", "Orthopedic Surgery", "ME", "pine_tree"),
    "boateng": ("Samuel", "Boateng", "200000002", "Orthopedic Surgery", "ME", "pine_tree"),  # enrollment pending
    "akana": ("Kalani", "Akana", "200000003", "Pain Medicine", "HI", "aloha"),
    "ortiz": ("Rebecca", "Ortiz", "200000004", "Neurology", "AZ", "desert_sun"),
    "lindqvist": ("Victor", "Lindqvist", "200000005", "Neurology", "AZ", "desert_sun"),  # enrollment expired
    "zhang": ("Mei", "Zhang", "200000006", "Family Medicine", "IL", "lakeshore"),
    "penn": ("Arthur", "Penn", "200000007", "Cardiology", "ME", None),  # affiliated with nobody
    "brennan": ("Nadia", "Brennan", "200000008", "Orthopedic Surgery", "ME", "pine_tree"),  # Part A ONLY
    "marlowe": ("Elias", "Marlowe", "200000009", "Orthopedic Surgery", "RI", "harbor"),  # Part A ONLY
}

# (owner kind, owner key, part, status, years back effective, years ahead end | None, mac)
ENROLLMENTS = [
    ("facility", "pine_tree", "A", "approved", 5, None, "Northeast MAC"),
    ("facility", "pine_tree", "B", "approved", 5, None, "Northeast MAC"),
    ("facility", "aloha", "B", "approved", 4, None, "Pacific MAC"),
    ("facility", "desert_sun", "B", "approved", 3, None, "Southwest MAC"),
    ("facility", "lakeshore", "B", "revoked", 3, None, "Midwest MAC"),
    ("physician", "hartwell", "B", "approved", 6, None, "Northeast MAC"),
    ("physician", "boateng", "B", "pending", 0, None, "Northeast MAC"),
    ("physician", "akana", "B", "approved", 4, None, "Pacific MAC"),
    ("physician", "ortiz", "B", "approved", 3, None, "Southwest MAC"),
    ("physician", "lindqvist", "B", "approved", 5, -1, "Southwest MAC"),  # ended a year ago
    ("physician", "zhang", "B", "approved", 2, None, "Midwest MAC"),
    ("physician", "penn", "B", "approved", 8, None, "Northeast MAC"),
    # Part-specific providers: a Part A case needs Part A on BOTH the facility and the physician, and vice versa.
    ("facility", "harbor", "A", "approved", 6, None, "Northeast MAC"),  # Part A ONLY facility
    ("physician", "brennan", "A", "approved", 4, None, "Northeast MAC"),  # Part A ONLY physician (Pine Tree is A + B)
    ("physician", "marlowe", "A", "approved", 5, None, "Northeast MAC"),
]

# Where decision letters are faxed. Dr. Akana deliberately has none, to demonstrate a failed delivery.
FAX = {
    "hartwell": "207-555-0140",
    "boateng": "207-555-0141",
    "ortiz": "602-555-0142",
    "lindqvist": "602-555-0143",
    "zhang": "312-555-0144",
    "penn": "207-555-0145",
    "brennan": "207-555-0146",
    "marlowe": "401-555-0147",
}

REQUESTERS = {
    "pine_tree": [
        ("Dana Whitfield", "Prior Auth Coordinator", "207-555-0101"),
        ("Chris Landry", "Billing Lead", "207-555-0102"),
    ],
    "aloha": [("Leilani Kahale", "Scheduling Manager", "808-555-0111")],
    "desert_sun": [("Marcus Ibarra", "Clinic Administrator", "602-555-0121")],
    "lakeshore": [("Priya Raman", "Intake Coordinator", "312-555-0131")],
    "harbor": [("Owen Fitch", "Utilization Nurse", "401-555-0141")],
}

# Synthetic street addresses and phone numbers (reserved 555 exchange); nothing here is real.
CITY = {
    "ME": ("Portland", "04101"),
    "HI": ("Honolulu", "96813"),
    "AZ": ("Phoenix", "85004"),
    "IL": ("Chicago", "60601"),
    "RI": ("Providence", "02903"),
}
GENDER = {"alice": "F", "bob": "M", "carol": "F", "dmitri": "M", "elena": "F", "frank": "M", "grace": "F"}


def _addr(state: str, n: int, street: str) -> dict:
    city, zip_ = CITY.get(state, ("Springfield", "62701"))
    return {"address_line1": f"{100 + n * 7} {street}", "city": city, "postal_code": zip_}


USERNAMES = {
    "admin": "admin",
    "reviewer_lee": "marcus.lee",
    "reviewer_nair": "priya.nair",
    "reviewer_rossi": "elena.rossi",
    "office_pine_tree": "pinetree.frontdesk",
    "office_pine_tree_2": "pinetree.billing",
    "office_aloha": "aloha.frontdesk",
    "office_desert_sun": "desertsun.frontdesk",
    "office_lakeshore": "lakeshore.intake",
    "office_harbor": "harbor.frontdesk",
}

OFFICE_USERS = {  # user key -> (facility key, display name)
    "office_pine_tree": ("pine_tree", "Pine Tree front desk"),
    "office_pine_tree_2": ("pine_tree", "Pine Tree billing"),
    "office_aloha": ("aloha", "Aloha front desk"),
    "office_desert_sun": ("desert_sun", "Desert Sun front desk"),
    "office_lakeshore": ("lakeshore", "Lakeshore intake"),
    "office_harbor": ("harbor", "Harbor front desk"),
}

REVIEWERS = {
    "reviewer_nair": "Dr. Priya Nair, MD",
    "reviewer_lee": "Marcus Lee, RN",
    "reviewer_rossi": "Dr. Elena Rossi, MD",
}

# key -> (member_number, first, middle, last, dob, coverage kind, facility keys, has login)
# coverage kinds: active | ends_soon | expired | future | none
MEMBERS = {
    "alice": ("1EG4TE5MK73", "Alice", "M", "Whitaker", date(1948, 3, 14), "active", ["pine_tree", "harbor"], True),
    "bob": ("2AB7CD9XY41", "Robert", None, "Okafor", date(1951, 9, 2), "ends_soon", ["pine_tree", "desert_sun"], True),
    "carol": ("3QR2ST6UV58", "Carol", "J", "Nakamura", date(1944, 11, 30), "active", ["aloha"], False),
    "dmitri": ("4WX9YZ1AB22", "Dmitri", None, "Volkov", date(1957, 6, 21), "expired", ["pine_tree"], False),
    "elena": ("5CD3EF8GH96", "Elena", "R", "Santos", date(1949, 1, 8), "future", ["desert_sun"], False),
    "frank": ("6JK5MN2PQ07", "Franklin", None, "Brooks", date(1953, 4, 17), "active", ["aloha", "desert_sun"], False),
    "grace": ("7RS8TU4VW63", "Grace", "L", "Delacroix", date(1946, 8, 25), "none", ["pine_tree"], False),
    "henry": ("8XY1ZA6BC35", "Henry", None, "Aldridge", date(1950, 12, 3), "active", [], False),  # linked to nobody
}

# reviewer key -> member keys that reviewer treats (and so may never review)
TREATS = {"reviewer_nair": ["alice"], "reviewer_rossi": ["frank"]}

# Short descriptions are this POC's own words. requires_prior_auth=False shows the "not required" rejection.


def _coverage(kind: str, today: date) -> list[Coverage]:
    start = today - relativedelta(years=2)
    plan = "Oxbridge Medicare Advantage PPO"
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


def seed_reference_data(session: Session, today: date) -> Seeded:
    users: dict[str, User] = {}

    def add_user(key: str, role: Role, name: str) -> User:
        username = USERNAMES.get(key)
        user = User(
            id=sid(f"user:{key}"),
            role=role.value,
            display_name=name,
            username=username,
            password_hash=demo_hash(DEMO_PASSWORD) if username else None,
        )
        session.add(user)
        users[key] = user
        return user

    seed_codes(session)  # codes (dimensions), shared by every dataset

    # -- facilities, physicians, affiliation, Part A/B enrollments
    facilities = {
        key: Facility(
            id=sid(f"facility:{key}"),
            name=n,
            npi=make_npi(stem),
            facility_type=t,
            state=st,
            timezone=tz,
            phone=f"{(200 + i) % 1000:03d}-555-01{i:02d}",
            **_addr(st, i, "Medical Plaza"),
        )
        for i, (key, (n, stem, t, st, tz)) in enumerate(FACILITIES.items())
    }
    physicians = {
        key: Physician(
            id=sid(f"physician:{key}"),
            first_name=first,
            last_name=last,
            npi=make_npi(stem),
            specialty=spec,
            state=st,
            fax_number=FAX.get(key),
            phone=f"{(300 + i) % 1000:03d}-555-02{i:02d}",
            **_addr(st, i, "Clinic Drive"),
        )
        for i, (key, (first, last, stem, spec, st, _fac)) in enumerate(PHYSICIANS.items())
    }
    session.add_all([*facilities.values(), *physicians.values()])
    session.flush()
    session.add_all(
        FacilityPhysician(facility_id=facilities[fac].id, physician_id=physicians[key].id)
        for key, (*_, fac) in PHYSICIANS.items()
        if fac
    )
    for i, (kind, key, part, status, back, ahead, mac) in enumerate(ENROLLMENTS):
        owner = facilities[key] if kind == "facility" else physicians[key]
        session.add(
            ProviderEnrollment(
                id=sid(f"enrollment:{i}"),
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

    # -- people who sign in
    add_user("admin", Role.ADMIN, "Ops Admin")
    for key, name in REVIEWERS.items():
        add_user(key, Role.REVIEWER, name)
    for key, (_, name) in OFFICE_USERS.items():
        add_user(key, Role.PROVIDER_OFFICE, name)
    session.flush()
    session.add_all(
        OfficeStaff(user_id=users[key].id, facility_id=facilities[fkey].id) for key, (fkey, _) in OFFICE_USERS.items()
    )

    requesters: dict[str, Requester] = {}
    for fkey, rows in REQUESTERS.items():
        for n, (name, title, phone) in enumerate(rows):
            r = Requester(
                id=sid(f"requester:{fkey}:{n}"),
                facility_id=facilities[fkey].id,
                name=name,
                title=title,
                phone=phone,
                email=f"{name.split()[0].lower()}@example.org",
                fax=f"{phone[:-4]}9{phone[-3:]}" if phone else None,
            )
            session.add(r)
            requesters[f"{fkey}_{n}"] = r

    # -- members, coverage, facility links
    members: dict[str, Member] = {}
    for key, (number, first, middle, last, dob, kind, facility_keys, has_login) in MEMBERS.items():
        user = add_user(f"member_{key}", Role.MEMBER, f"{first} {last}") if has_login else None
        session.flush()
        member = Member(
            id=sid(f"member:{key}"),
            user_id=user.id if user else None,
            member_number=number,
            first_name=first,
            middle_name=middle,
            last_name=last,
            date_of_birth=dob,
            gender=GENDER.get(key, "U"),
            state=(m_state := facilities[facility_keys[0]].state if facility_keys else "ME"),
            **_addr(m_state, len(members) + 1, "Maple Street"),
        )
        session.add(member)
        session.flush()
        for cov in _coverage(kind, today):
            cov.member_id = member.id
            session.add(cov)
        session.add_all(FacilityPatient(facility_id=facilities[f].id, member_id=member.id) for f in facility_keys)
        members[key] = member

    session.flush()
    session.add_all(
        ReviewerPatientRelationship(reviewer_id=users[r].id, member_id=members[m].id)
        for r, keys in TREATS.items()
        for m in keys
    )
    session.flush()
    return Seeded(users=users, facilities=facilities, physicians=physicians, members=members, requesters=requesters)
