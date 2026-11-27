"use client";

/** One-click market data: start, watch, read the result. Also source management and the schedule. */
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check as CheckIcon, Circle, ExternalLink, Loader2, Radar, Settings2, Square, TrendingDown, TrendingUp, X } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Cred } from "@/components/cred";
import { More, Tip } from "@/components/friendly";
import { Async, Bar, Check, Field, Go, KV, Panel, Pick, Tag, type Tone, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any, api, day, isoDay, money, num, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const PERIODS: [string, string, string][] = [["today", "Today", "Latest available"], ["7d", "Last 7 days", ""], ["30d", "Last 30 days", ""], ["custom", "Custom period", ""]];
const STATE: Record<string, [string, Tone]> = {
  ok: ["Collected", "good"], ready: ["Ready", "good"], running: ["Asking now", "info"], waiting: ["Waiting", "mute"], disabled: ["Off", "mute"], not_connected: ["Not connected", "mute"],
  free_mode: ["Off in Free Mode (paid)", "mute"], payment: ["Asked for payment: switched off", "bad"], unavailable: ["Not available", "mute"], permission: ["Needs permission", "warn"], practice: ["Off in practice", "mute"], skipped: ["Skipped", "mute"], expired: ["Reconnect", "bad"],
  denied: ["Refused", "bad"], quota: ["Limit reached", "warn"], limit: ["Your limit", "warn"], blocked: ["Blocked", "warn"], unreachable: ["No answer", "bad"], error: ["Problem", "bad"],
};
const PROBLEM = ["expired", "denied", "quota", "limit", "blocked", "unreachable", "error"];
const cost = (v: Any, unit: string) => (unit === "USD" ? money(v) : `${num(v)} ${unit}`);
const periodLabel = (r: Any) => (r.starts_on === r.ends_on ? day(r.ends_on) : `${day(r.starts_on)} to ${day(r.ends_on)}`);

export function FetchPanel() {
  const qc = useQueryClient();
  const { act } = useAct();
  const me = useMe();
  const q = useApi("/market/status", (d) => (d?.active ? 1500 : 20000));
  const src = useApi("/market/sources");
  const [period, setPeriod] = useState("today");
  const today = isoDay(new Date());
  const [from, setFrom] = useState(() => isoDay(new Date(Date.now() - 14 * 864e5))), [to, setTo] = useState(today);
  const [yesterday] = useState(() => isoDay(new Date(Date.now() - 864e5)));
  const active = q.data?.active, last = q.data?.last;
  const was = useRef<string | null>(null);
  useEffect(() => {
    if (was.current && !active) {
      qc.invalidateQueries();
      api(`/market/runs/${was.current}`).then((r: Any) => (r.status === "succeeded" || r.status === "partial"
        ? toast.success(`Research finished: ${r.results.length} product ideas`) : toast.error(`Research stopped: ${r.summary.stopped ?? r.status}`))).catch(() => {});
    }
    was.current = active?.id ?? null;
  }, [active, qc]);
  const start = async () => {
    await act("/market/collect", { body: period === "custom" ? { period, start: from, end: to } : { period } });
    await q.refetch();
  };
  const est = src.data?.estimate;
  return (
    <div className="space-y-4">
      <section className="rounded-xl border bg-card p-4" aria-label="Fetch market data">
        <div className="flex flex-wrap items-end gap-4">
          <div className="min-w-0 flex-1 basis-72">
            <h2 className="text-base font-semibold">Let the app do the research</h2>
            <p className="mt-0.5 text-sm text-muted-foreground">It finds keywords, checks them with outside sources, updates costs and ranks product ideas. You only review the result.</p>
            <div role="radiogroup" aria-label="Period" className="mt-3 flex flex-wrap gap-1.5">
              {PERIODS.map(([k, l, sub]) => (
                <button key={k} type="button" role="radio" aria-checked={period === k} disabled={!!active} onClick={() => setPeriod(k)} title={sub || undefined}
                  className={cn("rounded-lg border px-3 py-1.5 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50", period === k ? "border-primary bg-primary/10 font-medium" : "hover:bg-muted")}>{l}</button>
              ))}
            </div>
            {period === "custom" && (
              <div className="mt-3 flex flex-wrap items-end gap-3">
                <Field label="From"><Input type="date" max={to} value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
                <Field label="To"><Input type="date" min={from} max={today} value={to} onChange={(e) => setTo(e.target.value)} /></Field>
                {to < yesterday && <p className="max-w-sm pb-1 text-xs text-muted-foreground">Sources that only know today, such as Etsy figures and prices, are skipped for past periods.</p>}
              </div>
            )}
          </div>
          <div className="flex flex-col items-stretch gap-1.5">
            {active ? <Go key="stop" size="lg" variant="outline" run={() => act(`/market/runs/${active.id}/cancel`, { method: "POST" }, { ok: "Stopping after the current step" })}><Square /> Stop</Go>
              : <Go key="fetch" size="lg" disabled={period === "custom" && (!from || !to || from > to)} run={start}><Radar /> Fetch Market Data</Go>}
            <span className="text-center text-xs text-muted-foreground">
              {src.data && <>{src.data.ready} sources ready · {est.alura_credits || est.dataforseo_usd ? [est.alura_credits && `up to ${est.alura_credits} Alura credits`, est.dataforseo_usd && `up to ${money(est.dataforseo_usd)}`].filter(Boolean).join(", ") : "free"}</>}
              {" "}<Link href="/settings?tab=sources" className="underline underline-offset-2">Manage</Link>
            </span>
          </div>
        </div>
        {me.workspace === "simulation" && <p className="mt-3 text-xs text-muted-foreground">Practice mode: figures are real and read-only, but they are kept apart from your real business. Paid sources stay off.</p>}
      </section>
      {active ? <Live r={active} /> : last ? <Result key={last.id} r={last} /> : null}
    </div>
  );
}

function Stages({ r }: { r: Any }) {
  return (
    <ol className="space-y-1.5" aria-label="Progress">
      {r.stages.map((s: Any) => (
        <li key={s.key} className={cn("flex items-center gap-2 text-sm", s.status === "waiting" && "text-muted-foreground")}>
          {s.status === "done" ? <CheckIcon className="size-4 text-emerald-700 dark:text-emerald-400" aria-label="Done" /> : s.status === "running" ? <Loader2 className="size-4 animate-spin" aria-label="In progress" /> : s.status === "stopped" ? <X className="size-4" aria-label="Stopped" /> : <Circle className="size-4 opacity-40" aria-label="Waiting" />}
          <span className={s.status === "running" ? "font-medium" : ""}>{s.label}</span>
          {s.detail && <span className="text-xs text-muted-foreground">{s.detail}</span>}
        </li>
      ))}
    </ol>
  );
}

function SourceList({ r, quiet }: { r: Any; quiet?: boolean }) {
  const rows = Object.entries(r.sources).filter(([, s]: Any) => !quiet || !["unavailable", "disabled", "practice"].includes(s.status));
  return (
    <ul className="divide-y">
      {rows.map(([k, s]: Any) => (
        <li key={k} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5 text-sm">
          <span className="min-w-40 flex-1">{r.labels[k] ?? k}</span>
          {s.records > 0 && <span className="text-xs tabular-nums text-muted-foreground">{num(s.records)} new</span>}
          {s.duplicates > 0 && <span className="text-xs tabular-nums text-muted-foreground">{num(s.duplicates)} already known</span>}
          {Number(s.cost) > 0 && <span className="text-xs tabular-nums text-muted-foreground">{cost(s.cost, s.unit)}</span>}
          <Tag tone={STATE[s.status]?.[1] ?? "mute"}>{STATE[s.status]?.[0] ?? s.status}</Tag>
          {s.message && s.status !== "unavailable" && s.status !== "disabled" && <span className="basis-full text-xs text-muted-foreground">{s.message}</span>}
        </li>
      ))}
    </ul>
  );
}

function Costs({ r }: { r: Any }) {
  const paid = Object.values(r.sources).filter((s: Any) => Number(s.cost) > 0).map((s: Any) => cost(s.cost, s.unit));
  return <>{[...paid, `AI ${money(r.ai_cost_usd)}`].join(" · ")}</>;
}

function Live({ r }: { r: Any }) {
  const n = r.stages.filter((s: Any) => s.status === "done").length;
  const now = Object.entries(r.sources).filter(([, s]: Any) => s.status === "running").map(([k]) => r.labels[k] ?? k);
  const live = Object.values(r.sources).reduce((a: number, s: Any) => a + (s.records ?? 0), 0) as number;
  return (
    <Panel title="Researching now" sub={now.length ? `Asking ${now.join(", ")}` : `Period: ${periodLabel(r)}`}>
      <div aria-live="polite"><Bar v={(n / r.stages.length) * 100} /></div>
      <div className="mt-4 grid gap-6 lg:grid-cols-3">
        <Stages r={r} />
        <div>
          <KV k="Records collected" v={num(Math.max(live, r.counts.records ?? 0))} />
          <KV k="Keywords discovered" v={num(r.counts.keywords ?? 0)} />
          <KV k="Confirmed by a source" v={r.counts.validated != null ? num(r.counts.validated) : "—"} />
          <KV k="Trends found" v={r.counts.trends != null ? num(r.counts.trends) : "—"} />
          <KV k="Ideas created" v={r.counts.opportunities != null ? num(r.counts.opportunities) : "—"} />
          <KV k="Cost so far" v={<Costs r={r} />} />
        </div>
        <SourceList r={r} quiet />
      </div>
      <p className="mt-3 text-xs text-muted-foreground">You can leave this page; it keeps running. A local AI model can take several minutes.</p>
    </Panel>
  );
}

function Result({ r }: { r: Any }) {
  const bad = Object.values(r.sources).filter((s: Any) => PROBLEM.includes(s.status)).length;
  const s = r.summary;
  return (
    <Panel title={`Research summary · ${when(r.finished_at)}`} sub={`Period: ${periodLabel(r)} · cost: ${[...Object.values(r.sources).filter((x: Any) => Number(x.cost) > 0).map((x: Any) => cost(x.cost, x.unit)), `AI ${money(r.ai_cost_usd)}`].join(", ")}`}
      actions={<>{r.trigger === "schedule" && <Tag>Scheduled</Tag>}{bad ? <Tag tone="warn">{bad} source{bad > 1 ? "s" : ""} had a problem</Tag> : <Tag tone="good">All connected sources answered</Tag>}</>}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-3 lg:grid-cols-6">
        {([["New records", r.counts.records], ["Keywords checked", r.counts.keywords], ["Confirmed", r.counts.validated], ["Trends", r.counts.trends], ["New ideas", r.counts.opportunities], ["Ready to make", r.counts.eligible]] as [string, number][]).map(([l, v]) => (
          <div key={l}><dt className="text-xs text-muted-foreground">{l}</dt><dd className="text-lg font-semibold tabular-nums">{num(v ?? 0)}</dd></div>))}
      </dl>
      {s.ideas_note && <p className="mt-3 text-sm text-muted-foreground">{s.ideas_note}</p>}
      {s.ai_note && <p className="mt-1 text-sm text-muted-foreground">{s.ai_note}</p>}
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div className="min-w-0">
          <h3 className="mb-1 text-sm font-semibold">Product ideas, best first</h3>
          {r.results.length ? (
            <ul className="divide-y">{r.results.slice(0, 8).map((o: Any) => (
              <li key={o.id}><Link href={`/opportunities?open=${o.id}`} className="flex items-center gap-3 py-2 text-sm hover:underline">
                <span className="w-8 text-right font-semibold tabular-nums">{num(o.score)}</span><span className="min-w-0 flex-1 truncate">{o.name}</span>
                <Tag tone={o.eligible ? "good" : "mute"}>{o.eligible ? "Ready to make" : o.data_expired ? "Needs fresh data" : "Needs more data"}</Tag></Link></li>))}</ul>
          ) : <p className="text-sm text-muted-foreground">No idea had enough evidence.</p>}
          {r.results.length > 0 && <Link href={`/opportunities/manage?run=${r.id}`} className="mt-2 inline-flex items-center gap-1 text-sm font-medium underline underline-offset-2">Review all {r.results.length} <ArrowRight className="size-3.5" /></Link>}
        </div>
        <div className="min-w-0">
          <h3 className="mb-1 text-sm font-semibold">Trends</h3>
          {s.trends?.length ? <ul className="space-y-1">{s.trends.slice(0, 8).map((t: Any) => (
            <li key={t.keyword} className="flex items-center gap-2 text-sm">{t.direction === "rising" ? <TrendingUp className="size-4" aria-label="Rising" /> : <TrendingDown className="size-4" aria-label="Falling" />}<span>{t.keyword}</span><span className="text-xs text-muted-foreground">{t.where}</span></li>))}</ul>
            : <p className="text-sm text-muted-foreground">No clear change found.</p>}
        </div>
      </div>
      {s.tips?.length > 0 && <div className="mt-4"><Tip><span className="font-semibold">To get better results:</span><ul className="mt-1 list-disc pl-4">{s.tips.map((t: Any) => <li key={t.text}><Link href={t.link} className="underline underline-offset-2">{t.text}</Link></li>)}</ul></Tip></div>}
      <More label="Sources and checked keywords" className="mt-4" open={bad > 0}>
        <div className="grid gap-6 lg:grid-cols-2"><SourceList r={r} /><Candidates run={r.id} /></div>
      </More>
    </Panel>
  );
}

const CAND: Record<string, [string, Tone]> = { validated: ["Confirmed by a source", "good"], topic_only: ["Only the topic is confirmed", "info"], unverified: ["Not confirmed", "mute"], rejected: ["Not allowed", "bad"], candidate: ["Being checked", "mute"] };
const ORIGIN: Record<string, string> = { ai: "AI suggestion", rules: "Built-in list", calendar: "Calendar", alura: "Alura", pinterest: "Pinterest" };

function Candidates({ run }: { run: string }) {
  const q = useApi(`/market/candidates?run=${run}`);
  return (
    <Async q={q} rows={2}>{(d) => (
      <ul className="max-h-80 divide-y overflow-y-auto" tabIndex={0} aria-label="Checked keywords">{d.map((c: Any) => (
        <li key={c.id} className="flex flex-wrap items-center gap-2 py-1.5 text-sm" title={c.reason || c.origin_detail}><span className="min-w-0 flex-1 truncate">{c.phrase}</span><span className="text-xs text-muted-foreground">{ORIGIN[c.origin] ?? c.origin}</span><Tag tone={CAND[c.status]?.[1]}>{CAND[c.status]?.[0] ?? c.status}</Tag></li>))}</ul>
    )}</Async>
  );
}

// ---- settings: data sources ------------------------------------------------------------------------
const ACCESS: Record<string, string> = { open: "Free, no account", key: "Free account or plan", paid: "Paid, prepaid by you", permission: "Permission required", unavailable: "No authorised access" };
const OWN_TAB: Record<string, string> = { printful: "/settings?tab=suppliers", printify: "/settings?tab=suppliers", etsy: "/settings?tab=etsy" };

export function Sources() {
  const q = useApi("/market/sources");
  return (
    <Async q={q}>{(d) => (
      <div className="space-y-4">
        <Tip>Connect a source once and every collection uses it. The app never buys credits or subscriptions.</Tip>
        {[["Your sources", (s: Any) => s.access !== "unavailable"], ["No authorised automatic access", (s: Any) => s.access === "unavailable"]].map(([t, f]: Any) => (
          <section key={t} className="space-y-3"><h2 className="text-sm font-semibold">{t}</h2>
            <div className="grid items-start gap-3 lg:grid-cols-2">{d.sources.filter(f).map((s: Any) => <SourceCard key={[s.key, s.row?.enabled, s.row?.daily_limit, s.row?.monthly_limit].join()} s={s} />)}</div></section>))}
        <p className="text-xs text-muted-foreground">The term “Etsy” is a trademark of Etsy, Inc. This application uses data from Etsy-related services but is not endorsed or certified by Etsy. Alura figures: Data from <a href="https://alura.io" target="_blank" rel="noreferrer" className="underline">Alura</a>.</p>
      </div>
    )}</Async>
  );
}

function SourceCard({ s }: { s: Any }) {
  const { act } = useAct();
  const r = s.row;
  const [lim, setLim] = useState({ daily_limit: r?.daily_limit ?? "0", monthly_limit: r?.monthly_limit ?? "0" });
  const [st, setSt] = useState(""), [on, setOn] = useState<boolean>(!!r?.enabled);
  const put = (body: Any) => act(`/market/sources/${s.key}`, { method: "PUT", body }, { ok: "Saved" });
  const dirty = r && (Number(lim.daily_limit) !== Number(r.daily_limit) || Number(lim.monthly_limit) !== Number(r.monthly_limit));
  const problem = r && PROBLEM.includes(r.status);
  return (
    <Panel title={s.label} sub={s.measures} actions={<Tag tone={problem ? STATE[r.status][1] : STATE[s.state]?.[1]}>{problem ? STATE[r.status][0] : STATE[s.state]?.[0] ?? s.state}</Tag>}>
      <div className="space-y-3 text-sm">
        <p className="text-muted-foreground">{s.note}</p>
        <div>
          <KV k="Access" v={ACCESS[s.access]} />
          {s.verified && <KV k="Tested" v={s.verified} />}
          {s.access !== "unavailable" && <KV k="Past periods" v={s.snapshot_only ? "No, today only" : "Yes"} />}
          {r && <KV k="Last successful sync" v={r.last_success_at ? when(r.last_success_at) : "Never"} />}
          {problem && r.message && <p className="mt-1 text-xs text-red-700 dark:text-red-300">{r.message}</p>}
          {r?.quota?.remaining != null && <KV k="Left at provider" v={`${num(r.quota.remaining)}${r.quota.allowance ? ` of ${num(r.quota.allowance)}` : ""} ${s.unit}`} />}
          {r?.quota?.balance_usd != null && <KV k="Balance at provider" v={money(r.quota.balance_usd)} />}
          {s.unit && s.usage && <><KV k="Used today" v={cost(s.usage.today, s.unit)} /><KV k="Used this month" v={cost(s.usage.month, s.unit)} /></>}
        </div>
        {s.unit && r && (
          <div className="grid grid-cols-2 gap-3">
            <Field label={`Daily limit (${s.unit})`}><Input inputMode="decimal" value={lim.daily_limit} onChange={(e) => setLim({ ...lim, daily_limit: e.target.value })} /></Field>
            <Field label={`Monthly limit (${s.unit})`}><Input inputMode="decimal" value={lim.monthly_limit} onChange={(e) => setLim({ ...lim, monthly_limit: e.target.value })} /></Field>
            {dirty && <Go size="sm" className="col-span-2" run={() => put(lim)}>Save limits</Go>}
          </div>
        )}
        {s.access === "permission" && (r.config.permission_confirmed_by
          ? <div className="flex flex-wrap items-center gap-2"><span>Confirmed by {r.config.permission_confirmed_by} on {day(r.config.permission_confirmed_at)}</span><Go size="xs" variant="outline" run={() => act("/market/etsy-permission", { body: { statement: "REVOKE" } }, { ok: "Switched off" })}>Withdraw</Go></div>
          : <More label="I have Etsy’s written permission"><p className="mb-2 text-xs text-muted-foreground">The app cannot check this. Type <strong>I HAVE ETSY&apos;S WRITTEN PERMISSION</strong> to confirm it. Your statement is kept in the audit log.</p><div className="flex gap-2"><Input aria-label="Confirmation sentence" value={st} onChange={(e) => setSt(e.target.value)} /><Go size="sm" disabled={!st} run={() => act("/market/etsy-permission", { body: { statement: st } }, { ok: "Recorded" })}>Confirm</Go></div></More>)}
        {r && <div className="flex flex-wrap items-center gap-2">
          {s.access !== "permission" && <Check checked={on} onChange={async (v) => { setOn(v); if (!(await put({ enabled: v }))) setOn(!v); }}>Use this source</Check>}
          <Go size="sm" variant="outline" className="ml-auto" disabled={s.credential && s.access !== "open" && !s.connected} run={async () => { const x = await act(`/market/sources/${s.key}/test`, { method: "POST" }); if (x) (x.ok ? toast.success : toast.error)(x.message); }}>Test connection</Go>
        </div>}
        {s.credential && (OWN_TAB[s.credential]
          ? <Link href={OWN_TAB[s.credential]} className="inline-flex items-center gap-1 underline underline-offset-2"><Settings2 className="size-3.5" /> {s.connected ? `Key saved ${s.hint}. Change it` : "Add its key"}</Link>
          : <More label={s.connected ? `Key saved ${s.hint}. Change it` : "Connect"} open={false}><Cred provider={s.credential} bare /></More>)}
        {s.signup && <a href={s.signup} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-xs underline underline-offset-2">{s.access === "unavailable" || s.access === "permission" ? "Read more" : "Create an account"} <ExternalLink className="size-3" /></a>}
      </div>
    </Panel>
  );
}

// ---- automations: schedule -------------------------------------------------------------------------
const EVERY: [string, string][] = [["6", "Every 6 hours"], ["12", "Every 12 hours"], ["24", "Every day"], ["168", "Every week"], ["custom", "Custom"]];

export function MarketSchedule({ mode, row }: { mode: string; row?: Any }) {
  const q = useApi("/settings");
  return <Async q={q} rows={1}>{(d) => <Schedule key={JSON.stringify(d.market)} v={d.market} mode={mode} row={row} />}</Async>;
}

function Schedule({ v, mode, row }: { v: Any; mode: string; row?: Any }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>(v);
  const [custom, setCustom] = useState(!EVERY.some(([k]) => k === String(v.every_hours)));
  const dirty = JSON.stringify(f) !== JSON.stringify(v);
  const bad = !(Number(f.every_hours) >= 1 && Number(f.every_hours) <= 720);
  return (
    <Panel title="Automatic market research" sub="Runs on its own while the app is running. No browser needs to be open."
      actions={dirty && <><Button size="sm" variant="ghost" onClick={() => setF(v)}>Discard</Button><Go size="sm" disabled={bad} run={() => act("/settings/market", { method: "PUT", body: { ...f, every_hours: Number(f.every_hours), max_keywords: Number(f.max_keywords) } }, { ok: "Saved" })}>Save</Go></>}>
      <div className="space-y-3">
        <Check checked={f.schedule_enabled} onChange={(x) => setF({ ...f, schedule_enabled: x })}>Fetch market data automatically</Check>
        {f.schedule_enabled && mode === "manual" && <Tip>The app is in manual mode, so nothing runs on a schedule. Choose Semi-automatic above to use this.</Tip>}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Field label="How often"><Pick value={custom ? "custom" : String(f.every_hours)} onChange={(x) => { setCustom(x === "custom"); if (x !== "custom") setF({ ...f, every_hours: Number(x) }); }} options={EVERY} /></Field>
          {custom && <Field label="Every (hours)"><Input inputMode="numeric" value={f.every_hours} onChange={(e) => setF({ ...f, every_hours: e.target.value })} /></Field>}
          <Field label="Period"><Pick value={f.schedule_period} onChange={(x) => setF({ ...f, schedule_period: x })} options={PERIODS.slice(0, 3).map(([k, l]) => [k, l] as [string, string])} /></Field>
          <Field label="Keywords per run"><Input inputMode="numeric" value={f.max_keywords} onChange={(e) => setF({ ...f, max_keywords: e.target.value })} /></Field>
        </div>
        <Check checked={f.use_ai} onChange={(x) => setF({ ...f, use_ai: x })}>Use AI to suggest keywords and ideas <span className="text-muted-foreground">(within your AI limits; suggestions stay unconfirmed until a source confirms them)</span></Check>
        {row && <p className="text-xs text-muted-foreground">{row.last_run ? `Last run ${when(row.last_run)}` : "Not run yet"}{row.on && row.next_run ? ` · next ${when(row.next_run)}` : ""}. Connected sources keep their own limits in <Link href="/settings?tab=sources" className="underline">Data sources</Link>.</p>}
      </div>
    </Panel>
  );
}
