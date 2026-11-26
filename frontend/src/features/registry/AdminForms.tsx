// Admin forms: enrollment, coverage, register a provider, add or link people.

import { BadgeCheck, Building2, Link2, Sparkles, UserPlus } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type FacilityReg, type PhysicianReg } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card, Field, fieldErrors, useToast } from "../../components/ui";
import { FACILITY_TYPES, STATES, ZONES } from "../../constants";
import { today } from "../../lib/format";
import { NpiField, suggestMemberNumber } from "./shared";

// ================================================================= admin: forms
export function EnrollmentForm({
  ownerType,
  ownerId,
  ownerName,
  onDone,
}: {
  ownerType: "facility" | "physician";
  ownerId: string;
  ownerName: string;
  onDone: () => void;
}) {
  const toast = useToast();
  const [f, setF] = useState({
    part_type: "B",
    status: "approved",
    mac_name: "Northeast MAC",
    medicare_id: "",
    effective_date: today(),
    end_date: "",
  });
  const [error, setError] = useState<unknown>();
  const errs = fieldErrors(error);
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v });
  const submit = async () => {
    setError(undefined);
    try {
      await api("/v1/admin/enrollments", {
        method: "POST",
        body: { ...f, end_date: f.end_date || null, owner_type: ownerType, owner_id: ownerId },
      });
      toast(`Part ${f.part_type} enrollment recorded for ${ownerName}`);
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Card title={`Record a Medicare enrollment for ${ownerName}`} icon={<BadgeCheck size={17} />}>
      <div className="stack">
        <div className="row">
          <Field label="Medicare part">
            <select value={f.part_type} onChange={(e) => set("part_type")(e.target.value)}>
              <option value="B">Part B</option>
              <option value="A">Part A</option>
            </select>
          </Field>
          <Field label="Status">
            <select value={f.status} onChange={(e) => set("status")(e.target.value)}>
              <option value="approved">Approved</option>
              <option value="pending">Pending</option>
              <option value="revoked">Revoked</option>
            </select>
          </Field>
          <Field label="MAC" error={errs.mac_name}>
            <input value={f.mac_name} onChange={(e) => set("mac_name")(e.target.value)} />
          </Field>
          <Field label="Medicare ID" error={errs.medicare_id}>
            <input
              value={f.medicare_id}
              onChange={(e) => set("medicare_id")(e.target.value)}
              placeholder="e.g. PB900001"
            />
          </Field>
        </div>
        <div className="row">
          <Field label="Effective from" error={errs.effective_date}>
            <input type="date" value={f.effective_date} onChange={(e) => set("effective_date")(e.target.value)} />
          </Field>
          <Field label="Ends" hint="Leave blank if open-ended" error={errs.end_date}>
            <input type="date" value={f.end_date} onChange={(e) => set("end_date")(e.target.value)} />
          </Field>
        </div>
        {!Object.keys(errs).length && <ErrorBox error={error} />}
        <div className="form-actions">
          <button className="primary" disabled={!f.medicare_id} onClick={submit}>
            Record enrollment
          </button>
          <button className="btn" onClick={onDone}>
            Cancel
          </button>
        </div>
      </div>
    </Card>
  );
}

export function CoverageForm({
  memberId,
  memberName,
  onDone,
  path = `/v1/admin/members/${memberId}/coverages`,
}: {
  memberId: string;
  memberName: string;
  onDone: () => void;
  /** Where to post: admins use their own endpoint, facility staff use `/v1/provider/members/{id}/coverages`. */
  path?: string;
}) {
  const toast = useToast();
  const [f, setF] = useState({ plan_name: "Oxbridge Medicare Advantage PPO", start_date: today(), end_date: "" });
  const [error, setError] = useState<unknown>();
  const errs = fieldErrors(error);
  const submit = async () => {
    setError(undefined);
    try {
      await api(path, {
        method: "POST",
        body: { ...f, end_date: f.end_date || null },
      });
      toast(`Coverage recorded for ${memberName}`);
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Card title={`Record coverage for ${memberName}`} icon={<BadgeCheck size={17} />}>
      <div className="stack">
        <div className="row">
          <Field label="Plan" error={errs.plan_name}>
            <input value={f.plan_name} onChange={(e) => setF({ ...f, plan_name: e.target.value })} />
          </Field>
          <Field label="Coverage starts" error={errs.start_date}>
            <input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} />
          </Field>
          <Field label="Ends" hint="Blank = open-ended" error={errs.end_date}>
            <input type="date" value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} />
          </Field>
        </div>
        {!Object.keys(errs).length && <ErrorBox error={error} />}
        <div className="form-actions">
          <button className="primary" onClick={submit}>
            Record coverage
          </button>
          <button className="btn" onClick={onDone}>
            Cancel
          </button>
        </div>
      </div>
    </Card>
  );
}

export function RegisterProvider({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const blank = {
    name: "",
    npi: "",
    facility_type: "physician_office",
    state: "ME",
    timezone: "America/New_York",
    staff_display_name: "",
    staff_username: "",
    staff_password: "",
    requester_name: "",
    mac_name: "Northeast MAC",
    effective_date: today(),
  };
  const [f, setF] = useState(blank);
  const [partA, setPartA] = useState({ on: false, id: "" });
  const [partB, setPartB] = useState({ on: true, id: "" });
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const errs = fieldErrors(error);
  const set = (k: keyof typeof blank) => (v: string) => setF({ ...f, [k]: v });
  const submit = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const enrollments = [
        ["A", partA],
        ["B", partB],
      ]
        .filter(([, p]) => (p as typeof partA).on)
        .map(([part, p]) => ({
          part_type: part,
          status: "approved",
          mac_name: f.mac_name,
          medicare_id: (p as typeof partA).id || `F${part}${Math.floor(Math.random() * 900000 + 100000)}`,
          effective_date: f.effective_date,
        }));
      const r = await api<FacilityReg & { staff_user_id: string }>("/v1/admin/facilities", {
        method: "POST",
        body: {
          name: f.name,
          npi: f.npi,
          facility_type: f.facility_type,
          state: f.state,
          timezone: f.timezone,
          staff_display_name: f.staff_display_name,
          staff_username: f.staff_username,
          staff_password: f.staff_password,
          enrollments,
          requester: f.requester_name ? { name: f.requester_name, title: "Prior authorization contact" } : null,
        },
      });
      toast(`${r.name} registered. ${f.staff_display_name} can sign in with the username "${f.staff_username}".`);
      setF(blank);
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Register a new provider" icon={<Building2 size={17} />}>
      <div className="stack">
        <Field label="Provider name" error={errs.name}>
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
          <Field label="State">
            <select value={f.state} onChange={(e) => set("state")(e.target.value)}>
              {STATES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Time zone" hint="'Today' for date-of-service rules is judged here." error={errs.timezone}>
          <select value={f.timezone} onChange={(e) => set("timezone")(e.target.value)}>
            {ZONES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label="First staff login"
          error={errs.staff_display_name}
          hint="Creates a provider-office user you can sign in as."
        >
          <input
            value={f.staff_display_name}
            onChange={(e) => set("staff_display_name")(e.target.value)}
            placeholder="e.g. Maple front desk"
          />
        </Field>
        <div className="row">
          <Field label="Username" error={errs.staff_username} hint="Lower-case letters, digits, dot, dash.">
            <input
              autoComplete="off"
              value={f.staff_username}
              onChange={(e) => set("staff_username")(e.target.value)}
              placeholder="e.g. maple.frontdesk"
            />
          </Field>
          <Field label="Password" error={errs.staff_password} hint="8+ characters with a letter and a digit.">
            <input
              type="password"
              autoComplete="new-password"
              value={f.staff_password}
              onChange={(e) => set("staff_password")(e.target.value)}
            />
          </Field>
        </div>
        <Field label="Requester contact" hint="Optional: who appears as 'requested by'." error={errs.name}>
          <input
            value={f.requester_name}
            onChange={(e) => set("requester_name")(e.target.value)}
            placeholder="e.g. Rita Voss"
          />
        </Field>
        <div>
          <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 8 }}>Verified Medicare enrollment</div>
          <div className="stack" style={{ gap: 10 }}>
            {(
              [
                ["A", partA, setPartA],
                ["B", partB, setPartB],
              ] as const
            ).map(([p, v, setV]) => (
              <div key={p} className="row" style={{ alignItems: "center" }}>
                <label className="check fixed" style={{ minWidth: 90 }}>
                  <input type="checkbox" checked={v.on} onChange={(e) => setV({ ...v, on: e.target.checked })} />
                  Part {p}
                </label>
                <input
                  disabled={!v.on}
                  placeholder={`Medicare ID (optional)`}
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
            disabled={busy || !f.name || !f.npi || !f.staff_display_name || !f.staff_username || !f.staff_password}
            onClick={submit}
          >
            <Building2 size={16} />
            Register provider
          </button>
        </div>
      </div>
    </Card>
  );
}

export function AddPerson({
  kind,
  facilities,
  onDone,
}: {
  kind: "physician" | "member";
  facilities: FacilityReg[];
  onDone: () => void;
}) {
  const toast = useToast();
  const [facility, setFacility] = useState("");
  const blankP = {
    first_name: "",
    last_name: "",
    npi: "",
    specialty: "",
    state: "ME",
    fax_number: "",
    part: "B",
    medicare_id: "",
  };
  const blankM = {
    member_number: "",
    first_name: "",
    middle_name: "",
    last_name: "",
    date_of_birth: "",
    plan_name: "Oxbridge Medicare Advantage PPO",
    start_date: today(),
  };
  const [p, setP] = useState(blankP);
  const [m, setM] = useState(blankM);
  const [withVerified, setWithVerified] = useState(true);
  const [linkNpi, setLinkNpi] = useState("");
  const [error, setError] = useState<unknown>();
  const errs = fieldErrors(error);
  const fid = facility || facilities[0]?.id;

  const submit = async () => {
    setError(undefined);
    try {
      if (kind === "physician") {
        const enrollments = withVerified
          ? [
              {
                part_type: p.part,
                status: "approved",
                mac_name: "Northeast MAC",
                medicare_id: p.medicare_id || `P${p.part}${Math.floor(Math.random() * 900000 + 100000)}`,
                effective_date: today(),
              },
            ]
          : [];
        await api(`/v1/admin/facilities/${fid}/physicians`, {
          method: "POST",
          body: {
            first_name: p.first_name,
            last_name: p.last_name,
            npi: p.npi,
            specialty: p.specialty || null,
            state: p.state,
            fax_number: p.fax_number || null,
            enrollments,
          },
        });
        toast(`Dr. ${p.first_name} ${p.last_name} added${withVerified ? " with a verified enrollment" : ""}`);
        setP(blankP);
      } else {
        const coverage = withVerified ? { plan_name: m.plan_name, start_date: m.start_date, end_date: null } : null;
        await api(`/v1/admin/facilities/${fid}/members`, {
          method: "POST",
          body: {
            member_number: m.member_number,
            first_name: m.first_name,
            middle_name: m.middle_name || null,
            last_name: m.last_name,
            date_of_birth: m.date_of_birth,
            coverage,
          },
        });
        toast(`${m.first_name} ${m.last_name} added${withVerified ? " with verified coverage" : ""}`);
        setM(blankM);
      }
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  const link = async () => {
    setError(undefined);
    try {
      const r = await api<PhysicianReg>(`/v1/admin/facilities/${fid}/physicians/link`, {
        method: "POST",
        body: { npi: linkNpi },
      });
      toast(`${r.name} is now part of the facility`);
      setLinkNpi("");
      onDone();
    } catch (e) {
      setError(e);
    }
  };
  return (
    <Card title={kind === "physician" ? "Add a physician" : "Add a member"} icon={<UserPlus size={17} />}>
      <div className="stack">
        <Field label="To facility">
          <select value={fid ?? ""} onChange={(e) => setFacility(e.target.value)}>
            {facilities.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </Field>
        {kind === "physician" ? (
          <>
            <div className="row">
              <Field label="First name" error={errs.first_name}>
                <input value={p.first_name} onChange={(e) => setP({ ...p, first_name: e.target.value })} />
              </Field>
              <Field label="Last name" error={errs.last_name}>
                <input value={p.last_name} onChange={(e) => setP({ ...p, last_name: e.target.value })} />
              </Field>
            </div>
            <NpiField value={p.npi} onChange={(v) => setP({ ...p, npi: v })} lead="2" error={errs.npi} />
            <div className="row">
              <Field label="Specialty (optional)">
                <input value={p.specialty} onChange={(e) => setP({ ...p, specialty: e.target.value })} />
              </Field>
              <Field label="State">
                <select value={p.state} onChange={(e) => setP({ ...p, state: e.target.value })}>
                  {STATES.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </Field>
              <Field label="Fax" error={errs.fax_number}>
                <input value={p.fax_number} onChange={(e) => setP({ ...p, fax_number: e.target.value })} />
              </Field>
            </div>
            <label className="check">
              <input type="checkbox" checked={withVerified} onChange={(e) => setWithVerified(e.target.checked)} />
              Also record a verified Medicare enrollment
            </label>
            {withVerified && (
              <div className="row">
                <Field label="Part">
                  <select value={p.part} onChange={(e) => setP({ ...p, part: e.target.value })}>
                    <option value="B">Part B</option>
                    <option value="A">Part A</option>
                  </select>
                </Field>
                <Field label="Medicare ID" hint="Optional: generated if blank">
                  <input value={p.medicare_id} onChange={(e) => setP({ ...p, medicare_id: e.target.value })} />
                </Field>
              </div>
            )}
          </>
        ) : (
          <>
            <Field label="MBI" error={errs.member_number}>
              <div style={{ display: "flex", gap: 8 }}>
                <input value={m.member_number} onChange={(e) => setM({ ...m, member_number: e.target.value })} />
                <button
                  type="button"
                  className="btn small fixed"
                  onClick={() => setM({ ...m, member_number: suggestMemberNumber() })}
                >
                  <Sparkles size={14} />
                  Test ID
                </button>
              </div>
            </Field>
            <div className="row">
              <Field label="First name" error={errs.first_name}>
                <input value={m.first_name} onChange={(e) => setM({ ...m, first_name: e.target.value })} />
              </Field>
              <Field label="Last name" error={errs.last_name}>
                <input value={m.last_name} onChange={(e) => setM({ ...m, last_name: e.target.value })} />
              </Field>
              <Field label="Date of birth" error={errs.date_of_birth}>
                <input
                  type="date"
                  value={m.date_of_birth}
                  max={today()}
                  onChange={(e) => setM({ ...m, date_of_birth: e.target.value })}
                />
              </Field>
            </div>
            <label className="check">
              <input type="checkbox" checked={withVerified} onChange={(e) => setWithVerified(e.target.checked)} />
              Also record verified coverage (open-ended)
            </label>
            {withVerified && (
              <div className="row">
                <Field label="Plan">
                  <input value={m.plan_name} onChange={(e) => setM({ ...m, plan_name: e.target.value })} />
                </Field>
                <Field label="Starts">
                  <input
                    type="date"
                    value={m.start_date}
                    onChange={(e) => setM({ ...m, start_date: e.target.value })}
                  />
                </Field>
              </div>
            )}
            <div className="muted" style={{ fontSize: 12.5 }}>
              If the MBI already exists with the same name and date of birth, they are linked to this facility instead.
              The member shows in the admin lists once a case exists for them.
            </div>
          </>
        )}
        {!Object.keys(errs).length && <ErrorBox error={error} />}
        <div className="form-actions">
          <button className="primary" disabled={!fid} onClick={submit}>
            <UserPlus size={16} />
            {kind === "physician" ? "Add physician" : "Add or link member"}
          </button>
        </div>
        {kind === "physician" && (
          <>
            <hr className="divider" />
            <div className="row" style={{ alignItems: "flex-end" }}>
              <Field
                label="Or link an existing physician by NPI"
                hint="A physician may practise at several facilities."
              >
                <input value={linkNpi} onChange={(e) => setLinkNpi(e.target.value)} placeholder="NPI" />
              </Field>
              <button className="btn fixed" disabled={!linkNpi || !fid} onClick={link}>
                <Link2 size={15} />
                Link
              </button>
            </div>
          </>
        )}
      </div>
    </Card>
  );
}
