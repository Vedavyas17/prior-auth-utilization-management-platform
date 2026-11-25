// Admin Registry tab: facility requests, physician approvals, facilities, physicians, verification, activity.

import {
  Building2,
  CheckCircle2,
  ClipboardCheck,
  History,
  ShieldAlert,
  Stethoscope,
  Users,
  XCircle,
} from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import {
  type FacilityReg,
  type FacilityRequest,
  type Page,
  type PhysicianReg,
  type RegistryEvent,
  type VerificationQueue,
} from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card, Empty, Field, SubTabs, useToast } from "../../components/ui";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { typeLabel } from "../../lib/format";
import { FacilityDetailCard } from "./AdminDetails";
import { AddPerson, CoverageForm, EnrollmentForm, RegisterProvider } from "./AdminForms";
import { PartBadges } from "./shared";

// ================================================================= admin: the registry area
export type Section = "requests" | "approvals" | "providers" | "physicians" | "verify" | "activity";

export function AdminRegistry() {
  const [section, setSection] = useState<Section>("requests");
  const [q, setQ] = useState("");
  const facilities = useLoad(() => api<Page<FacilityReg>>("/v1/admin/facilities?limit=200"));
  const physicians = useLoad(() => api<PhysicianReg[]>(`/v1/admin/physicians?q=${encodeURIComponent(q)}`), [q]);
  const queue = useLoad(() => api<VerificationQueue>("/v1/admin/verification-queue"));
  const events = useLoad(() => api<RegistryEvent[]>("/v1/admin/registry-events?limit=40"));
  const [enrolFor, setEnrolFor] = useState<{ type: "facility" | "physician"; id: string; name: string }>();
  const [coverFor, setCoverFor] = useState<{ id: string; name: string }>();
  const [openFacility, setOpenFacility] = useState<string>();
  const [rejecting, setRejecting] = useState<string>();
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<unknown>();
  const toast = useToast();
  const refresh = () => {
    facilities.reload();
    physicians.reload();
    queue.reload();
    events.reload();
    setEnrolFor(undefined);
    setCoverFor(undefined);
  };
  useRefreshOnFocus(refresh);
  const approvals = queue.data?.physician_approvals ?? [];
  const requests = queue.data?.facility_requests ?? [];
  const pending =
    (queue.data?.facilities.length ?? 0) + (queue.data?.physicians.length ?? 0) + (queue.data?.members.length ?? 0);
  const facs = facilities.data?.items ?? [];

  const decidePhysician = async (a: { facility_id: string; physician: PhysicianReg }, approve: boolean) => {
    setActionError(undefined);
    try {
      await api(
        `/v1/admin/facilities/${a.facility_id}/physicians/${a.physician.id}/${approve ? "approve" : "reject"}`,
        { method: "POST", body: approve ? undefined : { reason } },
      );
      toast(
        approve
          ? `${a.physician.name} approved. Their Medicare enrollment is now verified and they can be used on cases.`
          : `${a.physician.name} rejected.`,
      );
      setRejecting(undefined);
      setReason("");
      refresh();
    } catch (e) {
      setActionError(e);
    }
  };
  const decideFacility = async (r: FacilityRequest, approve: boolean) => {
    setActionError(undefined);
    try {
      await api(`/v1/admin/facility-requests/${r.id}/${approve ? "approve" : "reject"}`, {
        method: "POST",
        body: approve ? undefined : { reason },
      });
      toast(
        approve
          ? `${r.name} approved. ${r.staff_display_name} can now sign in as "${r.username}".`
          : `${r.name} rejected.`,
      );
      setRejecting(undefined);
      setReason("");
      refresh();
    } catch (e) {
      setActionError(e);
    }
  };
  const rejectBox = (run: () => void) => (
    <div className="row" style={{ alignItems: "flex-end" }}>
      <Field label="Reason (recorded)">
        <input
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="e.g. Medicare ID does not match"
        />
      </Field>
      <button className="btn danger fixed" disabled={reason.trim().length < 3} onClick={run}>
        Confirm rejection
      </button>
      <button
        className="btn fixed"
        onClick={() => {
          setRejecting(undefined);
          setReason("");
        }}
      >
        Cancel
      </button>
    </div>
  );

  return (
    <div className="stack" style={{ gap: 18 }}>
      <SubTabs
        value={section}
        onChange={(s) => {
          setSection(s);
          setQ("");
          setActionError(undefined);
        }}
        items={[
          { id: "requests", label: "Facility requests", icon: <Building2 size={15} />, count: requests.length },
          { id: "approvals", label: "Physician approvals", icon: <CheckCircle2 size={15} />, count: approvals.length },
          { id: "providers", label: "Facilities", icon: <Building2 size={15} /> },
          { id: "physicians", label: "Physicians", icon: <Stethoscope size={15} /> },
          { id: "verify", label: "Needs verification", icon: <ShieldAlert size={15} />, count: pending },
          { id: "activity", label: "Activity", icon: <History size={15} /> },
        ]}
      />
      {enrolFor && (
        <EnrollmentForm ownerType={enrolFor.type} ownerId={enrolFor.id} ownerName={enrolFor.name} onDone={refresh} />
      )}
      {coverFor && <CoverageForm memberId={coverFor.id} memberName={coverFor.name} onDone={refresh} />}

      {section === "requests" &&
        (requests.length === 0 ? (
          <Card>
            <Empty icon={<ClipboardCheck size={22} />} title="No facility requests waiting">
              A facility that asks to join from the provider portal appears here. Nothing exists for it until you
              approve.
            </Empty>
          </Card>
        ) : (
          <div className="stack">
            <div className="note">
              Someone asked to join as a facility. <strong>Approving</strong> creates the facility, its first staff
              sign-in and the Medicare enrollments they submitted.
            </div>
            <ErrorBox error={actionError} />
            {requests.map((r) => (
              <Card
                key={r.id}
                title={r.name}
                icon={<Building2 size={17} />}
                sub={`NPI ${r.npi} · ${typeLabel(r.facility_type)} · ${r.state} · ${r.timezone} · first login: ${r.staff_display_name}${r.requester_name ? ` · contact: ${r.requester_name}` : ""}`}
              >
                <div className="stack">
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Part</th>
                          <th>Medicare ID</th>
                          <th>MAC</th>
                          <th>Effective</th>
                        </tr>
                      </thead>
                      <tbody>
                        {r.enrollments.map((e) => (
                          <tr key={e.part_type}>
                            <td>Part {e.part_type}</td>
                            <td className="mono">{e.medicare_id}</td>
                            <td>{e.mac_name}</td>
                            <td>{e.effective_date}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {rejecting === r.id ? (
                    rejectBox(() => decideFacility(r, false))
                  ) : (
                    <div className="form-actions">
                      <button className="primary" onClick={() => decideFacility(r, true)}>
                        <CheckCircle2 size={16} />
                        Approve facility
                      </button>
                      <button className="btn" onClick={() => setRejecting(r.id)}>
                        <XCircle size={16} />
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        ))}

      {section === "approvals" &&
        (approvals.length === 0 ? (
          <Card>
            <Empty icon={<ClipboardCheck size={22} />} title="No physician requests waiting">
              When a facility adds a physician and approves the request, it appears here for your final approval.
            </Empty>
          </Card>
        ) : (
          <div className="stack">
            <div className="note">
              These requests were added by facility staff and already <strong>approved by the facility</strong>.
              Approving also approves the Medicare enrollment details they submitted, which is what makes the physician
              usable on a case.
            </div>
            <ErrorBox error={actionError} />
            {approvals.map((a) => (
              <Card
                key={a.physician.id + a.facility_id}
                title={`${a.physician.name} · ${a.facility_name}`}
                icon={<Stethoscope size={17} />}
                sub={`NPI ${a.physician.npi} · requested by ${a.requested_by ?? "?"} · approved by facility: ${a.facility_approved_by ?? "?"}`}
              >
                <div className="stack">
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Part</th>
                          <th>Medicare ID</th>
                          <th>MAC</th>
                          <th>Effective</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {a.physician.enrollments.map((e) => (
                          <tr key={e.id}>
                            <td>Part {e.part_type}</td>
                            <td className="mono">{e.medicare_id}</td>
                            <td>{e.mac_name}</td>
                            <td>{e.effective_date}</td>
                            <td>
                              <span className="badge warn">{e.status}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="muted">
                    {a.physician.specialty ?? "No specialty"} · {a.physician.state} · fax{" "}
                    {a.physician.fax_number ?? "none"}
                  </div>
                  {rejecting === a.physician.id ? (
                    rejectBox(() => decidePhysician(a, false))
                  ) : (
                    <div className="form-actions">
                      <button className="primary" onClick={() => decidePhysician(a, true)}>
                        <CheckCircle2 size={16} />
                        Approve physician
                      </button>
                      <button className="btn" onClick={() => setRejecting(a.physician.id)}>
                        <XCircle size={16} />
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        ))}

      {section === "providers" && (
        <div className="stack">
          <Card
            flush
            title="Facilities"
            icon={<Building2 size={17} />}
            sub={`${facilities.data?.total ?? 0} approved. Click one to see everything about it.`}
          >
            <ErrorBox error={facilities.error} />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Facility</th>
                    <th>NPI</th>
                    <th>Medicare</th>
                    <th>People</th>
                  </tr>
                </thead>
                <tbody>
                  {facs.map((f) => (
                    <tr key={f.id} className="click" onClick={() => setOpenFacility(f.id)}>
                      <td style={{ minWidth: 220 }}>
                        <strong>{f.name}</strong>
                        <div className="muted">
                          {typeLabel(f.facility_type)} · {f.state}
                        </div>
                        <div className="muted" style={{ fontSize: 12 }}>
                          Login: {f.staff.join(", ") || "none yet"}
                        </div>
                      </td>
                      <td className="mono nowrap">{f.npi}</td>
                      <td>
                        <PartBadges parts={f.parts} verified={f.verified} />
                      </td>
                      <td className="muted nowrap">
                        {f.physician_count} physicians
                        <br />
                        {f.member_count} members
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          {openFacility && (
            <FacilityDetailCard
              id={openFacility}
              onClose={() => setOpenFacility(undefined)}
              onEnrol={(type, id, name) => setEnrolFor({ type, id, name })}
            />
          )}
          <RegisterProvider onDone={refresh} />
        </div>
      )}

      {section === "physicians" && (
        <div className="split">
          <div className="stack">
            <div style={{ maxWidth: 360 }}>
              <input placeholder="Search by name or NPI" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Card
              flush
              title="Physicians"
              icon={<Stethoscope size={17} />}
              sub={`${physicians.data?.length ?? 0} shown`}
            >
              <ErrorBox error={physicians.error} />
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Physician</th>
                      <th>NPI</th>
                      <th>Practises at</th>
                      <th>Medicare</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {physicians.data?.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <strong>{p.name}</strong>
                          <div className="muted">
                            {p.specialty ?? "—"} · {p.state}
                          </div>
                        </td>
                        <td className="mono">{p.npi}</td>
                        <td>{p.facilities.join(", ") || <span className="muted">no facility</span>}</td>
                        <td>
                          <PartBadges parts={p.parts} verified={p.verified} />
                          {p.enrollments
                            .filter((e) => !e.in_force)
                            .map((e) => (
                              <div key={e.id} className="muted" style={{ fontSize: 12 }}>
                                Part {e.part_type}: {e.status}
                                {e.end_date ? ` (ended ${e.end_date})` : ""}
                              </div>
                            ))}
                        </td>
                        <td>
                          <button
                            className="btn small nowrap"
                            onClick={() => setEnrolFor({ type: "physician", id: p.id, name: p.name })}
                          >
                            + Enrollment
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
          <AddPerson kind="physician" facilities={facs} onDone={refresh} />
        </div>
      )}

      {section === "verify" &&
        (pending === 0 ? (
          <Card>
            <Empty icon={<ClipboardCheck size={22} />} title="Everything is verified">
              No facility, physician or member is waiting for enrollment or coverage.
            </Empty>
          </Card>
        ) : (
          <div className="stack">
            <div className="note">
              Approved physicians or facilities with no approved Medicare enrollment in force, and members with no
              coverage in force. (Requests still moving through approval are under Facility requests and Physician
              approvals.)
            </div>
            {(queue.data?.physicians.length ?? 0) > 0 && (
              <Card flush title="Physicians without an approved enrollment" icon={<Stethoscope size={17} />}>
                <table>
                  <thead>
                    <tr>
                      <th>Physician</th>
                      <th>NPI</th>
                      <th>Practises at</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {queue.data!.physicians.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <strong>{p.name}</strong>
                        </td>
                        <td className="mono">{p.npi}</td>
                        <td>{p.facilities.join(", ")}</td>
                        <td>
                          <button
                            className="btn small nowrap"
                            onClick={() => setEnrolFor({ type: "physician", id: p.id, name: p.name })}
                          >
                            Record enrollment
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
            {(queue.data?.members.length ?? 0) > 0 && (
              <Card flush title="Members without coverage" icon={<Users size={17} />}>
                <table>
                  <thead>
                    <tr>
                      <th>Member</th>
                      <th>Facilities</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {queue.data!.members.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <strong>{m.name}</strong>
                          <div className="mono muted">{m.member_number}</div>
                        </td>
                        <td>{m.facilities.join(", ")}</td>
                        <td>
                          <button className="btn small nowrap" onClick={() => setCoverFor({ id: m.id, name: m.name })}>
                            Record coverage
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
            {(queue.data?.facilities.length ?? 0) > 0 && (
              <Card flush title="Facilities without an approved enrollment" icon={<Building2 size={17} />}>
                <table>
                  <thead>
                    <tr>
                      <th>Facility</th>
                      <th>NPI</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {queue.data!.facilities.map((f) => (
                      <tr key={f.id}>
                        <td>
                          <strong>{f.name}</strong>
                        </td>
                        <td className="mono">{f.npi}</td>
                        <td>
                          <button
                            className="btn small nowrap"
                            onClick={() => setEnrolFor({ type: "facility", id: f.id, name: f.name })}
                          >
                            Record enrollment
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </div>
        ))}

      {section === "activity" && (
        <Card
          flush
          title="Registry activity"
          icon={<History size={17} />}
          sub="who changed what, newest first (append-only)"
        >
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Who</th>
                  <th>What</th>
                  <th>Facility</th>
                </tr>
              </thead>
              <tbody>
                {events.data?.map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap">{new Date(e.occurred_at).toLocaleString()}</td>
                    <td>
                      <strong>{e.actor_name}</strong> <span className="muted">({e.actor_role.replace("_", " ")})</span>
                    </td>
                    <td>{e.action.replace(/_/g, " ")}</td>
                    <td>{e.facility_name ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
