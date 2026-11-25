// Support lookups: find a submission by tracking id, recent rejections, failed checks.

import { useState } from "react";

import { api } from "../../api/client";
import { type Page } from "../../api/types";
import { OkBadge } from "../../components/badges";
import { ErrorBox } from "../../components/feedback";
import { useLoad } from "../../hooks/useLoad";
import { type Attempt, type CheckRow } from "./types";

export function Support() {
  const [tid, setTid] = useState("");
  const [attempts, setAttempts] = useState<Attempt[]>();
  const checks = useLoad(() => api<Page<CheckRow>>("/v1/admin/eligibility-checks?eligible=false&limit=10"));
  const [error, setError] = useState<unknown>();
  const search = async (q: string) => {
    setError(undefined);
    try {
      setAttempts((await api<Page<Attempt>>(`/v1/admin/submission-attempts${q}`)).items);
    } catch (e) {
      setError(e);
    }
  };
  return (
    <div className="card">
      <h2>Support: "my submission didn't go through"</h2>
      <div className="row">
        <label>
          Tracking id
          <input value={tid} onChange={(e) => setTid(e.target.value)} placeholder="from the provider's error message" />
        </label>
        <button className="btn fixed" onClick={() => search(`?tracking_id=${tid.trim()}`)}>
          Find
        </button>
        <button className="btn fixed" onClick={() => search("?outcome=rejected")}>
          Recent rejections
        </button>
      </div>
      <ErrorBox error={error} />
      {attempts?.map((a) => (
        <div key={a.tracking_id} style={{ marginTop: 10 }}>
          <OkBadge ok={a.outcome === "accepted"} yes="Accepted" no="Rejected" /> <code>{a.tracking_id}</code>{" "}
          <span className="muted">{new Date(a.created_at).toLocaleString()}</span>
          <ul>
            {a.errors.map((e, i) => (
              <li key={i}>
                <code>{e.code}</code> {e.field && <code>{e.field}</code>} {e.message}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <h2 style={{ marginTop: 14 }}>Recent failed eligibility checks</h2>
      <table>
        <tbody>
          {checks.data?.items.map((c) => (
            <tr key={c.id}>
              <td>{new Date(c.created_at).toLocaleString()}</td>
              <td>{c.kind}</td>
              <td>
                {[
                  ...(c.result.reasons ?? []),
                  ...(c.result.facility?.reasons ?? []),
                  ...(c.result.physician?.reasons ?? []),
                ]
                  .map((r) => r.code)
                  .join(", ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
