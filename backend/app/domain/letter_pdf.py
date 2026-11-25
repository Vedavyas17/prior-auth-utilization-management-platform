"""Letters as PDF: the downloadable copy (portals) and the fax (cover sheet + the same letter).

Pure and dependency-light (fpdf2, core fonts only). Compression is off on purpose: the files are tiny, and it keeps
the text greppable in tests and by support.
"""

from dataclasses import dataclass

from fpdf import FPDF

from app.constants import ORGANISATION


def _latin(text: str) -> str:
    """Core PDF fonts are latin-1 only; replace anything else rather than fail a decision letter."""
    return text.encode("latin-1", "replace").decode("latin-1")


@dataclass(frozen=True)
class FaxCover:
    to_name: str
    to_npi: str
    to_fax: str
    facility_name: str
    case_number: str
    letter_tracking_id: str
    sent_on: str


def _new() -> FPDF:
    pdf = FPDF(format="Letter")
    pdf.set_compression(False)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(20, 18, 20)
    return pdf


def _letter_pages(pdf: FPDF, subject: str, body: str, tracking_id: str) -> None:
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, _latin(ORGANISATION), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.cell(0, 5, _latin(f"Letter tracking ID: {tracking_id}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.multi_cell(0, 6, _latin(subject), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Courier", "", 10)
    pdf.multi_cell(0, 5, _latin(body), new_x="LMARGIN", new_y="NEXT")


def build_letter_pdf(subject: str, body: str, tracking_id: str) -> bytes:
    pdf = _new()
    _letter_pages(pdf, subject, body, tracking_id)
    return bytes(pdf.output())


def build_fax_pdf(cover: FaxCover, subject: str, body: str) -> bytes:
    """Page 1: fax cover sheet addressed by NPI and fax number. Then the letter."""
    pdf = _new()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 22)
    pdf.cell(0, 14, "FAX", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    for label, value in (
        ("To", cover.to_name),
        ("Recipient NPI", cover.to_npi),
        ("Fax number", cover.to_fax),
        ("Facility", cover.facility_name),
        ("From", ORGANISATION),
        ("Date", cover.sent_on),
        ("Case", cover.case_number),
        ("Letter tracking ID", cover.letter_tracking_id),
        ("Pages", "2 (cover + letter)"),
    ):
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(42, 8, _latin(f"{label}:"))
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 8, _latin(value), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 9)
    pdf.multi_cell(
        0,
        5,
        _latin(
            "CONFIDENTIAL: This fax contains protected health information intended only for the addressee. If you "
            "received it in error, notify us immediately and destroy all copies. Quote the letter tracking ID above "
            "in any correspondence."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    _letter_pages(pdf, subject, body, cover.letter_tracking_id)
    return bytes(pdf.output())
