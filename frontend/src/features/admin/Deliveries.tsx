// Fax delivery table.

import { Printer } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type Page } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { useLoad } from "../../hooks/useLoad";
import { type DeliveryRow } from "./types";

export function Deliveries() {
  const list = useLoad(() => api<Page<DeliveryRow>>("/v1/admin/deliveries?limit=15"));
  const [msg, setMsg] = useState<string>();
  const [error, setError] = useState<unknown>();
  const dispatch = async () => {
    setError(undefined);
    try {
      const r = await api<{ attempted: number; sent: number; failed: number }>("/v1/admin/deliveries/dispatch", {
        method: "POST",
      });
      setMsg(`Attempted ${r.attempted}: ${r.sent} sent, ${r.failed} failed.`);
      list.reload();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <div className="card">
      <div className="card-head">
        <h2>
          <Printer size={17} />
          Letter faxes to physicians
        </h2>
        <span className="right" />
        <button className="btn fixed" onClick={dispatch}>
          Send pending faxes now
        </button>
      </div>
      {msg && <p className="muted">{msg}</p>}
      <ErrorBox error={error ?? list.error} />
      <table>
        <thead>
          <tr>
            <th>Letter</th>
            <th>Case</th>
            <th>Physician (NPI)</th>
            <th>Fax number</th>
            <th>Status</th>
            <th>Detail</th>
          </tr>
        </thead>
        <tbody>
          {list.data?.items.map((d) => (
            <tr key={d.letter_tracking_id}>
              <td>
                <code>{d.letter_tracking_id}</code>
              </td>
              <td>{d.case_number}</td>
              <td>
                {d.recipient_name} <span className="muted">({d.recipient_npi})</span>
              </td>
              <td>{d.destination ?? "—"}</td>
              <td>
                <span className={`badge fax-${d.status}`}>{d.status}</span>
              </td>
              <td className="muted">
                {d.last_error ??
                  (d.sent_at ? `sent ${new Date(d.sent_at).toLocaleString()}` : `${d.attempts} attempts`)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
