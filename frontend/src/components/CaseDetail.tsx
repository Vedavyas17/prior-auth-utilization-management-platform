// The full details page of one case (shared by all three portals).

import { ArrowLeft, FileText } from "lucide-react";
import { type ReactNode } from "react";

import { type Case } from "../api/types";
import { fmt, words } from "../lib/format";
import { Badge, PriorityBadge, shownStatus } from "./badges";
import { DueCell } from "./CaseTable";
import { PdfButton } from "./letters";
import { Card } from "./ui";

export function ProcedureList({ c, reasons = true }: { c: Case; reasons?: boolean }) {
  return (
    <div className="table-wrap" style={{ border: "1px solid var(--line)", borderRadius: 10, overflow: "hidden" }}>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Code</th>
            <th>Description</th>
            <th>Modifier</th>
            <th>Units</th>
            <th>Decision</th>
            {reasons && <th>Reason</th>}
          </tr>
        </thead>
        <tbody>
          {c.procedures.map((p) => (
            <tr key={p.id ?? p.line_number}>
              <td>
                {p.line_number}
                {p.is_primary ? " ★" : ""}
              </td>
              <td>
                <strong>{p.code}</strong>
              </td>
              <td>{p.description}</td>
              <td>{p.modifier ?? <span className="muted">—</span>}</td>
              <td>{p.units}</td>
              <td>
                <Badge v={p.decision ?? p.status} />
                {p.decision_date && (
                  <div className="muted" style={{ fontSize: 11.5 }}>
                    {p.decision_date}
                  </div>
                )}
              </td>
              {reasons && <td>{p.decision_reason ?? ""}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const Fact = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="fact">
    <div className="fact-label">{label}</div>
    <div className="fact-value">{children}</div>
  </div>
);

/** Everything known about a case, in sections. Fields a portal may not see simply are not in its response, so they are not shown. */
export function CaseFacts({ c }: { c: Case }) {
  const patient =
    c.member ??
    (c.member_name
      ? { name: c.member_name, member_number: c.member_number ?? "", date_of_birth: c.member_date_of_birth ?? "" }
      : undefined);
  const decided = c.status !== "ready_for_review";
  const reviewer = c.assigned_reviewer_name ?? null;
  const decider = c.decided_by_name ?? c.reviewed_by ?? null;
  return (
    <div className="stack" style={{ gap: 16 }}>
      <Card title="Request" icon={<FileText size={17} />}>
        <div className="facts">
          <Fact label="Facility">
            {c.facility_name ?? "—"}
            {c.facility_npi && <span className="muted"> · NPI {c.facility_npi}</span>}
          </Fact>
          <Fact label="Rendering physician">
            {c.physician_name ?? "—"}
            {c.physician_npi && <span className="muted"> · NPI {c.physician_npi}</span>}
          </Fact>
          <Fact label="Patient">
            {patient?.name ?? "—"}
            {patient?.member_number && (
              <span className="muted">
                {" "}
                · {patient.member_number}
                {patient.date_of_birth ? ` · DOB ${patient.date_of_birth}` : ""}
                {c.member?.gender ? ` · ${c.member.gender}` : ""}
              </span>
            )}
            {c.member?.address && (
              <div className="muted" style={{ fontSize: 12.5 }}>
                {c.member.address}
              </div>
            )}
          </Fact>
          <Fact label="Created by">
            {c.submitted_by ?? "—"}
            <span className="muted"> · {fmt(c.submitted_at)}</span>
          </Fact>
          <Fact label="Requester">{c.requester_name ?? "—"}</Fact>
          <Fact label="Date of service">
            <strong>{c.date_of_service}</strong>
          </Fact>
          <Fact label="Place of service">{words(c.place_of_service)}</Fact>
          <Fact label="Medicare part">{c.part_type ? `Part ${c.part_type}` : "—"}</Fact>
          <Fact label="Diagnosis">
            <code>{c.diagnosis_code}</code> {c.diagnosis_description}
          </Fact>
          {c.place_of_service_code && <Fact label="Place of service code">{c.place_of_service_code}</Fact>}
          {c.service_request_end_date && <Fact label="Service end date">{c.service_request_end_date}</Fact>}
          {c.clinical_note !== undefined && (
            <Fact label="Clinical note">
              <em>{c.clinical_note ?? "none"}</em>
            </Fact>
          )}
        </div>
      </Card>

      <Card title="Case" icon={<FileText size={17} />}>
        <div className="facts">
          <Fact label="Case type">
            {c.case_type === "PREPAY" ? "Prepayment review" : "Prior authorization"}
            {c.claim_id && <span className="muted"> · claim {c.claim_id}</span>}
          </Fact>
          <Fact label="Request type">
            {c.request_type ?? "Initial"}
            {c.previous_case_number && <span className="muted"> · resubmission of {c.previous_case_number}</span>}
          </Fact>
          <Fact label="Priority">
            <PriorityBadge p={c.priority} />
          </Fact>
          <Fact label="Review due">
            <DueCell c={c} />
          </Fact>
          {c.unique_id && (
            <Fact label="Submission ID">
              <code>{c.unique_id}</code>
            </Fact>
          )}
          <Fact label="Created via">{words(c.created_via)}</Fact>
          {c.in_review_at && <Fact label="In review since">{fmt(c.in_review_at)}</Fact>}
          {c.version !== undefined && (
            <Fact label="Record version">
              v{c.version}
              {c.updated_at && (
                <span className="muted">
                  {" "}
                  · updated {fmt(c.updated_at)}
                  {c.last_updated_by_name ? ` by ${c.last_updated_by_name}` : ""}
                </span>
              )}
            </Fact>
          )}
        </div>
      </Card>

      <Card title="Procedures" icon={<FileText size={17} />}>
        <ProcedureList c={c} />
      </Card>

      <Card title="Review and decision" icon={<FileText size={17} />}>
        <div className="facts">
          <Fact label="Status">
            <Badge v={shownStatus(c)} />
          </Fact>
          <Fact label="Final decision">
            {decided ? (
              <>
                <Badge v={c.status} />
                {c.utn && (
                  <>
                    {" "}
                    <code>UTN {c.utn}</code>
                  </>
                )}
              </>
            ) : (
              <span className="muted">Not decided yet</span>
            )}
          </Fact>
          {reviewer !== null || c.assigned_reviewer_name === null ? (
            <Fact label="Assigned reviewer">
              {reviewer ?? <span className="muted">unassigned</span>}
              {c.assigned_by_name && (
                <span className="muted">
                  {" "}
                  · by {c.assigned_by_name}
                  {c.assigned_at ? `, ${fmt(c.assigned_at)}` : ""}
                </span>
              )}
            </Fact>
          ) : null}
          <Fact label="Reviewed by">
            {decider ?? <span className="muted">{decided ? "—" : "pending"}</span>}
            {decided && c.decided_at && <span className="muted"> · {fmt(c.decided_at)}</span>}
          </Fact>
          {c.status === "dismissal" && (
            <Fact label="Dismissal reason">
              <strong>{c.decision_reason ?? c.dismissal_detail}</strong>
              {c.dismissal_reason_code && <span className="muted"> · {words(c.dismissal_reason_code)}</span>}
            </Fact>
          )}
          {c.letters_released !== undefined && decided && (
            <Fact label="Letters">
              {c.letters_released ? (
                <>
                  Sent by {c.letters_released_by}
                  <span className="muted"> · {fmt(c.letters_released_at)}</span>
                </>
              ) : (
                <span className="muted">On hold until an admin sends them</span>
              )}
            </Fact>
          )}
        </div>
      </Card>

      <Card title="Attached document" icon={<FileText size={17} />}>
        {c.document ? (
          <div className="row" style={{ alignItems: "center" }}>
            <div>
              <strong>{c.document.filename}</strong>
              <div className="muted">{(c.document.size_bytes / 1024).toFixed(1)} KB · uploaded with the request</div>
            </div>
            <div className="fixed">
              <PdfButton doc={c.document} />
            </div>
          </div>
        ) : (
          <span className="muted">No document.</span>
        )}
      </Card>

      {!!c.timeline?.length && (
        <Card title="Timeline" icon={<FileText size={17} />}>
          <ol className="timeline">
            {c.timeline.map((e, i) => (
              <li key={i}>
                <span className="dot" />
                <div>
                  <strong>{e.label}</strong>
                  {e.actor && <span className="muted"> · {e.actor}</span>}
                  <div className="muted" style={{ fontSize: 12.5 }}>
                    {fmt(e.at)}
                    {e.detail ? ` · ${e.detail}` : ""}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </Card>
      )}
    </div>
  );
}

/** A full page for one case: back link, title, the facts, then whatever the portal adds (actions, letters, audit). */
export function CaseDetailPage({
  c,
  onBack,
  backLabel,
  children,
}: {
  c: Case;
  onBack: () => void;
  backLabel: string;
  children?: ReactNode;
}) {
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div>
        <button className="btn back" onClick={onBack}>
          <ArrowLeft size={14} />
          {backLabel}
        </button>
      </div>
      <div className="detail-head">
        <h1>{c.case_number}</h1>
        <Badge v={shownStatus(c)} />
        {c.utn && <code>UTN {c.utn}</code>}
        <span className="muted">{c.case_name}</span>
      </div>
      <CaseFacts c={c} />
      {children}
    </div>
  );
}
