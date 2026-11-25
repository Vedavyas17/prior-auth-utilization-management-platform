"""Decision letters. Pure text builders: facts in, (subject, body) out. Wording is the POC's own placeholder text.

Privacy rule baked in here, not in callers: the MEMBER letter never contains the reviewer's clinical reasoning
(per-line non-affirm reasons). The dismissal reason is a process reason (duplicate, missing documents, ...) and is
shown to both parties, as the business asked.
"""

from dataclasses import dataclass
from datetime import date

from app.constants import DISMISSAL_LABELS, LETTER_FOOTER
from app.models.enums import CaseStatus, DismissalReason


@dataclass(frozen=True)
class LetterLine:
    line_number: int
    code: str
    description: str
    units: int
    decision: str | None  # "affirm" | "non_affirm" | None (dismissal)
    reason: str | None


@dataclass(frozen=True)
class LetterFacts:
    case_number: str
    case_name: str
    letter_tracking_id: str
    kind: CaseStatus  # affirm | non_affirm | dismissal
    utn: str | None
    decided_on: date
    date_of_service: date
    member_name: str
    member_number: str
    facility_name: str
    physician_name: str
    requester_name: str
    lines: tuple[LetterLine, ...]
    dismissal_reason_code: str | None = None
    dismissal_detail: str | None = None


def _line(ln: LetterLine, *, with_reason: bool) -> str:
    outcome = {"affirm": "AFFIRMED", "non_affirm": "NON-AFFIRMED"}.get(ln.decision or "", "NOT REVIEWED")
    text = f"  {ln.line_number}. {ln.code} - {ln.description} (units: {ln.units}): {outcome}"
    if with_reason and ln.decision == "non_affirm" and ln.reason:
        text += f"\n       Reason: {ln.reason}"
    return text


def _dismissal_reason(f: LetterFacts) -> str:
    label = DISMISSAL_LABELS[DismissalReason(f.dismissal_reason_code)]
    return f"{label}\n  Details: {f.dismissal_detail}" if f.dismissal_detail else label


def provider_letter(f: LetterFacts) -> tuple[str, str]:
    head = (
        f"Letter tracking ID: {f.letter_tracking_id}\n"
        f"To: {f.requester_name}, {f.facility_name}\n"
        f"Re: Prior authorization case {f.case_number} for {f.member_name} (member {f.member_number})\n"
        f"Rendering physician: {f.physician_name}    Date of service: {f.date_of_service}\n"
        f"Decision date: {f.decided_on}\n\n"
    )
    if f.kind is CaseStatus.DISMISSAL:
        subject = f"Prior authorization {f.case_number}: request dismissed"
        body = (
            head
            + "Your prior authorization request has been DISMISSED without a clinical determination.\n\n"
            + f"Reason: {_dismissal_reason(f)}\n\n"
            + "No Unique Tracking Number (UTN) is issued for a dismissed request. If you still need authorization, "
            + "please submit a new request that addresses the reason above.\n"
        )
    else:
        verdict = "AFFIRMED" if f.kind is CaseStatus.AFFIRM else "NON-AFFIRMED"
        subject = f"Prior authorization {f.case_number}: {verdict.lower()} (UTN {f.utn})"
        body = (
            head
            + f"Your prior authorization request has been {verdict}.\n"
            + f"Unique Tracking Number (UTN): {f.utn}\n\n"
            + "Decision by procedure:\n"
            + "\n".join(_line(ln, with_reason=True) for ln in f.lines)
            + "\n\n"
            + (
                "Quote the UTN on the claim for the affirmed services.\n"
                if f.kind is CaseStatus.AFFIRM
                else "Quote the UTN if you resubmit or contact us about this decision.\n"
            )
        )
    return subject, body + f"\n{LETTER_FOOTER}\n"


def member_letter(f: LetterFacts) -> tuple[str, str]:
    head = (
        f"Letter tracking ID: {f.letter_tracking_id}\n"
        f"To: {f.member_name} (member {f.member_number})\n"
        f"Re: Prior authorization request {f.case_number}, requested by {f.facility_name}\n"
        f"Planned date of service: {f.date_of_service}\n"
        f"Decision date: {f.decided_on}\n\n"
    )
    if f.kind is CaseStatus.DISMISSAL:
        subject = f"Your prior authorization request {f.case_number} was not reviewed"
        body = (
            head
            + "We were not able to review the request your provider sent us.\n\n"
            + f"Reason: {_dismissal_reason(f)}\n\n"
            + "No decision about your care has been made. Your provider can send a new request.\n"
        )
    else:
        subject = f"Your prior authorization request {f.case_number}: decision made (UTN {f.utn})"
        body = (
            head
            + "We have made a decision on the request your provider sent us.\n"
            + f"Reference (UTN): {f.utn}\n\n"
            + "\n".join(_line(ln, with_reason=False) for ln in f.lines)
            + "\n\n"
            + (
                "These services were approved for coverage review.\n"
                if f.kind is CaseStatus.AFFIRM
                else "If you disagree with this decision you have the right to appeal. Your provider or our member "
                "services team can explain how.\n"
            )
        )
    return subject, body + f"\n{LETTER_FOOTER}\n"
