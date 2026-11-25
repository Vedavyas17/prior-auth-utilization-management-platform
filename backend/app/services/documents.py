import hashlib
import re
import uuid
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.errors import ErrorCode, ErrorDetail, NotFoundError, ValidationFailedError
from app.models import Case, CaseMetadata, Document
from app.security.principal import Principal
from app.services.visibility import visible_to


class DocumentStorage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...
    def load(self, key: str) -> bytes: ...


class LocalDocumentStorage:
    """Files on local disk. On AWS, implement the same two methods over S3 (SSE-KMS) and inject it instead."""

    def __init__(self, root: str):
        self.root = Path(root)

    def save(self, key: str, data: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def load(self, key: str) -> bytes:
        return (self.root / key).read_bytes()


def _safe_filename(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name or "document.pdf").name).strip(" .") or "document.pdf"
    return base[:120]


class DocumentService:
    def __init__(self, session: Session, settings: Settings, clock: Clock, storage: DocumentStorage):
        self.session, self.settings, self.clock, self.storage = session, settings, clock, storage

    def upload(self, principal: Principal, filename: str, data: bytes) -> Document:
        """Wizard step 4. Accept only real PDFs: checked by content (magic bytes), never by the filename or header."""
        errors: list[ErrorDetail] = []
        if not data:
            errors.append(
                ErrorDetail(
                    code=ErrorCode.INVALID_DOCUMENT, field="file", message="The file is empty.", fix="Choose a PDF."
                )
            )
        elif len(data) > self.settings.max_upload_bytes:
            mb = self.settings.max_upload_bytes // (1024 * 1024)
            errors.append(
                ErrorDetail(
                    code=ErrorCode.DOCUMENT_TOO_LARGE,
                    field="file",
                    message=f"The file is larger than {mb} MB.",
                    fix=f"Upload a PDF of {mb} MB or less (compress images or split the document).",
                )
            )
        elif not data.startswith(b"%PDF-"):
            errors.append(
                ErrorDetail(
                    code=ErrorCode.INVALID_DOCUMENT,
                    field="file",
                    message="The file is not a PDF.",
                    fix="Upload a PDF document (.pdf).",
                )
            )
        if errors:
            raise ValidationFailedError("The document was rejected.", details=errors)

        doc_id = uuid.uuid4()
        key = f"{principal.facility_id}/{doc_id}.pdf"
        self.storage.save(key, data)
        doc = Document(
            id=doc_id,
            facility_id=principal.facility_id,
            uploaded_by=principal.user_id,
            original_filename=_safe_filename(filename),
            content_type="application/pdf",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key=key,
        )
        self.session.add(doc)
        self.session.flush()
        return doc

    def read(self, principal: Principal, document_id: uuid.UUID) -> tuple[Document, bytes]:
        """Same 404-for-everything-out-of-scope rule as cases. Attached documents follow the case's visibility."""
        doc = self.session.get(Document, document_id)
        allowed = False
        if doc is not None:
            attached_case = self.session.scalar(
                select(Case.id)
                .join(CaseMetadata, CaseMetadata.case_id == Case.id)
                .where(CaseMetadata.document_id == document_id, visible_to(principal))
            )
            attached_anywhere = self.session.scalar(
                select(CaseMetadata.case_id).where(CaseMetadata.document_id == document_id)
            )
            allowed = attached_case is not None or (attached_anywhere is None and doc.uploaded_by == principal.user_id)
        if not allowed:
            raise NotFoundError("Document not found.")
        return doc, self.storage.load(doc.storage_key)
