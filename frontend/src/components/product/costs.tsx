"use client";

import { useState } from "react";
import Link from "next/link";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Async, Check, Empty, Field, Go, KV, Nature, Panel, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, human, money } from "@/lib/api";

export function Costs({ p }: { p: Any }) {
  const { act } = useAct();
  const s = (v: Any) => (v == null ? "" : String(v));
  const [f, setF] = useState({ name: p.name, price: s(p.price), production_cost: s(p.production_cost), shipping_cost: s(p.shipping_cost), shipping_price: s(p.shipping_price), cost_source: p.cost_source, supplier: p.supplier, keywords: (p.meta.keywords ?? []).join(", "), facts: p.meta.facts ?? "", partner: p.meta.production_partner?.name ?? "", about: p.meta.production_partner?.about ?? "" });
  const [pers, setPers] = useState<Any[]>(p.personalization);
  const [vmap, setVmap] = useState(JSON.stringify(p.supplier_ref.variant_map ?? {}, null, 1));
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e.target.value });
  const n = (v: string) => (v === "" ? null : Number(v));
  const cmp = useApi(p.business_model === "digital" ? null : `/suppliers/compare?product_type=${p.product_type}`);
  const pr = p.pricing, m = (v: Any) => money(v, p.currency);
  const save = () => {
    let variant_map: Any = {};
    try { variant_map = JSON.parse(vmap || "{}"); } catch { toast.error("The variation map is not valid JSON"); return; }
    return act(`/products/${p.id}`, { method: "PATCH", body: {
      name: f.name, price: n(f.price), shipping_price: n(f.shipping_price), supplier: f.supplier, personalization: pers.filter((x) => x.question_text),
      ...(s(p.production_cost) !== f.production_cost || s(p.shipping_cost) !== f.shipping_cost ? { production_cost: n(f.production_cost), shipping_cost: n(f.shipping_cost), cost_source: f.cost_source } : {}),
      supplier_ref: { variant_map },
      meta: { keywords: f.keywords.split(",").map((x: string) => x.trim()).filter(Boolean), facts: f.facts, production_partner: f.partner ? { name: f.partner, about: f.about } : null },
    } }, { ok: "Saved" });
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Product details" actions={<Go size="sm" run={save}>Save</Go>}>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Name" className="col-span-2"><Input value={f.name} onChange={set("name")} /></Field>
          <Field label={`Price (${p.currency})`}><Input inputMode="decimal" value={f.price} onChange={set("price")} /></Field>
          <Field label="Shipping charged to buyer"><Input inputMode="decimal" value={f.shipping_price} onChange={set("shipping_price")} /></Field>
          {p.business_model !== "digital" && <>
            <Field label="Production cost"><Input inputMode="decimal" value={f.production_cost} onChange={set("production_cost")} /></Field>
            <Field label="Shipping cost"><Input inputMode="decimal" value={f.shipping_cost} onChange={set("shipping_cost")} /></Field>
            <Field label="Cost source"><Input value={f.cost_source} onChange={set("cost_source")} /></Field>
            <Field label="Supplier"><Input placeholder="printify" value={f.supplier} onChange={set("supplier")} /></Field>
            <Field label="Production partner name"><Input value={f.partner} placeholder={human(f.supplier)} onChange={set("partner")} /></Field>
            <Field label="What the partner does"><Input value={f.about} onChange={set("about")} /></Field>
          </>}
          <Field label="Target keywords" hint="Separated by commas" className="col-span-2"><Input value={f.keywords} onChange={set("keywords")} /></Field>
          <Field label="Verified product facts" hint="Materials, sizes, care. Listings use only what is recorded here." className="col-span-2"><Textarea rows={3} value={f.facts} onChange={set("facts")} /></Field>
        </div>
      </Panel>
      <div className="space-y-4">
        <Panel title="Pricing guidance">
          {pr?.error ? <p className="text-sm">{pr.error} <Link className="font-medium underline" href="/finance?tab=fx">Exchange rates</Link></p> : <>
            {pr?.current && <><KV k="Contribution at current price" v={`${m(pr.current.contribution_profit)} (${pr.current.margin_percent}%)`} /><KV k="Fees" v={m(pr.current.fees_total)} /></>}
            <KV k="Break-even price" v={m(pr?.break_even)} /><KV k="Price for minimum margin" v={m(pr?.for_minimum_margin)} /><KV k="Price for target margin" v={m(pr?.for_target_margin)} />
            {pr?.market_median && <KV k={<span>Market median <Nature v={pr.market_median.nature} /></span>} v={money(pr.market_median.value, pr.market_median.currency)} />}
            <p className="mt-2 flex items-center gap-2 text-xs text-muted-foreground"><Nature v={p.cost_nature} /> {p.cost_source || "No cost source recorded"}</p>
          </>}
        </Panel>
        <Panel title="Personalization" sub="Up to 5 questions" actions={<Button size="xs" variant="outline" disabled={pers.length >= 5} onClick={() => setPers([...pers, { question_text: "", instructions: "", required: true, max_allowed_characters: 20 }])}><Plus /> Add</Button>}>
          {pers.length === 0 ? <p className="text-sm text-muted-foreground">Not personalized.</p> : pers.map((x, i) => {
            const up = (k: string, v: Any) => setPers(pers.map((y, j) => (j === i ? { ...y, [k]: v } : y)));
            return <div key={i} className="mb-3 grid grid-cols-[1fr_80px_auto] gap-2 border-b pb-3 last:border-0">
              <Input aria-label="Question" placeholder="Question" maxLength={45} value={x.question_text} onChange={(e) => up("question_text", e.target.value)} /><Input aria-label="Max characters" type="number" value={x.max_allowed_characters} onChange={(e) => up("max_allowed_characters", Number(e.target.value))} /><Button size="icon" variant="ghost" aria-label="Remove" onClick={() => setPers(pers.filter((_, j) => j !== i))}><Trash2 /></Button>
              <Input className="col-span-2" aria-label="Instructions" placeholder="Instructions (max 120)" maxLength={120} value={x.instructions ?? ""} onChange={(e) => up("instructions", e.target.value)} /><Check checked={!!x.required} onChange={(v) => up("required", v)}>Required</Check></div>;
          })}
          {pers.length > 0 && <p className="text-xs text-muted-foreground">Save with the button above. Personalized orders always wait for your artwork check.</p>}
        </Panel>
      </div>
      {p.business_model !== "digital" && (
        <Panel title="Supplier comparison" className="lg:col-span-2" flush sub="Cost 40, availability 20, delivery 15, documented reliability 15, region 10. Unknown values score zero.">
          <Async q={cmp} rows={2}>{(rows) => rows.length === 0 ? <Empty title="No offers for this product type" action={<Link className="text-sm font-medium text-primary" href="/suppliers">Add supplier offers</Link>} /> : (
            <ul className="divide-y">{rows.slice(0, 12).map((r: Any, i: number) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                <span className="w-8 text-lg font-semibold tabular-nums">{Math.round(r.score)}</span>
                <span className="min-w-0 flex-1"><span className="font-medium">{human(r.provider)}</span> {r.print_provider} · {r.title} {i === 0 && <Tag tone="good">Best match</Tag>}<span className="block text-xs text-muted-foreground">{r.delivery_days_max ? `${r.delivery_days_min ?? "?"}–${r.delivery_days_max} days` : "Delivery unknown"} · {r.in_stock === null ? "Stock unknown" : r.in_stock ? "In stock" : "Out of stock"}{r.unknown.length > 0 && ` · Unknown: ${r.unknown.join(", ")}`}</span></span>
                <span className="font-medium tabular-nums">{money(r.landed_cost, r.landed_currency)}</span><Nature v={r.nature} />
                <Go size="xs" variant="outline" run={() => act(`/products/${p.id}/supplier-product`, { body: { offer_id: r.id } }, { ok: "Supplier product created", confirm: { title: "Create supplier product?", message: `Creates an unpublished product at ${human(r.provider)} with your approved design. Nothing is ordered.`, confirm: "Create" } })}>Use</Go>
              </li>))}</ul>)}</Async>
          {p.supplier_ref.product_id && <div className="border-t p-4"><Field label="Variation map" hint='Links Etsy variations to supplier variant ids, for example {"default": 11, "Size: L": 12}. Saved with the button above.'><Textarea rows={3} className="font-mono text-xs" value={vmap} onChange={(e) => setVmap(e.target.value)} /></Field><p className="mt-2 text-xs text-muted-foreground">Linked product: {p.supplier} {p.supplier_ref.product_id}</p></div>}
        </Panel>
      )}
    </div>
  );
}
