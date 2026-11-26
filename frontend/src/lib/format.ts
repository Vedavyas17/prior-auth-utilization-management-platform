// Small pure helpers for dates, labels and query strings.

import { FACILITY_TYPES } from "../constants";

export const typeLabel = (t: string) => FACILITY_TYPES.find((x) => x[0] === t)?.[1] ?? t;

/** Today's calendar date where the user is (not the UTC date, which is already tomorrow in the evening in the Americas). */
export const today = () => new Intl.DateTimeFormat("en-CA").format(new Date());

/** Today's calendar date in the FACILITY's own time zone (a Honolulu office's "today" is not the browser's). */
export const todayIn = (tz: string) => new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date());

export const addDays = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

export const addMonths = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + n);
  return d.toISOString().slice(0, 10);
};

export const queryString = (o: Record<string, string | boolean | undefined>) => {
  const p = Object.entries(o)
    .filter(([, v]) => v !== "" && v !== undefined && v !== false)
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`);
  return p.length ? `?${p.join("&")}` : "";
};

// ================================================================= case detail page
export const fmt = (t?: string | null) => (t ? new Date(t).toLocaleString() : "—");

export const words = (v?: string) => (v ?? "—").replace(/_/g, " ");

export const initials = (name: string) =>
  name
    .split(/[\s,]+/)
    .filter((p) => /^[A-Za-z]/.test(p))
    .slice(0, 2)
    .map((p) => p[0])
    .join("")
    .toUpperCase();
