"use client";

import { useState } from "react";
import { Hand, OctagonX, Play, Rocket, ShieldCheck, Zap } from "lucide-react";
import { useAct } from "@/components/act";
import { MarketSchedule } from "@/components/market";
import { Async, Bar, Check, Field, Go, Page, Panel, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Any, human, money, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const MODES: [string, string, string, React.ElementType][] = [
  ["manual", "Manual", "You start every operation. Nothing runs on a schedule.", Hand],
  ["semi", "Semi-automatic", "Researches, prepares and analyses on a schedule. You approve important actions. Recommended.", ShieldCheck],
  ["autonomous", "Autonomous", "Also submits supplier orders and tracking where you allow it, inside your limits. Publishing still needs you.", Zap],
];
const NUMS: [string, string, string][] = [
  ["research_interval_hours", "Research every (hours)", "Work"], ["opportunities_per_run", "Ideas per research run", "Work"], ["max_daily_designs", "Design generations per day", "Work"], ["max_daily_drafts", "Draft listings per day", "Work"],
  ["max_order_cost", "Maximum per supplier order", "Money"], ["daily_supplier_limit", "Supplier spend per day", "Money"], ["max_financial_exposure", "Maximum open exposure", "Money"], ["ad_monthly_limit", "Advertising per month", "Money"],
  ["ai_daily_limit", "AI spend per day (USD)", "AI"], ["ai_monthly_limit", "AI spend per month (USD)", "AI"], ["ai_confirm_above", "Confirm AI calls above (USD)", "AI"],
];

export default function Automations() {
  const q = useApi("/automation");
  return <Page title="Automations" sub="What the application may do on its own, and within which limits."><Async q={q}>{(d) => <Body key={JSON.stringify(d.settings)} d={d} />}</Async></Page>;
}

function Body({ d }: { d: Any }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>(d.settings), [live, setLive] = useState(false), [phrase, setPhrase] = useState("");
  const dirty = JSON.stringify(f) !== JSON.stringify(d.settings);
  const save = () => act("/settings/automation", { method: "PUT", body: f }, { ok: "Saved" });
  const stopped = d.settings.emergency_stop, m = (v: Any) => money(v, d.currency), b = d.ai_budget;
  const meters: [string, number, number, (v: Any) => string][] = [["AI spend today", b.today, b.daily_limit, (v) => money(v)], ["AI spend this month", b.month, b.monthly_limit, (v) => money(v)], ["Supplier spend today", d.supplier_today, d.settings.daily_supplier_limit, m], ["Open exposure", d.exposure, d.settings.max_financial_exposure, m]];
  return (
    <div className="space-y-4">
      <section className={cn("flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4", stopped ? "border-red-600/40 bg-red-600/10" : "bg-card")}>
        <div className="flex items-start gap-3"><OctagonX className={cn("mt-0.5 size-5", stopped ? "text-red-700 dark:text-red-300" : "text-muted-foreground")} /><div><p className="text-sm font-semibold">{stopped ? "Emergency stop is active" : "Emergency stop"}</p><p className="text-sm text-muted-foreground">{stopped ? "Scheduled jobs are paused and every external action is refused." : "Immediately cancels queued jobs and blocks all external actions."}</p></div></div>
        {stopped ? <Go variant="outline" run={() => act("/automation/resume", { method: "POST" }, { ok: "Resumed", confirm: { title: "Resume automation?", message: "Scheduled jobs start again according to your settings.", confirm: "Resume" } })}><Play /> Resume</Go> : <Go variant="destructive" run={() => act("/automation/stop", { method: "POST" }, { ok: "Stopped" })}><OctagonX /> Stop now</Go>}
      </section>
      <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Operating mode">{MODES.map(([k, l, t, I]) => <button key={k} role="radio" aria-checked={f.mode === k} onClick={() => setF({ ...f, mode: k })} className={cn("rounded-xl border bg-card p-4 text-left", f.mode === k && "border-primary ring-2 ring-primary/25")}><span className="flex items-center gap-2 text-sm font-semibold"><I className="size-4" />{l}</span><span className="mt-1 block text-sm text-muted-foreground">{t}</span></button>)}</div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Limits" className="lg:col-span-2" actions={dirty && <><Button size="sm" variant="ghost" onClick={() => setF(d.settings)}>Discard</Button><Go size="sm" run={save}>Save changes</Go></>}>
          {["Work", "Money", "AI"].map((g) => <div key={g} className="mb-4 last:mb-0"><h3 className="mb-2 text-xs font-semibold text-muted-foreground">{g === "Money" ? `Money (${d.currency})` : g}</h3><div className="grid grid-cols-2 gap-3 md:grid-cols-4">{NUMS.filter((n) => n[2] === g).map(([k, l]) => <Field key={k} label={l}><Input inputMode="decimal" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>)}</div></div>)}
          <div className="space-y-2 border-t pt-3">
            <Check checked={f.require_publish_confirmation} onChange={(v) => setF({ ...f, require_publish_confirmation: v })}>Ask again before publishing an approved listing</Check>
            <Check checked={f.auto_prepare_fulfillment} onChange={(v) => setF({ ...f, auto_prepare_fulfillment: v })}>Validate new orders and prepare fulfilment automatically</Check>
            <Check checked={f.auto_submit_fulfillment} onChange={(v) => setF({ ...f, auto_submit_fulfillment: v })}>Submit supplier orders automatically <span className="text-muted-foreground">(autonomous mode only; never for loss-making or personalized orders)</span></Check>
            <Check checked={f.auto_sync_tracking} onChange={(v) => setF({ ...f, auto_sync_tracking: v })}>Send tracking to Etsy automatically <span className="text-muted-foreground">(autonomous mode only; Etsy emails the buyer)</span></Check>
          </div>
        </Panel>
        <div className="space-y-4">
          <Panel title="Usage against limits"><div className="space-y-3">{meters.map(([l, v, max, fmt]) => <div key={l} className="text-sm"><div className="flex justify-between"><span>{l}</span><span className="tabular-nums">{fmt(v)} of {fmt(max)}</span></div><Bar v={Number(max) ? (Number(v) / Number(max)) * 100 : 0} tone={Number(max) && Number(v) / Number(max) > 0.8 ? "bg-amber-500" : "primary"} /></div>)}<div className="flex justify-between border-t pt-2 text-sm"><span>Available capital</span><span className="font-medium tabular-nums">{m(d.available_capital)}</span></div></div></Panel>
          <Panel title="Live actions"><p className="text-sm text-muted-foreground">Two locks protect your accounts: a server setting and this switch. Both must be open before anything outside this app can change.</p>
            <ul className="mt-3 space-y-1.5 text-sm"><li className="flex justify-between">Server lock <Tag tone={d.live_latch ? "good" : "mute"}>{d.live_latch ? "Open" : "Closed"}</Tag></li><li className="flex justify-between">Live switch <Tag tone={d.settings.live_actions_enabled ? "good" : "mute"}>{d.settings.live_actions_enabled ? "On" : "Off"}</Tag></li></ul>
            <div className="mt-3">{d.settings.live_actions_enabled ? <Go size="sm" variant="outline" run={() => act("/automation/live", { body: { enabled: false } }, { ok: "Live actions off" })}>Turn off</Go> : <Button size="sm" variant="outline" disabled={!d.live_latch} onClick={() => setLive(true)}><Rocket /> Turn on</Button>}</div>{!d.live_latch && <p className="mt-2 text-xs text-muted-foreground">Set ACM_ALLOW_LIVE_ACTIONS=true in .env and restart to open the server lock.</p>}</Panel>
        </div>
      </div>
      <MarketSchedule mode={f.mode} row={d.schedule.find((s: Any) => s.kind === "research.collect")} />
      <Panel title="Schedule" flush><ul className="divide-y">{d.schedule.map((s: Any) => <li key={s.kind} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm"><span className="min-w-44 font-medium">{s.kind === "research.collect" ? "Fetch market data" : human(s.kind)}</span><span className="text-muted-foreground">every {s.hours} h</span>{s.on ? <Tag tone="good">On</Tag> : <Tag title={s.why}>Off: {s.why}</Tag>}<span className="text-xs text-muted-foreground">{s.last_run ? `Last ${when(s.last_run)}` : "Not run yet"}{s.next_run && ` · next ${when(s.next_run)}`}</span>{s.last_status && <Status v={s.last_status} />}<Go size="xs" variant="outline" className="ml-auto" run={() => act("/automation/run", { body: { kind: s.kind } }, { ok: "Finished" })}><Play /> Run now</Go></li>)}</ul></Panel>
      <Panel title="Agents" sub="Each has one responsibility, typed inputs and outputs, and a hard boundary." flush><div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground">{["Agent", "Responsibility", "Engine", "Reads", "Writes", "Cannot"].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead><tbody>{d.agents.map((a: Any) => <tr key={a.key} className="border-b align-top last:border-0"><td className="px-4 py-2 font-medium whitespace-nowrap">{a.name}</td><td className="px-4 py-2">{a.does}</td><td className="px-4 py-2"><Tag tone={a.engine === "deterministic" ? "mute" : "info"}>{a.engine === "both" ? "Rules + AI" : human(a.engine)}</Tag></td><td className="px-4 py-2 text-muted-foreground">{a.reads}</td><td className="px-4 py-2 text-muted-foreground">{a.writes}</td><td className="px-4 py-2 text-muted-foreground">{a.cannot}</td></tr>)}</tbody></table></div></Panel>
      <Dialog open={live} onOpenChange={setLive}><DialogContent><DialogHeader><DialogTitle>Turn on live actions?</DialogTitle><DialogDescription>Approved actions will reach Etsy and your suppliers and may cost real money. Type ENABLE LIVE to confirm.</DialogDescription></DialogHeader><Input aria-label="Confirmation" value={phrase} onChange={(e) => setPhrase(e.target.value)} /><Go variant="destructive" disabled={phrase !== "ENABLE LIVE"} run={async () => { if (await act("/automation/live", { body: { enabled: true, confirm: phrase } }, { ok: "Live actions on" })) setLive(false); }}>Turn on</Go></DialogContent></Dialog>
    </div>
  );
}
