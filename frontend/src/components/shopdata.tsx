"use client";

/** My shop data: the steps from an empty workspace to a profit figure traced to the Etsy statement. Works without an API key. */
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleCheck, CircleDashed, FileSpreadsheet, Info, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Check, Empty, Field, Go, Panel, Pick, Tag, type Tone, useApi } from "@/components/kit";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Signed } from "@/components/v2";
import { Any, day, isoDay, money, num, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return isoDay(d); };
const addDays = (s: string, n: number) => { const d = new Date(`${s}T00:00`); d.setDate(d.getDate() + n); return isoDay(d); };

/** The steps, the next incomplete one first. Used on Home and on the My shop data page. */
export function ShopSteps({ d, onPick, compact }: { d: Any; onPick?: (tab: string) => void; compact?: boolean }) {
  const router = useRouter();
  const next = d.next;
  return (
    <div className="space-y-3">
      {next && !compact && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-primary/8 p-4 ring-1 ring-primary/30">
          <div className="min-w-0 flex-1 basis-64">
            <p className="text-xs font-semibold tracking-wider text-primary uppercase">Next step</p>
            <p className="font-semibold">{next.title}</p>
            <p className="text-sm text-muted-foreground">{next.where}</p>
          </div>
          {onPick ? <Go run={() => onPick(next.tab)}>Go to this step <ArrowRight /></Go>
            : <Link href={`/shop?tab=${next.tab}`} className={buttonVariants()}>Go to this step <ArrowRight /></Link>}
        </div>
      )}
      <ol className="space-y-1.5">{d.steps.map((s: Any, i: number) => (
        <li key={s.key}>
          <button type="button" onClick={() => (onPick ? onPick(s.tab) : router.push(`/shop?tab=${s.tab}`))}
            className={cn("flex w-full items-start gap-3 rounded-xl px-3 py-2 text-left hover:bg-muted", next?.key === s.key && "bg-muted")}>
            {s.done ? <CircleCheck className="mt-0.5 size-5 shrink-0 text-emerald-600" aria-label="Done" /> : <CircleDashed className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-label="To do" />}
            <span className="min-w-0"><span className="block text-sm font-medium">{i + 1}. {s.title}</span><span className="block text-xs text-muted-foreground">{s.detail}</span></span>
          </button>
        </li>))}</ol>
    </div>
  );
}

/** Which shop and workspace, and what data exists, from where, and how fresh. */
export function DataPanel({ d }: { d: Any }) {
  return (
    <Panel title="What the app knows about your shop" sub={d.environment_label}>
      <p className="mb-3 text-sm"><span className="text-muted-foreground">Shop: </span><span className="font-semibold">{d.shop.name ?? "not chosen yet"}</span>
        {d.shop.source && <Tag className="ml-2" tone={d.shop.connected ? "good" : "info"}>{d.shop.connected ? "Connected to Etsy (read-only)" : "Entered by hand"}</Tag>}
        <Tag className="ml-2" tone={d.environment === "live" ? "good" : "sim"}>{d.environment === "live" ? "Real shop" : "Practice workspace"}</Tag></p>
      <table className="w-full text-sm">
        <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal">Data</th><th className="text-right font-normal">How many</th><th className="text-left font-normal pl-4">From</th><th className="text-left font-normal">Last updated</th></tr></thead>
        <tbody>{d.data.map((x: Any) => (
          <tr key={x.what} className="border-t"><td className="py-1.5">{x.what}</td><td className="text-right tabular-nums">{num(x.count)}</td>
            <td className="pl-4">{x.from.length ? x.from.join(", ") : <span className="text-muted-foreground">nothing yet</span>}</td><td>{x.updated ? when(x.updated) : "—"}</td></tr>))}</tbody>
      </table>
    </Panel>
  );
}

export function ShopForm({ d }: { d: Any }) {
  const { act } = useAct();
  const [name, setName] = useState(d.shop.name ?? ""), [url, setUrl] = useState(d.shop.url ?? "");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Your Etsy shop" sub="The manual path needs no API key and sends nothing to Etsy: you copy figures from Shop Manager and import statement files.">
        <div className="grid gap-3">
          <Field label="Shop name" hint="As in the address of your shop: etsy.com/shop/YourShopName"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="QuietDeskPrints" /></Field>
          <Field label="Shop address (optional)"><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.etsy.com/shop/QuietDeskPrints" /></Field>
          <div><Go disabled={name.trim().length < 2} run={() => act("/shopdata/shop", { method: "PUT", body: { name, url } }, { ok: "Shop saved. You are using the manual path." })}>Use the manual path for this shop</Go></div>
        </div>
      </Panel>
      <Panel title="Or connect read-only access (optional)" sub="Needs a free Etsy developer key. Read-only: listings and orders are read, nothing is written.">
        <p className="text-sm">{d.shop.connected ? "Your shop is connected." : d.shop.has_key ? "Your key is saved. Connect the shop in Settings > Integrations." : "No key saved yet. You can start with the manual path and connect later."}</p>
        <Link href="/settings/integrations" className={cn(buttonVariants({ variant: "outline", size: "sm" }), "mt-3")}>Open Settings › Integrations</Link>
      </Panel>
    </div>
  );
}

export function Listings({ d }: { d: Any }) {
  const { act } = useAct();
  const blank = { listing_id: "", title: "", price: "", currency: "USD", digital: true, cost_per_sale: "", live_since: "", product_id: "" };
  const [f, setF] = useState<Any>(blank);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const linkable = d.listings.filter((l: Any) => !l.etsy_listing_id);
  const save = async () => {
    const body = { ...f, price: f.price || null, live_since: f.live_since || null, product_id: f.product_id || null };
    if (await act("/shopdata/listings", { body }, { ok: "Listing saved" })) setF(blank);
  };
  return (
    <div className="space-y-4">
      <Panel title="Add a listing that is on Etsy" sub="Open the listing on Etsy. The long number after /listing/ in the address is the listing number. You can paste the whole address.">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Listing number or address" className="sm:col-span-2"><Input value={f.listing_id} onChange={set("listing_id")} placeholder="https://www.etsy.com/listing/1601234567/…" /></Field>
          {linkable.length > 0 && <Field label="It is one of my products (optional)" className="sm:col-span-2"><Pick value={f.product_id} onChange={(v) => setF({ ...f, product_id: v })} options={[["", "No: a listing I made outside the app"], ...linkable.map((l: Any) => [l.id, l.name] as [string, string])]} /></Field>}
          {!f.product_id && <>
            <Field label="Title (the first words are enough)" className="sm:col-span-2"><Input value={f.title} onChange={set("title")} /></Field>
            <Field label="Price"><Input inputMode="decimal" value={f.price} onChange={set("price")} /></Field>
            <Field label="Currency"><Pick value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={["USD", "EUR", "GBP", "MAD"]} /></Field>
            <div className="flex items-end"><Check checked={f.digital} onChange={(v) => setF({ ...f, digital: v })}>Digital download</Check></div>
          </>}
          <Field label="Live on Etsy since (optional)" hint="Helps judge how long shoppers have seen it."><Input type="date" value={f.live_since} onChange={set("live_since")} /></Field>
          <Field label="Your cost per sale" hint="What one sale costs you besides Etsy's fees. 0 if a digital file costs nothing per sale."><Input inputMode="decimal" value={f.cost_per_sale} onChange={set("cost_per_sale")} placeholder="0" /></Field>
        </div>
        <Go className="mt-3" disabled={!f.listing_id || f.cost_per_sale === "" || (!f.product_id && f.title.trim().length < 3)} run={save}>Save listing</Go>
      </Panel>
      <Panel title="Your listings" flush>
        {d.listings.length === 0 ? <Empty title="No listing yet">Add the listing you want to follow.</Empty> : (
          <ul className="divide-y text-sm">{d.listings.map((l: Any) => <ListingRow key={l.id} l={l} />)}</ul>
        )}
      </Panel>
    </div>
  );
}

function ListingRow({ l }: { l: Any }) {
  const { act } = useAct();
  const [c, setC] = useState(l.cost_per_sale != null ? String(Number(l.cost_per_sale)) : "");
  return (
    <li className="flex flex-wrap items-center gap-3 px-4 py-2.5">
      <span className="min-w-0 flex-1"><Link href={`/products/${l.id}`} className="font-medium hover:text-primary">{l.name}</Link>
        <span className="block text-xs text-muted-foreground">{l.etsy_listing_id ? `Listing #${l.etsy_listing_id}` : "Not on Etsy yet"} · {l.source} · {l.price != null ? money(l.price, l.currency) : "price unknown"}</span></span>
      {!l.cost_known && <Tag tone="warn">Cost per sale missing</Tag>}
      <span className="inline-flex items-center gap-1"><Input aria-label={`Cost per sale for ${l.name}`} className="h-8 w-20" inputMode="decimal" value={c} onChange={(e) => setC(e.target.value)} placeholder="cost" />
        <Go size="sm" variant="ghost" disabled={c === ""} run={() => act(`/shopdata/listings/${l.id}/cost`, { method: "PUT", body: { cost_per_sale: c } }, { ok: "Cost saved" })}>Save cost</Go></span>
    </li>
  );
}

const FIG: [string, string][] = [["views", "Views"], ["visits", "Visits"], ["favorites", "Favorites"], ["orders", "Orders"], ["impressions", "Search impressions"], ["units", "Items sold"]];

export function Traffic({ d, product }: { d: Any; product?: string | null }) {
  const { act } = useAct();
  const listed = d.listings.filter((l: Any) => l.on_etsy);
  const last = d.traffic.find((t: Any) => t.kind === "period");
  const [f, setF] = useState<Any>({ product_id: product ?? listed[0]?.id ?? "", starts_on: last ? addDays(last.to, 1) : daysAgo(7), ends_on: last ? addDays(last.to, 7) : daysAgo(1),
    views: "", visits: "", favorites: "", orders: "", impressions: "", units: "" });
  const [c, setC] = useState<Any>({ as_of: daysAgo(0), views: "", favorites: "" });
  const n = (v: string) => (v === "" ? null : Number(v));
  const save = async () => {
    const body: Any = { product_id: f.product_id || null, starts_on: f.starts_on, ends_on: f.ends_on, source_detail: "Shop Manager > Stats" };
    for (const [k] of FIG) body[k] = n(f[k]);
    const r = await act("/shopdata/traffic", { body }, { ok: "Figures saved" });
    if (r) { // quick repeat: same dates, next listing
      const i = listed.findIndex((l: Any) => l.id === f.product_id);
      setF({ ...f, product_id: listed[i + 1]?.id ?? f.product_id, views: "", visits: "", favorites: "", orders: "", impressions: "", units: "" });
      if (r.outcome === "updated") toast.info(r.message);
    }
  };
  return (
    <div className="space-y-4">
      <Panel title="Record Shop Manager figures for a period" sub="Shop Manager > Stats: choose the dates, then the listing. Copy only what Etsy shows. Leave a box empty when Etsy does not show it: empty means unknown, never zero.">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Listing" className="sm:col-span-3"><Pick value={f.product_id} onChange={(v) => setF({ ...f, product_id: v })} options={[...listed.map((l: Any) => [l.id, l.name] as [string, string]), ["", "Whole shop (all listings together)"]]} /></Field>
          <Field label="From"><Input type="date" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></Field>
          <Field label="To (inclusive)"><Input type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></Field>
          <div className="flex flex-wrap items-end gap-1.5">
            <button type="button" className="rounded-full border px-2.5 py-1 text-xs hover:bg-muted" onClick={() => setF({ ...f, starts_on: daysAgo(7), ends_on: daysAgo(1) })}>Last 7 days</button>
            <button type="button" className="rounded-full border px-2.5 py-1 text-xs hover:bg-muted" onClick={() => setF({ ...f, starts_on: daysAgo(30), ends_on: daysAgo(1) })}>Last 30 days</button>
          </div>
          {FIG.map(([k, label]) => <Field key={k} label={label} hint={d.where[k]?.split(":")[0]}><Input inputMode="numeric" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value.replace(/[^\d]/g, "") })} placeholder="unknown" /></Field>)}
        </div>
        <Go className="mt-3" disabled={!f.starts_on || !f.ends_on || FIG.every(([k]) => f[k] === "")} run={save}>Save figures</Go>
        <More label="Where to find each figure" open={false} className="mt-3 text-sm"><dl className="space-y-1">{FIG.map(([k, label]) => <div key={k}><dt className="inline font-medium">{label}: </dt><dd className="inline text-muted-foreground">{d.where[k]}</dd></div>)}</dl></More>
        <More label="I only have the all-time views shown on the listing" open={false} className="mt-2 text-sm">
          <p className="text-muted-foreground">Enter the all-time number on two different days. The difference becomes that period&apos;s views, so typing the same total twice never adds anything.</p>
          <div className="mt-2 grid gap-3 sm:grid-cols-4">
            <Field label="Read on"><Input type="date" value={c.as_of} onChange={(e) => setC({ ...c, as_of: e.target.value })} /></Field>
            <Field label="All-time views"><Input inputMode="numeric" value={c.views} onChange={(e) => setC({ ...c, views: e.target.value })} /></Field>
            <Field label="All-time favorites"><Input inputMode="numeric" value={c.favorites} onChange={(e) => setC({ ...c, favorites: e.target.value })} /></Field>
            <div className="flex items-end"><Go size="sm" disabled={!f.product_id} run={async () => { const r = await act("/shopdata/traffic/counter", { body: { product_id: f.product_id, as_of: c.as_of, views: n(c.views), favorites: n(c.favorites) } }); if (r) toast.info(r.message); }}>Save reading</Go></div>
          </div>
        </More>
      </Panel>
      <Panel title="Figures you entered" flush>
        {d.traffic.length === 0 ? <Empty title="Nothing entered yet" /> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr className="text-xs text-muted-foreground"><th className="px-4 py-2 text-left font-normal">Listing</th><th className="text-left font-normal">Dates</th>{FIG.map(([k, l]) => <th key={k} className="text-right font-normal">{l}</th>)}<th /></tr></thead>
            <tbody>{d.traffic.map((t: Any) => (
              <tr key={t.id} className="border-t"><td className="px-4 py-1.5">{t.product}{t.kind !== "period" && <Tag className="ml-1">{t.kind === "snapshot" ? "all-time reading" : "from two readings"}</Tag>}</td>
                <td>{day(t.from)}{t.to !== t.from && ` – ${day(t.to)}`}</td>{FIG.map(([k]) => <td key={k} className="text-right tabular-nums">{t[k] == null ? <span className="text-muted-foreground">?</span> : num(t[k])}</td>)}
                <td className="pr-2 text-right"><Go size="icon-sm" variant="ghost" aria-label="Delete" run={() => act(`/shopdata/traffic/${t.id}`, { method: "DELETE" }, { ok: "Deleted" })}><Trash2 /></Go></td></tr>))}</tbody>
          </table></div>
        )}
      </Panel>
    </div>
  );
}

const ROW: Record<string, [string, Tone]> = { ready: ["Will be booked", "good"], matched: ["Already known from Etsy", "info"], duplicate: ["Already imported", "mute"], needs_choice: ["Needs your choice", "warn"], error: ["Cannot be read", "bad"] };

export function StatementImport({ listings }: { listings: Any[] }) {
  const { act } = useAct();
  const [pv, setPv] = useState<Any>(null), [res, setRes] = useState<Any>(null);
  const [ch, setCh] = useState<Record<string, Any>>({});
  const pending = pv ? pv.rows.filter((r: Any) => r.status === "needs_choice" && !ch[r.line]?.action).length : 0;
  const choose = (line: number, v: string) => setCh({ ...ch, [line]: v === "skip" || v === "shop" ? { action: v } : v ? { action: "product", product_id: v } : undefined });
  return (
    <div className="space-y-4">
      <Panel title="Import an Etsy statement" sub="Shop Manager > Finances > Monthly statements: choose the month and click Download CSV. You see every row before anything is booked; importing the same file again never doubles anything.">
        <label className="flex flex-wrap items-center gap-3 text-sm"><FileSpreadsheet className="size-5 text-muted-foreground" /><span className="font-medium">Statement CSV</span>
          <input aria-label="Statement CSV" type="file" accept=".csv,text/csv" className="text-sm" onChange={async (e) => {
            const file = e.target.files?.[0];
            if (!file) return;
            const form = new FormData();
            form.append("file", file);
            const out = await act("/shopdata/statements/preview", { form });
            if (out) { setPv(out); setRes(null); setCh({}); }
            e.target.value = "";
          }} /></label>
      </Panel>
      {pv && !res && (
        <Panel title={`Preview: ${pv.filename || "statement"} (${day(pv.period[0])} – ${day(pv.period[1])})`} sub="Nothing is booked yet. Check each row; choose for the yellow ones.">
          <p className="mb-3 flex flex-wrap gap-1.5 text-sm">{Object.entries(pv.counts).map(([k, v]) => <Tag key={k} tone={ROW[k]?.[1]}>{String(v)} {ROW[k]?.[0].toLowerCase()}</Tag>)}</p>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal">Line</th><th className="text-left font-normal">Date</th><th className="text-left font-normal">Row</th><th className="text-right font-normal">Net</th><th className="pl-3 text-left font-normal">What happens</th></tr></thead>
            <tbody>{pv.rows.map((r: Any) => (
              <tr key={r.line} className={cn("border-t align-top", r.status === "needs_choice" && "bg-amber-500/5", r.status === "error" && "bg-red-500/5")}>
                <td className="py-1.5 tabular-nums">{r.line}</td><td>{r.date ? day(r.date) : "?"}</td><td>{r.title}<span className="block text-xs text-muted-foreground">{r.info}</span></td>
                <td className="text-right tabular-nums">{r.net ?? "?"}</td>
                <td className="pl-3"><Tag tone={ROW[r.status][1]}>{ROW[r.status][0]}</Tag>{r.product && <span className="ml-1 text-xs">→ {r.product.name}</span>}
                  {r.attribution === "shop" && r.status !== "error" && r.status !== "needs_choice" && <span className="ml-1 text-xs text-muted-foreground">shop-level</span>}
                  <span className="block text-xs text-muted-foreground">{r.message}</span>
                  {r.status === "needs_choice" && <Pick label={`Choice for line ${r.line}`} className="mt-1 max-w-xs" value={ch[r.line]?.product_id ?? ch[r.line]?.action ?? ""} onChange={(v) => choose(r.line, v)}
                    options={[["", "Choose…"], ...(r.options.includes("product") ? (r.candidates.length ? r.candidates : listings).map((c: Any) => [c.id, `Listing: ${c.name}`] as [string, string]) : []),
                      ...(r.options.includes("shop") ? [["shop", "Book as shop-level"] as [string, string]] : []), ["skip", "Skip this row"]]} />}</td>
              </tr>))}</tbody>
          </table></div>
          <Go className="mt-3" disabled={pending > 0} run={async () => { const r = await act(`/shopdata/statements/${pv.id}/commit`, { body: { resolutions: ch } }, { ok: "Statement imported" }); if (r) setRes(r); }}>
            {pending ? `Choose for ${pending} row(s) first` : "Import this statement"}</Go>
        </Panel>
      )}
      {res && (
        <Panel title="Imported" sub={res.format_note}>
          <p className="text-sm">{res.posted} row(s) booked, {res.duplicates} already known, {res.skipped} skipped.{res.orders_created.length > 0 && ` New orders: ${res.orders_created.map((o: Any) => `#${o.order} (${o.product})`).join(", ")}.`}</p>
          {res.errors.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs">{res.errors.map((e: Any) => <li key={e.line}>Line {e.line}: {e.message}</li>)}</ul>}
          <table className="mt-3 w-full max-w-xl text-sm">
            <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal">Category</th><th className="text-right font-normal">Etsy statement</th><th className="text-right font-normal">App estimate</th><th className="text-right font-normal">Difference</th></tr></thead>
            <tbody>{res.reconciliation.map((l: Any) => <tr key={l.category}><td>{l.category.replace(/_/g, " ")}</td><td className="text-right tabular-nums">{Number(l.statement).toFixed(2)}</td><td className="text-right tabular-nums">{Number(l.app_estimate).toFixed(2)}</td><td className="text-right tabular-nums">{Number(l.difference).toFixed(2)}</td></tr>)}</tbody>
          </table>
          <Link href="/shop?tab=profit" className={cn(buttonVariants({ size: "sm" }), "mt-3")}>See the profit <ArrowRight /></Link>
        </Panel>
      )}
    </div>
  );
}

const CERT: Record<string, Tone> = { reconciled: "good", estimated: "warn", incomplete: "bad", no_data: "mute" };

export function Profit() {
  const [days, setDays] = useState("90");
  const q = useApi(`/shopdata/profit?days=${days}`);
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2"><Pick label="Period" className="w-40" value={days} onChange={setDays} options={[["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"]]} /></div>
      <Async q={q} rows={3}>{(p) => (
        <>
          <section aria-label="How certain" className={cn("rounded-xl border p-4", p.certainty.status === "reconciled" ? "border-emerald-600/30 bg-emerald-600/5" : "border-amber-600/40 bg-amber-500/5")}>
            <p className="flex items-center gap-2 font-semibold"><Tag tone={CERT[p.certainty.status]}>{p.certainty.label}</Tag> {day(p.from)} – {day(p.to)}</p>
            {p.certainty.issues.length > 0 && <ul className="mt-2 list-disc pl-5 text-sm">{p.certainty.issues.map((i: string) => <li key={i}>{i}</li>)}</ul>}
            <p className="mt-1 text-xs text-muted-foreground">{p.certainty.explain}</p>
          </section>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Fig label="Sales" v={money(p.totals.revenue, p.currency)} />
            <Fig label="Profit from listings" v={<Signed v={p.totals.listing_profit} cur={p.currency} />} />
            <Fig label="Shop-level costs" v={<Signed v={p.totals.shop_level} cur={p.currency} />} />
            <Fig label="Net profit (recorded)" v={<Signed v={p.totals.net_profit} cur={p.currency} />} note={`App's estimate at the time of sale: ${money(p.totals.expected_profit, p.currency)}`} />
          </div>
          {p.listings.map((l: Any) => (
            <Panel key={l.id} title={<span id={`p-${l.id}`}>{l.name}</span>} sub={`${l.orders} order(s) · units ${l.units ?? "unknown"} · fees from ${l.fees_from === "statement" ? "your Etsy statement" : l.fees_from === "estimate" ? "the app's estimate" : l.fees_from}`}>
              <dl className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3 lg:grid-cols-6">
                <K k="Sales" v={money(l.revenue, p.currency)} /><K k="Etsy fees" v={<Signed v={l.fees} cur={p.currency} />} /><K k="Refunds" v={<Signed v={l.refunds} cur={p.currency} />} />
                <K k="Your costs" v={<Signed v={l.costs} cur={p.currency} />} /><K k="Actual profit (recorded)" v={<Signed v={l.actual_profit} cur={p.currency} />} />
                <K k="Expected profit (estimate)" v={l.expected_profit != null ? <Signed v={l.expected_profit} cur={p.currency} /> : "—"} />
              </dl>
              {l.missing.length > 0 && <p className="mt-2 text-sm text-amber-800 dark:text-amber-200">Missing: {l.missing.join("; ")}</p>}
              <More label={`Where these figures come from (${l.lines.length} lines)`} open={false} className="mt-2 text-sm"><Lines rows={l.lines} cur={p.currency} /></More>
            </Panel>
          ))}
          {p.listings.length === 0 && <Empty title="No listing has money recorded yet">Import a statement or record an order.</Empty>}
          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Shop-level costs and credits" sub="Could not be tied to one listing, so shown apart instead of guessed.">
              {p.shop_level.length ? <dl>{p.shop_level.map((x: Any) => <K key={x.category} k={x.label} v={<Signed v={x.amount} cur={p.currency} />} row />)}</dl> : <p className="text-sm text-muted-foreground">None</p>}
              {p.shop_lines.length > 0 && <More label="Lines" open={false} className="mt-2 text-sm"><Lines rows={p.shop_lines} cur={p.currency} /></More>}
            </Panel>
            <Panel title="Cash movements (not profit)" sub="Money moving between Etsy, your bank and the business.">
              {p.cash.length ? <dl>{p.cash.map((x: Any) => <K key={x.category} k={x.label} v={money(x.amount, p.currency)} row />)}</dl> : <p className="text-sm text-muted-foreground">None</p>}
            </Panel>
          </div>
          <ul className="space-y-1 text-xs text-muted-foreground">{p.notes.map((n: string) => <li key={n} className="flex gap-1.5"><Info className="mt-0.5 size-3 shrink-0" />{n}</li>)}</ul>
        </>
      )}</Async>
    </div>
  );
}

function Lines({ rows, cur }: { rows: Any[]; cur: string }) {
  return (
    <table className="w-full text-xs">
      <tbody>{rows.map((r: Any, i: number) => (
        <tr key={i} className="border-t"><td className="py-1 pr-2">{day(r.date)}</td><td className="pr-2">{r.label}</td><td className="pr-2 text-right tabular-nums"><Signed v={r.amount} cur={cur} /></td>
          <td>{r.statement ? `Statement ${r.statement.filename || ""}, line ${r.statement.line}` : r.source}{r.nature !== "actual" && r.nature !== "simulated" ? ` (${r.nature})` : ""}</td></tr>))}</tbody>
    </table>
  );
}

const Fig = ({ label, v, note }: { label: string; v: React.ReactNode; note?: string }) => (
  <div className="rounded-xl border bg-card p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="text-lg font-semibold tabular-nums">{v}</p>{note && <p className="text-xs text-muted-foreground">{note}</p>}</div>
);
const K = ({ k, v, row }: { k: string; v: React.ReactNode; row?: boolean }) => (
  <div className={row ? "flex justify-between gap-3 py-0.5 text-sm" : ""}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-medium tabular-nums">{v}</dd></div>
);
