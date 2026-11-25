"""Letter delivery by fax: transactional outbox + dispatcher.

`enqueue_fax` runs INSIDE the decision transaction, so a decision cannot commit without its delivery being recorded.
`LetterDispatcher.dispatch_pending` runs afterwards (best-effort right after the decision, and from a script/loop or the
admin endpoint), so a crash or a fax-provider outage can't lose a letter: the row stays queued/failed and is retried.

The fax provider is behind `FaxSender`. This POC ships `SimulatedFaxSender`, which writes exactly what would be
transmitted (the cover sheet + letter PDF) to local disk. A real provider is one class implementing `send`.
"""

import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.domain.letter_pdf import FaxCover, build_fax_pdf
from app.models import Case, Letter, LetterDelivery
from app.models.enums import DeliveryChannel, DeliveryStatus


@dataclass(frozen=True)
class FaxMessage:
    to_number: str
    to_npi: str
    to_name: str
    reference: str  # the letter tracking id
    pdf: bytes


class FaxSender(Protocol):
    def send(self, message: FaxMessage) -> str:
        """Transmit the fax. Return the provider's reference. Raise on any failure."""
        ...


class SimulatedFaxSender:
    """Writes `<root>/outbox/fax/<tracking id>.pdf` plus a `.json` receipt. No network."""

    def __init__(self, root: str):
        self.dir = Path(root) / "outbox" / "fax"

    def send(self, message: FaxMessage) -> str:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"{message.reference}.pdf").write_bytes(message.pdf)
        reference = f"SIM-{uuid.uuid4().hex[:12]}"
        (self.dir / f"{message.reference}.json").write_text(
            json.dumps(
                {
                    "to_number": message.to_number,
                    "to_npi": message.to_npi,
                    "to_name": message.to_name,
                    "reference": reference,
                }
            )
        )
        return reference


def enqueue_fax(session: Session, *, letter: Letter, physician, clock: Clock) -> LetterDelivery:
    """Record that this (provider) letter must be faxed to the physician. Never sends anything itself."""
    has_number = bool(physician.fax_number and physician.fax_number.strip())
    delivery = LetterDelivery(
        letter_id=letter.id,
        channel=DeliveryChannel.FAX,
        recipient_npi=physician.npi,
        destination=physician.fax_number.strip() if has_number else None,
        status=DeliveryStatus.QUEUED if has_number else DeliveryStatus.FAILED,
        attempts=0,
        last_error=None if has_number else "NO_FAX_NUMBER: the physician has no fax number on file",
        created_at=clock.now(),
    )
    session.add(delivery)
    session.flush()
    return delivery


@dataclass(frozen=True)
class DispatchResult:
    attempted: int
    sent: int
    failed: int


class LetterDispatcher:
    def __init__(self, session: Session, settings: Settings, clock: Clock, sender: FaxSender):
        self.session, self.settings, self.clock, self.sender = session, settings, clock, sender

    def dispatch_pending(self, limit: int = 50) -> DispatchResult:
        """Send queued deliveries and retry failed ones (up to `fax_max_attempts`).

        FOR UPDATE SKIP LOCKED: two dispatchers running at once never fax the same letter twice.
        Deliveries with no destination are not retried; they need a fax number on file first.
        """
        rows = self.session.scalars(
            select(LetterDelivery)
            .where(
                LetterDelivery.status.in_([DeliveryStatus.QUEUED, DeliveryStatus.FAILED]),
                LetterDelivery.destination.is_not(None),
                LetterDelivery.attempts < self.settings.fax_max_attempts,
            )
            .order_by(LetterDelivery.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        sent = failed = 0
        for delivery in rows:
            if self._send(delivery):
                sent += 1
            else:
                failed += 1
        self.session.flush()
        return DispatchResult(attempted=len(rows), sent=sent, failed=failed)

    def _send(self, delivery: LetterDelivery) -> bool:
        now = self.clock.now()
        letter = delivery.letter
        case = self.session.get(Case, letter.case_id)
        physician = case.meta.physician
        cover = FaxCover(
            to_name=physician.full_name,
            to_npi=delivery.recipient_npi,
            to_fax=delivery.destination,
            facility_name=case.meta.facility.name,
            case_number=case.case_number,
            letter_tracking_id=letter.tracking_id,
            sent_on=now.date().isoformat(),
        )
        delivery.attempts += 1
        delivery.last_attempt_at = now
        try:
            reference = self.sender.send(
                FaxMessage(
                    to_number=delivery.destination,
                    to_npi=delivery.recipient_npi,
                    to_name=physician.full_name,
                    reference=letter.tracking_id,
                    pdf=build_fax_pdf(cover, letter.subject, letter.body),
                )
            )
        except Exception as exc:  # any sender failure is recorded and retried; never raised into the caller
            delivery.status, delivery.last_error = DeliveryStatus.FAILED, f"{type(exc).__name__}: {exc}"[:500]
            return False
        delivery.status, delivery.last_error = DeliveryStatus.SENT, None
        delivery.provider_reference, delivery.sent_at = reference, now
        return True


def dispatch_in_background(app, clock: Clock) -> None:
    """Best-effort send right after a decision commits. Own session; never raises (the outbox retries anyway)."""
    import logging

    try:
        with app.state.session_factory() as session:
            LetterDispatcher(session, app.state.settings, clock, app.state.fax_sender).dispatch_pending()
            session.commit()
    except Exception:
        logging.getLogger("prior_auth").exception("background letter dispatch failed; the outbox will retry")
