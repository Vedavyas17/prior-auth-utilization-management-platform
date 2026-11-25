import { API_BASE, SESSION_STORAGE_KEY } from "../constants";
import { type ErrorDetail } from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public trackingId: string,
    public details: ErrorDetail[],
  ) {
    super(message);
  }
}

// The only module that talks to the network. Everything else calls api(), openDocument() or downloadFile().
// The session token lives in localStorage so a reload keeps you signed in; sign-out removes it AND revokes it on the server.
let token = localStorage.getItem(SESSION_STORAGE_KEY) ?? "";
export const getToken = () => token;
export const setToken = (t: string) => {
  token = t;
  if (t) localStorage.setItem(SESSION_STORAGE_KEY, t);
  else localStorage.removeItem(SESSION_STORAGE_KEY);
};

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown; form?: FormData; headers?: Record<string, string> } = {},
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: init.method ?? "GET",
    headers: {
      ...(init.form ? {} : { "content-type": "application/json" }),
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
    body: init.form ?? (init.body === undefined ? undefined : JSON.stringify(init.body)),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = data.error ?? {};
    if (res.status === 401 && token && !path.startsWith("/v1/auth/login")) {
      setToken(""); // the server no longer accepts this session (signed out elsewhere, expired): drop it
      window.dispatchEvent(new Event("session-ended"));
    }
    throw new ApiError(
      res.status,
      e.code ?? "UNKNOWN",
      e.message ?? res.statusText,
      e.tracking_id ?? "",
      e.details ?? [],
    );
  }
  return data as T;
}

/** PDFs need the bearer token, so fetch as a blob and open that (a plain <a href> would be unauthenticated). */
export async function openDocument(id: string) {
  const res = await fetch(`${API_BASE}/v1/documents/${id}/content`, { headers: { authorization: `Bearer ${token}` } });
  if (!res.ok) throw new ApiError(res.status, "DOCUMENT", "Could not open the document", "", []);
  window.open(URL.createObjectURL(await res.blob()), "_blank");
}

/** Authenticated download (a plain <a href> would not carry the bearer token). */
export async function downloadFile(path: string, filename: string) {
  const res = await fetch(`${API_BASE}${path}`, { headers: { authorization: `Bearer ${token}` } });
  if (!res.ok) throw new ApiError(res.status, "DOWNLOAD", "Could not download the file", "", []);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** 404 (not yours / not found) and 409 (someone else got there first, or already decided) mean the card on screen is stale. */
export const isStale = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 409);
