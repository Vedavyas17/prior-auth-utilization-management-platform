// Small status pills.

import { type Case, type Letter } from "../api/types";
import { STATUS_LABEL } from "../constants";

export const Badge = ({ v }: { v: string | null | undefined }) => (
  <span className={`badge ${v ?? "pending"}`}>{STATUS_LABEL[v ?? ""] ?? (v ?? "pending").replace("_", " ")}</span>
);

/**
 * What staff see as a case's status. The stored status stays `ready_for_review` until a decision is made, but once a
 * reviewer holds the case it reads "In review".
 */
export const shownStatus = (c: Pick<Case, "status" | "assigned_reviewer_id">): string =>
  c.status === "ready_for_review" && c.assigned_reviewer_id ? "in_review" : c.status;

/** An audit row's status change as readable text, e.g. "Ready for review → In review". */
export function auditTransition(e: { action: string; from_status?: string | null; to_status: string }): string {
  const label = (s: string | null | undefined) => (s ? (STATUS_LABEL[s] ?? s.replace("_", " ")) : "");
  // Taking or reassigning a reviewer moves the case into (or keeps it in) review.
  const [from, to] =
    e.action === "claimed" || e.action === "assigned"
      ? ["ready_for_review", "in_review"]
      : e.action === "reassigned"
        ? ["in_review", "in_review"]
        : [e.from_status, e.to_status];
  return from ? `${label(from)} → ${label(to)}` : `→ ${label(to)}`;
}

/** Yes/no pill for eligibility checks and submission attempts (not a case decision, so it must not say Affirm). */
export const OkBadge = ({ ok, yes = "Eligible", no = "Not eligible" }: { ok: boolean; yes?: string; no?: string }) => (
  <span className={`badge ${ok ? "affirm" : "non_affirm"}`}>{ok ? yes : no}</span>
);

// ================================================================= priority and SLA
export const PriorityBadge = ({ p }: { p?: string }) => (
  <span className={`badge ${p === "expedited" ? "warn" : p === "low" ? "info" : "pending"}`}>{p ?? "standard"}</span>
);

export function DeliveryBadge({ d }: { d?: Letter["delivery"] }) {
  if (!d) return null;
  const label =
    d.status === "sent"
      ? `Faxed to ${d.destination}`
      : d.status === "queued"
        ? `Fax queued → ${d.destination}`
        : "Fax failed";
  return (
    <span className={`badge fax-${d.status}`} title={d.last_error ?? ""}>
      {label}
      {d.status !== "queued" && d.attempts ? ` · ${d.attempts} attempt${d.attempts > 1 ? "s" : ""}` : ""}
    </span>
  );
}
