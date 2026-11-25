"""Code reference data shared by every dataset: CPT / HCPCS procedures, ICD-10 diagnoses and which diagnoses are
accepted for which procedure. Descriptions are written for this project; the pairs are synthetic reference data.
"""

import uuid

from sqlalchemy.orm import Session

from app.models import DiagnosisCode, ProcedureCode, ProcedureDiagnosisPair

_NAMESPACE = uuid.UUID("5eed0000-0000-4000-8000-0000000b01d1")


def sid(name: str) -> uuid.UUID:
    """Deterministic id (uuid5) so tokens, documents and links stay valid across re-seeds."""
    return uuid.uuid5(_NAMESPACE, name)


# Demonstrates a per-code unit limit: 15271 is limited to 3 units (guideline L36690); other codes use the global limit.
CODE_RULES = {"15271": {"max_requested_units": 3, "guideline_id": "L36690"}}

PROCEDURES = [
    ("64483", "CPT", "Epidural steroid injection through the nerve opening, lumbar/sacral, first level", True),
    ("64484", "CPT", "Epidural steroid injection through the nerve opening, lumbar/sacral, each added level", True),
    ("62323", "CPT", "Epidural injection between the vertebrae, lumbar/sacral, with imaging", True),
    ("62321", "CPT", "Epidural injection between the vertebrae, cervical/thoracic, with imaging", True),
    ("64479", "CPT", "Epidural steroid injection through the nerve opening, cervical/thoracic, first level", True),
    ("64480", "CPT", "Epidural steroid injection through the nerve opening, cervical/thoracic, each added level", True),
    ("64493", "CPT", "Facet joint injection, lumbar/sacral, first level, with imaging", True),
    ("22514", "CPT", "Percutaneous vertebral augmentation (cement), lumbar", True),
    ("22513", "CPT", "Percutaneous vertebral augmentation (cement), thoracic", True),
    ("15271", "CPT", "Skin substitute graft, trunk/arms/legs, first 25 sq cm", True),
    ("15272", "CPT", "Skin substitute graft, trunk/arms/legs, each additional 25 sq cm", True),
    ("15275", "CPT", "Skin substitute graft, face/neck/hands/feet/genitalia, first 25 sq cm", True),
    ("15276", "CPT", "Skin substitute graft, face/neck/hands/feet/genitalia, each additional 25 sq cm", True),
    ("64561", "CPT", "Sacral nerve neurostimulator electrode placement", True),
    ("64581", "CPT", "Open implantation of a sacral nerve neurostimulator electrode array", True),
    ("64590", "CPT", "Insertion or replacement of a peripheral or gastric neurostimulator generator", True),
    ("57288", "CPT", "Bladder neck sling procedure for incontinence", True),
    ("54405", "CPT", "Inflatable penile prosthesis insertion", True),
    ("64582", "CPT", "Hypoglossal nerve stimulator implantation for sleep apnea", True),
    ("C8007", "HCPCS", "Hypoglossal nerve stimulator with sensing lead (hospital outpatient)", True),
    ("99213", "CPT", "Office visit, established patient, low complexity", False),  # NOT a prior-auth service
]

# The diagnosis list (own plain-language wording).
DIAGNOSES = [
    ("M54.16", "Radiculopathy, lumbar region"),
    ("M54.17", "Radiculopathy, lumbosacral region"),
    ("M54.12", "Radiculopathy, cervical region"),
    ("M54.14", "Radiculopathy, thoracic region"),
    ("M48.061", "Spinal stenosis, lumbar, without neurogenic claudication"),
    ("M48.062", "Spinal stenosis, lumbar, with neurogenic claudication"),
    ("M48.02", "Spinal stenosis, cervical region"),
    ("M51.16", "Disc disorder with radiculopathy, lumbar"),
    ("M51.360", "Disc degeneration, lumbar, with discogenic back pain only"),
    ("M47.26", "Spondylosis with radiculopathy, lumbar"),
    ("M47.816", "Spondylosis without myelopathy or radiculopathy, lumbar"),
    ("M43.16", "Spondylolisthesis, lumbar"),
    ("M99.53", "Disc stenosis of the neural canal, lumbar"),
    ("M99.73", "Connective tissue and disc stenosis of the foramina, lumbar"),
    ("M96.1", "Postlaminectomy syndrome"),
    ("M80.08XA", "Age-related osteoporosis with vertebral fracture, initial encounter"),
    ("E11.621", "Type 2 diabetes with foot ulcer"),
    ("N39.41", "Urge urinary incontinence"),
    ("N39.3", "Stress urinary incontinence"),
    ("G47.33", "Obstructive sleep apnea"),
]

# Which diagnoses are accepted for which procedure: the wizard offers only these once a CPT is chosen, and the server
# rejects any other (checked against the case's PRIMARY procedure). Pairs only: no volumes or any other data.
PROCEDURE_DIAGNOSES: dict[str, list[str]] = {
    "64483": [
        "M54.16",
        "M48.062",
        "M54.12",
        "M54.17",
        "M48.061",
        "M51.16",
        "M96.1",
        "M47.26",
        "M54.14",
        "G47.33",
        "M80.08XA",
        "M47.816",
        "M48.02",
        "M99.53",
        "M51.360",
        "M43.16",
        "M99.73",
    ],
    "62323": [
        "M54.16",
        "M48.062",
        "M54.12",
        "M54.17",
        "M48.061",
        "M51.16",
        "M96.1",
        "M47.26",
        "M54.14",
        "M80.08XA",
        "M47.816",
        "M48.02",
        "M99.53",
        "M51.360",
        "M43.16",
        "M99.73",
    ],
    "64484": [
        "M54.16",
        "M48.062",
        "M54.12",
        "M54.17",
        "M48.061",
        "M51.16",
        "M96.1",
        "M47.26",
        "M54.14",
        "M47.816",
        "M48.02",
        "M99.53",
        "M51.360",
        "M43.16",
        "M99.73",
    ],
    "62321": [
        "M54.16",
        "M48.062",
        "M54.12",
        "M54.17",
        "M48.061",
        "M51.16",
        "M96.1",
        "M47.26",
        "M54.14",
        "M80.08XA",
        "M47.816",
        "M48.02",
        "M51.360",
    ],
    "64479": ["M54.16", "M48.062", "M54.12", "M96.1", "M54.14", "M48.02"],
    "15271": ["E11.621"],
    "15275": ["E11.621"],
    "64561": ["M54.12", "N39.41", "N39.3"],
    "57288": ["N39.41", "N39.3"],
    "22514": ["M54.16", "M48.062", "M96.1", "M80.08XA", "M47.816"],
    "22513": ["M48.061", "M80.08XA", "M47.816"],
    "64480": ["M54.16", "M48.062", "M54.12", "M96.1", "M54.14", "M48.02"],
    "64582": ["G47.33"],
    "54405": ["N39.3"],
    "15272": ["E11.621"],
    "64581": ["N39.41", "G47.33", "N39.3"],
    "64590": ["M96.1", "N39.41", "N39.3"],
    "C8007": ["G47.33"],
    "64493": ["M54.16", "M48.062", "M54.12", "M54.17", "M48.061", "M47.26", "M54.14", "M47.816", "M43.16"],
    "15276": ["E11.621"],
}


def seed_codes(session: Session) -> None:
    session.add_all(
        ProcedureCode(code=c, code_system=system, short_description=d, requires_prior_auth=req, **CODE_RULES.get(c, {}))
        for c, system, d, req in PROCEDURES
    )
    session.add_all(DiagnosisCode(code=c, short_description=d) for c, d in DIAGNOSES)
    session.flush()
    session.add_all(
        ProcedureDiagnosisPair(procedure_code=cpt, diagnosis_code=icd)
        for cpt, icds in PROCEDURE_DIAGNOSES.items()
        for icd in icds
    )
