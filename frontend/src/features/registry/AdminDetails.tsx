// Admin drill-downs: one facility, one member.

import { Building2, Users } from "lucide-react";

import { api } from "../../api/client";
import { type FacilityDetail, type MemberDetail } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card } from "../../components/ui";
import { useLoad } from "../../hooks/useLoad";
import { typeLabel } from "../../lib/format";
import { ApprovalBadge, CoverageBadge, PartBadges } from "./shared";

// ================================================================= admin: shared detail cards
export function FacilityDetailCard({
  id,
  onClose,
  onEnrol,
}: {
  id: string;
  onClose: () => void;
  onEnrol: (type: "facility" | "physician", id: string, name: string) => void;
}) {
  const d = useLoad(() => api<FacilityDetail>(`/v1/admin/facilities/${id}`), [id]);
  if (!d.data)
    return (
      <Card title="Loading…">
        <ErrorBox error={d.error} />
      </Card>
    );
  const f = d.data.facility;
  return (
    <Card
      title={f.name}
      icon={<Building2 size={17} />}
      sub={`NPI ${f.npi} · ${typeLabel(f.facility_type)} · ${f.state} · ${d.data.case_count} cases · logins: ${f.staff.join(", ") || "none"}`}
    >
      <div className="stack">
        <div className="row" style={{ alignItems: "center" }}>
          <div>
            <span className="sublabel">Medicare: </span>
            <PartBadges parts={f.parts} verified={f.verified} />
          </div>
          <button className="btn small fixed" onClick={() => onEnrol("facility", f.id, f.name)}>
            + Enrollment
          </button>
          <button className="btn small fixed" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="sublabel">Physicians ({d.data.physicians.length})</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Physician</th>
                <th>NPI</th>
                <th>Status at this facility</th>
                <th>Medicare</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.data.physicians.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="muted">{p.specialty ?? "—"}</div>
                  </td>
                  <td className="mono">{p.npi}</td>
                  <td>
                    <ApprovalBadge p={p} />
                  </td>
                  <td>
                    {p.enrollments.map((e) => (
                      <div key={e.id} className="muted" style={{ fontSize: 12 }}>
                        Part {e.part_type}: {e.status}
                      </div>
                    ))}
                  </td>
                  <td>
                    <button className="btn small nowrap" onClick={() => onEnrol("physician", p.id, p.name)}>
                      + Enrollment
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="sublabel">Members with a case ({d.data.members.length})</div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Member</th>
                <th>Date of birth</th>
                <th>Coverage</th>
                <th>Approved by</th>
              </tr>
            </thead>
            <tbody>
              {d.data.members.map((m) => (
                <tr key={m.id}>
                  <td>
                    <strong>{m.name}</strong>
                    <div className="mono muted">{m.member_number}</div>
                  </td>
                  <td>{m.date_of_birth}</td>
                  <td>
                    <CoverageBadge m={m} />
                  </td>
                  <td className="muted">{m.approved_by ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Card>
  );
}

export function MemberDetailCard({
  id,
  onClose,
  onCover,
}: {
  id: string;
  onClose: () => void;
  onCover: (id: string, name: string) => void;
}) {
  const d = useLoad(() => api<MemberDetail>(`/v1/admin/members/${id}`), [id]);
  if (!d.data)
    return (
      <Card title="Loading…">
        <ErrorBox error={d.error} />
      </Card>
    );
  const m = d.data.member;
  return (
    <Card title={m.name} icon={<Users size={17} />} sub={`${m.member_number} · born ${m.date_of_birth}`}>
      <div className="stack">
        <div className="row" style={{ alignItems: "center" }}>
          <div>
            <CoverageBadge m={m} />
          </div>
          <button className="btn small fixed" onClick={() => onCover(m.id, m.name)}>
            + Coverage
          </button>
          <button className="btn small fixed" onClick={onClose}>
            Close
          </button>
        </div>
        <div className="sublabel">Coverage</div>
        {d.data.coverages.length === 0 ? (
          <div className="muted">None recorded.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Plan</th>
                <th>From</th>
                <th>To</th>
              </tr>
            </thead>
            <tbody>
              {d.data.coverages.map((c, i) => (
                <tr key={i}>
                  <td>{c.plan_name}</td>
                  <td>{c.start_date}</td>
                  <td>{c.end_date ?? "open"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="sublabel">Facilities that have this member</div>
        <table>
          <thead>
            <tr>
              <th>Facility</th>
              <th>Approved by</th>
              <th>When</th>
            </tr>
          </thead>
          <tbody>
            {d.data.facilities.map((f, i) => (
              <tr key={i}>
                <td>{f.facility_name}</td>
                <td>{f.approved_by}</td>
                <td className="muted">{f.approved_at ? new Date(f.approved_at).toLocaleString() : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="sublabel">Cases ({d.data.cases.length})</div>
        {d.data.cases.length === 0 ? (
          <div className="muted">No cases yet.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Case</th>
                <th>Facility</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {d.data.cases.map((c) => (
                <tr key={c.id}>
                  <td className="mono nowrap">
                    {c.case_number}
                    <div className="muted" style={{ fontFamily: "inherit" }}>
                      {c.case_name}
                    </div>
                  </td>
                  <td>{c.facility_name}</td>
                  <td>
                    <span className="badge info">{c.status.replace("_", " ")}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}
