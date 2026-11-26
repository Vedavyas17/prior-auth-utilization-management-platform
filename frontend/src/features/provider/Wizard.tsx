// The four-step prior-authorization request wizard.

import { Check, ClipboardPlus } from "lucide-react";
import { Fragment, useEffect, useState } from "react";

import { api } from "../../api/client";
import {
  type Case,
  type Code,
  type ErrorDetail,
  type MemberElig,
  type ProviderContext,
  type ProviderElig,
  type ResubmissionLookup,
} from "../../api/types";
import { OkBadge } from "../../components/badges";
import { ErrorBox, Reasons } from "../../components/feedback";
import { PARTS, PLACES_BY_PART, PRIORITY_OPTIONS, STEPS } from "../../constants";
import { useLoad } from "../../hooks/useLoad";
import { addMonths, todayIn } from "../../lib/format";

export function EntityCard({ title, e }: { title: string; e: ProviderElig["facility"] }) {
  return (
    <div className={`entity ${e.eligible ? "good" : "bad"}`}>
      <div className="entity-head">
        <strong>{title}</strong> <OkBadge ok={e.eligible} />
      </div>
      <div className="name">
        {e.name ?? "—"}{" "}
        <span className="muted" style={{ fontWeight: 400 }}>
          NPI {e.npi}
        </span>
      </div>
      {e.enrollment && (
        <div className="muted">
          Part {e.enrollment.part_type} · {e.enrollment.mac_name} · {e.enrollment.medicare_id} ·{" "}
          {e.enrollment.effective_date}
          {e.enrollment.end_date ? ` → ${e.enrollment.end_date}` : " → open"}
        </div>
      )}
      <Reasons items={e.reasons} />
    </div>
  );
}

export function CodePicker({
  label,
  kind,
  value,
  onChange,
}: {
  label: string;
  kind: "procedure" | "diagnosis";
  value: string;
  onChange: (v: string) => void;
}) {
  const [options, setOptions] = useState<Code[]>([]);
  const id = `${kind}-${label}`.replace(/\W/g, "");
  const search = (q: string) => {
    onChange(q);
    api<Code[]>(`/v1/provider/reference/${kind}-codes?q=${encodeURIComponent(q)}`)
      .then(setOptions)
      .catch(() => setOptions([]));
  };
  return (
    <label>
      {label}
      <input
        list={id}
        value={value}
        onChange={(e) => search(e.target.value)}
        onFocus={() => options.length || search(value)}
      />
      <datalist id={id}>
        {options.map((o) => (
          <option key={o.code} value={o.code}>
            {o.description}
          </option>
        ))}
      </datalist>
    </label>
  );
}

export function Wizard({
  onCreated,
  onGoto,
}: {
  onCreated: (c: Case) => void;
  onGoto: (t: "physicians" | "members") => void;
}) {
  const ctx = useLoad(() => api<ProviderContext>("/v1/provider/context"));
  const [step, setStep] = useState(0);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);

  // step 1
  const [requestType, setRequestType] = useState<"Initial" | "Resubmission">("Initial");
  const [utn, setUtn] = useState("");
  const [lookup, setLookup] = useState<{ utn: string; result: ResubmissionLookup }>();
  const [facilityNpi, setFacilityNpi] = useState("");
  const [physicianNpi, setPhysicianNpi] = useState("");
  const [part, setPart] = useState("B");
  const [place, setPlace] = useState("physician_office");
  const [dosInput, setDosInput] = useState("");
  const [provChecked, setProvChecked] = useState<{ key: string; result: ProviderElig }>();
  // step 2
  const [m, setM] = useState({ member_number: "", first_name: "", last_name: "", date_of_birth: "" });
  const [memChecked, setMemChecked] = useState<{ key: string; result: MemberElig }>();
  // step 3
  const [dx, setDx] = useState("");
  const [primary, setPrimary] = useState({ code: "", units: "1" });
  const [extra, setExtra] = useState<{ code: string; units: string }[]>([]);
  const [requester, setRequester] = useState("");
  const [note, setNote] = useState("");
  const [priority, setPriority] = useState("standard");
  const [endDate, setEndDate] = useState("");
  // step 4
  const [file, setFile] = useState<File>();

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await fn();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const units = (u: string) => (u === "" || isNaN(Number(u)) ? u : Number(u));
  const fNpi = facilityNpi || ctx.data?.facility.npi || "";

  // Date of service: today (facility time zone) up to 12 months ahead. The picker enforces it; the server re-checks.
  const tz = ctx.data?.facility.timezone ?? "UTC";
  const today = todayIn(tz);
  const maxDos = addMonths(today, 12);
  const isResub = requestType === "Resubmission";
  const found = isResub && lookup?.utn === utn.trim() ? lookup.result : undefined; // the lookup for the UTN now typed
  // A resubmission's date of service starts the day after the challenged case was created (pre-filled, any later date).
  const earliest = found ? found.earliest_date_of_service : isResub ? undefined : today;
  const dos = dosInput || earliest || today;
  const dosProblem =
    !isResub && dos < today
      ? `Back dates are not allowed. Today at your facility is ${today}; choose today or later.`
      : isResub && found && dos < found.earliest_date_of_service
        ? `A resubmission cannot be dated before ${found.earliest_date_of_service}, the day after the challenged case was created.`
        : dos > maxDos
          ? `Too far ahead. The latest allowed date is ${maxDos} (12 months).`
          : undefined;

  // A check is only valid for exactly the details it was run with. Edit anything and the result is stale: re-check.
  const previousUtn = isResub ? utn.trim() : undefined;
  const provKey = JSON.stringify([fNpi.trim(), physicianNpi.trim(), part, place, dos, previousUtn]);
  const prov = provChecked?.key === provKey ? provChecked.result : undefined;
  const provStale = !!provChecked && !prov;
  const memKey = JSON.stringify([
    m.member_number.trim(),
    m.first_name.trim(),
    m.last_name.trim(),
    m.date_of_birth,
    prov?.date_of_service,
    previousUtn,
  ]);
  const mem = memChecked?.key === memKey ? memChecked.result : undefined;
  const memStale = !!memChecked && !mem;

  // Step 3: the diagnosis list follows the primary CPT, and duplicate cases are caught before the final submit.
  const primaryCode = primary.code.trim().toUpperCase();
  const [dxOptions, setDxOptions] = useState<Code[]>();
  const [dup, setDup] = useState<ErrorDetail[]>();
  const [dupBusy, setDupBusy] = useState(false);

  useEffect(() => {
    if (primaryCode.length < 5) {
      // Clearing dependent options when the primary code is cleared: a deliberate reset-on-input-change.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setDxOptions(undefined);
      setDx("");
      return;
    }
    let live = true;
    api<Code[]>(`/v1/provider/reference/diagnosis-codes?procedure_code=${encodeURIComponent(primaryCode)}`)
      .then((o) => {
        if (live) {
          setDxOptions(o);
          setDx((cur) => (o.some((x) => x.code === cur) ? cur : ""));
        }
      })
      .catch(() => live && setDxOptions([]));
    return () => {
      live = false;
    };
  }, [primaryCode]);

  const allCodes = [primaryCode, ...extra.map((x) => x.code.trim().toUpperCase())].filter((c) => c.length >= 5);
  const codesKey = JSON.stringify(allCodes);
  useEffect(() => {
    if (step !== 2 || !prov || !mem || !primaryCode || isResub) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setDup(undefined);
      return;
    }
    let live = true;
    setDupBusy(true);
    const t = setTimeout(() => {
      api<{ ok: boolean; problems: ErrorDetail[] }>("/v1/provider/cases/precheck", {
        method: "POST",
        body: {
          provider_check_id: prov.check_id,
          member_check_id: mem.check_id,
          procedure_codes: allCodes.length ? allCodes : [primaryCode],
        },
      })
        .then((r) => live && setDup(r.problems))
        .catch(() => live && setDup(undefined))
        .finally(() => live && setDupBusy(false));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, prov?.check_id, mem?.check_id, codesKey]);

  const choosePart = (p: string) => {
    setPart(p);
    setPlace(PLACES_BY_PART[p][0][0]);
  };
  const chooseRequestType = (t: "Initial" | "Resubmission") => {
    setRequestType(t);
    setUtn("");
    setLookup(undefined);
    setDosInput("");
    setProvChecked(undefined);
    setMemChecked(undefined);
  };
  const lookUpUtn = () =>
    run(async () => {
      const result = await api<ResubmissionLookup>("/v1/provider/resubmission/lookup", {
        method: "POST",
        body: { utn: utn.trim() },
      });
      setLookup({ utn: utn.trim(), result });
      setDosInput("");
      setPhysicianNpi(result.physician_npi);
      setProvChecked(undefined);
      setMemChecked(undefined);
    });
  const checkProvider = () =>
    run(async () => {
      const result = await api<ProviderElig>("/v1/provider/eligibility/provider", {
        method: "POST",
        body: {
          facility_npi: fNpi.trim(),
          physician_npi: physicianNpi.trim(),
          part_type: part,
          place_of_service: place,
          date_of_service: dos,
          ...(previousUtn ? { previous_utn: previousUtn } : {}),
        },
      });
      setProvChecked({ key: provKey, result });
      setMemChecked(undefined); // a new provider check means the member must be checked again for the same date
    });
  const checkMember = () =>
    run(async () => {
      const result = await api<MemberElig>("/v1/provider/eligibility/member", {
        method: "POST",
        body: { ...m, date_of_service: prov!.date_of_service, ...(previousUtn ? { previous_utn: previousUtn } : {}) },
      });
      setMemChecked({ key: memKey, result });
    });
  const submit = () =>
    run(async () => {
      if (!file) throw new Error("Choose a PDF first.");
      const form = new FormData();
      form.append("file", file);
      const doc = await api<{ id: string }>("/v1/provider/documents", { method: "POST", form });
      const created = await api<Case>("/v1/provider/cases", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: {
          provider_check_id: prov!.check_id,
          member_check_id: mem!.check_id,
          diagnosis_code: dx,
          primary_procedure: { code: primary.code, units: units(primary.units) },
          additional_procedures: extra.filter((x) => x.code).map((x) => ({ code: x.code, units: units(x.units) })),
          requester_id: requester,
          document_id: doc.id,
          clinical_note: note || null,
          priority,
          service_request_end_date: endDate || null,
          request_type: requestType,
          ...(previousUtn ? { previous_utn: previousUtn } : {}),
        },
      });
      onCreated(created);
      chooseRequestType("Initial");
      setStep(0);
      setProvChecked(undefined);
      setMemChecked(undefined);
      setFile(undefined);
      setPriority("standard");
      setEndDate("");
    });

  const canNext = [
    !!prov?.eligible,
    !!mem?.eligible,
    !!dx && !!primaryCode && !!requester && !dupBusy && !dup?.length,
    !!file,
  ][step];
  const memberOk = mem?.member;

  return (
    <div className="card">
      <div className="card-head">
        <h2>
          <ClipboardPlus size={17} />
          New prior authorization
        </h2>
      </div>
      <div className="steps">
        {STEPS.map((label, i) => (
          <Fragment key={label}>
            {i > 0 && <div className={`step-line ${i <= step ? "done" : ""}`} />}
            <div className={`step ${i === step ? "on" : i < step ? "done" : ""}`}>
              <span className="dot">{i < step ? <Check size={15} /> : i + 1}</span>
              <span className="t">{label}</span>
            </div>
          </Fragment>
        ))}
      </div>

      {step === 0 && (
        <div className="stack">
          <p className="muted">
            {ctx.data?.facility.name} · enrolled in Medicare{" "}
            {ctx.data?.facility.parts.map((p) => `Part ${p}`).join(" and ") || "—"}. Type the details exactly as they
            should be checked; you can only continue when every check passes.
          </p>
          <div className="row">
            <label>
              Request type
              <select
                value={requestType}
                onChange={(e) => chooseRequestType(e.target.value as "Initial" | "Resubmission")}
              >
                <option value="Initial">Initial request</option>
                <option value="Resubmission">Resubmission (challenge a non-affirm decision)</option>
              </select>
            </label>
            {isResub && (
              <label>
                UTN of the non-affirmed case
                <input placeholder="from the non-affirm letter" value={utn} onChange={(e) => setUtn(e.target.value)} />
              </label>
            )}
            {isResub && (
              <div className="fixed" style={{ alignSelf: "end" }}>
                <button className="ghost" disabled={busy || !utn.trim()} onClick={lookUpUtn}>
                  Look up
                </button>
              </div>
            )}
          </div>
          {isResub && found && (
            <div className="hold">
              Challenging <strong>{found.previous_case_number}</strong> ({found.physician_name}, {found.member_name}).
              The UTN can be used until {found.valid_until}. The date of service can be{" "}
              <strong>{found.earliest_date_of_service}</strong> (the day after that case was created) or any later date.
              Use the same physician and enter the same member in step 2.
              <Reasons items={found.problems} />
            </div>
          )}
          <div className="row">
            <label>
              Facility NPI
              <input value={fNpi} onChange={(e) => setFacilityNpi(e.target.value)} />
            </label>
            <label>
              Rendering physician NPI
              <input
                list="physicians"
                placeholder="10-digit NPI"
                value={physicianNpi}
                onChange={(e) => setPhysicianNpi(e.target.value)}
              />
              <datalist id="physicians">
                {ctx.data?.physicians.map((p) => (
                  <option key={p.id} value={p.npi}>
                    {p.name} · {p.specialty} · {p.parts.length ? `Part ${p.parts.join("+")}` : "not verified"}
                  </option>
                ))}
              </datalist>
            </label>
          </div>
          <div className="row">
            <label>
              Medicare part for this case
              <select value={part} onChange={(e) => choosePart(e.target.value)}>
                {PARTS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Place of service
              <select value={place} onChange={(e) => setPlace(e.target.value)}>
                {PLACES_BY_PART[part].map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Planned date of service
              <input
                type="date"
                value={dos}
                min={earliest}
                max={maxDos}
                disabled={isResub && !found}
                onChange={(e) => setDosInput(e.target.value)}
              />
            </label>
          </div>
          {dosProblem && <div className="err">{dosProblem}</div>}
          <div className="stack" style={{ gap: 8 }}>
            <div className="sublabel">
              Your facility's physicians (click to fill in the NPI), or type any NPI to see how it is checked:
            </div>
            <div className="chips">
              {ctx.data?.physicians.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  className="chip"
                  onClick={() => setPhysicianNpi(p.npi)}
                  title={`NPI ${p.npi}`}
                >
                  {p.name}
                  <span className={p.parts.length ? "verified" : "unverified"}>
                    {p.parts.length ? `Part ${p.parts.join(" + ")}` : "enrollment not verified"}
                  </span>
                </button>
              ))}
            </div>
            <div className="sublabel">
              Physician not listed?{" "}
              <a
                href="#physicians"
                onClick={(e) => {
                  e.preventDefault();
                  onGoto("physicians");
                }}
              >
                Add a new physician to {ctx.data?.facility.name ?? "your facility"}
              </a>{" "}
              (your entries here are kept).
            </div>
            <div className="sublabel">
              Both the facility and the physician must hold an approved <strong>Part {part}</strong> enrollment on the
              date of service.
            </div>
          </div>
          <div className="form-actions">
            <button
              className="primary"
              disabled={busy || !physicianNpi.trim() || !!dosProblem || (isResub && !found)}
              onClick={checkProvider}
            >
              Check eligibility
            </button>
          </div>
          {provStale && (
            <div className="hold">
              You changed the details after the last check. Check eligibility again to continue.
            </div>
          )}
          {prov && (
            <>
              <EntityCard title="Facility" e={prov.facility} />
              <EntityCard title="Physician" e={prov.physician} />
              <Reasons items={prov.reasons} />
              {!prov.eligible && (
                <div className="err">Not eligible, so you cannot continue. Fix the problems above and check again.</div>
              )}
            </>
          )}
        </div>
      )}

      {step === 1 && (
        <div className="stack">
          <div className="row">
            <label>
              MBI (Medicare number)
              <input value={m.member_number} onChange={(e) => setM({ ...m, member_number: e.target.value })} />
            </label>
            <label>
              First name
              <input value={m.first_name} onChange={(e) => setM({ ...m, first_name: e.target.value })} />
            </label>
            <label>
              Last name
              <input value={m.last_name} onChange={(e) => setM({ ...m, last_name: e.target.value })} />
            </label>
            <label>
              Date of birth
              <input
                type="date"
                value={m.date_of_birth}
                onChange={(e) => setM({ ...m, date_of_birth: e.target.value })}
              />
            </label>
          </div>
          <div className="sublabel">
            New patient?{" "}
            <a
              href="#members"
              onClick={(e) => {
                e.preventDefault();
                onGoto("members");
              }}
            >
              Add a new member to {ctx.data?.facility.name ?? "your facility"}
            </a>{" "}
            (your entries here are kept).
          </div>
          <div className="row">
            <span className="sublabel">
              Date of service {prov?.date_of_service}. Demo: <code>1EG4TE5MK73</code> Alice Whitaker 1948-03-14 ·{" "}
              <code>2AB7CD9XY41</code> Robert Okafor 1951-09-02
            </span>
            <button
              className="primary fixed"
              disabled={busy || !m.member_number.trim() || !m.date_of_birth}
              onClick={checkMember}
            >
              Check member
            </button>
          </div>
          {memStale && (
            <div className="hold">
              You changed the details after the last check. Check the member again to continue.
            </div>
          )}
          {mem && (
            <div className={`entity ${mem.eligible ? "good" : "bad"}`}>
              <strong>Member</strong> <OkBadge ok={mem.eligible} />
              {memberOk && (
                <div>
                  {memberOk.name}{" "}
                  <span className="muted">
                    · {memberOk.member_number} · DOB {memberOk.date_of_birth}
                  </span>
                </div>
              )}
              {mem.plan_name && (
                <div className="muted">
                  {mem.plan_name} · {mem.plan_status} · {mem.coverage_start} → {mem.coverage_end ?? "open"}
                </div>
              )}
              <Reasons items={mem.reasons} />
            </div>
          )}
        </div>
      )}

      {step === 2 && (
        <div className="stack">
          <div className="row">
            <CodePicker
              label="Primary CPT / HCPCS"
              kind="procedure"
              value={primary.code}
              onChange={(v) => setPrimary({ ...primary, code: v })}
            />
            <label>
              Units
              <input value={primary.units} onChange={(e) => setPrimary({ ...primary, units: e.target.value })} />
            </label>
            <label>
              Diagnosis (ICD-10), as accepted for this CPT
              <select value={dx} onChange={(e) => setDx(e.target.value)} disabled={!dxOptions?.length}>
                <option value="">
                  {dxOptions === undefined
                    ? "Choose the CPT first…"
                    : dxOptions.length
                      ? "Choose a diagnosis…"
                      : "No diagnoses on file for this CPT"}
                </option>
                {dxOptions?.map((o) => (
                  <option key={o.code} value={o.code}>
                    {o.code} · {o.description}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {dxOptions && dxOptions.length > 0 && (
            <p className="muted">
              {dxOptions.length} diagnoses are accepted for CPT {primaryCode}.
            </p>
          )}
          {extra.map((x, i) => (
            <div className="row" key={i}>
              <CodePicker
                label={`Additional CPT / HCPCS #${i + 1}`}
                kind="procedure"
                value={x.code}
                onChange={(v) => setExtra(extra.map((y, j) => (j === i ? { ...y, code: v } : y)))}
              />
              <label>
                Units
                <input
                  value={x.units}
                  onChange={(e) => setExtra(extra.map((y, j) => (j === i ? { ...y, units: e.target.value } : y)))}
                />
              </label>
              <button className="btn fixed" onClick={() => setExtra(extra.filter((_, j) => j !== i))}>
                Remove
              </button>
            </div>
          ))}
          <div>
            <button className="btn" onClick={() => setExtra([...extra, { code: "", units: "1" }])}>
              + Add additional CPT code
            </button>
          </div>
          {dup && dup.length > 0 && (
            <div className="err">
              <strong>This case would be refused as a duplicate, so you cannot continue.</strong>
              <Reasons items={dup} />
            </div>
          )}
          <div className="row">
            <label>
              Requested by
              <select value={requester} onChange={(e) => setRequester(e.target.value)}>
                <option value="">Choose…</option>
                {ctx.data?.requesters.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} · {r.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            Clinical note (internal)
            <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </div>
      )}

      {step === 3 && (
        <div className="stack">
          <label>
            Supporting documentation (PDF, max 10 MB)
            <input type="file" accept="application/pdf" onChange={(e) => setFile(e.target.files?.[0])} />
          </label>
          <div className="row">
            <label>
              Priority
              <select value={priority} onChange={(e) => setPriority(e.target.value)}>
                {PRIORITY_OPTIONS.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Service end date (optional)
              <input
                type="date"
                value={endDate}
                min={prov?.date_of_service}
                onChange={(e) => setEndDate(e.target.value)}
              />
            </label>
          </div>
          <div className="summary">
            <strong>Summary</strong>
            <div>
              {ctx.data?.facility.name} · {prov?.physician.name} · Medicare Part {part} ·{" "}
              {PLACES_BY_PART[part].find((p) => p[0] === place)?.[1]}
            </div>
            <div>
              {memberOk?.name} · DOS {prov?.date_of_service} · Dx {dx}
            </div>
            <div>
              CPT {[primary.code, ...extra.map((x) => x.code)].filter(Boolean).join(", ")} · {priority} priority
              {endDate ? ` · service ends ${endDate}` : ""}
            </div>
          </div>
          <div>
            <button className="primary" disabled={busy || !file} onClick={submit}>
              Create case
            </button>
          </div>
        </div>
      )}

      <div style={{ marginTop: 12 }}>
        <ErrorBox error={error} />
      </div>
      <div className="nav">
        <button
          className="btn"
          disabled={step === 0}
          onClick={() => {
            setError(undefined);
            setStep(step - 1);
          }}
        >
          Back
        </button>
        {step < 3 && (
          <button
            className="primary"
            disabled={!canNext}
            onClick={() => {
              setError(undefined);
              setStep(step + 1);
            }}
          >
            Next
          </button>
        )}
      </div>
    </div>
  );
}
