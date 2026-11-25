"""Load synthetic data into an empty (migrated) database.

python -m scripts.seed                       # DEMO dataset: FACILITY-1 / FACILITY-2, no cases (default)
python -m scripts.seed --dataset showcase    # the larger showcase cast PLUS six demo cases pushed through the REAL
                                             # service layer (genuine eligibility checks, PDFs, UTNs, letters, audit)
"""

import argparse
import uuid

from dateutil.relativedelta import relativedelta

from app.clock import Clock
from app.config import get_settings
from app.constants import DEMO_PASSWORD
from app.db import make_session_factory
from app.domain.codes import make_npi
from app.models.enums import PartType, PlaceOfService, Priority, Role
from app.schemas.provider import CreateCaseIn, MemberEligibilityIn, ProcedureIn, ProviderEligibilityIn
from app.schemas.reviewer import DecisionIn, LineDecisionIn
from app.security.principal import Principal
from app.seed.demo import USERS as DEMO_USERS
from app.seed.demo import seed_demo_data
from app.seed.reference import sid
from app.seed.showcase import FACILITIES, MEMBERS, PHYSICIANS, seed_reference_data
from app.services.case_creation import CaseCreationService
from app.services.delivery import LetterDispatcher, SimulatedFaxSender
from app.services.documents import DocumentService, LocalDocumentStorage
from app.services.eligibility import EligibilityService
from app.services.release import LetterReleaseService
from app.services.review import ReviewService

# A tiny but structurally valid single-page PDF for the demo cases.
DEMO_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 144]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
    b"4 0 obj<</Length 60>>stream\nBT /F1 14 Tf 20 80 Td (Synthetic clinical records - demo) Tj ET\nendstream endobj\n"
    b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
)


def seed_demo() -> None:
    clock = Clock()
    with make_session_factory(get_settings().database_url)() as session:
        s = seed_demo_data(session, clock.today_in("America/New_York"))
        session.commit()
    print(
        f"Seeded the DEMO dataset: {len(s.facilities)} facilities, {len(s.physicians)} physicians, "
        f"{len(s.members)} members, "
        f"{len(s.users)} users and NO cases. Case numbers will start at PA-1000.\n"
        f"Sign in with any of these (password {DEMO_PASSWORD}): " + ", ".join(u[2] for u in DEMO_USERS.values())
    )


def seed_showcase() -> None:
    settings, clock = get_settings(), Clock()
    storage = LocalDocumentStorage(settings.storage_dir)
    with make_session_factory(settings.database_url)() as session:
        s = seed_reference_data(session, clock.today_in("America/New_York"))
        session.commit()

        def provider(key: str, facility: str) -> Principal:
            return Principal(
                s.users[key].id, Role.PROVIDER_OFFICE, s.users[key].display_name, facility_id=s.facilities[facility].id
            )

        def reviewer(key: str) -> Principal:
            return Principal(s.users[key].id, Role.REVIEWER, s.users[key].display_name)

        eligibility = EligibilityService(session, settings, clock)
        cases = CaseCreationService(session, settings, clock)
        docs = DocumentService(session, settings, clock, storage)
        review = ReviewService(session, clock)

        def open_case(
            user,
            facility,
            physician,
            member,
            days,
            primary,
            additional,
            dx,
            place=PlaceOfService.PHYSICIAN_OFFICE,
            part=PartType.B,
            priority=Priority.STANDARD,
        ):
            who, dos = provider(user, facility), clock.today_in("America/New_York") + relativedelta(days=days)
            number, first, _mid, last, dob, *_ = MEMBERS[member]
            p = eligibility.check_provider(
                who,
                ProviderEligibilityIn(
                    facility_npi=make_npi(FACILITIES[facility][1]),
                    physician_npi=make_npi(PHYSICIANS[physician][2]),
                    part_type=part,
                    place_of_service=place,
                    date_of_service=dos,
                ),
                uuid.uuid4(),
            )
            m = eligibility.check_member(
                who,
                MemberEligibilityIn(
                    member_number=number, first_name=first, last_name=last, date_of_birth=dob, date_of_service=dos
                ),
                uuid.uuid4(),
            )
            doc = docs.upload(who, "clinical-records.pdf", DEMO_PDF)
            case, _ = cases.create(
                who,
                CreateCaseIn(
                    provider_check_id=p.check_id,
                    member_check_id=m.check_id,
                    diagnosis_code=dx,
                    primary_procedure=ProcedureIn(code=primary[0], units=primary[1]),
                    additional_procedures=[
                        ProcedureIn(code=c, units=u, modifier=(m[0] if m else None)) for c, u, *m in additional
                    ],
                    priority=priority,
                    requester_id=sid(f"requester:{facility}:0"),
                    document_id=doc.id,
                    clinical_note="Synthetic demo note. Conservative therapy failed; imaging supports the request.",
                ),
                tracking_id=uuid.uuid4(),
                idempotency_key=None,
            )
            session.commit()
            return case

        open_case(
            "office_pine_tree",
            "pine_tree",
            "brennan",
            "alice",
            21,
            ("22514", 1),
            [("64493", 1)],
            "M80.08XA",
            place=PlaceOfService.HOSPITAL_OUTPATIENT,
            part=PartType.A,
        )  # the Part A demo case
        open_case(
            "office_aloha",
            "aloha",
            "akana",
            "carol",
            14,
            ("64483", 1),
            [("64484", 2, "L5")],
            "M54.16",
            priority=Priority.EXPEDITED,
        )
        assigned = open_case("office_desert_sun", "desert_sun", "ortiz", "bob", 30, ("64479", 1), [], "M54.12")
        affirmed = open_case("office_pine_tree", "pine_tree", "hartwell", "bob", 10, ("64483", 1), [], "M54.16")
        non_affirmed = open_case(
            "office_pine_tree", "pine_tree", "hartwell", "bob", 12, ("62323", 1), [("64484", 2)], "M48.062"
        )
        dismissed = open_case("office_aloha", "aloha", "akana", "frank", 9, ("64493", 1), [], "M54.16")

        admin = Principal(s.users["admin"].id, Role.ADMIN, "Ops Admin")
        review.assign(admin, assigned.id, s.users["reviewer_lee"].id, "Workload balancing", uuid.uuid4())
        session.commit()

        review.claim(reviewer("reviewer_rossi"), affirmed.id, uuid.uuid4())
        review.decide(reviewer("reviewer_rossi"), affirmed.id, DecisionIn(decision="affirm"), uuid.uuid4())
        review.assign(admin, non_affirmed.id, s.users["reviewer_lee"].id, "Orthopedics specialty", uuid.uuid4())
        lines = [
            LineDecisionIn(procedure_id=non_affirmed.procedures[0].id, decision="affirm"),
            LineDecisionIn(
                procedure_id=non_affirmed.procedures[1].id,
                decision="non_affirm",
                reason="The medical necessity of an additional level is not documented.",
            ),
        ]
        review.decide(
            reviewer("reviewer_lee"), non_affirmed.id, DecisionIn(decision="non_affirm", lines=lines), uuid.uuid4()
        )
        review.claim(reviewer("reviewer_lee"), dismissed.id, uuid.uuid4())
        review.decide(
            reviewer("reviewer_lee"),
            dismissed.id,
            DecisionIn(
                decision="dismissal",
                dismissal_reason_code="insufficient_documentation",
                reason="The attached PDF does not include the imaging report.",
            ),
            uuid.uuid4(),
        )
        session.commit()
        # The admin approves the affirm and dismissal letters; the non-affirm letters are left HELD for the demo.
        releaser = LetterReleaseService(session, clock)
        releaser.release(admin, affirmed.id, "Reviewed; OK to send.", uuid.uuid4())
        releaser.release(admin, dismissed.id, "Reviewed; OK to send.", uuid.uuid4())
        session.commit()
        sent = LetterDispatcher(session, settings, clock, SimulatedFaxSender(settings.storage_dir)).dispatch_pending()
        session.commit()
        print(
            f"Letters: 2 cases released by the admin ({sent.sent} faxed; 1 shows a failed delivery on purpose: "
            "Dr. Akana has no fax number). 1 decided case is HELD: open the admin portal to send its letters."
        )
        print(
            f"Seeded {len(s.users)} users, {len(s.facilities)} facilities, {len(s.physicians)} physicians, "
            f"{len(s.members)} members and 6 demo cases: 2 ready_for_review (unassigned), 1 assigned, "
            "1 affirm, 1 non_affirm, 1 dismissal."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", choices=["demo", "showcase"], default="demo")
    seed_showcase() if parser.parse_args().dataset == "showcase" else seed_demo()


if __name__ == "__main__":
    main()
