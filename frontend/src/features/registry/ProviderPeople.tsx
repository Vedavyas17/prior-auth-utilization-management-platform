// Provider portal: the facility's own members and physicians.

import { CheckCircle2, Sparkles, Stethoscope, UserPlus, Users } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type MemberReg, type PhysicianReg } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card, Empty, Field, fieldErrors, useToast } from "../../components/ui";
import { STATES } from "../../constants";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { today } from "../../lib/format";
import { CoverageForm } from "./AdminForms";
import { ApprovalBadge, CoverageBadge, NpiField, suggestMemberNumber } from "./shared";

export function ProviderMembers() {
  const list = useLoad(() => api<MemberReg[]>("/v1/provider/members"));
  const docs = useLoad(() => api<PhysicianReg[]>("/v1/provider/physicians"));
  const [coverFor, setCoverFor] = useState<{ id: string; name: string }>();
  useRefreshOnFocus(() => {
    list.reload();
    docs.reload();
  });
  const toast = useToast();
  const blank = {
    member_number: "",
    first_name: "",
    middle_name: "",
    last_name: "",
    date_of_birth: "",
    plan_name: "Oxbridge Medicare Advantage PPO",
    start_date: today(),
    end_date: "",
    approver: "facility",
  };
  const [f, setF] = useState(blank);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const errs = fieldErrors(error);
  const set = (k: keyof typeof blank) => (v: string) => setF({ ...f, [k]: v });
  const approvers = (docs.data ?? []).filter((p) => p.approval_status === "approved");

  const submit = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const body = {
        member_number: f.member_number,
        first_name: f.first_name,
        middle_name: f.middle_name || null,
        last_name: f.last_name,
        date_of_birth: f.date_of_birth,
        coverage: { plan_name: f.plan_name, start_date: f.start_date, end_date: f.end_date || null },
        approved_by: f.approver === "facility" ? { kind: "facility" } : { kind: "physician", physician_id: f.approver },
      };
      const m = await api<MemberReg>("/v1/provider/members", { method: "POST", body });
      toast(`${m.name} was added and approved by ${m.approved_by}. They can be used in a new request now.`);
      setF(blank);
      list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="split">
      {coverFor && (
        <CoverageForm
          memberId={coverFor.id}
          memberName={coverFor.name}
          path={`/v1/provider/members/${coverFor.id}/coverages`}
          onDone={() => {
            setCoverFor(undefined);
            list.reload();
          }}
        />
      )}
      <Card
        flush
        title="Your members"
        icon={<Users size={17} />}
        sub={`${list.data?.length ?? 0} patients linked to your facility`}
      >
        <ErrorBox error={list.error} />
        {list.data?.length === 0 ? (
          <Empty icon={<Users size={22} />} title="No members yet">
            Add your first patient with the form.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>MBI</th>
                  <th>Name</th>
                  <th>Date of birth</th>
                  <th>Coverage</th>
                  <th>Approved by</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {list.data?.map((m) => (
                  <tr key={m.id}>
                    <td className="mono">{m.member_number}</td>
                    <td>
                      <strong>{m.name}</strong>
                    </td>
                    <td>{m.date_of_birth}</td>
                    <td>
                      <CoverageBadge m={m} />
                    </td>
                    <td className="muted">{m.approved_by ?? "—"}</td>
                    <td>
                      {!m.coverage_in_force && (
                        <button className="ghost" onClick={() => setCoverFor({ id: m.id, name: m.name })}>
                          Add coverage
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card title="Add a member" icon={<UserPlus size={17} />}>
        <div className="stack">
          <div className="note">
            Your facility or one of its physicians approves the member, and that is all that is needed: no operations
            approval. The member can be used in a new request straight away.
          </div>
          <Field
            label="MBI"
            error={errs.member_number}
            hint="The member's Medicare Beneficiary Identifier, as printed on their Medicare card."
          >
            <div style={{ display: "flex", gap: 8 }}>
              <input
                value={f.member_number}
                onChange={(e) => set("member_number")(e.target.value)}
                placeholder="e.g. 1EG4TE5MK73"
              />
              <button
                type="button"
                className="btn small fixed"
                onClick={() => set("member_number")(suggestMemberNumber())}
              >
                <Sparkles size={14} />
                Test ID
              </button>
            </div>
          </Field>
          <div className="row">
            <Field label="First name" error={errs.first_name}>
              <input value={f.first_name} onChange={(e) => set("first_name")(e.target.value)} />
            </Field>
            <Field label="Last name" error={errs.last_name}>
              <input value={f.last_name} onChange={(e) => set("last_name")(e.target.value)} />
            </Field>
          </div>
          <div className="row">
            <Field label="Middle name (optional)" error={errs.middle_name}>
              <input value={f.middle_name} onChange={(e) => set("middle_name")(e.target.value)} />
            </Field>
            <Field label="Date of birth" error={errs.date_of_birth}>
              <input
                type="date"
                value={f.date_of_birth}
                max={today()}
                onChange={(e) => set("date_of_birth")(e.target.value)}
              />
            </Field>
          </div>
          <div className="sublabel">Coverage</div>
          <div className="row">
            <Field label="Plan" error={errs.plan_name}>
              <input value={f.plan_name} onChange={(e) => set("plan_name")(e.target.value)} />
            </Field>
            <Field label="Coverage starts" error={errs.start_date}>
              <input type="date" value={f.start_date} onChange={(e) => set("start_date")(e.target.value)} />
            </Field>
            <Field label="Ends (optional)" error={errs.end_date}>
              <input type="date" value={f.end_date} onChange={(e) => set("end_date")(e.target.value)} />
            </Field>
          </div>
          <Field
            label="Approved by"
            error={errs.approved_by}
            hint="The facility itself, or one of your approved physicians."
          >
            <select value={f.approver} onChange={(e) => set("approver")(e.target.value)}>
              <option value="facility">The facility (me)</option>
              {approvers.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
          {!Object.keys(errs).length && <ErrorBox error={error} />}
          <div className="form-actions">
            <button
              className="primary"
              disabled={busy || !f.member_number || !f.first_name || !f.last_name || !f.date_of_birth || !f.plan_name}
              onClick={submit}
            >
              <UserPlus size={16} />
              Add and approve member
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
}

export function ProviderPhysicians() {
  const list = useLoad(() => api<PhysicianReg[]>("/v1/provider/physicians"));
  useRefreshOnFocus(() => list.reload());
  const toast = useToast();
  const blank = {
    first_name: "",
    last_name: "",
    npi: "",
    specialty: "",
    state: "ME",
    fax_number: "",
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
      const p = await api<PhysicianReg>("/v1/provider/physicians", {
        method: "POST",
        body: {
          first_name: f.first_name,
          last_name: f.last_name,
          npi: f.npi,
          specialty: f.specialty || null,
          state: f.state,
          fax_number: f.fax_number || null,
          enrollments,
        },
      });
      toast(`${p.name} was requested. Approve the request below to send it to operations.`);
      setF(blank);
      setPartA({ on: false, id: "" });
      setPartB({ on: true, id: "" });
      list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const approve = async (p: PhysicianReg) => {
    try {
      await api(`/v1/provider/physicians/${p.id}/approve`, { method: "POST" });
      toast(`${p.name} approved by your facility. Sent to operations for final approval.`);
      list.reload();
    } catch (e) {
      setError(e);
      list.reload();
    }
  };
  const needsPartIds = (partA.on && !partA.id) || (partB.on && !partB.id) || (!partA.on && !partB.on);

  return (
    <div className="split">
      <Card
        flush
        title="Your physicians"
        icon={<Stethoscope size={17} />}
        sub={`${list.data?.length ?? 0} at your facility`}
      >
        <ErrorBox error={list.error} />
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Physician</th>
                <th>NPI</th>
                <th>Specialty</th>
                <th>Fax</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {list.data?.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="muted">{p.state}</div>
                  </td>
                  <td className="mono">{p.npi}</td>
                  <td>{p.specialty ?? "—"}</td>
                  <td className="mono">{p.fax_number ?? <span className="muted">none</span>}</td>
                  <td>
                    <ApprovalBadge p={p} />
                    {p.approval_status !== "approved" &&
                      p.approval_status !== "rejected" &&
                      p.enrollments.length > 0 && (
                        <div className="muted" style={{ fontSize: 12 }}>
                          Requested: {p.enrollments.map((e) => `Part ${e.part_type}`).join(" + ")}
                        </div>
                      )}
                    {p.approval_status === "rejected" && (
                      <div className="muted" style={{ fontSize: 12 }}>
                        {p.rejection_reason}
                      </div>
                    )}
                  </td>
                  <td>
                    {p.approval_status === "awaiting_facility" && (
                      <button className="btn small primary nowrap" onClick={() => approve(p)}>
                        <CheckCircle2 size={14} />
                        Approve
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Add a physician" icon={<UserPlus size={17} />}>
        <div className="stack">
          <div className="note">
            <strong>Two approvals:</strong> first your facility approves the request (button in the list), then the
            plan's operations team approves it in the admin portal. Only then can the physician be used in a new
            request.
          </div>
          <div className="row">
            <Field label="First name" error={errs.first_name}>
              <input value={f.first_name} onChange={(e) => set("first_name")(e.target.value)} />
            </Field>
            <Field label="Last name" error={errs.last_name}>
              <input value={f.last_name} onChange={(e) => set("last_name")(e.target.value)} />
            </Field>
          </div>
          <NpiField value={f.npi} onChange={set("npi")} lead="2" error={errs.npi} />
          <div className="row">
            <Field label="Specialty (optional)">
              <input
                value={f.specialty}
                onChange={(e) => set("specialty")(e.target.value)}
                placeholder="e.g. Orthopedic Surgery"
              />
            </Field>
            <Field label="State" error={errs.state}>
              <select value={f.state} onChange={(e) => set("state")(e.target.value)}>
                {STATES.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </Field>
          </div>
          <Field label="Fax number" error={errs.fax_number} hint="Decision letters are faxed here. Optional.">
            <input
              value={f.fax_number}
              onChange={(e) => set("fax_number")(e.target.value)}
              placeholder="207-555-0140"
            />
          </Field>
          <div>
            <div className="sublabel" style={{ marginBottom: 8 }}>
              Medicare enrollment details (operations verifies them)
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
              {(errs.enrollments || errs.medicare_id || errs.part_type || errs.effective_date) && (
                <div className="err">
                  {errs.enrollments ?? errs.medicare_id ?? errs.part_type ?? errs.effective_date}
                </div>
              )}
            </div>
          </div>
          {!Object.keys(errs).length && <ErrorBox error={error} />}
          <div className="form-actions">
            <button
              className="primary"
              disabled={busy || !f.first_name || !f.last_name || !f.npi || needsPartIds}
              onClick={submit}
            >
              <UserPlus size={16} />
              Request physician
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
}
