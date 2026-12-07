"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, CircleHelp, Info, RefreshCw, Sparkles, X } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Conf, Empty, Go, Page, Panel, Tag, useApi } from "@/components/kit";
import { Progress } from "@/components/simple";
import { Button, buttonVariants } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Artwork } from "@/components/artwork";
import { DecisionSnapshot, IdeaEvidence } from "@/components/evidence";
import { DECISION_LABEL, NatureTag, Provenance, SectionStatus, Signed, Stage } from "@/components/v2";
import { Any, money, pct, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const FILTERS: [string, string][] = [["open", "To review"], ["validated", "Strong evidence"], ["investigating", "Looking into"], ["monitoring", "Keeping an eye on"],
  ["insufficient_evidence", "Not enough evidence"], ["approved", "Being made"], ["rejected", "Rejected"], ["all", "All"]];
const OPEN = ["discovered", "validated", "investigating"];

export default function Opportunities() {
  const sp = useSearchParams();
  const open = sp.get("open");
  return open ? <Detail id={open} /> : <Board />;
}

function Board() {
  const { act } = useAct();
  const router = useRouter();
  const [f, setF] = useState("open");
  const q = useApi("/intel/opportunities", (d: Any) => (d?.workflow?.running ? 2500 : 0));
  const running = !!q.data?.workflow?.running;
  return (
    <Page title="Ideas" sub="Product ideas backed by evidence and checked against your recorded results. Open one to see why it might work, why it might not, and what it would cost."
      actions={<Link href="/research/inbox" className={buttonVariants({ variant: "outline" })}>Research Inbox: compare ideas for a buyer</Link>}>
      <section className="sheet flex flex-wrap items-center gap-4 p-5">
        <div className="min-w-0 flex-1 basis-64">
          <h2 className="text-lg font-semibold">Find an idea</h2>
          <p className="text-sm text-muted-foreground">{q.data?.freshness?.age_hours != null ? (q.data.freshness.fresh ? `Market data is ${Math.round(q.data.freshness.age_hours)} hours old.` : "Market data is old and will be refreshed first.") : "No market data yet: it will be collected first."} Free sources only; nothing is bought or published.</p>
        </div>
        <Go size="lg" disabled={running} run={() => act("/simple/discover", { body: {} })}><Sparkles /> {running ? "Looking…" : "Find an idea"}</Go>
        <More label="Options" open={false}><Go variant="outline" size="sm" disabled={running} run={() => act("/simple/discover", { body: { force: true } }, { ok: "Refreshing market data" })}><RefreshCw /> Refresh market data first</Go></More>
      </section>
      <Async q={q} rows={4}>{(d) => {
        const rows = d.items.filter((x: Any) => f === "all" ? true : f === "open" ? OPEN.includes(x.lifecycle.key) : x.lifecycle.key === f);
        // A line that is the same on every idea is said once above the list, not repeated on each row.
        const shared = (k: string) => rows.length > 1 && rows.every((x: Any) => x[k] && x[k] === rows[0][k]) ? rows[0][k] as string : null;
        const sameAudience = shared("audience"), sameUnknown = shared("uncertainty");
        const allPractice = rows.length > 1 && rows.every((x: Any) => x.provenance);
        return (
          <>
            {d.workflow && (d.workflow.running || d.workflow.status !== "succeeded") && <Progress wf={d.workflow} title="Opportunity discovery" />}
            {!running && d.conclusion && (
              <section aria-label="Conclusion" className={cn("rounded-xl border p-4 text-sm", d.conclusion.verdict === "none" ? "border-amber-600/40 bg-amber-500/5" : "border-emerald-600/30 bg-emerald-600/5")}>
                <p className="font-semibold">{d.conclusion.verdict === "none" ? "No recommendation this time" : `${d.conclusion.count} idea${d.conclusion.count === 1 ? " passes" : "s pass"} every check`}</p>
                <p className="text-muted-foreground">{d.conclusion.message}</p>
              </section>
            )}
            <div role="tablist" aria-label="Filter" className="flex flex-wrap gap-1.5">
              {FILTERS.map(([k, label]) => {
                const n = k === "all" ? d.items.length : k === "open" ? d.items.filter((x: Any) => OPEN.includes(x.lifecycle.key)).length : d.counts[k] ?? 0;
                return <button key={k} role="tab" aria-selected={f === k} onClick={() => setF(k)} className={cn("rounded-full border px-3 py-1 text-xs", f === k ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted")}>{label} <span className="tabular-nums opacity-70">{n}</span></button>;
              })}
            </div>
            {rows.length === 0 ? <Empty icon={Sparkles} title="Nothing here">{f === "open" ? "Press Find an idea. Only ideas with supporting evidence are kept, and finding none is a valid answer." : "No idea in this state."}</Empty> : (
              <div className="space-y-2">
              {(sameAudience || sameUnknown || allPractice) && (
                <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
                  {allPractice && <span>Every idea below comes from <span className="text-foreground">practice sample data</span>, not the real market.</span>}
                  {sameAudience && <span>Every idea below is for <span className="text-foreground">{sameAudience}</span>.</span>}
                  {sameUnknown && <span className="inline-flex items-start gap-1.5"><CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0" /><span>Biggest unknown for all of them: <span className="text-foreground">{sameUnknown}</span></span></span>}
                </p>
              )}
              <ul className="sheet divide-y divide-border/70 overflow-hidden">{rows.map((o: Any) => (
                <li key={o.id}>
                  <button onClick={() => router.push(`/opportunities?open=${o.id}`)} className="group grid w-full gap-x-6 gap-y-3 p-5 text-left transition-colors hover:bg-muted/50 md:grid-cols-[4.5rem_minmax(0,1fr)_13.5rem]">
                    <Artwork type={o.product_type} size="sm" ratio="aspect-square" className="hidden w-[4.5rem] md:flex" />
                    <span className="block min-w-0 space-y-1.5">
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground"><Stage s={o.lifecycle} /><span>{o.type} · {o.business_model === "digital" ? "Digital download" : "Made to order"}</span>{!allPractice && <Provenance p={o.provenance} />}</span>
                      <span className="block font-display text-xl leading-snug font-bold tracking-[-0.01em] text-pretty">{o.name}</span>
                      {o.audience && !sameAudience && <span className="block text-sm"><span className="text-muted-foreground">For </span>{o.audience}</span>}
                      {o.reason && <span className="block max-w-prose text-sm"><span className="text-muted-foreground">Why look: </span>{o.reason} <NatureTag n={o.reason_nature} /></span>}
                      {o.business_model !== "digital" && <span className="block text-sm text-amber-800 dark:text-amber-200">You pay the supplier before Etsy pays you.</span>}
                      {o.uncertainty && !sameUnknown && <span className="flex items-start gap-1.5 text-sm text-muted-foreground"><CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0" /><span><span className="font-medium text-foreground">Biggest unknown: </span>{o.uncertainty}</span></span>}
                    </span>
                    <span className="grid content-start gap-1 border-border/70 max-md:border-t max-md:pt-3 md:justify-items-end md:text-right">
                      <span className="text-xs text-muted-foreground">Profit per sale</span>
                      <span className="font-display text-2xl leading-none font-bold">{o.profit != null ? <Signed v={o.profit} cur={o.currency} nature={o.provenance ? "simulated" : "estimated"} className="normal-nums" /> : "Unknown"}</span>
                      <span className="text-xs text-muted-foreground">Margin {o.margin != null ? pct(o.margin) : "unknown"} · {o.confidence ? `${o.confidence} confidence` : "confidence unknown"}</span>
                      <span className="text-xs text-muted-foreground">{o.evidence_level}</span>
                      <span className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium whitespace-nowrap text-primary">Suggested: {DECISION_LABEL[o.recommended.decision]} <ArrowRight aria-hidden className="size-3.5 shrink-0 transition-transform group-hover:translate-x-0.5" /></span>
                    </span>
                  </button>
                </li>))}</ul>
              </div>
            )}
            {d.limitations?.length > 0 && (
              <section aria-label="What could not be measured" className="rounded-xl border bg-card p-4 text-sm">
                <p className="font-medium">What could not be measured</p>
                <p className="text-muted-foreground">Shown instead of guessed figures.</p>
                <ul className="mt-2 list-disc space-y-1 pl-5">{d.limitations.map((x: string) => <li key={x}>{x}</li>)}</ul>
              </section>
            )}
          </>
        );
      }}</Async>
      <SectionStatus section="opportunities" />
    </Page>
  );
}

const FIELDS: [string, string][] = [["concept", "Product concept"], ["target_customer", "Target customer"], ["customer_problem", "Customer problem"], ["product_type", "Product type"],
  ["demand", "Evidence of demand"], ["competition", "Competition"], ["complaints", "Customer complaints and unmet needs"], ["differentiation", "Differentiation"],
  ["difficulty", "Production difficulty"], ["development_time", "Development time"], ["legal", "Legal and IP risks"]];

function Detail({ id }: { id: string }) {
  const q = useApi(`/intel/opportunities/${id}`);
  return (
    <Page title="Idea" actions={<Link href="/opportunities" className={buttonVariants({ variant: "ghost", size: "sm" })}><ArrowLeft /> All ideas</Link>}>
      <Async q={q} rows={6}>{(o) => <DetailBody o={o} />}</Async>
    </Page>
  );
}

function DetailBody({ o }: { o: Any }) {
  const { act } = useAct();
  const router = useRouter();
  const [reason, setReason] = useState("");
  const F = o.fields, cur = o.currency;
  const decide = async (decision: string) => {
    const r = await act(`/intel/opportunities/${o.id}/decide`, { body: { decision, reason } }, { ok: decision === "approve" ? "Product started: its listing, prompts and files are being prepared" : "Decision saved", confirm: decision === "approve" ? { title: "Make this product?", message: "A product is created and its listing, picture prompts and files are prepared with free tools. Nothing is published or spent.", confirm: "Make this product" } : undefined });
    if (r?.product_id) router.push(`/products/${r.product_id}`);
  };
  const closed = ["approved", "rejected"].includes(o.status);
  return (
    <>
      <header className="flex items-start gap-4">
        <Artwork type={o.product_type} size="sm" className="w-24 shrink-0" />
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2"><Stage s={o.lifecycle} /><Tag>{o.type}</Tag><Tag>{o.evidence_level}</Tag><Conf v={o.confidence.level} /></div>
          <h2 className="text-xl font-semibold text-pretty">{o.name}</h2>
        </div>
      </header>

      <section aria-label="Recommended decision" className={cn("rounded-xl border p-4", o.recommended.decision === "approve" ? "border-emerald-600/30 bg-emerald-600/5" : o.recommended.decision === "reject" ? "border-red-700/30 bg-red-600/5" : "border-amber-600/40 bg-amber-500/5")}>
        <p className="text-xs font-medium text-muted-foreground">Suggested by fixed rules. You decide.</p>
        <p className="flex flex-wrap items-center gap-2 font-semibold">{DECISION_LABEL[o.recommended.decision]} <Provenance p={o.provenance} /></p>
        <p className="text-sm text-muted-foreground">{o.recommended.why}</p>
        {o.provenance && <p className="text-xs text-muted-foreground">{o.provenance.note}</p>}
        {!closed ? (
          <div className="mt-3 space-y-2">
            <Textarea aria-label="Reason for your decision (optional)" placeholder="Why? (optional, kept with the decision so you can learn from it later)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
            <div className="flex flex-wrap gap-2">
              <Go disabled={!o.eligible} title={o.eligible ? undefined : "Fails a required check"} run={() => decide("approve")}>Make this product</Go>
              <Go variant="outline" run={() => decide("investigate")}>Look into it more</Go>
              <Go variant="outline" run={() => decide("monitor")}>Keep an eye on it</Go>
              <Go variant="outline" run={() => decide("insufficient")}>Not enough evidence yet</Go>
              <Go variant="ghost" run={() => decide("reject")}><X /> Reject</Go>
            </div>
          </div>
        ) : <p className="mt-2 text-sm">Decided {o.decided_at ? when(o.decided_at) : ""}{o.decided_by ? ` by ${o.decided_by}` : ""}.</p>}
      </section>

      <IdeaEvidence id={o.id} editable={!closed} />

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Economics per sale" className="lg:col-span-1" sub={`In ${cur}`}>
          <dl className="space-y-2 text-sm">
            <Row k="Selling price" f={F.price} v={F.price.value != null ? money(F.price.value, cur) : null} />
            <Row k="Production and shipping" f={F.costs} v={F.costs.value != null ? money(F.costs.value, cur) : null} />
            <Row k="Etsy fees" f={F.fees} v={F.fees.value != null ? money(F.fees.value, cur) : null} />
            <Row k="Contribution" f={F.contribution} v={F.contribution.value != null ? <Signed v={F.contribution.value} cur={cur} nature={o.provenance ? "simulated" : "estimated"} /> : null} />
            <Row k="Contribution margin" f={F.margin} v={F.margin.value != null ? pct(F.margin.value) : null} />
            <Row k="Working capital before first payout" f={F.working_capital} v={money(o.working_capital.total, o.working_capital.currency)} />
          </dl>
          {o.capital_warning && <p className="mt-3 rounded-lg bg-amber-500/10 p-2 text-xs">{o.capital_warning}</p>}
        </Panel>
        <Panel title="Arguments against" className="lg:col-span-2" sub="The app challenges its own idea. Read these before deciding.">
          {o.against.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{o.against.map((x: string) => <li key={x}>{x}</li>)}</ul> : <p className="text-sm text-muted-foreground">No argument against was found. That is not proof of success.</p>}
        </Panel>
      </div>

      <Panel title="The opportunity" sub="Each line says whether it is observed, calculated, an estimate, a hypothesis or unknown.">
        <dl className="divide-y text-sm">{FIELDS.map(([k, label]) => {
          const f = F[k];
          return (
            <div key={k} className="grid gap-1 py-2.5 sm:grid-cols-[14rem_1fr]">
              <dt className="flex items-center gap-2 font-medium">{label}</dt>
              <dd className="min-w-0"><div className="flex flex-wrap items-start gap-2"><NatureTag n={f.nature} /><span className="min-w-0 flex-1 text-pretty">{f.value ?? <span className="text-muted-foreground">Not known</span>}</span></div>
                {f.source && <p className="mt-0.5 text-xs text-muted-foreground">{f.source}</p>}</dd>
            </div>
          );
        })}</dl>
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Supporting sources" sub={o.freshness.age_hours != null ? `Newest figure ${Math.round(o.freshness.age_hours)} hours old` : "No dated source"} flush>
          {o.sources.length === 0 ? <Empty title="No source on record">This opportunity rests on no measured figure.</Empty> : (
            <ul className="divide-y text-sm">{o.sources.map((s: Any, i: number) => <li key={s.id ?? i} className="px-4 py-2"><span className="font-medium">{s.metric.replace(/_/g, " ")}</span> for “{s.keyword}”: {s.value ?? "deleted"} {s.unit} <span className="block text-xs text-muted-foreground">{s.source} · {when(s.retrieved_at)} · {s.nature}</span></li>)}</ul>
          )}
        </Panel>
        <Panel title="Confidence and checks" sub={o.confidence.explain}>
          <p className="text-sm">Data coverage: <span className="font-semibold">{o.confidence.coverage_percent ?? 0}%</span> of the score is backed by data.</p>
          <ul className="mt-2 space-y-1.5 text-sm">{o.filters.map((f: Any) => <li key={f.name} className="flex items-start gap-2"><Tag tone={f.status === "pass" ? "good" : f.status === "fail" ? "bad" : "warn"}>{f.status === "pass" ? "Pass" : f.status === "fail" ? "Fail" : "Review"}</Tag><span><span className="font-medium">{f.name}:</span> {f.message}</span></li>)}</ul>
        </Panel>
      </div>

      {o.history.length > 0 && (
        <Panel title="Decision history" flush>
          <ul className="divide-y text-sm">{o.history.map((h: Any) => <li key={h.id} className="px-4 py-2"><Tag>{h.decision.replace(/_/g, " ")}</Tag> <span className="text-xs text-muted-foreground">{when(h.at)} · {h.actor}</span>{h.reason && <p className="mt-1">{h.reason}</p>}<DecisionSnapshot r={h.evidence?.review} /></li>)}</ul>
        </Panel>
      )}
      <p className="flex items-start gap-2 text-xs text-muted-foreground"><Info className="mt-0.5 size-3.5 shrink-0" />Demand figures, confidence and prices are never invented. Missing information is shown as unknown.</p>
      {closed && o.status === "approved" && <Button variant="outline" onClick={() => router.push("/products")}>Go to Products</Button>}
    </>
  );
}

function Row({ k, f, v }: { k: string; f: Any; v: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="min-w-0"><span>{k}</span>{f.source && <span className="block text-xs text-muted-foreground">{f.source}</span>}</dt>
      <dd className="flex shrink-0 flex-col items-end gap-1"><span className="font-medium tabular-nums">{v ?? "Unknown"}</span><NatureTag n={f.nature} /></dd>
    </div>
  );
}
