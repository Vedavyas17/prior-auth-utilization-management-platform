// The case list, its priority / due cell and its filters (shared by all three portals).

import { Search } from "lucide-react";
import { type ReactNode, useState } from "react";

import { type Case } from "../api/types";
import { Badge, PriorityBadge, shownStatus } from "./badges";
import { Empty } from "./ui";

export function CaseTable({
  items,
  onPick,
  extra,
  columns = ["patient"],
}: {
  items: Case[];
  onPick: (c: Case) => void;
  extra?: (c: Case) => ReactNode;
  columns?: ("patient" | "physician" | "submitted_by" | "reviewer" | "letters" | "due")[];
}) {
  if (!items.length)
    return <Empty title="Nothing here yet">Cases will appear here as they move through the process.</Empty>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Case</th>
            {columns.includes("patient") && <th>Patient</th>}
            {columns.includes("physician") && <th>Physician</th>}
            <th>Procedures</th>
            <th>Service date</th>
            <th>Status</th>
            {columns.includes("due") && <th>Priority / due</th>}
            <th>UTN</th>
            {columns.includes("submitted_by") && <th>Submitted by</th>}
            {columns.includes("reviewer") && <th>Reviewer</th>}
            {columns.includes("letters") && <th>Letters</th>}
            {extra && <th />}
          </tr>
        </thead>
        <tbody>
          {items.map((c) => (
            <tr key={c.id} className="click" onClick={() => onPick(c)}>
              <td className="case-no">{c.case_number}</td>
              {columns.includes("patient") && <td>{c.member?.name ?? c.member_name ?? "—"}</td>}
              {columns.includes("physician") && <td>{c.physician_name ?? "—"}</td>}
              <td>{c.procedures.map((p) => p.code).join(", ")}</td>
              <td className="nowrap">{c.date_of_service}</td>
              <td>
                <Badge v={shownStatus(c)} />
              </td>
              {columns.includes("due") && (
                <td>
                  <DueCell c={c} />
                </td>
              )}
              <td>
                <code>{c.utn ?? "—"}</code>
              </td>
              {columns.includes("submitted_by") && (
                <td>
                  {c.submitted_by} <span className="muted">· {c.facility_name}</span>
                </td>
              )}
              {columns.includes("reviewer") && (
                <td>{c.assigned_reviewer_name ?? <span className="muted">unassigned</span>}</td>
              )}
              {columns.includes("letters") && (
                <td>
                  {c.status === "ready_for_review" ? (
                    <span className="muted">—</span>
                  ) : c.letters_released ? (
                    <span className="badge fax-sent">Sent</span>
                  ) : (
                    <span className="badge fax-queued">Awaiting approval</span>
                  )}
                </td>
              )}
              {extra && <td>{extra(c)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Priority plus the review due date. Overdue (red) only while the case is still undecided. */
export function DueCell({ c }: { c: Case }) {
  const [now] = useState(() => Date.now()); // fixed at first render so the cell is pure
  if (!c.due_date) return <span className="muted">—</span>;
  const decided = c.status !== "ready_for_review";
  const ms = new Date(c.due_date).getTime() - now;
  const days = Math.round(ms / 86_400_000);
  const note = decided
    ? ""
    : ms < 0
      ? `overdue by ${Math.abs(days) || "<1"}d`
      : days <= 1
        ? "due soon"
        : `${days}d left`;
  return (
    <div>
      <PriorityBadge p={c.priority} />
      <div className="nowrap" style={{ fontSize: 12, marginTop: 3 }}>
        {new Date(c.due_date).toLocaleDateString()}
        {note && <span className={ms < 0 ? "overdue" : "muted"}> · {note}</span>}
      </div>
    </div>
  );
}

// ================================================================= case lists: filters
export type Option = { id: string; name: string };

/** Search + physician (+ optional facility / status) filters shared by every case list. They only narrow what the server already allows. */
export function CaseFilters({
  physicians,
  facilities,
  status,
  state,
  set,
}: {
  physicians: Option[];
  facilities?: Option[];
  status?: boolean;
  state: { q: string; physician: string; facility: string; status: string };
  set: (patch: Partial<{ q: string; physician: string; facility: string; status: string }>) => void;
}) {
  return (
    <div className="filters">
      <div className="search">
        <Search size={15} />
        <input
          placeholder="Search case number, patient or code"
          value={state.q}
          onChange={(e) => set({ q: e.target.value })}
        />
      </div>
      <select aria-label="Physician" value={state.physician} onChange={(e) => set({ physician: e.target.value })}>
        <option value="">All physicians</option>
        {physicians.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
      {facilities && (
        <select aria-label="Facility" value={state.facility} onChange={(e) => set({ facility: e.target.value })}>
          <option value="">All facilities</option>
          {facilities.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      )}
      {status && (
        <select aria-label="Status" value={state.status} onChange={(e) => set({ status: e.target.value })}>
          <option value="">Any status</option>
          <option value="ready_for_review">Ready for review</option>
          <option value="affirm">Affirm</option>
          <option value="non_affirm">Non-affirm</option>
          <option value="dismissal">Dismissal</option>
        </select>
      )}
    </div>
  );
}
