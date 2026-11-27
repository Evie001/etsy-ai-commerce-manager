/* eslint-disable @typescript-eslint/no-explicit-any */
export type Any = any;

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Any,
  ) {
    super(message);
  }
}

function csrf(): string {
  return document.cookie.match(/(?:^|; )acm_csrf=([^;]+)/)?.[1] ?? "";
}

export type Req = { method?: string; body?: Any; form?: FormData };

export async function api<T = Any>(path: string, { method, body, form }: Req = {}): Promise<T> {
  const m = method ?? (body !== undefined || form ? "POST" : "GET");
  let r: Response;
  try {
    r = await fetch(`/api${path}`, {
      method: m,
      credentials: "same-origin",
      headers: {
        ...(m === "GET" ? {} : { "X-CSRF-Token": csrf() }),
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
  } catch {
    throw new ApiError(0, "offline", "The server cannot be reached. Check that the backend is running.");
  }
  const text = await r.text();
  let data: Any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON body, e.g. a proxy error page */
  }
  if (!r.ok) {
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload drops cached data on auth change
    if (r.status === 401 && !location.pathname.startsWith("/login")) location.href = "/login";
    const e = data?.error;
    throw new ApiError(r.status, e?.code ?? "error", e?.message ?? `Request failed (${r.status})`, e?.details);
  }
  return data as T;
}

export async function download(path: string, fallback: string) {
  const r = await fetch(`/api${path}`, { credentials: "same-origin" });
  if (!r.ok) throw new ApiError(r.status, "download", "Download failed");
  const name = /filename\*?=(?:UTF-8'')?"?([^";]+)/.exec(r.headers.get("content-disposition") ?? "")?.[1];
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name ? decodeURIComponent(name) : fallback });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export const asset = (id?: string | null, w = 400) => (id ? `/api/assets/${id}?w=${w}` : undefined);

// ---- formatting ------------------------------------------------------------------------------------
export function money(v: Any, currency = "USD"): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  const z = Math.abs(n) < 0.005 ? 0 : n; // avoids "-$0.00"
  return new Intl.NumberFormat("en-US", { style: "currency", currency, currencyDisplay: currency === "MAD" ? "code" : "narrowSymbol" }).format(z);
}
export const num = (v: Any, d = 0) =>
  v === null || v === undefined ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: d });
export const pct = (v: Any, d = 1) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(d)}%`);
export const day = (v: Any) =>
  v ? new Date(/^\d{4}-\d\d-\d\d$/.test(v) ? `${v}T00:00` : v).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";
export const when = (v: Any) =>
  v ? new Date(v).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
export const human = (s: Any) => {
  const t = String(s ?? "").replace(/[_.]/g, " ").trim();
  return t.charAt(0).toUpperCase() + t.slice(1);
};
export const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
