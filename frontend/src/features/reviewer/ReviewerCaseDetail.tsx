// A reviewer's case page: claim it and decide it, or just read it when it belongs to someone else.

import { useState } from "react";

import { api, isStale } from "../../api/client";
import { type Case } from "../../api/types";
import { CaseDetailPage } from "../../components/CaseDetail";
import { ErrorBox } from "../../components/feedback";
import { LetterView } from "../../components/letters";
import { Card } from "../../components/ui";
import { DISMISSAL_REASONS } from "../../constants";

export function DecisionPanel({ c, onDone, onGone }: { c: Case; onDone: (c: Case) => void; onGone: () => void }) {
  const [kind, setKind] = useState<"affirm" | "non_affirm" | "dismissal">("affirm");
  const [lines, setLines] = useState<Record<string, { decision: string; reason: string }>>(
    Object.fromEntries(c.procedures.map((p) => [p.id, { decision: "affirm", reason: "" }])),
  );
  const [code, setCode] = useState("insufficient_documentation");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<unknown>();

  const send = async () => {
    setError(undefined);
    const body =
      kind === "affirm"
        ? { decision: "affirm" }
        : kind === "dismissal"
          ? { decision: "dismissal", dismissal_reason_code: code, reason }
          : {
              decision: "non_affirm",
              lines: c.procedures.map((p) => ({
                procedure_id: p.id,
                decision: lines[p.id].decision,
                reason: lines[p.id].reason || null,
              })),
            };
    try {
      onDone(await api<Case>(`/v1/reviewer/cases/${c.id}/decision`, { method: "POST", body }));
    } catch (e) {
      if (isStale(e)) onGone();
      else setError(e);
    }
  };

  return (
    <div className="stack">
      <div className="seg">
        {(["affirm", "non_affirm", "dismissal"] as const).map((k) => (
          <button key={k} className={kind === k ? `on ${k}` : ""} onClick={() => setKind(k)}>
            {k === "affirm" ? "Affirm" : k === "non_affirm" ? "Non-affirm" : "Dismiss"}
          </button>
        ))}
      </div>
      {kind === "affirm" && (
        <p className="muted">
          Every procedure is affirmed and a UTN is issued. Letters go to the provider and the member.
        </p>
      )}
      {kind === "non_affirm" && (
        <>
          <p className="muted">
            Decide each procedure. At least one must be non-affirmed, with a reason. A UTN is issued.
          </p>
          {c.procedures.map((p) => (
            <div className="row" key={p.id}>
              <div className="fixed" style={{ width: 230 }}>
                <strong>{p.code}</strong> × {p.units}
                <br />
                <span className="muted">{p.description}</span>
              </div>
              <select
                className="fixed"
                style={{ width: 130 }}
                value={lines[p.id].decision}
                onChange={(e) => setLines({ ...lines, [p.id]: { ...lines[p.id], decision: e.target.value } })}
              >
                <option value="affirm">Affirm</option>
                <option value="non_affirm">Non-affirm</option>
              </select>
              <input
                placeholder={lines[p.id].decision === "non_affirm" ? "Reason (required)" : "—"}
                disabled={lines[p.id].decision === "affirm"}
                value={lines[p.id].reason}
                onChange={(e) => setLines({ ...lines, [p.id]: { ...lines[p.id], reason: e.target.value } })}
              />
            </div>
          ))}
        </>
      )}
      {kind === "dismissal" && (
        <>
          <p className="muted">No clinical determination and no UTN. The reason is printed in both letters.</p>
          <div className="row">
            <label>
              Reason
              <select value={code} onChange={(e) => setCode(e.target.value)}>
                {DISMISSAL_REASONS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Details (required)
              <input value={reason} onChange={(e) => setReason(e.target.value)} />
            </label>
          </div>
        </>
      )}
      <div>
        <button className="primary" onClick={send}>
          Submit final decision
        </button>{" "}
        <span className="muted">Decisions cannot be changed.</span>
      </div>
      <ErrorBox error={error} />
    </div>
  );
}

export function ReviewerCaseDetail({
  c,
  meId,
  onChanged,
  onGone,
  onBack,
}: {
  c: Case;
  meId: string;
  onChanged: (c?: Case) => void;
  onGone: () => void;
  onBack: () => void;
}) {
  const [error, setError] = useState<unknown>();
  const claim = async () => {
    setError(undefined);
    try {
      onChanged(await api<Case>(`/v1/reviewer/cases/${c.id}/claim`, { method: "POST" }));
    } catch (e) {
      if (isStale(e)) onGone();
      else {
        setError(e);
        onChanged();
      }
    }
  };
  const decided = c.status !== "ready_for_review";
  const mine = c.assigned_reviewer_id === meId && !decided; // the panel is only for the reviewer who owns the case
  return (
    <CaseDetailPage c={c} onBack={onBack} backLabel="Back to the list">
      <Card title={decided ? "Outcome" : "Your action"}>
        {!decided && !c.assigned_reviewer_id && (
          <button className="primary" onClick={claim}>
            Claim this case
          </button>
        )}
        {mine && <DecisionPanel c={c} onDone={onChanged} onGone={onGone} />}
        {!decided && c.assigned_reviewer_id && !mine && (
          <p className="muted">
            This case is assigned to {c.assigned_reviewer_name ?? "another reviewer"}. You can read it, but only they
            can decide it. An admin can reassign it.
          </p>
        )}
        {decided && (
          <p className="muted" style={{ margin: 0 }}>
            {c.letters_released
              ? `Letters sent by ${c.letters_released_by}.`
              : "Letters are on hold until an admin approves sending them."}
          </p>
        )}
        <ErrorBox error={error} />
      </Card>
      <LetterView letter={c.provider_letter} title="Letter to the provider" />
      <LetterView letter={c.member_letter} title="Letter to the member" />
    </CaseDetailPage>
  );
}
