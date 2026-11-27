"use client";

import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { FlaskConical, PackageCheck, RefreshCw, Truck } from "lucide-react";
import { useAct } from "@/components/act";
import { Tip } from "@/components/friendly";
import { Async, DataTable, Empty, Field, Go, KV, Nature, Page, Panel, Pick, Status, Tag, type Tone, useApi } from "@/components/kit";
import Link from "next/link";
import { cn } from "@/lib/utils";
import { useMe } from "@/components/me";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Any, human, money, when } from "@/lib/api";

const SIMPLE_TONE: Record<string, Tone> = { New: "info", Processing: "info", "In production": "info", Shipped: "good", Completed: "good", "Action required": "warn" };

export default function Orders() {
  const me = useMe();
  const full = useSearchParams().get("full") === "1";
  return me.simple && !full ? <SimpleOrders /> : <FullOrders />;
}

/** Simple Mode: six plain statuses; preparation, tracking and finance updates run in the background. */
function SimpleOrders() {
  const me = useMe();
  const { act } = useAct();
  const sp = useSearchParams();
  const [f, setF] = useState(""), [open, setOpen] = useState<string | null>(sp.get("open"));
  const q = useApi("/simple/orders", 30000);
  return (
    <Page title="Orders" sub="Orders arrive from Etsy automatically. Sending to the supplier and tracking run on their own only where you allowed it in Automation & safety."
      actions={<>{me.workspace === "simulation" ? <Go variant="outline" run={() => act("/orders/simulate", { body: { count: 10, days: 30 } }, { ok: "Practice orders added" })}><FlaskConical /> Add practice orders</Go> : <Go variant="outline" run={() => act("/orders/sync", { method: "POST" }, { ok: "Orders synchronised" })}><RefreshCw /> Check for new orders</Go>}
        <Link href="/orders?full=1" className={buttonVariants({ variant: "ghost" })}>Full order tools</Link></>}>
      <Async q={q}>{(d) => (
        <>
          <div role="tablist" aria-label="Filter by status" className="flex flex-wrap gap-1.5">
            <button role="tab" aria-selected={!f} onClick={() => setF("")} className={cn("rounded-full border px-3 py-1 text-sm", !f ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted")}>All ({d.orders.length})</button>
            {Object.entries(d.counts).map(([k, n]) => <button key={k} role="tab" aria-selected={f === k} onClick={() => setF(k)} className={cn("rounded-full border px-3 py-1 text-sm", f === k ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted", k === "Action required" && Number(n) > 0 && f !== k && "border-amber-600/50")}>{k} ({String(n)})</button>)}
          </div>
          {d.orders.length === 0 ? <Empty title="No orders yet">{d.environment === "simulation" ? "Add practice orders to see how it works." : d.shop ? "New Etsy orders appear here automatically." : "Connect your Etsy shop in Settings."}</Empty> : (
            <ul className="space-y-2">{d.orders.filter((o: Any) => !f || o.status === f).map((o: Any) => (
              <li key={o.id}><button onClick={() => setOpen(o.id)} className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border bg-card p-3 text-left hover:border-primary/40">
                <span className="font-medium">#{o.external_id}</span>
                <span className="min-w-0 flex-1 basis-48 truncate text-sm text-muted-foreground">{o.items.map((i: Any) => `${i.quantity}× ${i.title}`).join(", ")}</span>
                <Tag tone={SIMPLE_TONE[o.status]}>{o.status}</Tag>
                <span className="text-sm tabular-nums">{money(o.total, o.currency)}</span>
                <span className="text-xs text-muted-foreground">{when(o.ordered_at)}{o.tracking ? ` · tracking ${o.tracking}` : ""}</span>
                {o.status === "Action required" && o.issues?.length > 0 && <span className="w-full text-xs text-amber-700 dark:text-amber-300">{o.issues.map((i: Any) => i.message).join("; ")}</span>}
              </button></li>))}</ul>
          )}
        </>
      )}</Async>
      {open && <Detail id={open} close={() => setOpen(null)} />}
    </Page>
  );
}

function FullOrders() {
  const me = useMe();
  const sp = useSearchParams();
  const [st, setSt] = useState(sp.get("status") ?? ""), [open, setOpen] = useState<string | null>(sp.get("open"));
  const q = useApi(`/orders${st ? `?status=${st}` : ""}`);
  const { act } = useAct();
  return (
    <Page title="Orders" sub="Open an order to check it and send it to your supplier. The same order can never be sent twice."
      actions={me.workspace === "simulation" ? <Go variant="outline" run={() => act("/orders/simulate", { body: { count: 10, days: 30 } }, { ok: "Practice orders added" })}><FlaskConical /> Add 10 practice orders</Go> : <Go variant="outline" run={() => act("/orders/sync", { method: "POST" }, { ok: "Orders synchronised" })}><RefreshCw /> Sync from Etsy</Go>}>
      <Async q={q}>{(d) => (
        <Panel flush><DataTable rows={d} search={(r) => `${r.external_id} ${r.items.map((i: Any) => i.title).join(" ")}`} onRow={(r) => setOpen(r.id)}
          toolbar={<Pick label="Status" className="w-44" value={st} onChange={setSt} options={[["", "All orders"], ["open", "Open"], "needs_attention", "in_production", "shipped", "delivered", "cancelled"]} />}
          empty={<Empty title="No orders">{me.workspace === "simulation" ? "Create a product with a price, then add practice orders to see how it works." : "Connect your Etsy shop and synchronise."}</Empty>}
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

/** One sentence saying where the order stands and what the owner should do. */
function OrderGuide({ o, physical }: { o: Any; physical: boolean }) {
  const f = o.fulfillment, stop = o.issues.filter((i: Any) => i.severity === "block" && !i.acknowledged).length;
  const text = o.status === "cancelled" ? "This order was cancelled. Nothing to do." : o.status === "awaiting_payment" ? "Waiting for the buyer to pay. Nothing to do yet."
    : !physical ? "A digital order. Etsy delivers the file by itself, so there is nothing to do."
    : f && ["unknown", "submitting"].includes(f.status) ? "The connection dropped while sending. Check with your supplier below before doing anything else."
    : stop ? `${stop} thing${stop > 1 ? "s" : ""} to sort out before it can be made.` : f?.status === "prepared" ? "Checked and ready. Send it to the supplier when you are happy with the cost."
    : ["new", "ready", "needs_attention"].includes(o.status) ? "New order. Check it first; nothing is ordered or paid yet."
    : o.status === "in_production" ? "Your supplier is making it. Refresh tracking to see if it has shipped." : o.status === "shipped" ? (o.tracking_synced || o.environment === "simulation" ? "On its way to the buyer." : "Shipped. Send the tracking number to Etsy so the buyer is told.") : o.status === "delivered" ? "Delivered. All done." : "";
  return text ? <Tip>{text}</Tip> : null;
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
            <OrderGuide o={o} physical={physical} />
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
              {isOpen && physical && <Go variant={f?.status === "prepared" ? "ghost" : "default"} run={() => act(`/orders/${id}/prepare`, { method: "POST" }, { ok: "Checked. Ready to send" })}><PackageCheck /> {f?.status === "prepared" ? "Check again" : "Check this order"}</Go>}
              {f?.status === "prepared" && <Go run={() => act(`/orders/${id}/submit`, { body: {} }, { ok: "Sent to supplier" })}>Send to supplier</Go>}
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
