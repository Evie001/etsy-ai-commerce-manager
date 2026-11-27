"use client";

import { useState } from "react";
import Link from "next/link";
import { FlaskConical, Info, Plus } from "lucide-react";
import { useAct } from "@/components/act";
import { Async, Empty, Field, Go, Page, Panel, Pick, Tag, useApi, useTab } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { SectionStatus, Signed, Stage } from "@/components/v2";
import { Any, day, num, pct, when } from "@/lib/api";

const REC_TONE: Record<string, "good" | "warn" | "bad" | "info" | "mute"> = { expand: "good", maintain: "good", improve: "warn", reprice: "warn", pause: "bad", discontinue: "bad", collect_more: "mute" };
const VERDICTS: [string, string][] = [["collect_more", "Collect more evidence"], ["improve", "Improve"], ["maintain", "Maintain"], ["reprice", "Reprice"], ["expand", "Expand"], ["pause", "Pause"], ["discontinue", "Discontinue"]];

export default function Performance() {
  const [tab, setTab] = useTab("products");
  const q = useApi("/performance");
  return (
    <Page title="Results" sub="What is selling, what to change or stop, and what each experiment taught you. No strong conclusion is drawn from too little data.">
      <Async q={q} rows={4}>{(d) => (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Box label="Live products" v={num(d.summary.live)} />
            <Box label="Orders (all time)" v={num(d.summary.orders)} />
            <Box label="Running experiments" v={num(d.summary.running_experiments)} />
            <Box label="Need more evidence" v={num(d.summary.need_evidence)} note={`Rule: ${d.thresholds.visits} visits and ${d.thresholds.days} days`} />
          </div>
          <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
            <div className="overflow-x-auto"><TabsList><TabsTrigger value="products">Products</TabsTrigger><TabsTrigger value="experiments">Experiments</TabsTrigger><TabsTrigger value="decisions">Decision history</TabsTrigger></TabsList></div>
            <TabsContent value="products" className="mt-4"><Products rows={d.products} cur={d.currency} /></TabsContent>
            <TabsContent value="experiments" className="mt-4"><Experiments rows={d.experiments} products={d.products} /></TabsContent>
            <TabsContent value="decisions" className="mt-4"><Decisions rows={d.decisions} /></TabsContent>
          </Tabs>
          <ul className="space-y-1 text-xs text-muted-foreground">{d.notes.map((n: string) => <li key={n} className="flex gap-1.5"><Info className="mt-0.5 size-3 shrink-0" />{n}</li>)}</ul>
        </>
      )}</Async>
      <SectionStatus section="performance" />
    </Page>
  );
}

function Box({ label, v, note }: { label: string; v: string; note?: string }) {
  return <div className="rounded-xl border bg-card p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="text-lg font-semibold tabular-nums">{v}</p>{note && <p className="text-xs text-muted-foreground">{note}</p>}</div>;
}

function Products({ rows, cur }: { rows: Any[]; cur: string }) {
  const { act } = useAct();
  if (!rows.length) return <Empty title="No products yet">Approve an opportunity to start one.</Empty>;
  return (
    <div className="space-y-3">{rows.map((r) => {
      const m = r.metrics, rec = r.recommendation;
      return (
        <article key={r.id} className="rounded-xl border bg-card p-4">
          <div className="flex flex-wrap items-center gap-2"><Stage s={r.lifecycle} /><Link href={`/products/${r.id}`} className="min-w-0 flex-1 font-medium hover:text-primary">{r.name}</Link>
            {r.days_live != null && <span className="text-xs text-muted-foreground">{r.days_live} days live</span>}</div>
          {r.days_live != null ? (
            <dl className="mt-2 grid grid-cols-3 gap-2 text-sm sm:grid-cols-4 lg:grid-cols-8">
              <M k="Impressions" v={m.impressions != null ? num(m.impressions) : "Not available"} /><M k="Visits" v={m.has_visit_data ? num(m.visits) : "Not entered"} /><M k="Favorites" v={num(m.favorites)} />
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

function Experiments({ rows, products }: { rows: Any[]; products: Any[] }) {
  const [add, setAdd] = useState(false);
  return (
    <div className="space-y-3">
      <Button variant="outline" onClick={() => setAdd(!add)}><Plus /> New experiment</Button>
      {add && <NewExperiment products={products} done={() => setAdd(false)} />}
      {rows.length === 0 && !add && <Empty icon={FlaskConical} title="No experiments yet">Change one thing at a time (a photo, the price, the title) and measure it against the period before.</Empty>}
      {rows.map((e) => <Experiment key={e.id} e={e} />)}
    </div>
  );
}

function NewExperiment({ products, done }: { products: Any[]; done: () => void }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ product_id: "", title: "", hypothesis: "", change: "", metric: "orders", target: "", budget: "0", review_days: "30" });
  return (
    <Panel title="New experiment" sub="One hypothesis, one change, one metric. Results are compared with the same length of time before it started.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Product"><Pick value={f.product_id} onChange={(v) => setF({ ...f, product_id: v })} options={[["", "Not tied to a product"], ...products.map((p) => [p.id, p.name] as [string, string])]} /></Field>
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="New first photo" /></Field>
        <Field label="Hypothesis" className="sm:col-span-2"><Textarea rows={2} value={f.hypothesis} onChange={(e) => setF({ ...f, hypothesis: e.target.value })} placeholder="A lifestyle first photo will raise visits that turn into orders" /></Field>
        <Field label="What changes"><Input value={f.change} onChange={(e) => setF({ ...f, change: e.target.value })} /></Field>
        <Field label="Metric"><Pick value={f.metric} onChange={(v) => setF({ ...f, metric: v })} options={[["orders", "Orders"], ["visits", "Visits"], ["favorites", "Favorites"], ["conversion", "Conversion"], ["revenue", "Revenue"], ["profit", "Profit"]]} /></Field>
        <Field label="Success looks like"><Input value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} placeholder="2 orders in 30 days" /></Field>
        <Field label="Budget (from the experiment budget)"><Input type="number" min="0" step="0.01" value={f.budget} onChange={(e) => setF({ ...f, budget: e.target.value })} /></Field>
        <Field label="Review after (days)"><Input type="number" min="1" value={f.review_days} onChange={(e) => setF({ ...f, review_days: e.target.value })} /></Field>
      </div>
      <Go className="mt-3" run={async () => { const r = await act("/experiments", { body: { ...f, product_id: f.product_id || null } }, { ok: "Experiment planned" }); if (r) done(); }}>Save experiment</Go>
    </Panel>
  );
}

function Experiment({ e }: { e: Any }) {
  const { act } = useAct();
  const [verdict, setVerdict] = useState(e.enough_evidence ? "maintain" : "collect_more"), [outcome, setOutcome] = useState(""), [hours, setHours] = useState("");
  const cur = e.current, base = e.baseline;
  return (
    <article className="rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2"><Tag tone={e.status === "running" ? "info" : e.status === "concluded" ? "good" : "mute"}>{e.status}</Tag><span className="min-w-0 flex-1 font-medium">{e.title}</span>
        {e.product && <Link href={`/products/${e.product.id}`} className="text-xs text-primary">{e.product.name}</Link>}{e.review_on && <span className="text-xs text-muted-foreground">Review on {day(e.review_on)}</span>}</div>
      <p className="mt-1 text-sm"><span className="text-muted-foreground">Hypothesis:</span> {e.hypothesis}</p>
      {e.change && <p className="text-sm"><span className="text-muted-foreground">Change:</span> {e.change}</p>}
      <p className="text-sm"><span className="text-muted-foreground">Metric:</span> {e.metric}{e.target && ` · success: ${e.target}`}</p>
      {(base || cur) && (
        <table className="mt-2 w-full max-w-lg text-sm"><thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal" /><th className="text-right font-normal">Before</th><th className="text-right font-normal">During</th></tr></thead>
          <tbody>{["visits", "orders", "conversion", "revenue", "profit"].map((k) => <tr key={k} className={k === e.metric ? "font-semibold" : ""}><td>{k}</td><td className="text-right tabular-nums">{base?.[k] ?? "—"}</td><td className="text-right tabular-nums">{cur?.[k] ?? "—"}</td></tr>)}</tbody></table>
      )}
      {e.status === "running" && !e.enough_evidence && <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">Not enough visits yet for a reliable conclusion.</p>}
      {e.status === "planned" && <Go className="mt-2" size="sm" run={() => act(`/experiments/${e.id}/start`, { method: "POST" }, { ok: "Experiment started: baseline recorded" })}>Start now</Go>}
      {e.status === "running" && (
        <div className="mt-3 grid gap-2 sm:grid-cols-[12rem_1fr_7rem_auto] sm:items-end">
          <Field label="What next"><Pick value={verdict} onChange={setVerdict} options={VERDICTS} /></Field>
          <Field label="What you learned"><Input value={outcome} onChange={(x) => setOutcome(x.target.value)} /></Field>
          <Field label="Hours spent"><Input type="number" min="0" step="0.5" value={hours} onChange={(x) => setHours(x.target.value)} /></Field>
          <div className="flex gap-2"><Go size="sm" run={() => act(`/experiments/${e.id}/conclude`, { body: { verdict, outcome, time_minutes: Math.round(Number(hours || 0) * 60) } }, { ok: "Experiment concluded" })}>Conclude</Go>
            <Go size="sm" variant="ghost" run={() => act(`/experiments/${e.id}/conclude`, { body: { abandon: true, outcome } }, { ok: "Experiment abandoned" })}>Abandon</Go></div>
        </div>
      )}
      {e.status === "concluded" && <p className="mt-2 text-sm"><Tag tone="good">{e.verdict_label}</Tag> {e.outcome}</p>}
    </article>
  );
}

function Decisions({ rows }: { rows: Any[] }) {
  if (!rows.length) return <Empty title="No decisions yet">Approvals, rejections, pauses and experiment conclusions are kept here with their reasons.</Empty>;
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
