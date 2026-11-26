// Admin portal: overview, case folders, letters, registry, members, support.

import {
  Building2,
  Clock,
  FileCheck2,
  Inbox,
  LayoutDashboard,
  LifeBuoy,
  ListChecks,
  Mail,
  Search,
  ShieldCheck,
  UserCog,
  Users,
} from "lucide-react";
import { type ReactNode, useState } from "react";

import { api } from "../../api/client";
import { type Case, type Page } from "../../api/types";
import { CaseTable } from "../../components/CaseTable";
import { ErrorBox } from "../../components/feedback";
import { Card, Empty, PageHead, Stat, SubTabs, Tabs } from "../../components/ui";
import { BUCKET_TITLE } from "../../constants";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { queryString } from "../../lib/format";
import { AdminMembers } from "../registry/AdminMembers";
import { AdminRegistry } from "../registry/AdminRegistry";
import { AdminReviewers } from "../registry/AdminReviewers";
import { AdminCaseDetail } from "./AdminCaseDetail";
import { Deliveries } from "./Deliveries";
import { Support } from "./Support";
import { type Bucket, type Summary, type Workload } from "./types";

export const BUCKETS: [Bucket, string, ReactNode][] = [
  ["unassigned", "Unassigned", <Inbox size={15} />],
  ["open", "Open", <Clock size={15} />],
  ["affirm", "Affirmed", <FileCheck2 size={15} />],
  ["non_affirm", "Non-affirmed", <ShieldCheck size={15} />],
  ["dismissal", "Dismissed", <LifeBuoy size={15} />],
  ["all", "All cases", <ListChecks size={15} />],
];

export type Tab = "overview" | "cases" | "letters" | "registry" | "members" | "reviewers" | "support";

export function Admin() {
  const [tab, setTab] = useState<Tab>("overview");
  const [bucket, setBucket] = useState<Bucket>("unassigned");
  const [pending, setPending] = useState(false);
  const [q, setQ] = useState("");
  const [cpt, setCpt] = useState("");
  const [physician, setPhysician] = useState("");
  const [facility, setFacility] = useState("");
  const shared = queryString({ q, procedure_code: cpt, physician_id: physician, facility_id: facility });
  const qs = queryString({
    limit: "50",
    bucket,
    letters_pending: pending,
    q,
    procedure_code: cpt,
    physician_id: physician,
    facility_id: facility,
  });
  const summary = useLoad(() => api<Summary>(`/v1/admin/cases/summary${shared}`), [shared]);
  const physicianOpts = useLoad(() => api<{ id: string; name: string }[]>("/v1/admin/physicians?limit=200"));
  const facilityOpts = useLoad(() => api<Page<{ id: string; name: string }>>("/v1/admin/facilities?limit=200"));
  const list = useLoad(() => api<Page<Case>>(`/v1/admin/cases${qs}`), [qs]);
  const all = useLoad(() => api<Page<Case>>("/v1/admin/cases?limit=1"));
  const workload = useLoad(() => api<Workload>("/v1/admin/reviewers/workload"));
  const queue = useLoad(() =>
    api<{
      facility_requests: unknown[];
      physician_approvals: unknown[];
      facilities: unknown[];
      physicians: unknown[];
      members: unknown[];
    }>("/v1/admin/verification-queue"),
  );
  const [picked, setPicked] = useState<string>();
  const open = useLoad(() => (picked ? api<Case>(`/v1/admin/cases/${picked}`) : Promise.resolve(undefined)), [picked]);
  const changed = () => {
    list.reload();
    all.reload();
    summary.reload();
    workload.reload();
    open.reload();
    queue.reload();
  };
  useRefreshOnFocus(changed);
  const awaiting = workload.data?.letters_awaiting_release ?? 0;
  const toVerify =
    (queue.data?.facility_requests.length ?? 0) +
    (queue.data?.physician_approvals.length ?? 0) +
    (queue.data?.facilities.length ?? 0) +
    (queue.data?.physicians.length ?? 0) +
    (queue.data?.members.length ?? 0);
  const goCase = (id: string) => {
    setPicked(id);
    setTab("cases");
  };

  return (
    <>
      <PageHead
        title="Operations"
        subtitle="Keep the work moving: assign cases, approve letters, and keep the provider registry verified."
      />
      <Tabs
        value={tab}
        onChange={setTab}
        items={[
          { id: "overview", label: "Overview", icon: <LayoutDashboard size={16} /> },
          { id: "cases", label: "Cases", icon: <ListChecks size={16} />, count: all.data?.total },
          { id: "letters", label: "Letters & faxes", icon: <Mail size={16} />, count: awaiting, alert: true },
          { id: "registry", label: "Registry", icon: <Building2 size={16} />, count: toVerify, alert: true },
          { id: "members", label: "Members", icon: <Users size={16} /> },
          { id: "reviewers", label: "Reviewers", icon: <UserCog size={16} /> },
          { id: "support", label: "Support", icon: <LifeBuoy size={16} /> },
        ]}
      />

      {tab === "overview" && (
        <>
          <div className="grid4">
            <Stat
              icon={<Inbox size={20} />}
              label="Waiting for assignment"
              value={workload.data?.unassigned_in_queue ?? "–"}
              tone="info"
            />
            <Stat
              icon={<Mail size={20} />}
              label="Letters awaiting your approval"
              value={awaiting}
              tone={awaiting ? "warn" : "ok"}
            />
            <Stat
              icon={<ShieldCheck size={20} />}
              label="Registry items to verify"
              value={toVerify}
              tone={toVerify ? "warn" : "ok"}
            />
            <Stat icon={<ListChecks size={20} />} label="Cases in total" value={all.data?.total ?? "–"} />
          </div>
          <div className="grid2">
            <Card flush title="Reviewer workload" icon={<Users size={17} />} sub="open cases per reviewer">
              <table>
                <tbody>
                  {workload.data?.reviewers.map((r) => (
                    <tr key={r.reviewer_id}>
                      <td>
                        <strong>{r.name}</strong>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <span className={`badge ${r.open_cases ? "info" : "neutral"}`}>{r.open_cases} open</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Card flush title="Needs your attention" icon={<Clock size={17} />}>
              {awaiting + toVerify + (workload.data?.unassigned_in_queue ?? 0) === 0 ? (
                <Empty icon={<FileCheck2 size={22} />} title="All caught up" />
              ) : (
                <table>
                  <tbody>
                    <tr
                      className="click"
                      onClick={() => {
                        setBucket("all");
                        setPending(true);
                        setTab("cases");
                      }}
                    >
                      <td>Decision letters ready to send</td>
                      <td style={{ textAlign: "right" }}>
                        <span className="badge warn">{awaiting}</span>
                      </td>
                    </tr>
                    <tr
                      className="click"
                      onClick={() => {
                        setBucket("unassigned");
                        setTab("cases");
                      }}
                    >
                      <td>Cases waiting for a reviewer</td>
                      <td style={{ textAlign: "right" }}>
                        <span className="badge info">{workload.data?.unassigned_in_queue ?? 0}</span>
                      </td>
                    </tr>
                    <tr className="click" onClick={() => setTab("registry")}>
                      <td>Facility / physician approvals and registry items to verify</td>
                      <td style={{ textAlign: "right" }}>
                        <span className="badge warn">{toVerify}</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              )}
            </Card>
          </div>
        </>
      )}

      {tab === "cases" &&
        (open.data && picked ? (
          <AdminCaseDetail
            c={open.data}
            workload={workload.data}
            onChanged={changed}
            onBack={() => setPicked(undefined)}
          />
        ) : (
          <div className="stack" style={{ gap: 14 }}>
            <SubTabs
              value={bucket}
              onChange={setBucket}
              items={BUCKETS.map(([id, label, icon]) => ({ id, label, icon, count: summary.data?.counts[id] }))}
            />
            <Card
              flush
              title={BUCKET_TITLE[bucket]}
              icon={<ListChecks size={17} />}
              sub={`${list.data?.total ?? 0} shown. Click a case for every detail.`}
            >
              <div className="filters">
                <div className="search">
                  <Search size={15} />
                  <input
                    placeholder="Search by case number (PA-1004, 1004 or part of it like 100) or submission ID"
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                  />
                </div>
                <select aria-label="CPT code" value={cpt} onChange={(e) => setCpt(e.target.value)}>
                  <option value="">All CPT codes</option>
                  {summary.data?.procedure_codes.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.code} · {c.description.slice(0, 38)} ({c.cases})
                    </option>
                  ))}
                </select>
                <select aria-label="Physician" value={physician} onChange={(e) => setPhysician(e.target.value)}>
                  <option value="">All physicians</option>
                  {(physicianOpts.data ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <select aria-label="Facility" value={facility} onChange={(e) => setFacility(e.target.value)}>
                  <option value="">All facilities</option>
                  {facilityOpts.data?.items.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                {bucket !== "unassigned" && bucket !== "open" && (
                  <label className="check">
                    <input type="checkbox" checked={pending} onChange={(e) => setPending(e.target.checked)} /> Letters
                    awaiting approval
                  </label>
                )}
                {(q || cpt || physician || facility || pending) && (
                  <button
                    className="btn small"
                    onClick={() => {
                      setQ("");
                      setCpt("");
                      setPhysician("");
                      setFacility("");
                      setPending(false);
                    }}
                  >
                    Clear filters
                  </button>
                )}
              </div>
              <ErrorBox error={list.error} />
              <CaseTable
                items={list.data?.items ?? []}
                onPick={(c) => setPicked(c.id)}
                columns={["patient", "physician", "submitted_by", "reviewer", "letters", "due"]}
              />
            </Card>
          </div>
        ))}

      {tab === "letters" && (
        <>
          {awaiting > 0 && (
            <Card flush title="Decision letters awaiting your approval" icon={<Mail size={17} />}>
              <AwaitingList onPick={goCase} />
            </Card>
          )}
          <Deliveries />
        </>
      )}

      {tab === "registry" && <AdminRegistry />}
      {tab === "members" && <AdminMembers />}
      {tab === "reviewers" && <AdminReviewers />}
      {tab === "support" && <Support />}
    </>
  );
}

export function AwaitingList({ onPick }: { onPick: (id: string) => void }) {
  const list = useLoad(() => api<Page<Case>>("/v1/admin/cases?letters_pending=true&limit=20"));
  return (
    <CaseTable
      items={list.data?.items ?? []}
      onPick={(c) => onPick(c.id)}
      columns={["patient", "submitted_by", "reviewer", "letters"]}
    />
  );
}
