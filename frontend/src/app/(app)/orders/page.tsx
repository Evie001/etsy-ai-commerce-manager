"use client";

import { useState } from "react";
import { FlaskConical, PackageCheck, RefreshCw, Truck } from "lucide-react";
import { useAct } from "@/components/act";
import { Async, DataTable, Empty, Field, Go, KV, Nature, Page, Panel, Pick, Status, useApi } from "@/components/kit";
import { useMe } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Any, human, money, when } from "@/lib/api";

export default function Orders() {
  const me = useMe();
  const [st, setSt] = useState(""), [open, setOpen] = useState<string | null>(null);
  const q = useApi(`/orders${st ? `?status=${st}` : ""}`);
  const { act } = useAct();
  return (
    <Page title="Orders" sub="Each supplier order carries one stable reference, so a retry can never order twice. Spending limits are checked before anything is submitted."
      actions={me.workspace === "simulation" ? <Go variant="outline" run={() => act("/orders/simulate", { body: { count: 10, days: 30 } }, { ok: "Simulated orders created" })}><FlaskConical /> Simulate 10 orders</Go> : <Go variant="outline" run={() => act("/orders/sync", { method: "POST" }, { ok: "Orders synchronised" })}><RefreshCw /> Sync from Etsy</Go>}>
      <Async q={q}>{(d) => (
        <Panel flush><DataTable rows={d} search={(r) => `${r.external_id} ${r.items.map((i: Any) => i.title).join(" ")}`} onRow={(r) => setOpen(r.id)}
          toolbar={<Pick label="Status" className="w-44" value={st} onChange={setSt} options={[["", "All orders"], ["open", "Open"], "needs_attention", "in_production", "shipped", "delivered", "cancelled"]} />}
          empty={<Empty title="No orders">{me.workspace === "simulation" ? "Create a product with a price, then simulate orders." : "Connect your Etsy shop and synchronise."}</Empty>}
          cols={[
            { key: "external_id", label: "Order", render: (r) => <div><p className="font-medium">{r.external_id}</p><p className="text-xs text-muted-foreground">{when(r.ordered_at)}</p></div> },
            { key: "items", label: "Items", render: (r) => <span className="line-clamp-1 max-w-xs">{r.items.map((i: Any) => `${i.quantity}× ${i.title}`).join(", ")}</span> },
            { key: "status", label: "Status", render: (r) => <span className="inline-flex gap-1"><Status v={r.status} />{r.issues.some((i: Any) => i.severity === "block" && !i.acknowledged) && <Status v="blocked" label="Issue" />}</span> },
            { key: "total", label: "Total", num: true, render: (r) => money(r.total, r.currency) },
            { key: "profit", label: "Profit", num: true, sort: (r) => Number(r.profit.contribution_after_refunds), render: (r) => <span className="inline-flex items-center gap-1.5">{money(r.profit.contribution_after_refunds, r.currency)} <Nature v={r.environment === "simulation" ? "simulated" : r.profit.nature} /></span> },
            { key: "tracking_code", label: "Tracking", render: (r) => r.tracking_code || "—" },
          ]} /></Panel>)}</Async>
      {open && <Detail id={open} close={() => setOpen(null)} />}
    </Page>
  );
}

function Detail({ id, close }: { id: string; close: () => void }) {
  const q = useApi(`/orders/${id}`), products = useApi("/products");
  const { act } = useAct();
  const [link, setLink] = useState<Record<string, string>>({}), [man, setMan] = useState({ status: "shipped", tracking_code: "", carrier: "", cost: "" }), [rid, setRid] = useState("");
  return (
    <Dialog open onOpenChange={(o) => !o && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-3xl">
        <Async q={q}>{(o) => {
          const m = (v: Any) => money(v, o.currency), f = o.fulfillment, a = o.address, physical = o.items.some((i: Any) => !i.is_digital);
          const isOpen = ["new", "ready", "needs_attention"].includes(o.status);
          return <>
            <DialogHeader><DialogTitle className="flex items-center gap-2 pr-8">Order {o.external_id} <Status v={o.status} /></DialogTitle></DialogHeader>
            {o.issues.length > 0 && <div className="space-y-2 rounded-lg border p-3 text-sm">{o.issues.map((i: Any) => <div key={i.code} className="flex flex-wrap items-start gap-2"><Status v={i.acknowledged ? "done" : i.severity === "block" ? "block" : "review"} label={i.acknowledged ? "Checked" : i.severity === "block" ? "Must fix" : "Review"} /><span className="min-w-0 flex-1">{i.message}</span>{!i.acknowledged && ["buyer_message", "personalization_proof", "personalization_long", "personalization_missing"].includes(i.code) && <Go size="xs" variant="outline" run={() => act(`/orders/${id}/acknowledge`, { body: { code: i.code } })}>I have checked this</Go>}</div>)}</div>}
            {o.buyer_message && <div className="rounded-lg bg-muted p-3 text-sm"><p className="text-xs font-medium">Buyer’s message</p>{o.buyer_message}</div>}
            <ul className="divide-y rounded-lg border">{o.items.map((i: Any) => (
              <li key={i.id} className="space-y-1 px-3 py-2 text-sm">
                <div className="flex justify-between gap-3"><span className="font-medium">{i.quantity}× {i.title}</span><span className="tabular-nums">{m(i.price)}</span></div>
                <p className="text-xs text-muted-foreground">{i.sku || "No SKU"} {i.variations.map((v: Any) => `${v.name}: ${v.value}`).join(", ")} {i.is_digital && "Digital"}</p>
                {i.personalization && <p className="text-xs">Personalization: “{i.personalization}”</p>}
                {!i.product_id && <div className="flex gap-2"><Pick label="Product" value={link[i.id] ?? ""} onChange={(v) => setLink({ ...link, [i.id]: v })} options={[["", "Link to a product"], ...((products.data ?? []).map((p: Any) => [p.id, p.name]) as [string, string][])]} /><Go size="sm" variant="outline" disabled={!link[i.id]} run={() => act(`/orders/${id}/link`, { body: { item_id: i.id, product_id: link[i.id] } }, { ok: "Linked" })}>Link</Go></div>}
              </li>))}</ul>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-lg border p-3">
                <p className="mb-1 flex items-center gap-2 text-sm font-semibold">Profitability <Nature v={o.environment === "simulation" ? "simulated" : o.profit.nature} /></p>
                <KV k="Items" v={m(o.subtotal)} /><KV k="Discount" v={m(-o.discount)} /><KV k="Shipping charged" v={m(o.shipping_charged)} />
                {o.profit.fees?.map((x: Any) => <KV key={x.code} k={x.label} v={m(-x.amount)} />)}
                <KV k="Production" v={m(-o.profit.production_cost)} /><KV k="Supplier shipping" v={m(-o.profit.shipping_cost)} />{Number(o.refunded) > 0 && <KV k="Refunded" v={m(-o.refunded)} />}
                <div className="border-t"><KV k="Contribution" v={m(o.profit.contribution_after_refunds)} /></div>
                {o.profit.unknown_items?.length > 0 && <p className="text-xs text-destructive">Costs unknown for {o.profit.unknown_items.length} item(s).</p>}
              </div>
              <div className="space-y-3">
                {a && <div className="rounded-lg border p-3 text-sm"><p className="mb-1 font-semibold">Ship to</p>{[a.name, a.line1, a.line2, `${a.city} ${a.state ?? ""} ${a.zip}`, a.country].filter(Boolean).map((x, n) => <p key={n}>{x}</p>)}</div>}
                {f && <div className="rounded-lg border p-3 text-sm"><p className="mb-1 flex items-center gap-2 font-semibold">Fulfilment <Status v={f.status} /></p><KV k="Supplier" v={human(f.provider)} /><KV k={<span>Cost <Nature v={f.cost_nature} /></span>} v={money(f.cost, f.currency)} />{f.external_id && <KV k="Supplier order" v={f.external_id} />}{f.approved_by && <KV k="Approved by" v={f.approved_by} />}{f.error && <p className="text-xs text-destructive">{f.error}</p>}</div>}
                {o.tracking_code && <div className="rounded-lg border p-3 text-sm"><KV k="Tracking" v={`${o.tracking_code} (${o.tracking_carrier || "carrier unknown"})`} /><KV k="Sent to Etsy" v={o.tracking_synced ? "Yes" : "No"} /></div>}
              </div>
            </div>
            {f && ["unknown", "submitting"].includes(f.status) && (
              <div className="space-y-2 rounded-lg border border-amber-600/40 bg-amber-500/10 p-3 text-sm"><p className="font-medium">The outcome of this submission is unknown. Check {human(f.provider)} before choosing.</p><div className="flex flex-wrap gap-2"><Input aria-label="Supplier order id" className="w-44" placeholder="Supplier order id" value={rid} onChange={(e) => setRid(e.target.value)} /><Go size="sm" disabled={!rid} run={() => act(`/orders/${id}/resolve`, { body: { outcome: "submitted", external_id: rid } })}>It was ordered</Go><Go size="sm" variant="outline" run={() => act(`/orders/${id}/resolve`, { body: { outcome: "not_submitted" } }, { confirm: { title: "Certain it was not ordered?", message: "If the supplier did receive it, submitting again would order twice.", confirm: "It was not ordered", danger: true } })}>It was not ordered</Go></div></div>
            )}
            <div className="flex flex-wrap gap-2 border-t pt-3">
              {isOpen && physical && <Go variant="outline" run={() => act(`/orders/${id}/prepare`, { method: "POST" }, { ok: "Fulfilment prepared" })}><PackageCheck /> Prepare</Go>}
              {f?.status === "prepared" && <Go run={() => act(`/orders/${id}/submit`, { body: {} }, { ok: "Submitted to supplier" })}>Submit to supplier</Go>}
              {f?.external_id && <Go variant="outline" run={() => act(`/orders/${id}/tracking`, { method: "POST" })}><Truck /> Refresh tracking</Go>}
              {o.tracking_code && !o.tracking_synced && <Go variant="outline" run={() => act(`/orders/${id}/sync-tracking`, { method: "POST" }, { ok: "Etsy updated", confirm: { title: "Send tracking to Etsy?", message: "Etsy marks the order as shipped and emails the buyer.", confirm: "Send" } })}>Send tracking to Etsy</Go>}
            </div>
            <details className="rounded-lg border p-3 text-sm"><summary className="cursor-pointer font-medium">Record something done outside the app</summary>
              <div className="mt-3 grid grid-cols-2 gap-3"><Field label="Status"><Pick value={man.status} onChange={(v) => setMan({ ...man, status: v })} options={["shipped", "delivered", "cancelled", "needs_attention"]} /></Field><Field label="Actual cost"><Input inputMode="decimal" value={man.cost} onChange={(e) => setMan({ ...man, cost: e.target.value })} /></Field><Field label="Tracking number"><Input value={man.tracking_code} onChange={(e) => setMan({ ...man, tracking_code: e.target.value })} /></Field><Field label="Carrier"><Input value={man.carrier} onChange={(e) => setMan({ ...man, carrier: e.target.value })} /></Field></div>
              <Go size="sm" className="mt-3" variant="outline" run={() => act(`/orders/${id}/manual`, { body: { ...man, cost: man.cost ? Number(man.cost) : null } }, { ok: "Recorded" })}>Record</Go><p className="mt-2 text-xs text-muted-foreground">This does not contact Etsy or a supplier.</p></details>
            <Button variant="ghost" size="sm" className="justify-self-end" onClick={close}>Close</Button>
          </>;
        }}</Async>
      </DialogContent>
    </Dialog>
  );
}
