// Anyone may ask to join as a facility; an admin must approve.

import { BadgeCheck, Building2 } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { ErrorBox } from "../../components/feedback";
import { Card, Field, fieldErrors } from "../../components/ui";
import { FACILITY_TYPES, STATES, ZONES } from "../../constants";
import { today } from "../../lib/format";
import { NpiField } from "./shared";

// ================================================================= anyone: ask to join as a facility (admin must approve)
export function RequestFacility({ onDone }: { onDone: () => void }) {
  const blank = {
    name: "",
    npi: "",
    facility_type: "physician_office",
    state: "ME",
    timezone: "America/New_York",
    staff_display_name: "",
    username: "",
    password: "",
    requester_name: "",
    mac_name: "Northeast MAC",
    effective_date: today(),
  };
  const [f, setF] = useState(blank);
  const [partA, setPartA] = useState({ on: false, id: "" });
  const [partB, setPartB] = useState({ on: true, id: "" });
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const errs = fieldErrors(error);
  const set = (k: keyof typeof blank) => (v: string) => setF({ ...f, [k]: v });
  const needsIds = (partA.on && !partA.id) || (partB.on && !partB.id) || (!partA.on && !partB.on);
  const submit = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const enrollments = (
        [
          ["A", partA],
          ["B", partB],
        ] as const
      )
        .filter(([, p]) => p.on)
        .map(([part, p]) => ({
          part_type: part,
          mac_name: f.mac_name,
          medicare_id: p.id,
          effective_date: f.effective_date,
          end_date: null,
        }));
      await api("/v1/public/facility-requests", {
        method: "POST",
        body: {
          name: f.name,
          npi: f.npi,
          facility_type: f.facility_type,
          state: f.state,
          timezone: f.timezone,
          staff_display_name: f.staff_display_name,
          username: f.username,
          password: f.password,
          requester_name: f.requester_name || null,
          enrollments,
        },
      });
      setSent(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (sent) {
    return (
      <Card title="Request received" icon={<BadgeCheck size={17} />}>
        <div className="stack">
          <div className="ok">
            Thank you. <strong>{f.name}</strong> is now waiting for the plan's operations team. Nothing is set up until
            an admin approves it; after that, <strong>{f.staff_display_name}</strong> can sign in with the username{" "}
            <code>{f.username}</code> and the password you chose.
          </div>
          <div className="form-actions">
            <button className="primary" onClick={onDone}>
              Back to facilities
            </button>
          </div>
        </div>
      </Card>
    );
  }
  return (
    <Card title="Request a new facility" icon={<Building2 size={17} />}>
      <div className="stack">
        <div className="note">
          A new facility needs the <strong>admin's permission</strong>. Submit its details and Medicare enrollment; an
          admin reviews them in the admin portal. You can sign in once it is approved.
        </div>
        <Field label="Facility name" error={errs.name}>
          <input
            value={f.name}
            onChange={(e) => set("name")(e.target.value)}
            placeholder="e.g. Maple Grove Orthopedics"
          />
        </Field>
        <NpiField value={f.npi} onChange={set("npi")} lead="1" error={errs.npi} />
        <div className="row">
          <Field label="Type" error={errs.facility_type}>
            <select value={f.facility_type} onChange={(e) => set("facility_type")(e.target.value)}>
              {FACILITY_TYPES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>
          <Field label="State" error={errs.state}>
            <select value={f.state} onChange={(e) => set("state")(e.target.value)}>
              {STATES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="Time zone" error={errs.timezone}>
            <select value={f.timezone} onChange={(e) => set("timezone")(e.target.value)}>
              {ZONES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="row">
          <Field label="First staff member" error={errs.staff_display_name} hint="Who will sign in first.">
            <input
              value={f.staff_display_name}
              onChange={(e) => set("staff_display_name")(e.target.value)}
              placeholder="e.g. Maple front desk"
            />
          </Field>
          <Field label="Prior-authorization contact (optional)" error={errs.requester_name}>
            <input
              value={f.requester_name}
              onChange={(e) => set("requester_name")(e.target.value)}
              placeholder="e.g. Rita Voss"
            />
          </Field>
        </div>
        <div className="row">
          <Field label="Username" error={errs.username} hint="Lower-case letters, digits, dot, dash.">
            <input
              autoComplete="off"
              value={f.username}
              onChange={(e) => set("username")(e.target.value)}
              placeholder="e.g. maple.frontdesk"
            />
          </Field>
          <Field label="Password" error={errs.password} hint="8+ characters with a letter and a digit.">
            <input
              type="password"
              autoComplete="new-password"
              value={f.password}
              onChange={(e) => set("password")(e.target.value)}
            />
          </Field>
        </div>
        <div>
          <div className="sublabel" style={{ marginBottom: 8 }}>
            Medicare enrollment details (the admin verifies them)
          </div>
          <div className="stack" style={{ gap: 10 }}>
            {(
              [
                ["A", partA, setPartA],
                ["B", partB, setPartB],
              ] as const
            ).map(([part, v, setV]) => (
              <div key={part} className="row" style={{ alignItems: "center" }}>
                <label className="check fixed" style={{ minWidth: 90 }}>
                  <input type="checkbox" checked={v.on} onChange={(e) => setV({ ...v, on: e.target.checked })} />
                  Part {part}
                </label>
                <input
                  disabled={!v.on}
                  placeholder="Medicare ID"
                  value={v.id}
                  onChange={(e) => setV({ ...v, id: e.target.value })}
                />
              </div>
            ))}
            <div className="row">
              <Field label="MAC">
                <input value={f.mac_name} onChange={(e) => set("mac_name")(e.target.value)} />
              </Field>
              <Field label="Effective from">
                <input type="date" value={f.effective_date} onChange={(e) => set("effective_date")(e.target.value)} />
              </Field>
            </div>
          </div>
        </div>
        {!Object.keys(errs).length && <ErrorBox error={error} />}
        <div className="form-actions">
          <button
            className="primary"
            disabled={busy || !f.name || !f.npi || !f.staff_display_name || !f.username || !f.password || needsIds}
            onClick={submit}
          >
            <Building2 size={16} />
            Send request for approval
          </button>
        </div>
      </div>
    </Card>
  );
}
