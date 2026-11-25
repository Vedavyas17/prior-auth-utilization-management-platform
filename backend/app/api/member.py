import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.deps import PageDep, SessionDep, require
from app.api.responses import letter_pdf_response
from app.errors import ErrorResponse
from app.schemas.common import PageOut
from app.schemas.member import MemberCaseOut
from app.security.permissions import Permission
from app.security.principal import Principal
from app.services import queries

router = APIRouter(
    prefix="/v1/member/cases",
    tags=["Members"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)


@router.get("", response_model=PageOut[MemberCaseOut], summary="List your cases")
def list_cases(
    session: SessionDep, page: PageDep, principal: Annotated[Principal, Depends(require(Permission.CASE_READ_OWN))]
):
    rows, total = queries.list_visible(session, principal, limit=page.limit, offset=page.offset)
    return PageOut(items=[MemberCaseOut.from_model(c) for c in rows], total=total, limit=page.limit, offset=page.offset)


@router.get("/{case_id}", response_model=MemberCaseOut, summary="Get one of your cases, with your letter once decided")
def get_case(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_READ_OWN))],
):
    return MemberCaseOut.from_model(queries.get_visible(session, principal, case_id))


@router.get(
    "/{case_id}/letter/download",
    summary="Download your decision letter (PDF)",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_letter(
    case_id: uuid.UUID,
    session: SessionDep,
    principal: Annotated[Principal, Depends(require(Permission.CASE_READ_OWN))],
):
    case, letter = queries.get_letter(session, principal, case_id, "member")
    return letter_pdf_response(letter)
