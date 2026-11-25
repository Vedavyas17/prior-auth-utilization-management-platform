// Presentational building blocks: tabs, cards, form fields, toasts.

import { CheckCircle2, Inbox } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useState } from "react";

import { ApiError } from "../api/client";

// ---------------------------------------------------------------- navigation
export type TabItem<T extends string> = { id: T; label: string; icon?: ReactNode; count?: number; alert?: boolean };

export function Tabs<T extends string>({
  items,
  value,
  onChange,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div className="tabbar" role="tablist">
      {items.map((t) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={value === t.id}
          className={value === t.id ? "on" : ""}
          onClick={() => onChange(t.id)}
        >
          {t.icon}
          {t.label}
          {t.count !== undefined && t.count > 0 && <span className={`count ${t.alert ? "alert" : ""}`}>{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function SubTabs<T extends string>({
  items,
  value,
  onChange,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (v: T) => void;
}) {
  return (
    <div className="subtabs">
      {items.map((t) => (
        <button key={t.id} className={value === t.id ? "on" : ""} onClick={() => onChange(t.id)}>
          {t.icon}
          {t.label}
          {t.count !== undefined && t.count > 0 && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function PageHead({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div className="right">{actions}</div>}
    </div>
  );
}

// ---------------------------------------------------------------- containers
export function Card({
  title,
  icon,
  sub,
  actions,
  flush,
  children,
}: {
  title?: ReactNode;
  icon?: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
  flush?: boolean;
  children: ReactNode;
}) {
  return (
    <section className={`card ${flush ? "flush" : ""}`}>
      {(title || actions) && (
        <div className="card-head">
          <h2>
            {icon}
            {title}
            {sub && <span className="sub">{sub}</span>}
          </h2>
          {actions && (
            <div className="right row" style={{ flex: "none", alignItems: "center" }}>
              {actions}
            </div>
          )}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({
  icon,
  label,
  value,
  tone = "",
}: {
  icon: ReactNode;
  label: string;
  value: ReactNode;
  tone?: "" | "warn" | "ok" | "info";
}) {
  return (
    <div className={`stat ${tone ? `tone-${tone}` : ""}`}>
      <div className="ico">{icon}</div>
      <div>
        <div className="num">{value}</div>
        <div className="lbl">{label}</div>
      </div>
    </div>
  );
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty">
      <div className="ico">{icon ?? <Inbox size={22} />}</div>
      <strong>{title}</strong>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------- forms
/** Server field errors keyed by the last path segment ("member_number"), so each input can show its own message. */
export function fieldErrors(error: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (error instanceof ApiError) {
    for (const d of error.details) {
      if (d.field)
        out[
          d.field
            .split(".")
            .pop()!
            .replace(/\[\d+\]/g, "")
        ] = d.message;
    }
  }
  return out;
}

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <label className={error ? "invalid" : ""}>
      {label}
      {children}
      {error ? <span className="field-error">{error}</span> : hint ? <span className="hint">{hint}</span> : null}
    </label>
  );
}

// ---------------------------------------------------------------- toasts
export const ToastCtx = createContext<(message: string) => void>(() => {});

export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; message: string }[]>([]);
  const push = useCallback((message: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, message }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 4200);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className="toast">
            <CheckCircle2 size={18} />
            {t.message}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div className="stack">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={{ width: `${90 - i * 14}%` }} />
      ))}
    </div>
  );
}
