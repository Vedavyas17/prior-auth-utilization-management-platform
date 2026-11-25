from fastapi import Response

from app.domain.letter_pdf import build_letter_pdf
from app.models import Letter


def pdf_response(data: bytes, filename: str) -> Response:
    """Downloadable PDF. PHI: never cached, never content-sniffed."""
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def letter_pdf_response(letter: Letter) -> Response:
    return pdf_response(
        build_letter_pdf(letter.subject, letter.body, letter.tracking_id), f"letter-{letter.tracking_id}.pdf"
    )
