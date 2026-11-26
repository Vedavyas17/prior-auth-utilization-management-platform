// Admin Members tab (replaces the old member portal).

import { Users } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type FacilityReg, type MemberReg, type Page } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card } from "../../components/ui";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { MemberDetailCard } from "./AdminDetails";
import { AddPerson, CoverageForm } from "./AdminForms";
import { CoverageBadge } from "./shared";

// ================================================================= admin: all members (replaces the member portal)
export function AdminMembers() {
  const [q, setQ] = useState("");
  const members = useLoad(() => api<MemberReg[]>(`/v1/admin/members?q=${encodeURIComponent(q)}`), [q]);
  const facilities = useLoad(() => api<Page<FacilityReg>>("/v1/admin/facilities?limit=200"));
  const [open, setOpen] = useState<string>();
  const [coverFor, setCoverFor] = useState<{ id: string; name: string }>();
  const refresh = () => {
    members.reload();
    facilities.reload();
    setCoverFor(undefined);
  };
  useRefreshOnFocus(refresh);
  return (
    <div className="stack" style={{ gap: 18 }}>
      {coverFor && <CoverageForm memberId={coverFor.id} memberName={coverFor.name} onDone={refresh} />}
      <div className="split">
        <div className="stack">
          <div style={{ maxWidth: 360 }}>
            <input placeholder="Search by name or MBI" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Card
            flush
            title="Members with a case"
            icon={<Users size={17} />}
            sub={`${members.data?.length ?? 0} shown. A member appears here once a case exists for them.`}
          >
            <ErrorBox error={members.error} />
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Date of birth</th>
                    <th>Facilities</th>
                    <th>Coverage</th>
                  </tr>
                </thead>
                <tbody>
                  {members.data?.map((m) => (
                    <tr key={m.id} className="click" onClick={() => setOpen(m.id)}>
                      <td>
                        <strong>{m.name}</strong>
                        <div className="mono muted">{m.member_number}</div>
                      </td>
                      <td>{m.date_of_birth}</td>
                      <td>{m.facilities.join(", ") || <span className="muted">none</span>}</td>
                      <td>
                        <CoverageBadge m={m} />
                        {m.plan_name && (
                          <div className="muted" style={{ fontSize: 12 }}>
                            {m.plan_name}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          {open && (
            <MemberDetailCard
              id={open}
              onClose={() => setOpen(undefined)}
              onCover={(id, name) => setCoverFor({ id, name })}
            />
          )}
        </div>
        <AddPerson kind="member" facilities={facilities.data?.items ?? []} onDone={refresh} />
      </div>
    </div>
  );
}
