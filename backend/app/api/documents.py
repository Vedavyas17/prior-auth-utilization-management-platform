import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import ClockDep, SessionDep, SettingsDep, StorageDep, require
from app.errors import ErrorResponse
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services.documents import DocumentService

router = APIRouter(prefix="/v1/documents", tags=["Documents"], responses={404: {"model": ErrorResponse}})


@router.get(
    "/{document_id}/content",
    summary="Download a case's PDF",
    description=(
        "Providers: their facility's documents. Reviewers: cases assigned to them or in their queue. Admins: all."
    ),
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def content(
    document_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    clock: ClockDep,
    storage: StorageDep,
    principal: Annotated[Principal, Depends(require(Permission.DOCUMENT_READ))],
):
    doc, data = DocumentService(session, settings, clock, storage).read(principal, document_id)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{doc.original_filename}"',
            "Cache-Control": "no-store",  # PHI: never cached by browsers or proxies
            "X-Content-Type-Options": "nosniff",
        },
    )
