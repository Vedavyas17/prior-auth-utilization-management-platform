// Application shell: top bar, home screen, portal pickers and the signed-in portal.

import { ArrowLeft, ArrowRight, Building2, HeartPulse, LogOut, PlusCircle } from "lucide-react";
import { type CSSProperties, type ReactElement, useCallback, useEffect, useState } from "react";

import { api, getToken, setToken } from "./api/client";
import { type User } from "./api/types";
import { ToastProvider } from "./components/ui";
import { COPYRIGHT_OWNER, SESSION_STORAGE_KEY } from "./constants";
import { Admin } from "./features/admin/Admin";
import { Home } from "./features/auth/Home";
import { type Facility, LoginForm } from "./features/auth/LoginForm";
import { PORTAL, type Portal, portalOf } from "./features/auth/portals";
import { Provider } from "./features/provider/Provider";
import { RequestFacility } from "./features/registry/RequestFacility";
import { Reviewer } from "./features/reviewer/Reviewer";
import { useLoad } from "./hooks/useLoad";
import { initials } from "./lib/format";

const VIEW: Record<Portal, (props: { meId: string }) => ReactElement> = {
  provider: () => <Provider />,
  reviewer: Reviewer,
  admin: () => <Admin />,
};

type Screen =
  | { name: "home" }
  | { name: "facilities" }
  | { name: "request" }
  | { name: "login"; portal: Portal; facility?: Facility };

export function App() {
  const [me, setMe] = useState<User>();
  const [booting, setBooting] = useState(!!getToken());
  const [screen, setScreenState] = useState<Screen>({ name: "home" });
  const facilities = useLoad(() => api<Facility[]>("/v1/public/facilities"), [screen.name]);

  // Browser Back/Forward move between the PUBLIC screens only. A signed-in user stays in their portal.
  const go = useCallback((s: Screen) => {
    window.history.pushState(s, "");
    setScreenState(s);
  }, []);
  useEffect(() => {
    const onPop = (e: PopStateEvent) => setScreenState((e.state as Screen | null) ?? { name: "home" });
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // Restore a session after a reload; if the server no longer accepts the stored token, forget it.
  const restore = useCallback(async () => {
    if (!getToken()) {
      setMe(undefined);
      setBooting(false);
      return;
    }
    try {
      setMe(await api<User>("/v1/auth/me"));
    } catch {
      setToken("");
      setMe(undefined);
    }
    setBooting(false);
  }, []);
  useEffect(() => {
    // Restoring a stored session on first load is the one place an effect legitimately sets state.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    restore();
  }, [restore]);
  useEffect(() => {
    const ended = () => {
      setMe(undefined);
      setScreenState({ name: "home" });
    };
    const storage = (e: StorageEvent) => {
      if (e.key === SESSION_STORAGE_KEY) restore();
    }; // signed out / in from another tab
    window.addEventListener("session-ended", ended);
    window.addEventListener("storage", storage);
    return () => {
      window.removeEventListener("session-ended", ended);
      window.removeEventListener("storage", storage);
    };
  }, [restore]);

  const signOut = async () => {
    try {
      await api("/v1/auth/logout", { method: "POST" });
    } catch {
      /* already invalid: fine */
    }
    setToken("");
    setMe(undefined);
    window.history.replaceState({ name: "home" }, "");
    setScreenState({ name: "home" });
  };

  const portal = me ? portalOf(me.role) : undefined;
  // The pattern background is shown at full strength on public screens and softened inside the portals.
  useEffect(() => {
    document.body.dataset.view = me ? "portal" : "public";
    document.body.dataset.portal = portal ?? "";
  }, [me, portal]);
  const View = portal ? VIEW[portal] : null;
  const chip = portal ? PORTAL[portal] : undefined;

  return (
    <ToastProvider>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">
              <HeartPulse size={19} />
            </div>
            <div className="brand-name">Prior Authorization</div>
          </div>
          {chip && (
            <span className="portal-chip" style={{ "--dot": chip.dot } as CSSProperties}>
              <i />
              {chip.label}
            </span>
          )}
          {me?.facility_name && (
            <span className="portal-chip facility-chip">
              <Building2 size={13} />
              {me.facility_name}
            </span>
          )}
          <div className="who">
            {me && (
              <div className="avatar" title={me.display_name}>
                {initials(me.display_name)}
              </div>
            )}
            {me && <div className="who-name">{me.display_name}</div>}
            {me && (
              <button className="btn signout" onClick={signOut}>
                <LogOut size={14} />
                Sign out
              </button>
            )}
          </div>
        </div>
      </header>
      {!booting && !View && screen.name === "home" ? (
        <Home onChoose={(key) => go(key === "provider" ? { name: "facilities" } : { name: "login", portal: key })} />
      ) : (
        <main className="shell">
          {booting ? (
            <div className="welcome">
              <p>Loading…</p>
            </div>
          ) : View ? (
            <View key={me!.id} meId={me!.id} />
          ) : screen.name === "login" ? (
            <LoginForm
              portal={screen.portal}
              facility={screen.facility}
              onSignedIn={(u) => {
                setMe(u);
                window.history.replaceState({ name: "home" }, "");
              }}
              onBack={() => window.history.back()}
            />
          ) : screen.name === "facilities" ? (
            <div className="picker">
              <button className="btn back" onClick={() => window.history.back()}>
                <ArrowLeft size={14} />
                All portals
              </button>
              <h1>Which facility are you working for?</h1>
              <p>
                Choose your facility, then sign in with its username and password. You will only see that facility's
                physicians, members and cases.
              </p>
              <div className="facility-grid">
                {(facilities.data ?? []).map((f) => (
                  <div
                    key={f.id}
                    className="facility-card"
                    style={{ cursor: "pointer" }}
                    onClick={() => go({ name: "login", portal: "provider", facility: f })}
                  >
                    <div className="ico" style={{ background: PORTAL.provider.gradient }}>
                      <Building2 size={20} />
                    </div>
                    <h3>{f.name}</h3>
                    <p className="muted">{f.state}</p>
                    <span className="go">
                      Sign in <ArrowRight size={14} />
                    </span>
                  </div>
                ))}
                <div className="facility-card add" onClick={() => go({ name: "request" })}>
                  <div className="ico dashed">
                    <PlusCircle size={20} />
                  </div>
                  <h3>Request a new facility</h3>
                  <p className="muted">Not listed? Ask to join. The plan's operations team must approve it first.</p>
                </div>
              </div>
            </div>
          ) : screen.name === "request" ? (
            <div className="picker">
              <button className="btn back" onClick={() => window.history.back()}>
                <ArrowLeft size={14} />
                Back to facilities
              </button>
              <RequestFacility onDone={() => window.history.back()} />
            </div>
          ) : null}
        </main>
      )}
      <footer className="site-footer">
        <span>
          © {new Date().getFullYear()} {COPYRIGHT_OWNER}. All rights reserved.
        </span>
      </footer>
    </ToastProvider>
  );
}
