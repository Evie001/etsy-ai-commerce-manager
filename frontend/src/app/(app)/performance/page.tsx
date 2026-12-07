"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, CircleAlert, FlaskConical, Info, Plus } from "lucide-react";
import { useAct } from "@/components/act";
import { Async, Empty, Field, Go, Page, Panel, Pick, Tag, type Tone, useApi, useTab } from "@/components/kit";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { More } from "@/components/friendly";
import { SectionStatus, Signed, Stage } from "@/components/v2";
import { Any, day, money, num, pct, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const REC_TONE: Record<string, Tone> = { expand: "good", maintain: "good", improve: "warn", reprice: "warn", pause: "bad", discontinue: "bad", collect_more: "mute" };
const DIAG_TONE: Record<string, Tone> = { loss: "bad", margin: "warn", no_orders: "warn", visibility: "warn", no_data: "mute", too_little: "mute", healthy: "good" };
const VERDICTS: [string, string][] = [["keep", "Keep the change"], ["revise", "Revise and test again"], ["stop", "Stop: undo the change"], ["inconclusive", "Inconclusive"]];

export default function Performance() {
  const [tab, setTab] = useTab("review");
  const q = useApi("/performance");
  const [draft, setDraft] = useState<Any>(null);
  const plan = (t: Any) => { setDraft(t); setTab("experiments"); };
  return (
    <Page title="Results" sub="Your weekly review: which listing needs attention, what the figures say, and one thing to do next. No strong conclusion is drawn from too little data, and nothing here changes a listing or spends money.">
      <Async q={q} rows={4}>{(d) => (
        <>
          {/* Four counts as one ruled line of figures; with nothing live there is nothing to count, and the page says so once. */}
          {d.summary.live || d.summary.orders || d.summary.running_experiments ? (
            <dl className="grid grid-cols-2 divide-border/80 border-y border-border/80 lg:grid-cols-4 lg:divide-x">
              <Box label="Live products" v={num(d.summary.live)} />
              <Box label="Orders (all time)" v={num(d.summary.orders)} />
              <Box label="Running experiments" v={num(d.summary.running_experiments)} />
              <Box label="Need more evidence" v={num(d.summary.need_evidence)} note={`A listing needs ${d.thresholds.visits} visits and ${d.thresholds.days} days`} />
            </dl>
          ) : (
            <p className="border-y border-border/80 py-4 text-[15px] text-pretty"><span className="font-semibold">Nothing is live yet.</span> <span className="text-muted-foreground">Results appear once a listing is on Etsy and has visits. A listing needs {d.thresholds.visits} visits and {d.thresholds.days} days before the review draws a conclusion.</span></p>
          )}
          <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
            <div className="overflow-x-auto"><TabsList><TabsTrigger value="review">Weekly review</TabsTrigger><TabsTrigger value="products">Products</TabsTrigger><TabsTrigger value="experiments">Experiments</TabsTrigger><TabsTrigger value="decisions">Decision history</TabsTrigger></TabsList></div>
            <TabsContent value="review" className="mt-4"><Weekly plan={plan} /></TabsContent>
            <TabsContent value="products" className="mt-4"><Products rows={d.products} cur={d.currency} /></TabsContent>
            <TabsContent value="experiments" className="mt-4"><Experiments rows={d.experiments} products={d.products} draft={draft} clear={() => setDraft(null)} /></TabsContent>
            <TabsContent value="decisions" className="mt-4"><Decisions rows={d.decisions} /></TabsContent>
          </Tabs>
          {d.notes.length > 0 && <More label="How to read these figures" open={false}><ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">{d.notes.map((n: string) => <li key={n}>{n}</li>)}</ul></More>}
        </>
      )}</Async>
      <SectionStatus section="performance" />
    </Page>
  );
}

function Box({ label, v, note }: { label: string; v: string; note?: string }) {
  return <div className="px-4 py-3 first:pl-0 max-lg:odd:pl-0"><dt className="text-xs text-muted-foreground">{label}</dt><dd className="font-display text-3xl leading-tight font-extrabold tracking-[-0.02em] tabular-nums">{v}</dd>{note && <dd className="text-xs text-muted-foreground">{note}</dd>}</div>;
}

// ---- weekly review ---------------------------------------------------------------------------------------------------------
function Weekly({ plan }: { plan: (t: Any) => void }) {
  const q = useApi("/review/weekly");
  return (
    <Async q={q} rows={3}>{(r) => (
      <div className="space-y-4">
        <p className="text-sm text-muted-foreground">Week of {day(r.period.from)} – {day(r.period.to)}, compared with {day(r.prior_period.from)} – {day(r.prior_period.to)}. Books: <Tag tone={r.books.status === "reconciled" ? "good" : "warn"}>{r.books.label}</Tag></p>
        {r.alerts.map((a: Any, i: number) => <Link key={i} href={a.href} role="alert" className="flex items-start gap-2 rounded-xl bg-red-600/10 px-4 py-3 text-sm text-red-900 hover:bg-red-600/15 dark:text-red-100"><CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600" />{a.text}</Link>)}
        {r.lead ? <Lead x={r.lead} cur={r.currency} plan={plan} /> : r.items.length ? <p className="rounded-xl bg-emerald-600/5 p-4 text-sm">No listing needs attention this week. Keep entering your figures.</p>
          : <p className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm"><span className="text-muted-foreground">To start the weekly review, add your listing and its Shop Manager figures.</span><Link href="/shop" className="ink-link font-medium">Open My shop data <ArrowRight className="inline size-3.5" aria-hidden /></Link></p>}
        {r.items.filter((x: Any) => x !== r.lead && x.product.id !== r.lead?.product.id).map((x: Any) => <Row key={x.product.id} x={x} cur={r.currency} plan={plan} />)}
        <ul className="space-y-1 text-xs text-muted-foreground">{r.notes.map((n: string) => <li key={n} className="flex gap-1.5"><Info className="mt-0.5 size-3 shrink-0" />{n}</li>)}</ul>
      </div>
    )}</Async>
  );
}

function Action({ a, plan }: { a: Any; plan: (t: Any) => void }) {
  if (a.kind === "experiment") return <Button onClick={() => plan(a.template)}><FlaskConical /> {a.label}</Button>;
  if (a.href) return <Link href={a.href} className={buttonVariants({ variant: a.kind === "fix" ? "default" : "outline" })}>{a.label}</Link>;
  return <span className="text-sm font-medium">{a.label}</span>;
}

function Lead({ x, cur, plan }: { x: Any; cur: string; plan: (t: Any) => void }) {
  const g = x.diagnosis;
  return (
    <section aria-label="Needs attention first" className={cn("rounded-2xl p-5 ring-1", g.urgent ? "bg-red-600/5 ring-red-600/30" : "bg-amber-500/8 ring-amber-600/30")}>
      <p className="text-xs font-semibold text-muted-foreground">Needs attention first</p>
      <h2 className="mt-1 text-xl font-semibold"><Link href={`/products/${x.product.id}`} className="hover:text-primary">{x.product.name}</Link>: {g.title}</h2>
      <p className="mt-1 text-[15px]">{g.observation}</p>
      {g.hypotheses.length > 0 && <><p className="mt-2 text-xs font-medium text-muted-foreground">Possible causes (to test, not facts)</p><ul className="list-disc pl-5 text-sm">{g.hypotheses.map((h: string) => <li key={h}>{h}</li>)}</ul></>}
      <div className="mt-3 flex flex-wrap items-center gap-3"><Action a={g.action} plan={plan} />
        <span className="text-xs text-muted-foreground">{g.action.detail ?? ""} Review again on {day(g.review_on)}. Evidence: {g.strength}. Based on {g.basis}.</span></div>
      <Figures x={x} cur={cur} />
    </section>
  );
}

function Row({ x, cur, plan }: { x: Any; cur: string; plan: (t: Any) => void }) {
  const g = x.diagnosis;
  return (
    <article className="rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2"><Tag tone={DIAG_TONE[g.key]}>{g.title}</Tag><Link href={`/products/${x.product.id}`} className="min-w-0 flex-1 font-medium hover:text-primary">{x.product.name}</Link>
        <span className="text-xs text-muted-foreground">{x.product.days_live} days live</span>{x.experiment && <Tag tone="info">Experiment {x.experiment.status}</Tag>}</div>
      <p className="mt-1 text-sm">{g.observation}</p>
      {g.hypotheses.length > 0 && <p className="text-xs text-muted-foreground">Possible causes: {g.hypotheses.join("; ")}.</p>}
      <div className="mt-2 flex flex-wrap items-center gap-3"><Action a={g.action} plan={plan} /><span className="text-xs text-muted-foreground">{g.action.detail ?? ""} Review again on {day(g.review_on)}.</span></div>
      <Figures x={x} cur={cur} />
    </article>
  );
}

const WEEK: [string, string, boolean][] = [["impressions", "Impressions", false], ["views", "Views", false], ["visits", "Visits", false], ["orders", "Orders", false], ["conversion", "Conversion", false],
  ["revenue", "Revenue", true], ["fees", "Fees", true], ["refunds", "Refunds", true], ["profit", "Profit", true]];

function Figures({ x, cur }: { x: Any; cur: string }) {
  const show = (w: Any, k: string, m: boolean) => (w == null ? "—" : w[k] == null ? <span className="text-muted-foreground" title="Not entered">unknown</span>
    : m ? <Signed v={w[k]} cur={cur} className="text-foreground" /> : k === "conversion" ? pct(w[k], 2) : num(w[k]));
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full min-w-[36rem] text-sm">
        <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal" />{WEEK.map(([k, l]) => <th key={k} className="text-right font-normal">{l}</th>)}<th className="text-right font-normal">Time</th></tr></thead>
        <tbody>
          <tr><td className="text-xs text-muted-foreground">This week</td>{WEEK.map(([k, , m]) => <td key={k} className="text-right tabular-nums">{show(x.week, k, m)}</td>)}<td className="text-right">{x.product.time_hours ? `${x.product.time_hours} h total` : "not recorded"}</td></tr>
          <tr><td className="text-xs text-muted-foreground">Week before</td>{WEEK.map(([k, , m]) => <td key={k} className="text-right tabular-nums">{show(x.prior, k, m)}</td>)}<td /></tr>
          <tr><td className="text-xs text-muted-foreground">Since launch</td>{WEEK.map(([k, , m]) => <td key={k} className="text-right tabular-nums">{show(x.since_launch, k, m)}</td>)}<td /></tr>
        </tbody>
      </table>
      {x.week.gaps.length > 0 && <p className="mt-1 text-xs text-muted-foreground">Gaps this week: {x.week.gaps.join("; ")}.</p>}
      {x.week.conversion == null && <p className="text-xs text-muted-foreground">{x.week.conversion_basis}</p>}
    </div>
  );
}

// ---- products --------------------------------------------------------------------------------------------------------------
function Products({ rows, cur }: { rows: Any[]; cur: string }) {
  const { act } = useAct();
  if (!rows.length) return <Empty title="No products yet">Approve an opportunity to start one, or add an existing Etsy listing in My shop data.</Empty>;
  return (
    <div className="space-y-3">{rows.map((r) => {
      const m = r.metrics, rec = r.recommendation;
      return (
        <article key={r.id} className="rounded-xl border bg-card p-4">
          <div className="flex flex-wrap items-center gap-2"><Stage s={r.lifecycle} /><Link href={`/products/${r.id}`} className="min-w-0 flex-1 font-medium hover:text-primary">{r.name}</Link>
            {r.days_live != null && <span className="text-xs text-muted-foreground">{r.days_live} days live</span>}</div>
          {r.days_live != null ? (
            <dl className="mt-2 grid grid-cols-3 gap-2 text-sm sm:grid-cols-4 lg:grid-cols-8">
              <M k="Impressions" v={m.impressions != null ? num(m.impressions) : "Not available"} /><M k="Visits" v={m.has_visit_data ? num(m.visits) : "Not entered"} /><M k="Views" v={m.views != null ? num(m.views) : "—"} />
              <M k="Orders" v={num(m.orders)} /><M k="Conversion" v={m.conversion != null ? pct(m.conversion, 2) : "—"} /><M k="Revenue" v={<Signed v={m.revenue} cur={cur} className="text-foreground" />} />
              <M k="Actual profit" v={<Signed v={m.profit} cur={cur} />} /><M k="Time invested" v={r.time_hours ? `${r.time_hours} h` : "Not recorded"} />
            </dl>
          ) : <p className="mt-1 text-sm text-muted-foreground">Not published yet: performance starts when it goes live.</p>}
          {rec && <p className="mt-2 text-sm"><Tag tone={REC_TONE[rec.action]}>{rec.label}</Tag> {rec.reason} <span className="text-xs text-muted-foreground">Based on {rec.basis}.</span></p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {r.lifecycle.key === "paused" || r.lifecycle.key === "discontinued"
              ? <Go size="sm" variant="outline" run={() => act(`/performance/products/${r.id}/state`, { body: { state: "active" } }, { ok: "Active again" })}>Make active again</Go>
              : r.days_live != null && <Go size="sm" variant="outline" run={() => act(`/performance/products/${r.id}/state`, { body: { state: "paused", reason: rec?.reason ?? "" } }, { ok: "Paused" })}>Pause</Go>}
            {r.lifecycle.key !== "discontinued" && r.days_live != null && <Go size="sm" variant="ghost" run={() => act(`/performance/products/${r.id}/state`, { body: { state: "discontinued", reason: rec?.reason ?? "" } }, { ok: "Discontinued", confirm: { title: "Discontinue this product?", message: "It is marked as stopped and recorded in your decision history. Nothing is changed on Etsy automatically.", confirm: "Discontinue", danger: true } })}>Discontinue</Go>}
            <TimeInput id={r.id} hours={r.time_hours} />
          </div>
        </article>
      );
    })}</div>
  );
}

function M({ k, v }: { k: string; v: React.ReactNode }) {
  return <div><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-medium tabular-nums">{v}</dd></div>;
}

function TimeInput({ id, hours }: { id: string; hours: number }) {
  const { act } = useAct();
  const [h, setH] = useState(String(hours || ""));
  return (
    <span className="inline-flex items-center gap-1">
      <Input aria-label="Hours invested" type="number" min="0" step="0.5" className="h-8 w-20" value={h} onChange={(e) => setH(e.target.value)} placeholder="Hours" />
      <Go size="sm" variant="ghost" run={() => act(`/performance/products/${id}/time`, { method: "PUT", body: { minutes: Math.round(Number(h || 0) * 60) } }, { ok: "Time saved" })}>Save hours</Go>
    </span>
  );
}

// ---- experiments -----------------------------------------------------------------------------------------------------------
function Experiments({ rows, products, draft, clear }: { rows: Any[]; products: Any[]; draft: Any; clear: () => void }) {
  const [add, setAdd] = useState(false);
  const open = add || !!draft;
  return (
    <div className="space-y-3">
      {!open && <Button variant="outline" onClick={() => setAdd(true)}><Plus /> New experiment</Button>}
      {open && <NewExperiment key={draft?.title ?? "new"} products={products} draft={draft} done={() => { setAdd(false); clear(); }} />}
      {rows.length === 0 && !open && <Empty icon={FlaskConical} title="No experiments yet">Change one thing at a time (a photo, the price, the title) and compare it with the period before.</Empty>}
      {rows.map((e) => <Experiment key={e.id} e={e} />)}
    </div>
  );
}

function NewExperiment({ products, draft, done }: { products: Any[]; draft: Any; done: () => void }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ product_id: draft?.product_id ?? "", title: draft?.title ?? "", hypothesis: draft?.hypothesis ?? "", change: draft?.change ?? "",
    metric: draft?.metric ?? "orders", target: draft?.target ?? "", budget: "0", review_days: String(draft?.review_days ?? 30), start_now: true });
  const name = products.find((p) => p.id === f.product_id)?.name;
  return (
    <Panel title={draft ? `Experiment for ${name ?? "this listing"}` : "New experiment"} sub="One change, one hypothesis, one metric. The figures before the change are taken from what you already recorded: no retyping. You make the change on Etsy yourself; the app changes nothing.">
      <div className="grid gap-3 sm:grid-cols-2">
        {!draft && <Field label="Listing"><Pick value={f.product_id} onChange={(v) => setF({ ...f, product_id: v })} options={[["", "Not tied to a listing"], ...products.map((p) => [p.id, p.name] as [string, string])]} /></Field>}
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="New first photo" /></Field>
        <Field label="The one change you make" className="sm:col-span-2" hint="Replace the … with what you will actually do."><Input value={f.change} onChange={(e) => setF({ ...f, change: e.target.value })} /></Field>
        <Field label="Hypothesis" className="sm:col-span-2"><Textarea rows={2} value={f.hypothesis} onChange={(e) => setF({ ...f, hypothesis: e.target.value })} /></Field>
        <Field label="Metric"><Pick value={f.metric} onChange={(v) => setF({ ...f, metric: v })} options={[["orders", "Orders"], ["visits", "Visits"], ["favorites", "Favorites"], ["conversion", "Conversion"], ["revenue", "Revenue"], ["profit", "Profit"]]} /></Field>
        <Field label="Success looks like"><Input value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} placeholder="2 orders in 30 days" /></Field>
        <Field label="Budget (from the experiment budget)" hint="0 for a free change. Money is only held, never spent by the app."><Input type="number" min="0" step="0.01" value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} /></Field>
        <Field label="Review after (days)"><Input type="number" min="1" value={f.review_days} onChange={(e) => setF({ ...f, review_days: e.target.value })} /></Field>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Go disabled={f.title.trim().length < 3 || f.hypothesis.trim().length < 10 || f.change.trim().length < 3 || f.change.includes("…")}
          run={async () => { const r = await act("/experiments", { body: { ...f, product_id: f.product_id || null, start_now: true } }, { ok: "Experiment started: the figures before the change are recorded" }); if (r) done(); }}>I made the change today: start</Go>
        <Go variant="outline" disabled={f.title.trim().length < 3 || f.hypothesis.trim().length < 10}
          run={async () => { const r = await act("/experiments", { body: { ...f, product_id: f.product_id || null, start_now: false } }, { ok: "Experiment planned" }); if (r) done(); }}>Plan it for later</Go>
        <Button variant="ghost" onClick={done}>Cancel</Button>
      </div>
    </Panel>
  );
}

const CMP: [string, string, boolean][] = [["visits_known", "Visits", false], ["orders", "Orders", false], ["conversion", "Conversion %", false], ["visits_per_day", "Visits / day", false],
  ["orders_per_day", "Orders / day", false], ["revenue", "Revenue", true], ["fees", "Fees", true], ["profit", "Profit", true]];

function Experiment({ e }: { e: Any }) {
  const { act } = useAct();
  const [verdict, setVerdict] = useState("inconclusive"), [outcome, setOutcome] = useState(""), [hours, setHours] = useState("");
  const cur = e.current, base = e.baseline;
  return (
    <article className="rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2"><Tag tone={e.status === "running" ? "info" : e.status === "concluded" ? "good" : "mute"}>{e.status}</Tag><span className="min-w-0 flex-1 font-medium">{e.title}</span>
        {e.product && <Link href={`/products/${e.product.id}`} className="text-xs text-primary">{e.product.name}</Link>}{e.review_on && <span className={cn("text-xs", e.due ? "font-semibold text-amber-700" : "text-muted-foreground")}>{e.due ? "Due for review" : "Review on"} {day(e.review_on)}</span>}</div>
      <p className="mt-1 text-sm"><span className="text-muted-foreground">Change:</span> {e.change || "—"}</p>
      <p className="text-sm"><span className="text-muted-foreground">Hypothesis:</span> {e.hypothesis}</p>
      <p className="text-sm"><span className="text-muted-foreground">Metric:</span> {e.metric}{e.target && ` · success: ${e.target}`} · <span className="text-muted-foreground">Cost:</span> {money(e.budget)} held{e.time_minutes ? `, ${(e.time_minutes / 60).toFixed(1)} h` : ""}</p>
      {(base || cur) && (
        <table className="mt-2 w-full max-w-xl text-sm"><thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal" /><th className="text-right font-normal">Before{base ? ` (${base.days} days)` : ""}</th><th className="text-right font-normal">During{cur ? ` (${cur.days} days)` : ""}</th></tr></thead>
          <tbody>{CMP.map(([k, l, m]) => <tr key={k} className={k.startsWith(e.metric) ? "font-semibold" : ""}><td>{l}</td><td className="text-right tabular-nums">{base?.[k] == null ? "—" : m ? money(base[k]) : String(base[k])}</td><td className="text-right tabular-nums">{cur?.[k] == null ? "—" : m ? money(cur[k]) : String(cur[k])}</td></tr>)}</tbody></table>
      )}
      {e.limitations.length > 0 && <div className="mt-2 text-xs text-muted-foreground"><p className="font-medium">Limitations</p><ul className="list-disc pl-4">{e.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul></div>}
      {e.status === "planned" && <Go className="mt-2" size="sm" run={() => act(`/experiments/${e.id}/start`, { method: "POST" }, { ok: "Experiment started: the figures before the change are recorded" })}>I made the change: start now</Go>}
      {e.status === "running" && (
        <div className="mt-3 grid gap-2 sm:grid-cols-[13rem_1fr_7rem_auto] sm:items-end">
          <Field label="Decision"><Pick value={verdict} onChange={setVerdict} options={VERDICTS} /></Field>
          <Field label="Reason (required)"><Input value={outcome} onChange={(x) => setOutcome(x.target.value)} placeholder="What the figures showed" /></Field>
          <Field label="Hours spent"><Input type="number" min="0" step="0.5" value={hours} onChange={(x) => setHours(x.target.value)} /></Field>
          <div className="flex gap-2"><Go size="sm" disabled={outcome.trim().length < 3} run={() => act(`/experiments/${e.id}/conclude`, { body: { verdict, outcome, time_minutes: Math.round(Number(hours || 0) * 60) } }, { ok: "Decision recorded" })}>Record decision</Go>
            <Go size="sm" variant="ghost" run={() => act(`/experiments/${e.id}/conclude`, { body: { abandon: true, outcome } }, { ok: "Experiment abandoned" })}>Abandon</Go></div>
        </div>
      )}
      {e.status === "concluded" && <p className="mt-2 text-sm"><Tag tone="good">{e.verdict_label}</Tag> {e.outcome}</p>}
      {e.history.length > 0 && <p className="mt-2 text-xs text-muted-foreground">History: {e.history.slice().reverse().map((h: Any) => `${h.decision.replace(/_/g, " ")} ${when(h.at)}`).join(" → ")}</p>}
    </article>
  );
}

function Decisions({ rows }: { rows: Any[] }) {
  if (!rows.length) return <Empty title="No decisions yet">Approvals, rejections, pauses and experiment decisions are kept here with their reasons.</Empty>;
  return (
    <Panel flush>
      <ul className="divide-y text-sm">{rows.map((d) => (
        <li key={d.id} className="px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-2"><Tag>{d.entity_type}</Tag><Tag tone="info">{d.decision.replace(/_/g, " ")}</Tag><span className="min-w-0 flex-1 font-medium">{d.name}</span><span className="text-xs text-muted-foreground">{when(d.at)} · {d.actor}</span></div>
          {d.reason && <p className="mt-1 text-muted-foreground">{d.reason}</p>}
        </li>))}</ul>
    </Panel>
  );
}
