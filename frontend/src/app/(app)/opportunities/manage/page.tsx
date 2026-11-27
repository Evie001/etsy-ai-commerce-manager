"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Bookmark, Check as CheckIcon, Plus, RefreshCw, Sparkles, X } from "lucide-react";
import { useAct } from "@/components/act";
import { Help, More, Tip } from "@/components/friendly";
import { Async, Bar, Conf, Empty, Field, Go, KV, Nature, Page, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, human, money, num, when } from "@/lib/api";
import { verdict } from "@/lib/words";

const MODEL: Record<string, string> = { pod: "Print on demand", digital: "Digital", craft_supply: "Craft supply" };

export default function Opportunities() {
  const [status, setStatus] = useState("open"), [model, setModel] = useState(""), [elig, setElig] = useState("");
  const sp = useSearchParams();
  const run = sp.get("run") ?? "";
  const q = useApi(`/opportunities?run=${run}&model=${model}${status && status !== "open" ? `&status=${status}` : ""}${elig ? `&eligible=${elig}` : ""}`);
  const [gen, setGen] = useState(false), [edit, setEdit] = useState<Any | null>(null);
  const [view, setView] = useState<string | null>(sp.get("open"));
  const { act } = useAct();
  const router = useRouter();
  const rows = (q.data ?? []).filter((o: Any) => status !== "open" || ["new", "saved"].includes(o.status));
  return (
    <Page title="Opportunity table" sub={<>Every opportunity with its score and checks, for manual entry and comparison. The score uses only data on record. <Help k="score" /></>}
      actions={<>
        <Go variant="ghost" run={() => act("/opportunities/rescore", { method: "POST" }, { ok: "Rescored with current data" })}><RefreshCw /> Rescore</Go>
        <Button variant="outline" onClick={() => setEdit({})}><Plus /> My own idea</Button>
        <Button onClick={() => setGen(true)}><Sparkles /> Find ideas</Button>
      </>}>
      {run && <div className="flex flex-wrap items-center gap-2 text-sm"><span>Showing the ideas from one market research run.</span><Button size="xs" variant="outline" onClick={() => router.push("/opportunities/manage")}>Show all</Button></div>}
      <div className="flex flex-wrap gap-2">
        <Pick label="Status" className="w-40" value={status} onChange={setStatus} options={[["open", "Awaiting decision"], ["saved", "Saved"], ["approved", "Approved"], ["rejected", "Rejected"], ["", "All"]]} />
        <Pick label="Business model" className="w-44" value={model} onChange={setModel} options={[["", "All models"], ...Object.entries(MODEL) as [string, string][]]} />
        <Pick label="Eligibility" className="w-44" value={elig} onChange={setElig} options={[["", "Any eligibility"], ["true", "Passes all gates"], ["false", "Fails a gate"]]} />
      </div>
      <Async q={q}>{() => rows.length === 0 ? <Panel><Empty title="No ideas here yet" icon={Sparkles} action={<Button onClick={() => setGen(true)}>Find ideas</Button>}>The app looks through your market data and suggests products. You can also add an idea of your own.</Empty></Panel> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{rows.map((o: Any) => <Card key={o.id} o={o} open={() => setView(o.id)} />)}</div>
      )}</Async>
      {gen && <Generate close={() => setGen(false)} />}
      {edit && <Edit o={edit} close={() => setEdit(null)} />}
      {view && q.data && <Detail o={q.data.find((x: Any) => x.id === view)} close={() => setView(null)} edit={(o) => { setView(null); setEdit(o); }} />}
    </Page>
  );
}

function Card({ o, open }: { o: Any; open: () => void }) {
  const e = o.economics, vd = verdict(o);
  return (
    <button onClick={open} className="flex flex-col gap-3 rounded-xl border bg-card p-4 text-left transition-colors hover:border-foreground/25 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><p className="text-sm font-semibold text-pretty">{o.name}</p><p className="mt-0.5 text-xs text-muted-foreground">{MODEL[o.business_model]} · {o.type_label}</p></div>
        <div className="shrink-0 text-right"><div className="text-xl font-semibold tabular-nums">{num(o.score, 0)}</div><div className="text-[11px] text-muted-foreground">of 100</div></div>
      </div>
      <Bar v={Number(o.score)} />
      <div className="flex flex-wrap gap-1.5">
        <Tag tone={vd.tone}>{vd.label}</Tag>
        <Tag tone={o.scoring.coverage_percent < 60 ? "warn" : "mute"}>{o.scoring.coverage_percent}% of data available</Tag>
        {o.inputs.simulated && <Nature v="simulated" />}
        {o.data_expired && <Tag tone="warn">Needs fresh data</Tag>}
        {o.status !== "new" && <Status v={o.status} />}
      </div>
      <p className="line-clamp-2 text-xs text-muted-foreground">{vd.tip}</p>
      <div className="mt-auto grid grid-cols-3 gap-2 border-t pt-3 text-xs">
        <div><div className="text-muted-foreground">Price</div><div className="font-medium tabular-nums">{money(o.inputs.price, e.currency)}</div></div>
        <div><div className="text-muted-foreground">You keep</div><div className="font-medium tabular-nums">{money(e.contribution_profit, e.currency)}</div></div>
        <div><div className="text-muted-foreground">Margin</div><div className="font-medium tabular-nums">{e.margin_percent != null ? `${e.margin_percent}%` : "—"}</div></div>
      </div>
    </button>
  );
}

function Detail({ o, close, edit }: { o: Any; close: () => void; edit: (o: Any) => void }) {
  const { act } = useAct();
  const router = useRouter();
  if (!o) return null;
  const e = o.economics, m = (v: Any) => money(v, e.currency), vd = verdict(o);
  const decide = async (s: string) => {
    const r = await act(`/opportunities/${o.id}/decide?status=${s}`, { method: "POST" }, { ok: s === "approved" ? "Product created" : human(s) });
    if (r) { close(); if (r.product) router.push(`/products/${r.product.id}`); }
  };
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader><DialogTitle className="pr-8">{o.name}</DialogTitle></DialogHeader>
        <div className="flex flex-wrap gap-1.5"><Tag>{MODEL[o.business_model]}</Tag><Tag>{o.category || human(o.product_type)}</Tag><Conf v={o.scoring.confidence} />{o.scoring.competition_level && <Tag>{human(o.scoring.competition_level)} competition</Tag>}{o.origin === "ai" && <Tag tone={o.inputs.simulated ? "sim" : "info"}>{o.inputs.generated_by}</Tag>}</div>
        {o.concept && <p className="text-sm">{o.concept}</p>}
        <Tip><span className="font-semibold">{vd.label}.</span> {vd.tip}</Tip>
        {e.revenue && !o.inputs.price_circular && <div className="grid grid-cols-3 gap-3 rounded-xl border p-3 text-center"><div><p className="text-xs text-muted-foreground">Price</p><p className="text-lg font-semibold">{m(o.inputs.price)}</p></div><div><p className="text-xs text-muted-foreground">You keep</p><p className="text-lg font-semibold">{m(e.contribution_profit)}</p></div><div><p className="text-xs text-muted-foreground">Margin</p><p className="text-lg font-semibold">{e.margin_percent}%</p></div></div>}
        {o.inputs.price_circular && o.status !== "approved" && <QuickPrice o={o} hint={m(o.inputs.price)} />}
        <More label="How this was worked out"><div className="grid gap-4 pt-1 md:grid-cols-2">
          <section>
            <h3 className="mb-2 text-sm font-semibold">Score {num(o.score, 1)} <span className="font-normal text-muted-foreground">(up to {o.scoring.upper_bound} if every gap were filled perfectly)</span></h3>
            <div className="space-y-2.5">{o.scoring.components?.map((c: Any) => (
              <div key={c.key} className="text-xs">
                <div className="flex justify-between"><span className="font-medium">{human(c.key)} <span className="font-normal text-muted-foreground">{c.weight}%</span></span><span className="tabular-nums">{c.value ?? "no data"}</span></div>
                <Bar v={c.value} tone={c.value == null ? "bg-muted" : "primary"} />
                <p className="mt-0.5 text-muted-foreground">{c.evidence}</p>
              </div>))}</div>
          </section>
          <section>
            <h3 className="mb-1 text-sm font-semibold">Economics per unit <Nature v={e.nature} /></h3>
            {e.revenue ? <>
              <KV k={o.inputs.price_circular ? "Price your target would need" : "Selling price"} v={m(o.inputs.price)} /><p className="text-xs text-muted-foreground">{o.inputs.price_source}</p>
              <KV k="Production" v={m(e.production_cost)} /><KV k="Shipping" v={m(e.shipping_cost)} />
              {e.fees?.map((f: Any) => <KV key={f.code} k={f.label} v={m(f.amount)} />)}
              <KV k="Expected advertising" v={m(e.advertising)} />
              <div className="border-t"><KV k="Contribution profit" v={`${m(e.contribution_profit)} (${e.margin_percent}%)`} /><KV k="Break-even price" v={m(e.break_even_price)} /></div>
              <p className="text-xs text-muted-foreground">Costs: {o.inputs.cost_detail || (o.business_model === "digital" ? "no production cost" : o.inputs.cost_source)}.{e.unverified_fees?.length > 0 && ` Confirm before live use: ${e.unverified_fees.join(", ")}.`}</p>
            </> : <p className="text-sm text-muted-foreground">Not available yet. Add costs, or check exchange rates in Finance.</p>}
          </section>
        </div></More>
        <section>
          <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold">Must-pass checks <Help k="gates" /></h3>
          <ul className="space-y-1.5 text-sm">{o.filters.map((f: Any) => <li key={f.name} className="flex items-start gap-2"><span className="shrink-0"><Status v={f.status} /></span><span><span className="font-medium">{f.name}.</span> <span className="text-muted-foreground">{f.message}</span></span></li>)}</ul>
        </section>
        <section className="grid gap-3 text-sm md:grid-cols-2">
          <div><h3 className="font-semibold">Audience</h3><p className="text-muted-foreground">{o.audience || "Not recorded"}</p></div>
          <div><h3 className="font-semibold">Differentiation</h3><p className="text-muted-foreground">{o.differentiation || "Not recorded"}</p></div>
          <div><h3 className="font-semibold">Risks</h3>{o.risks.length ? <ul className="list-disc pl-4 text-muted-foreground">{o.risks.map((r: string) => <li key={r}>{r}</li>)}</ul> : <p className="text-muted-foreground">None recorded</p>}</div>
          <div><h3 className="font-semibold">Supporting evidence</h3>{o.evidence.length ? <ul className="space-y-1 text-muted-foreground">{o.evidence.map((x: Any) => <li key={x.id}>{human(x.metric)} for “{x.keyword}”: {x.expired ? "deleted after 24 hours under its licence" : `${num(x.value, 2)} ${x.unit}`} <Nature v={x.nature} /><span className="block text-xs">{x.source} · {when(x.retrieved_at)}</span></li>)}</ul> : <p className="text-muted-foreground">No imported figures match these keywords.</p>}</div>
          <div><h3 className="font-semibold">Recommended partner</h3><p className="text-muted-foreground">{o.supplier ? human(o.supplier) : o.business_model === "digital" ? "Not needed" : "Add supplier offers to compare"}</p></div>
        </section>
        {o.status !== "approved" && (
          <div className="flex flex-wrap justify-end gap-2 border-t pt-3">
            <Button variant="outline" onClick={() => edit(o)}>Edit</Button>
            <Go variant="outline" run={() => decide("rejected")}><X /> Reject</Go>
            <Go variant="outline" run={() => decide("saved")}><Bookmark /> Save</Go>
            <Go disabled={!o.eligible} run={() => decide("approved")}><CheckIcon /> Make this product</Go>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function QuickPrice({ o, hint }: { o: Any; hint: string }) {
  const { act } = useAct();
  const [v, setV] = useState("");
  return (
    <div className="flex flex-wrap items-end gap-3 rounded-xl border p-3">
      <Field label="What would you charge?" hint={`You would need about ${hint} for a healthy profit.`} className="flex-1"><Input inputMode="decimal" value={v} onChange={(e) => setV(e.target.value)} /></Field>
      <Go disabled={!Number(v)} run={() => act(`/opportunities/${o.id}`, { method: "PUT", body: { name: o.name, product_type: o.product_type, audience: o.audience, keywords: o.keywords, concept: o.concept, differentiation: o.differentiation, risks: o.risks, price: Number(v) } }, { ok: "Price saved" })}>Check</Go>
    </div>
  );
}

function Generate({ close }: { close: () => void }) {
  const { act } = useAct();
  const [count, setCount] = useState("5"), [niche, setNiche] = useState("");
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Find product ideas</DialogTitle></DialogHeader>
        <Field label="Ideas"><Pick value={count} onChange={setCount} options={["3", "5", "8", "10"]} /></Field>
        <Field label="Limit to keywords containing" hint="Optional"><Input value={niche} onChange={(e) => setNiche(e.target.value)} /></Field>
        <p className="text-xs text-muted-foreground">The model sees only your imported evidence and may not add numbers. A local model can take several minutes.</p>
        <Go run={async () => { close(); await act("/opportunities/generate", { body: { count: Number(count), niche } }, { ok: "New ideas are ready" }); }}><Sparkles /> Find ideas</Go>
      </DialogContent>
    </Dialog>
  );
}

function Edit({ o, close }: { o: Any; close: () => void }) {
  const { act } = useAct();
  const types = useApi("/product-types");
  const i = o.inputs ?? {};
  const [f, setF] = useState<Record<string, string>>({
    name: o.name ?? "", product_type: o.product_type ?? "tshirt", audience: o.audience ?? "", keywords: (o.keywords ?? []).join(", "), concept: o.concept ?? "", differentiation: o.differentiation ?? "", risks: (o.risks ?? []).join("\n"),
    price: i.price_auto ? "" : (i.price ?? ""), shipping_charged: i.shipping_charged ?? "", production_cost: i.production_cost ?? "", shipping_cost: i.shipping_cost ?? "", cost_detail: i.cost_source === "manual" ? i.cost_detail : "", differentiation_rating: i.differentiation_rating?.toString() ?? "",
  });
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const n = (v: string) => (v === "" ? null : Number(v));
  const digital = types.data?.find((t: Any) => t.key === f.product_type)?.model === "digital";
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader><DialogTitle>{o.id ? "Edit opportunity" : "Add an idea"}</DialogTitle></DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Name" className="col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
          <Field label="Product"><Pick value={f.product_type} onChange={(v) => setF({ ...f, product_type: v })} options={(types.data ?? []).map((t: Any) => [t.key, t.label])} /></Field>
          <Field label="Keywords" hint="Separated by commas"><Input value={f.keywords} onChange={set("keywords")} /></Field>
          <Field label="Concept" className="col-span-2"><Textarea rows={3} value={f.concept} onChange={set("concept")} /></Field>
          <Field label="Audience" className="col-span-2"><Input value={f.audience} onChange={set("audience")} /></Field>
          <Field label="Differentiation"><Textarea rows={2} value={f.differentiation} onChange={set("differentiation")} /></Field>
          <Field label="Risks" hint="One per line"><Textarea rows={2} value={f.risks} onChange={set("risks")} /></Field>
          <Field label="Selling price" hint="Leave empty to derive it"><Input inputMode="decimal" value={f.price} onChange={set("price")} /></Field>
          <Field label="Shipping charged"><Input inputMode="decimal" value={f.shipping_charged} onChange={set("shipping_charged")} /></Field>
          {!digital && <><Field label="Production cost" hint="Supplier offers are used if empty"><Input inputMode="decimal" value={f.production_cost} onChange={set("production_cost")} /></Field><Field label="Shipping cost"><Input inputMode="decimal" value={f.shipping_cost} onChange={set("shipping_cost")} /></Field></>}
          <Field label="Cost source"><Input value={f.cost_detail} onChange={set("cost_detail")} /></Field>
          <Field label="Differentiation rating" hint="Your 0–100 judgement"><Input inputMode="numeric" value={f.differentiation_rating} onChange={set("differentiation_rating")} /></Field>
        </div>
        <Go disabled={f.name.length < 3} run={async () => {
          const body = { ...f, keywords: f.keywords.split(",").map((x) => x.trim()).filter(Boolean), risks: f.risks.split("\n").map((x) => x.trim()).filter(Boolean), price: n(f.price), shipping_charged: n(f.shipping_charged), production_cost: digital ? null : n(f.production_cost), shipping_cost: digital ? null : n(f.shipping_cost), differentiation_rating: n(f.differentiation_rating) };
          if (await act(o.id ? `/opportunities/${o.id}` : "/opportunities", { method: o.id ? "PUT" : "POST", body }, { ok: "Saved and scored" })) close();
        }}>Save and score</Go>
      </DialogContent>
    </Dialog>
  );
}
