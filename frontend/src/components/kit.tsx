"use client";

import { cloneElement, isValidElement, useId, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ArrowDownRight, ArrowUp, ArrowUpRight, Ban, CheckCircle2, Clock, ImageIcon, Inbox, Loader2, RefreshCw, Search, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Any, api, asset, human } from "@/lib/api";
import { cn } from "@/lib/utils";

export function useApi<T = Any>(path: string | null, refetch?: number | ((data: T | undefined) => number)) {
  return useQuery<T, Error>({ queryKey: [path], queryFn: () => api<T>(path!), enabled: !!path, refetchInterval: typeof refetch === "function" ? (q) => refetch(q.state.data) : refetch });
}

/** Keeps the active tab in the URL so it survives reloads and can be linked to. */
export function useTab(fallback: string): [string, (v: string) => void] {
  const sp = useSearchParams(), router = useRouter(), path = usePathname();
  return [sp.get("tab") ?? fallback, (v) => router.replace(`${path}?tab=${v}`, { scroll: false })];
}

export function Page({ title, sub, actions, children }: { title: React.ReactNode; sub?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-7xl space-y-6 px-4 pt-3 pb-8 md:px-8 md:pt-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-[1.75rem] leading-tight font-semibold text-balance md:text-[2.15rem]">{title}</h1>
          {sub && <p className="mt-1.5 max-w-2xl text-[15px] text-muted-foreground">{sub}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  );
}

export function Panel({ title, sub, actions, children, className, flush }: { title?: React.ReactNode; sub?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cn("min-w-0 rounded-2xl bg-card ring-1 ring-border/70", className)}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 px-5 py-3.5">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-semibold">{title}</h2>}
            {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      )}
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

export function Async({ q, children, rows = 4 }: { q: { isPending: boolean; error: Error | null; data?: Any; refetch: () => void }; children: (d: Any) => React.ReactNode; rows?: number }) {
  if (q.isPending)
    return (
      <div className="space-y-3" role="status" aria-label="Loading">
        {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-14 w-full rounded-xl" />)}
      </div>
    );
  if (q.error)
    return (
      <div role="alert" className="flex flex-col items-center gap-3 rounded-xl border border-destructive/40 bg-destructive/5 p-8 text-center">
        <XCircle className="size-6 text-destructive" />
        <p className="text-sm">{q.error.message}</p>
        <Button variant="outline" size="sm" onClick={() => q.refetch()}><RefreshCw /> Try again</Button>
      </div>
    );
  return <>{children(q.data)}</>;
}

export function Empty({ title, children, action, icon: Icon = Inbox }: { title: string; children?: React.ReactNode; action?: React.ReactNode; icon?: React.ElementType }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <Icon className="size-7 text-muted-foreground/60" aria-hidden />
      <p className="text-sm font-medium">{title}</p>
      {children && <p className="max-w-md text-sm text-muted-foreground">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

// ---- badges ----------------------------------------------------------------------------------------
const TONES = {
  good: "border-emerald-600/25 bg-emerald-600/10 text-emerald-800 dark:text-emerald-300",
  warn: "border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  bad: "border-red-600/25 bg-red-600/10 text-red-800 dark:text-red-300",
  info: "border-sky-600/25 bg-sky-600/10 text-sky-800 dark:text-sky-300",
  mute: "border-border bg-muted text-muted-foreground",
  sim: "border-violet-600/30 bg-violet-600/10 text-violet-800 dark:text-violet-300",
};
export type Tone = keyof typeof TONES;

export function Tag({ tone = "mute", children, title, className }: { tone?: Tone; children: React.ReactNode; title?: string; className?: string }) {
  return <span title={title} className={cn("inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] leading-4 font-medium whitespace-nowrap [&_svg]:size-3", TONES[tone], className)}>{children}</span>;
}

const STATUS: Record<string, [Tone, React.ElementType]> = {};
const reg = (t: Tone, i: React.ElementType, ...k: string[]) => k.forEach((x) => (STATUS[x] = [t, i]));
reg("good", CheckCircle2, "ok", "pass", "approved", "succeeded", "published", "delivered", "shipped", "done", "ready", "accepted", "connected", "sent_manually", "published_manually");
reg("warn", AlertTriangle, "review", "warn", "needs_attention", "unknown", "pending", "reconnect", "awaiting_payment", "cancelling");
reg("bad", XCircle, "fail", "failed", "error", "block", "rejected", "cancelled", "disconnected");
reg("bad", Ban, "blocked");
reg("info", Clock, "queued", "running", "new", "in_production", "submitted", "submitting", "prepared", "etsy_draft", "open", "drafted", "approval", "saved");

export function Status({ v, label }: { v?: string | null; label?: string }) {
  if (!v) return null;
  const [tone, Icon] = STATUS[v] ?? ["mute", Clock];
  return <Tag tone={tone}><Icon className={v === "running" ? "animate-pulse" : ""} />{label ?? WORDS[v] ?? human(v)}</Tag>;
}

const NATURE: Record<string, string> = { actual: "Real", observed: "Measured", estimated: "Estimate", simulated: "Practice", mixed: "Partly estimated" };
const WORDS: Record<string, string> = { needs_attention: "Needs your help", in_production: "Being made", etsy_draft: "Draft on Etsy", sent_manually: "Sent", published_manually: "Posted", awaiting_payment: "Waiting for payment", unknown: "Please check", prepared: "Ready to send", submitted: "Sent to supplier", queued: "Waiting", succeeded: "Done" };

/** Actual / estimated / simulated: shown next to every business figure. */
export function Nature({ v }: { v?: string | null }) {
  if (!v || v === "none") return null;
  const tone: Tone = v === "simulated" ? "sim" : v.startsWith("actual") || v === "observed" ? "good" : "warn";
  const help: Record<string, string> = { actual: "Recorded from a real transaction", observed: "Measured by the stated source", estimated: "Calculated or supplied as an estimate", simulated: "Generated for practice. Not real", mixed: "Contains both actual and estimated parts" };
  return <Tag tone={tone} title={help[v]}>{NATURE[v] ?? human(v)}</Tag>;
}

export const Conf = ({ v }: { v?: string }) => (v ? <Tag tone={v === "high" ? "good" : v === "low" ? "mute" : "info"}>{human(v)} confidence</Tag> : null);

// ---- figures ---------------------------------------------------------------------------------------
export function Stat({ label, value, prev, cur, nature, note, invert, href }: { label: string; value: React.ReactNode; cur?: Any; prev?: Any; nature?: string; note?: React.ReactNode; invert?: boolean; href?: string }) {
  const a = Number(cur), b = Number(prev);
  const d = cur != null && prev != null && Number.isFinite(a) && Number.isFinite(b) && b !== 0 ? ((a - b) / Math.abs(b)) * 100 : null;
  const up = (d ?? 0) >= 0, good = invert ? !up : up;
  const body = (
    <>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">{label}</span>
        <Nature v={nature} />
      </div>
      <div className="mt-1.5 text-2xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 flex min-h-4 items-center gap-1 text-xs text-muted-foreground">
        {d !== null && (
          <span className={cn("inline-flex items-center gap-0.5 font-medium", Math.abs(d) < 0.05 ? "" : good ? "text-[#006300] dark:text-[#0ca30c]" : "text-red-700 dark:text-red-400")}>
            {up ? <ArrowUpRight className="size-3" /> : <ArrowDownRight className="size-3" />}{Math.abs(d).toFixed(1)}%
          </span>
        )}
        {note ?? (d !== null ? "vs previous period" : "")}
      </div>
    </>
  );
  const cls = "block min-w-0 rounded-xl border bg-card p-4";
  return href ? <Link href={href} className={cn(cls, "transition-colors hover:border-foreground/25")}>{body}</Link> : <div className={cls}>{body}</div>;
}

export function Bar({ v, tone = "primary" }: { v: number | null | undefined; tone?: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted" role="img" aria-label={v == null ? "No data" : `${Math.round(v)} of 100`}>
      <div className={cn("h-full rounded-full", tone === "primary" ? "bg-primary" : tone)} style={{ width: `${Math.max(0, Math.min(100, v ?? 0))}%` }} />
    </div>
  );
}

export const KV = ({ k, v }: { k: React.ReactNode; v: React.ReactNode }) => (
  <div className="flex items-baseline justify-between gap-4 py-1 text-sm">
    <span className="text-muted-foreground">{k}</span>
    <span className="text-right font-medium tabular-nums">{v}</span>
  </div>
);

// ---- forms -----------------------------------------------------------------------------------------
export function Field({ label, hint, children, className }: { label: string; hint?: React.ReactNode; children: React.ReactNode; className?: string }) {
  const id = useId();
  const one = isValidElement<{ id?: string; "aria-describedby"?: string }>(children) ? children : null;
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={one?.props.id ?? id} className="block text-xs font-medium">{label}</label>
      {one ? cloneElement(one, { id: one.props.id ?? id, "aria-describedby": hint ? `${id}-h` : undefined }) : children}
      {hint && <span id={`${id}-h`} className="block text-xs text-muted-foreground">{hint}</span>}
    </div>
  );
}

export function Pick({ value, onChange, options, className, label, ...rest }: { value: string; onChange: (v: string) => void; options: (string | [string, string])[]; className?: string; label?: string; id?: string; "aria-describedby"?: string }) {
  return (
    <select {...rest} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn("h-8 w-full rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50", className)}>
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, human(o)];
        return <option key={v} value={v}>{l}</option>;
      })}
    </select>
  );
}

export function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: React.ReactNode }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 accent-primary" />
      <span>{children}</span>
    </label>
  );
}

export function Busy({ busy, children, ...p }: React.ComponentProps<typeof Button> & { busy?: boolean }) {
  return <Button {...p} disabled={busy || p.disabled}>{busy && <Loader2 className="animate-spin" />}{children}</Button>;
}

/** Button that stays busy until its async handler settles. */
export function Go({ run, children, ...p }: Omit<React.ComponentProps<typeof Button>, "onClick"> & { run: () => Promise<Any> | void }) {
  const [b, setB] = useState(false);
  return (
    <Busy {...p} busy={b} onClick={async () => {
      setB(true);
      try { await run(); } finally { setB(false); }
    }}>{children}</Busy>
  );
}

export function FileDrop({ accept, onFile, label, disabled }: { accept: string; onFile: (f: File) => void; label: string; disabled?: boolean }) {
  return (
    <label className={cn("flex cursor-pointer items-center justify-center rounded-lg border border-dashed px-4 py-5 text-sm text-muted-foreground transition-colors focus-within:ring-3 focus-within:ring-ring/50 hover:border-foreground/30 hover:text-foreground", disabled && "pointer-events-none opacity-50")}
      onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}>
      {label}
      <input type="file" accept={accept} disabled={disabled} className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
    </label>
  );
}

export function Img({ id, w = 400, className, alt = "" }: { id?: string | null; w?: number; className?: string; alt?: string }) {
  return (
    <div className={cn("checker flex aspect-square items-center justify-center overflow-hidden rounded-lg border", className)}>
      {id
        // eslint-disable-next-line @next/next/no-img-element -- authenticated, already resized by the API
        ? <img src={asset(id, w)} alt={alt} loading="lazy" className="max-h-full max-w-full object-contain" />
        : <ImageIcon className="size-6 text-muted-foreground/40" aria-hidden />}
    </div>
  );
}

// ---- table -----------------------------------------------------------------------------------------
export type Col = { key: string; label: string; render?: (r: Any) => React.ReactNode; sort?: (r: Any) => Any; num?: boolean; className?: string };

export function DataTable({ rows, cols, search, onRow, empty, pageSize = 15, toolbar }: { rows: Any[]; cols: Col[]; search?: (r: Any) => string; onRow?: (r: Any) => void; empty?: React.ReactNode; pageSize?: number; toolbar?: React.ReactNode }) {
  const [q, setQ] = useState(""), [by, setBy] = useState<[string, 1 | -1] | null>(null), [page, setPage] = useState(0);
  const view = useMemo(() => {
    let r = rows;
    if (q && search) r = r.filter((x) => search(x).toLowerCase().includes(q.toLowerCase()));
    if (by) {
      const c = cols.find((x) => x.key === by[0]);
      const f = c?.sort ?? ((x: Any) => x[by[0]]);
      r = [...r].sort((a, b) => {
        const x = f(a), y = f(b);
        if (x == null) return 1;
        if (y == null) return -1;
        return (x > y ? 1 : x < y ? -1 : 0) * by[1];
      });
    }
    return r;
  }, [rows, q, by, cols, search]);
  const pages = Math.max(1, Math.ceil(view.length / pageSize)), p = Math.min(page, pages - 1);
  return (
    <div>
      {(search || toolbar) && (
        <div className="flex flex-wrap items-center gap-2 border-b p-3">
          {search && (
            <div className="relative w-full sm:w-64">
              <Search className="absolute top-2 left-2.5 size-4 text-muted-foreground" aria-hidden />
              <Input aria-label="Search" placeholder="Search" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} className="pl-8" />
            </div>
          )}
          {toolbar}
        </div>
      )}
      {view.length === 0 ? (empty ?? <Empty title={q ? "Nothing matches your search" : "Nothing here yet"} />) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                {cols.map((c) => (
                  <th key={c.key} className={cn("px-3 py-2 font-medium whitespace-nowrap", c.num && "text-right")} aria-sort={by?.[0] === c.key ? (by[1] === 1 ? "ascending" : "descending") : undefined}>
                    <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => setBy(by?.[0] === c.key ? [c.key, by[1] === 1 ? -1 : 1] : [c.key, c.num ? -1 : 1])}>
                      {c.label}{by?.[0] === c.key && (by[1] === 1 ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {view.slice(p * pageSize, (p + 1) * pageSize).map((r, i) => (
                <tr key={r.id ?? r.keyword ?? i} onClick={onRow ? () => onRow(r) : undefined} tabIndex={onRow ? 0 : undefined} onKeyDown={onRow ? (e) => e.key === "Enter" && e.target === e.currentTarget && onRow(r) : undefined}
                  className={cn("border-b last:border-0", onRow && "cursor-pointer hover:bg-muted/50 focus-visible:bg-muted/60 focus-visible:outline-none")}>
                  {cols.map((c) => <td key={c.key} className={cn("px-3 py-2.5 align-middle", c.num && "text-right tabular-nums", c.className)}>{c.render ? c.render(r) : (r[c.key] ?? "—")}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-between border-t px-3 py-2 text-xs text-muted-foreground">
          <span>{view.length} rows · page {p + 1} of {pages}</span>
          <div className="flex gap-1">
            <Button size="xs" variant="outline" disabled={p === 0} onClick={() => setPage(p - 1)}>Previous</Button>
            <Button size="xs" variant="outline" disabled={p >= pages - 1} onClick={() => setPage(p + 1)}>Next</Button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Findings({ items }: { items: Any[] }) {
  if (!items?.length) return <p className="text-sm text-muted-foreground">No findings.</p>;
  return (
    <ul className="space-y-2">
      {items.map((f, i) => (
        <li key={i} className="flex items-start gap-2 text-sm">
          <span className="mt-0.5 shrink-0"><Status v={f.severity === "info" ? "open" : f.severity} label={f.severity === "block" ? "Must fix" : f.severity === "review" ? "Please check" : "Good to know"} /></span>
          <span className="min-w-0">{f.message}{f.evidence && <span className="text-muted-foreground"> ({String(f.evidence).slice(0, 120)})</span>}{f.source === "ai" && <span className="ml-1"><Tag tone="info">AI opinion</Tag></span>}</span>
        </li>
      ))}
    </ul>
  );
}
