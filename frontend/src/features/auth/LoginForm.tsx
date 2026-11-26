// Username (or email) and password for one portal.

import { ArrowLeft, Check, KeyRound } from "lucide-react";
import { type FormEvent, useState } from "react";

import { api, setToken } from "../../api/client";
import { type User } from "../../api/types";
import { ErrorBox } from "../../components/feedback";
import { useLoad } from "../../hooks/useLoad";
import { PORTAL, type Portal } from "./portals";

export type Facility = { id: string; name: string; state: string };

export type Demo = {
  password: string;
  accounts: {
    username: string;
    email: string | null;
    display_name: string;
    portal: string;
    facility_name: string | null;
  }[];
};

export function LoginForm({
  portal,
  facility,
  onSignedIn,
  onBack,
}: {
  portal: Portal;
  facility?: Facility;
  onSignedIn: (u: User) => void;
  onBack: () => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const demo = useLoad(() => api<Demo>("/dev/demo-accounts").catch(() => undefined)); // only exists on a local install
  const mine =
    demo.data?.accounts.filter((a) => a.portal === portal && (!facility || a.facility_name === facility.name)) ?? [];
  const p = PORTAL[portal];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const r = await api<{ token: string; user: User }>("/v1/auth/login", {
        method: "POST",
        body: { username, password, portal, facility_id: facility?.id ?? null },
      });
      setToken(r.token);
      setPassword("");
      onSignedIn(r.user);
    } catch (err) {
      setError(err);
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <button className="btn back" onClick={onBack}>
        <ArrowLeft size={14} />
        Back
      </button>
      <div className="login-split">
        <aside className="login-side" style={{ background: p.gradient }}>
          <span className="ico">{p.icon}</span>
          <h2>{p.label}</h2>
          <p>{facility ? `Signing in to ${facility.name}` : p.blurb}</p>
          <ul>
            {p.perks.map((perk) => (
              <li key={perk}>
                <Check size={15} />
                {perk}
              </li>
            ))}
          </ul>
        </aside>
        <div className="login-main">
          <h1>Sign in</h1>
          <p className="muted">Use the username or the email address, and the password, for this portal.</p>
          <form onSubmit={submit} className="stack">
            <label>
              Username or email
              <input autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <ErrorBox error={error} />
            <button className="primary" type="submit" disabled={busy || !username || !password}>
              <KeyRound size={16} />
              Sign in
            </button>
          </form>
          {mine.length > 0 && demo.data && (
            <div className="demo-box">
              <div className="sublabel">
                Demo accounts (local install only). Password for all: <code>{demo.data.password}</code>
              </div>
              {mine.map((a) => (
                <button
                  key={a.username}
                  type="button"
                  className="demo-row"
                  onClick={() => {
                    setUsername(a.username);
                    setPassword(demo.data!.password);
                  }}
                >
                  <strong>{a.username}</strong>
                  <span className="muted"> · {a.email ?? a.display_name}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
