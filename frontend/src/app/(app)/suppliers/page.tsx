"use client";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { useAct } from "@/components/act";
import { Async, DataTable, Empty, Field, Go, Nature, Page, Panel, Pick, Status, Tag, useApi, useTab } from "@/components/kit";
import { useMe } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any, api, ApiError, day, human, money } from "@/lib/api";

export default function Suppliers() {
  const me = useMe();
  const [tab, setTab] = useTab("offers"), [type, setType] = useState("tshirt"), [edit, setEdit] = useState<Any | null>(null);
  const types = useApi("/product-types"), q = useApi("/suppliers"), cmp = useApi(tab === "compare" ? `/suppliers/compare?product_type=${type}` : null), creds = useApi("/credentials");
  const { act } = useAct();
  const opts = (types.data ?? []).filter((t: Any) => t.model !== "digital").map((t: Any) => [t.key, t.label] as [string, string]);
  return (
    <Page title="Suppliers" sub="Prices keep their source and date. Printify’s catalogue API does not return production prices, so those are entered or read after a product is created." actions={<Button onClick={() => setEdit({})}><Plus /> Add offer</Button>}>
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList><TabsTrigger value="offers">Offers</TabsTrigger><TabsTrigger value="compare">Compare</TabsTrigger><TabsTrigger value="catalog">Catalogue</TabsTrigger><TabsTrigger value="integrations">Integrations</TabsTrigger></TabsList>
        <TabsContent value="offers" className="mt-4"><Async q={q}>{(d) => <Panel flush><DataTable rows={d.items} search={(r) => `${r.provider} ${r.title} ${r.print_provider}`} onRow={setEdit} empty={<Empty title="No supplier offers" action={<Button size="sm" onClick={() => setEdit({})}>Add offer</Button>}>Add prices by hand or import them from a connected supplier.</Empty>} cols={[
          { key: "provider", label: "Supplier", render: (r) => <div><p className="font-medium">{human(r.provider)}</p><p className="text-xs text-muted-foreground">{r.print_provider}</p></div> },
          { key: "title", label: "Product", render: (r) => <div className="max-w-xs"><p className="line-clamp-1">{r.title}</p><p className="text-xs text-muted-foreground">{human(r.product_type)} {r.variant}</p></div> },
          { key: "production_cost", label: "Production", num: true, render: (r) => money(r.production_cost, r.currency) }, { key: "shipping_cost", label: "Shipping", num: true, render: (r) => money(r.shipping_cost, r.currency) },
          { key: "days", label: "Delivery", render: (r) => (r.delivery_days_max ? `${r.delivery_days_min ?? "?"}–${r.delivery_days_max} days` : "Unknown") },
          { key: "in_stock", label: "Stock", render: (r) => (r.in_stock === null ? <Tag>Unknown</Tag> : r.in_stock ? <Tag tone="good">In stock</Tag> : <Tag tone="bad">Out of stock</Tag>) },
          { key: "src", label: "Source", render: (r) => <div className="text-xs"><Nature v={r.nature} /> <span className="text-muted-foreground">{r.source}, {day(r.retrieved_at)}</span></div> },
          { key: "x", label: "", render: (r) => <Button size="icon-xs" variant="ghost" aria-label="Delete offer" onClick={(e) => { e.stopPropagation(); act(`/suppliers/offer/${r.id}`, { method: "DELETE" }, { confirm: { title: "Delete this offer?", message: r.title, confirm: "Delete", danger: true } }); }}><Trash2 /></Button> },
        ]} /></Panel>}</Async></TabsContent>
        <TabsContent value="compare" className="mt-4 space-y-3">
          <Pick label="Product type" className="w-52" value={type} onChange={setType} options={opts} />
          <Async q={cmp}>{(rows) => <Panel flush><DataTable rows={rows} empty={<Empty title="No offers to compare for this product" />} cols={[
            { key: "score", label: "Score", num: true, render: (r) => <span className="font-semibold">{r.score}</span> }, { key: "provider", label: "Supplier", render: (r) => `${human(r.provider)} ${r.print_provider}` }, { key: "title", label: "Product" },
            { key: "landed_cost", label: "Landed cost", num: true, render: (r) => money(r.landed_cost, r.landed_currency) },
            ...["cost", "availability", "delivery", "reliability", "region"].map((k) => ({ key: k, label: human(k), num: true, sort: (r: Any) => r.parts[k], render: (r: Any) => r.parts[k] == null ? <span className="text-muted-foreground">unknown</span> : Math.round(r.parts[k]) })),
          ]} /></Panel>}</Async>
        </TabsContent>
        <TabsContent value="catalog" className="mt-4"><Catalog opts={opts} /></TabsContent>
        <TabsContent value="integrations" className="mt-4 grid gap-4 md:grid-cols-3">
          {(creds.data ?? []).filter((c: Any) => ["printify", "printful", "gelato"].includes(c.provider)).map((c: Any) => (
            <Panel key={c.provider} title={human(c.provider)} actions={c.configured ? <Status v={c.status === "untested" ? "unknown" : c.status} label={human(c.status)} /> : <Tag>Not connected</Tag>}>
              <p className="text-sm text-muted-foreground">{c.verification}</p>{c.manual_steps.length > 0 && <ul className="mt-2 list-disc pl-4 text-sm">{c.manual_steps.map((s: string) => <li key={s}>{s}</li>)}</ul>}
            </Panel>))}
          {me.workspace === "simulation" && <Panel title="Simulated supplier" actions={<Tag tone="sim">Simulation</Tag>}><p className="text-sm text-muted-foreground">All supplier calls go to a local stand-in in this workspace. Nothing is sent over the network.</p></Panel>}
        </TabsContent>
      </Tabs>
      {edit && <Offer o={edit} opts={opts} close={() => setEdit(null)} />}
    </Page>
  );
}

function Catalog({ opts }: { opts: [string, string][] }) {
  const { act } = useAct();
  const [name, setName] = useState("printify"), [text, setText] = useState(""), [rows, setRows] = useState<Any[] | null>(null), [err, setErr] = useState(""), [type, setType] = useState("tshirt"), [country, setCountry] = useState("US");
  return (
    <Panel title="Search a supplier catalogue">
      <div className="grid gap-3 sm:grid-cols-5">
        <Field label="Supplier"><Pick value={name} onChange={setName} options={["printify", "printful", "gelato"]} /></Field>
        <Field label="Search" className="sm:col-span-2"><Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Bella Canvas 3001" /></Field>
        <Field label="Import as"><Pick value={type} onChange={setType} options={opts} /></Field>
        <Field label="Ship to"><Input value={country} maxLength={2} onChange={(e) => setCountry(e.target.value.toUpperCase())} /></Field>
      </div>
      <Go className="mt-3" disabled={text.length < 2} run={async () => { setErr(""); try { setRows(await api(`/suppliers/${name}/search?q=${encodeURIComponent(text)}`)); } catch (e) { setErr((e as ApiError).message); setRows(null); } }}>Search</Go>
      {err && <p role="alert" className="mt-3 text-sm text-destructive">{err}</p>}
      {rows && (rows.length === 0 ? <Empty title="No matches" /> : <ul className="mt-4 divide-y rounded-lg border">{rows.map((r) => <li key={r.external_id} className="flex items-center gap-3 px-3 py-2 text-sm"><span className="min-w-0 flex-1 truncate">{r.title}</span><span className="text-xs text-muted-foreground">{r.external_id}</span><Go size="xs" variant="outline" run={() => act(`/suppliers/${name}/offers`, { body: { external_id: r.external_id, product_type: type, country } }, { ok: "Offers imported" })}>Import offers</Go></li>)}</ul>)}
    </Panel>
  );
}

function Offer({ o, opts, close }: { o: Any; opts: [string, string][]; close: () => void }) {
  const { act } = useAct();
  const s = (v: Any) => (v == null ? "" : String(v));
  const [f, setF] = useState<Record<string, string>>(() => ({ provider: o.provider ?? "printify", external_id: o.external_id ?? `manual-${Date.now().toString(36)}`, variant: o.variant ?? "", product_type: o.product_type ?? "tshirt", title: o.title ?? "", print_provider: o.print_provider ?? "", currency: o.currency ?? "USD", production_cost: s(o.production_cost), shipping_cost: s(o.shipping_cost), regions: (o.regions ?? []).join(", "), delivery_days_min: s(o.delivery_days_min), delivery_days_max: s(o.delivery_days_max), in_stock: o.in_stock == null ? "" : String(o.in_stock), reliability: s(o.reliability), reliability_source: o.reliability_source ?? "", source: o.source ?? "" }));
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  const n = (v: string) => (v === "" ? null : Number(v));
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader><DialogTitle>{o.id ? "Edit offer" : "Add supplier offer"}</DialogTitle></DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Supplier"><Input value={f.provider} onChange={set("provider")} /></Field><Field label="Print provider"><Input value={f.print_provider} onChange={set("print_provider")} /></Field>
          <Field label="Product" className="col-span-2"><Input value={f.title} onChange={set("title")} /></Field>
          <Field label="Product type"><Pick value={f.product_type} onChange={set("product_type")} options={opts} /></Field><Field label="Variant"><Input value={f.variant} onChange={set("variant")} /></Field>
          <Field label="Currency"><Pick value={f.currency} onChange={set("currency")} options={[["USD", "USD"], ["EUR", "EUR"], ["GBP", "GBP"], ["MAD", "MAD"]]} /></Field><Field label="In stock"><Pick value={f.in_stock} onChange={set("in_stock")} options={[["", "Unknown"], ["true", "Yes"], ["false", "No"]]} /></Field>
          <Field label="Production cost"><Input inputMode="decimal" value={f.production_cost} onChange={set("production_cost")} /></Field><Field label="Shipping cost"><Input inputMode="decimal" value={f.shipping_cost} onChange={set("shipping_cost")} /></Field>
          <Field label="Delivery from (days)"><Input inputMode="numeric" value={f.delivery_days_min} onChange={set("delivery_days_min")} /></Field><Field label="Delivery to (days)"><Input inputMode="numeric" value={f.delivery_days_max} onChange={set("delivery_days_max")} /></Field>
          <Field label="Regions" hint="Country codes, or WORLDWIDE" className="col-span-2"><Input value={f.regions} onChange={set("regions")} /></Field>
          <Field label="Reliability 0–100" hint="Only a figure you can document"><Input inputMode="decimal" value={f.reliability} onChange={set("reliability")} /></Field><Field label="Reliability source"><Input value={f.reliability_source} onChange={set("reliability_source")} /></Field>
          <Field label="Price source" className="col-span-2"><Input value={f.source} placeholder="Supplier website, 24 Nov" onChange={set("source")} /></Field>
        </div>
        <Go disabled={f.title.length < 2} run={async () => { if (await act("/suppliers/offer", { method: "PUT", body: { ...f, source: f.source || "Entered by you", production_cost: n(f.production_cost), shipping_cost: n(f.shipping_cost), delivery_days_min: n(f.delivery_days_min), delivery_days_max: n(f.delivery_days_max), reliability: n(f.reliability), in_stock: f.in_stock === "" ? null : f.in_stock === "true", regions: f.regions.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean) } }, { ok: "Saved" })) close(); }}>Save</Go>
      </DialogContent>
    </Dialog>
  );
}
