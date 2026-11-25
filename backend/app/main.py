import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import admin, admin_registry, auth, dev, documents, member, provider, public, reviewer
from app.config import Settings, get_settings
from app.db import make_session_factory
from app.errors import AppError, ErrorBody, ErrorCode, ErrorDetail, ErrorResponse
from app.security.tokens import verify_token
from app.services.case_creation import record_rejection
from app.services.delivery import SimulatedFaxSender
from app.services.documents import LocalDocumentStorage

log = logging.getLogger("prior_auth")

ROUTERS = (provider.router, member.router, reviewer.router, admin.router, admin_registry.router, documents.router)

DESCRIPTION = """
Prior authorization service for Oxbridge Health Utilization Management: provider, reviewer, admin and member portals.

**Authentication:** `Authorization: Bearer <token>`, issued by the identity service (claims `sub`, `role`).

**Errors:** every non-2xx response has the same shape, `{"error": {"code", "message", "tracking_id", "details": []}}`.
`code` values are stable. See docs/ERROR_CODES.md. Quote `tracking_id` (also the `X-Tracking-Id` header) when
contacting support.

**Privacy:** responses are shaped per audience (members, offices, reviewers, admins). Fields are absent, not
blanked, when a caller may not see them.
"""


def _error_response(request: Request, status: int, code: ErrorCode, message: str, details=None) -> JSONResponse:
    tracking_id = str(getattr(request.state, "tracking_id", uuid.uuid4()))
    body = ErrorResponse(error=ErrorBody(code=code, message=message, tracking_id=tracking_id, details=details or []))
    return JSONResponse(body.model_dump(mode="json", exclude_none=True), status, headers={"X-Tracking-Id": tracking_id})


def _field_path(loc: tuple) -> str:
    path = ""
    for part in loc[1:]:  # drop the leading "body"
        path += f"[{part}]" if isinstance(part, int) else (f".{part}" if path else str(part))
    return path


def create_app(settings: Settings | None = None, session_factory: sessionmaker[Session] | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Prior Authorization API", version="1.0.0", description=DESCRIPTION)
    app.state.session_factory = session_factory or make_session_factory(settings.database_url)
    app.state.settings = settings
    app.state.storage = LocalDocumentStorage(settings.storage_dir)
    app.state.fax_sender = SimulatedFaxSender(settings.storage_dir)
    app.dependency_overrides[get_settings] = lambda: settings

    @app.middleware("http")
    async def tracking_and_access_log(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
        request.state.tracking_id = uuid.uuid4()
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Tracking-Id"] = str(request.state.tracking_id)
        if request.url.path.startswith(("/v1", "/dev")):  # nothing signed-in is ever cached or replayed by Back
            response.headers["Cache-Control"] = "no-store"
        # HIPAA: log WHO touched WHAT, never payloads. Paths hold opaque UUIDs only.
        log.info(
            "access tracking_id=%s user_id=%s method=%s path=%s status=%s ms=%d",
            request.state.tracking_id,
            getattr(request.state, "user_id", "-"),
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return _error_response(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.FORBIDDEN
        return _error_response(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def handle_malformed(request: Request, exc: RequestValidationError):
        details = [
            ErrorDetail(
                code=ErrorCode.MALFORMED_REQUEST,
                field=_field_path(e["loc"]) or None,
                message=e["msg"].removeprefix("Value error, "),
                fix="See the request schema in /docs for the expected type and format.",
            )
            for e in exc.errors()
        ]
        if request.method == "POST" and request.url.path == "/v1/provider/cases":
            await _record_malformed_submission(request, exc, details)
        return _error_response(request, 422, ErrorCode.VALIDATION_FAILED, "The request body is malformed.", details)

    async def _record_malformed_submission(request: Request, exc: RequestValidationError, details: list[ErrorDetail]):
        """A submission that fails schema validation never reaches the route; still log it for support."""
        try:
            from sqlalchemy import select

            from app.models import OfficeStaff
            from app.models.enums import Role
            from app.security.principal import Principal

            token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            user_id, _role, _ver = verify_token(settings, token)
            with request.app.state.session_factory() as session:
                facility_id = session.scalar(select(OfficeStaff.facility_id).where(OfficeStaff.user_id == user_id))
                if facility_id is None:
                    return  # not an office user: nothing to attribute it to
                principal = Principal(user_id, Role.PROVIDER_OFFICE, "", facility_id=facility_id)
                body = exc.body if isinstance(exc.body, dict) else {}
                from app.clock import Clock

                record_rejection(
                    session,
                    clock=Clock(),
                    principal=principal,
                    tracking_id=request.state.tracking_id,
                    payload=body,
                    errors=details,
                )
        except Exception:  # never let bookkeeping mask the real 422
            log.exception("could not record malformed submission tracking_id=%s", request.state.tracking_id)

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception):
        log.exception("unhandled error tracking_id=%s", getattr(request.state, "tracking_id", "-"))
        return _error_response(request, 500, ErrorCode.INTERNAL_ERROR, "Something went wrong on our side.")

    @app.get("/health", tags=["Health"], summary="Liveness/readiness probe")
    def health(request: Request):
        from sqlalchemy import text

        with request.app.state.session_factory() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ok"}

    for router in ROUTERS:
        app.include_router(router)
    app.include_router(public.router)
    app.include_router(auth.router)
    if settings.environment == "local":
        app.include_router(dev.router)
    return app
