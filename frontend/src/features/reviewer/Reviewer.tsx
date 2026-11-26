// Reviewer portal: my cases, the queue, and every case (read-only unless it is assigned to you).

import { Eye, Inbox, ListChecks } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type Case, type Page } from "../../api/types";
import { CaseFilters, CaseTable, type Option } from "../../components/CaseTable";
import { ErrorBox } from "../../components/feedback";
import { Card, PageHead, Tabs } from "../../components/ui";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { queryString } from "../../lib/format";
import { ReviewerCaseDetail } from "./ReviewerCaseDetail";

export function Reviewer({ meId }: { meId: string }) {
  const [tab, setTab] = useState<"mine" | "queue" | "all">("mine");
  const [f, setF] = useState({ q: "", physician: "", facility: "", status: "" });
  const qs = queryString({
    physician_id: f.physician,
    facility_id: f.facility,
    q: f.q,
    ...(tab === "queue" ? {} : { status: f.status }),
  });
  const queue = useLoad(() => api<Page<Case>>(`/v1/reviewer/queue${qs}`), [qs]);
  const mine = useLoad(() => api<Page<Case>>(`/v1/reviewer/cases${qs}`), [qs]);
  const everyone = useLoad(() => api<Page<Case>>(`/v1/reviewer/cases${qs}${qs ? "&" : "?"}scope=all`), [qs]);
  const opts = useLoad(() => api<{ physicians: Option[]; facilities: Option[] }>("/v1/reviewer/filters"));
  const [open, setOpen] = useState<Case>();
  const [error, setError] = useState<unknown>();
  const [gone, setGone] = useState(false);
  const reload = () => {
    queue.reload();
    mine.reload();
    everyone.reload();
    opts.reload();
  };
  useRefreshOnFocus(reload);
  const load = (c: Case) => api<Case>(`/v1/reviewer/cases/${c.id}`).then(setOpen).catch(setError);

  return (
    <>
      <PageHead
        title="Case review"
        subtitle="Cases assigned to you, the queue of unassigned cases, and every case. You can view any case, but only the reviewer it is assigned to can decide it."
      />
      {open ? (
        <ReviewerCaseDetail
          key={open.id + open.status + (open.assigned_reviewer_id ?? "")}
          c={open}
          meId={meId}
          onBack={() => {
            setOpen(undefined);
            reload();
          }}
          onChanged={(c) => {
            setGone(false);
            reload();
            if (c) setOpen(c);
            else setOpen(undefined);
          }}
          onGone={() => {
            setOpen(undefined);
            setGone(true);
            reload();
          }}
        />
      ) : (
        <>
          <Tabs
            value={tab}
            onChange={setTab}
            items={[
              { id: "mine", label: "My cases", icon: <ListChecks size={16} />, count: mine.data?.total },
              { id: "queue", label: "Queue", icon: <Inbox size={16} />, count: queue.data?.total },
              { id: "all", label: "All cases", icon: <Eye size={16} />, count: everyone.data?.total },
            ]}
          />
          <Card flush>
            {gone && (
              <div className="hold" style={{ margin: 14 }}>
                That case is no longer available to you. It may have been reassigned or decided by someone else, or the
                data was reset. The lists below have been refreshed.
              </div>
            )}
            <CaseFilters
              physicians={opts.data?.physicians ?? []}
              facilities={opts.data?.facilities}
              status={tab !== "queue"}
              state={f}
              set={(p) => setF({ ...f, ...p })}
            />
            <ErrorBox error={error ?? queue.error ?? mine.error ?? everyone.error} />
            <CaseTable
              items={(tab === "mine" ? mine.data : tab === "queue" ? queue.data : everyone.data)?.items ?? []}
              onPick={load}
              columns={
                tab === "all"
                  ? ["patient", "physician", "reviewer", "due"]
                  : ["patient", "physician", "submitted_by", "due"]
              }
            />
          </Card>
        </>
      )}
    </>
  );
}
