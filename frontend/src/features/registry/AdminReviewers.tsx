// Admin Reviewers tab: who can review cases, and a form to add a reviewer.

import { UserPlus, Users } from "lucide-react";
import { useState } from "react";

import { api } from "../../api/client";
import { type ReviewerReg } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { Card, Empty, Field, fieldErrors, useToast } from "../../components/ui";
import { useLoad, useRefreshOnFocus } from "../../hooks/useLoad";

const BLANK = { display_name: "", username: "", email: "", password: "" };

export function AdminReviewers() {
  const list = useLoad(() => api<ReviewerReg[]>("/v1/admin/reviewers"));
  useRefreshOnFocus(() => list.reload());
  const toast = useToast();
  const [f, setF] = useState(BLANK);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const errs = fieldErrors(error);
  const set = (k: keyof typeof BLANK) => (v: string) => setF({ ...f, [k]: v });

  const submit = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await api("/v1/admin/reviewers", { method: "POST", body: { ...f, email: f.email.trim() || null } });
      toast(`Reviewer ${f.display_name} added. They can sign in with the username or the email.`);
      setF(BLANK);
      list.reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="split">
      <Card
        flush
        title="Reviewers"
        icon={<Users size={17} />}
        sub={`${list.data?.length ?? 0} reviewers. New ones can be assigned cases straight away.`}
      >
        <ErrorBox error={list.error} />
        {list.data?.length === 0 ? (
          <Empty icon={<Users size={22} />} title="No reviewers yet">
            Add the first one with the form.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Username</th>
                  <th>Email</th>
                  <th>Open cases</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {list.data?.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <strong>{r.display_name}</strong>
                    </td>
                    <td className="mono">{r.username ?? "—"}</td>
                    <td className="mono muted">{r.email ?? "—"}</td>
                    <td>{r.open_cases}</td>
                    <td>
                      <span className={`badge ${r.is_active ? "ok" : "warn"}`}>
                        {r.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card title="Add a reviewer" icon={<UserPlus size={17} />}>
        <div className="stack">
          <Field label="Name" error={errs.display_name}>
            <input
              placeholder="e.g. Dana Whitfield, RN"
              value={f.display_name}
              onChange={(e) => set("display_name")(e.target.value)}
            />
          </Field>
          <Field
            label="Username"
            error={errs.username}
            hint="3-30 characters: lower-case letters, digits, dot, dash or underscore."
          >
            <input value={f.username} onChange={(e) => set("username")(e.target.value)} />
          </Field>
          <Field label="Email (optional)" error={errs.email} hint="Signing in works with the username or the email.">
            <input
              type="email"
              placeholder="name@demo.com"
              value={f.email}
              onChange={(e) => set("email")(e.target.value)}
            />
          </Field>
          <Field label="Password" error={errs.password} hint="At least 8 characters, with a letter and a digit.">
            <input
              type="password"
              autoComplete="new-password"
              value={f.password}
              onChange={(e) => set("password")(e.target.value)}
            />
          </Field>
          {!Object.keys(errs).length && <ErrorBox error={error} />}
          <div className="form-actions">
            <button
              className="primary"
              disabled={busy || !f.display_name.trim() || !f.username.trim() || !f.password}
              onClick={submit}
            >
              Add reviewer
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
}
