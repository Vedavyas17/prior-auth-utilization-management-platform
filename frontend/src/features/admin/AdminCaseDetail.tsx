// An admin's case page: assign, send the letters, audit trail.

import { useState } from "react";

import { api } from "../../api/client";
import { type Case } from "../../api/types";
import { auditTransition } from "../../components/badges";
import { CaseDetailPage } from "../../components/CaseDetail";
import { ErrorBox } from "../../components/feedback";
import { LetterView } from "../../components/letters";
import { Card } from "../../components/ui";
import { useLoad } from "../../hooks/useLoad";
import { type Audit, type Workload } from "./types";

export function ReleasePanel({ c, onChanged }: { c: Case; onChanged: () => void }) {
  const [note, setNote] = useState("");
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await api(`/v1/admin/cases/${c.id}/letters/release`, { method: "POST", body: note ? { note } : undefined });
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (c.letters_released) {
    return (
      <div className="ok" style={{ margin: "12px 0" }}>
        Letters sent by <strong>{c.letters_released_by}</strong> on{" "}
        {c.letters_released_at ? new Date(c.letters_released_at).toLocaleString() : ""}. The provider and member can now
        see them; the provider letter is faxed to the physician.
      </div>
    );
  }
  return (
    <div className="hold" style={{ margin: "12px 0" }}>
      <strong>Letters are ready and on hold.</strong> The provider and member cannot see the outcome or the letters, and
      nothing is faxed, until you review them below and send.
      <div className="row" style={{ marginTop: 8 }}>
        <label>
          Note (optional, audited)
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <button className="primary fixed" disabled={busy} onClick={send}>
          Send letters
        </button>
      </div>
      <ErrorBox error={error} />
    </div>
  );
}

export function AdminCaseDetail({
  c,
  workload,
  onChanged,
  onBack,
}: {
  c: Case;
  workload?: Workload;
  onChanged: () => void;
  onBack: () => void;
}) {
  const trail = useLoad(
    () => api<Audit[]>(`/v1/admin/cases/${c.id}/audit-trail`),
    [c.id, c.status, c.assigned_reviewer_id],
  );
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<unknown>();
  const assign = async () => {
    setError(undefined);
    try {
      await api(`/v1/admin/cases/${c.id}/assign`, { method: "POST", body: { reviewer_id: to, reason } });
      setReason("");
      onChanged();
    } catch (e) {
      setError(e);
    }
  };
  const decided = c.status !== "ready_for_review";
  return (
    <CaseDetailPage c={c} onBack={onBack} backLabel="All cases">
      {!decided && (
        <Card title={c.assigned_reviewer_id ? "Reassign" : "Assign to a reviewer"}>
          <div className="row">
            <label>
              {c.assigned_reviewer_id ? "Reassign to" : "Assign to"}
              <select value={to} onChange={(e) => setTo(e.target.value)}>
                <option value="">Choose a reviewer…</option>
                {workload?.reviewers.map((r) => (
                  <option key={r.reviewer_id} value={r.reviewer_id}>
                    {r.name} ({r.open_cases} open)
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reason (audited)
              <input value={reason} onChange={(e) => setReason(e.target.value)} />
            </label>
            <button className="btn fixed" disabled={!to || !reason} onClick={assign}>
              {c.assigned_reviewer_id ? "Reassign" : "Assign"}
            </button>
          </div>
          <ErrorBox error={error} />
        </Card>
      )}
      {decided && <ReleasePanel c={c} onChanged={onChanged} />}
      <LetterView
        letter={c.provider_letter}
        title="Letter to the provider"
        downloadPath={`/v1/admin/cases/${c.id}/letters/provider/download`}
      />
      <LetterView
        letter={c.member_letter}
        title="Letter to the member"
        downloadPath={`/v1/admin/cases/${c.id}/letters/member/download`}
      />
      <Card title="Audit trail" sub="every step, who did it and when">
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>What</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {trail.data?.map((e) => (
              <tr key={e.id}>
                <td>{new Date(e.occurred_at).toLocaleString()}</td>
                <td>
                  {e.actor_name} <span className="muted">({e.actor_role})</span>
                </td>
                <td>
                  {e.action}: <span className="muted">{auditTransition(e)}</span>
                </td>
                <td className="muted">
                  {Object.entries(e.details)
                    .filter(([k, v]) => v !== null && v !== undefined && typeof v !== "object" && !k.endsWith("_id"))
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(" · ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      {c.eligibility && (
        <Card title="Eligibility evidence" sub="what steps 1 and 2 of the wizard returned when the case was opened">
          <pre className="evidence">{JSON.stringify(c.eligibility, null, 2)}</pre>
        </Card>
      )}
    </CaseDetailPage>
  );
}
