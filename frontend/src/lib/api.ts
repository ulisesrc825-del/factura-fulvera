/** Cliente HTTP: access token en memoria (nunca localStorage) + refresh en cookie httpOnly. */

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSession: (s: Session | null) => void = () => {};

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "operativo" | "contador";
  is_active: boolean;
  totp_enabled: boolean;
  must_change_password: boolean;
  last_login_at?: string | null;
}

export interface Session {
  access_token: string;
  user: User;
  expires_in: number;
}

export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(errorText(detail));
    this.status = status;
    this.detail = detail;
  }
}

function errorText(detail: any): string {
  if (!detail) return "Error inesperado";
  if (typeof detail === "string") return detail;
  if (detail.message) {
    if (Array.isArray(detail.errors) && detail.errors.length)
      return `${detail.message}: ${detail.errors.map((e: any) => `${e.field} ${e.message}`).join("; ")}`;
    return detail.message;
  }
  return "Error inesperado";
}

export function setSessionListener(fn: (s: Session | null) => void) {
  onSession = fn;
}

export function applySession(s: Session | null) {
  accessToken = s?.access_token ?? null;
  onSession(s);
}

export async function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const r = await fetch("/api/auth/refresh", { method: "POST", credentials: "include" });
        if (!r.ok) return false;
        applySession(await r.json());
        return true;
      } catch {
        return false;
      } finally {
        setTimeout(() => (refreshing = null), 0);
      }
    })();
  }
  return refreshing;
}

type Opts = { method?: string; body?: unknown; headers?: Record<string, string>; raw?: boolean };

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const isForm = opts.body instanceof FormData;
  const run = () =>
    fetch(`/api${path}`, {
      method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
      credentials: "include",
      headers: {
        ...(opts.body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...opts.headers,
      },
      body: isForm ? (opts.body as FormData) : opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  let res = await run();
  if (res.status === 401 && accessToken && !path.startsWith("/auth/")) {
    if (await refreshSession()) res = await run();
    else applySession(null);
  }
  if (opts.raw) {
    if (!res.ok) throw new ApiError(res.status, (await safeJson(res))?.detail);
    return res as unknown as T;
  }
  const data = await safeJson(res);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? res.statusText);
  return data as T;
}

async function safeJson(res: Response) {
  const t = await res.text();
  try {
    return t ? JSON.parse(t) : null;
  } catch {
    return { detail: t };
  }
}

export function errMsg(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Error inesperado";
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

/** Descarga un blob autenticado (p.ej. ZIP mensual) */
export async function downloadAuthed(path: string, filename: string) {
  const res = await api<Response>(path, { raw: true });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
