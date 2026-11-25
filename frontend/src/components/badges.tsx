// Small status pills.

import { type Letter } from "../api/types";
import { STATUS_LABEL } from "../constants";

export const Badge = ({ v }: { v: string | null | undefined }) => (
  <span className={`badge ${v ?? "pending"}`}>{STATUS_LABEL[v ?? ""] ?? (v ?? "pending").replace("_", " ")}</span>
);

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
