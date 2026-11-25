// Provider portal: new request, cases, physicians, members.

import { ClipboardPlus, ListChecks, Stethoscope, Users } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type Case, type Page, type ProviderContext } from "../../api/types";
import { Badge } from "../../components/badges";
import { CaseDetailPage } from "../../components/CaseDetail";
import { CaseFilters, CaseTable } from "../../components/CaseTable";
import { ErrorBox } from "../../components/feedback";
import { LetterView } from "../../components/letters";
import { Card, PageHead, Tabs, useToast } from "../../components/ui";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";
import { queryString } from "../../lib/format";
import { ProviderMembers, ProviderPhysicians } from "../registry/ProviderPeople";
import { Wizard } from "./Wizard";

export type Tab = "new" | "cases" | "physicians" | "members";

export function Provider() {
  const [tab, setTab] = useState<Tab>("new");
  const [f, setF] = useState({ q: "", physician: "", facility: "", status: "" });
  const qs = queryString({ physician_id: f.physician, q: f.q });
  const list = useLoad(() => api<Page<Case>>(`/v1/provider/cases${qs}`), [qs]);
  const all = useLoad(() => api<Page<Case>>("/v1/provider/cases?limit=1"));
  const docs = useLoad(() => api<{ id: string; name: string }[]>("/v1/provider/physicians"));
  const ctx = useLoad(() => api<ProviderContext>("/v1/provider/context"));
  const [open, setOpen] = useState<Case>();
  const [created, setCreated] = useState<Case>();
  const toast = useToast();
  useRefreshOnFocus(() => {
    list.reload();
    all.reload();
  });
  return (
    <>
      <PageHead
        title={ctx.data?.facility.name ?? "Prior authorizations"}
        subtitle={
          ctx.data
            ? `NPI ${ctx.data.facility.npi} · ${ctx.data.facility.state} · Medicare ${ctx.data.facility.parts.map((p) => `Part ${p}`).join(" and ") || "enrollment awaiting verification"}`
            : undefined
        }
      />
      <Tabs
        value={tab}
        onChange={(t) => {
          setTab(t);
          if (t !== "cases") setOpen(undefined);
        }}
        items={[
          { id: "new", label: "New request", icon: <ClipboardPlus size={16} /> },
          { id: "cases", label: "Cases", icon: <ListChecks size={16} />, count: all.data?.total },
          { id: "physicians", label: "Physicians", icon: <Stethoscope size={16} /> },
          { id: "members", label: "Members", icon: <Users size={16} /> },
        ]}
      />

      <div hidden={tab !== "new"}>
        <>
          <Wizard
            onGoto={setTab}
            onCreated={(c) => {
              setCreated(c);
              list.reload();
              all.reload();
              toast(`Case ${c.case_number} created`);
            }}
          />
          {created && (
            <div className="ok">
              <div>
                Case <strong>{created.case_number}</strong> created. Status: <Badge v={created.status} />. It is now in
                the review queue.{" "}
                <a
                  href="#cases"
                  onClick={(e) => {
                    e.preventDefault();
                    setOpen(created);
                    setTab("cases");
                  }}
                >
                  View case
                </a>
              </div>
            </div>
          )}
        </>
      </div>

      {tab === "cases" &&
        (open ? (
          <CaseDetailPage c={open} onBack={() => setOpen(undefined)} backLabel="All cases">
            <LetterView
              letter={open.letter}
              title="Letter to your facility (also faxed to the requesting physician)"
              downloadPath={`/v1/provider/cases/${open.id}/letter/download`}
            />
          </CaseDetailPage>
        ) : (
          <Card
            flush
            title="Your facility's cases"
            icon={<ListChecks size={17} />}
            sub={`${list.data?.total ?? 0} shown. Click a case for every detail.`}
          >
            <CaseFilters physicians={docs.data ?? []} state={f} set={(p) => setF({ ...f, ...p })} />
            <ErrorBox error={list.error} />
            <CaseTable items={list.data?.items ?? []} onPick={setOpen} columns={["patient", "physician", "due"]} />
          </Card>
        ))}

      {tab === "physicians" && <ProviderPhysicians />}
      {tab === "members" && <ProviderMembers />}
    </>
  );
}
