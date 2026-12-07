"use client";

import { useState } from "react";
import { Download, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useAct } from "@/components/act";
import { Chart } from "@/components/charts";
import { Async, Check, DataTable, Empty, Field, Go, KV, Nature, Page, Panel, Pick, Stat, Tag, useApi, useTab } from "@/components/kit";
import { CapitalTab, MoneyHero, Scenarios } from "@/components/capital";
import { StatementImport } from "@/components/statements";
import { useMe } from "@/components/me";
import { SectionStatus } from "@/components/v2";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any, api, ApiError, day, download, human, isoDay, money, num, pct } from "@/lib/api";

const CUR: [string, string][] = [["USD", "USD"], ["EUR", "EUR"], ["GBP", "GBP"], ["MAD", "MAD"]];

export default function Finance() {
  const me = useMe();
  const [tab, setTab] = useTab("capital"), [days, setDays] = useState("30");
  const [now] = useState(() => Date.now());
  const start = isoDay(new Date(now - (Number(days) - 1) * 864e5));
  const q = useApi(`/finance?start=${start}`);
  const { act } = useAct();
  return (
    <Page title="Money" sub="What came in, what went out and where the money is now, from what you recorded. Projections are always labelled." actions={<><Pick label="Period" className="w-36" value={days} onChange={setDays} options={[["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"]]} /><Button variant="outline" onClick={() => download(`/finance/export?start=${start}`, "ledger.csv")}><Download /> Export CSV</Button></>}>
      <MoneyHero />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <div className="overflow-x-auto"><TabsList><TabsTrigger value="capital">Money position</TabsTrigger><TabsTrigger value="pnl">Profit & loss</TabsTrigger><TabsTrigger value="cash">Cash flow</TabsTrigger><TabsTrigger value="scenarios">Scenarios</TabsTrigger><TabsTrigger value="sim">Price simulator</TabsTrigger><TabsTrigger value="ledger">Ledger</TabsTrigger><TabsTrigger value="statement">Etsy statement</TabsTrigger><TabsTrigger value="fees">Fees</TabsTrigger><TabsTrigger value="fx">Exchange rates</TabsTrigger></TabsList></div>
        <TabsContent value="capital" className="mt-4"><CapitalTab /></TabsContent>
        <TabsContent value="scenarios" className="mt-4"><Scenarios /></TabsContent>
        <TabsContent value="pnl" className="mt-4"><Async q={q}>{(d) => {
          const p = d.pnl, b = d.previous, m = (v: Any) => money(v, p.currency);
          return <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Revenue" value={m(p.revenue)} cur={p.revenue} prev={b.revenue} nature={p.nature} /><Stat label="Contribution profit" value={m(p.contribution_profit)} cur={p.contribution_profit} prev={b.contribution_profit} nature={p.nature} /><Stat label="Net profit" value={m(p.net_profit)} cur={p.net_profit} prev={b.net_profit} nature={p.nature} /><Stat label="Return on ad spend" value={p.roas != null ? `${num(p.roas, 2)}×` : "—"} note={p.cac != null ? `${m(p.cac)} per order` : "No ad spend"} />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Panel title="Statement" flush>{p.lines.length === 0 ? <Empty title="No entries in this period" /> : <table className="w-full text-sm"><tbody>{p.lines.map((l: Any) => <tr key={l.category} className="border-b last:border-0"><td className="px-4 py-2">{human(l.category)}</td><td className="py-2"><Nature v={l.nature} /></td><td className="px-4 py-2 text-right tabular-nums">{m(l.amount)}</td></tr>)}<tr className="border-t-2 font-semibold"><td className="px-4 py-2" colSpan={2}>Net profit</td><td className="px-4 py-2 text-right tabular-nums">{m(p.net_profit)}</td></tr></tbody></table>}</Panel>
              <ExpenseForm />
            </div>
            {me.workspace === "live" && <Go variant="outline" run={() => act("/automation/run", { body: { kind: "orders.ledger" } }, { ok: "Etsy statement synchronised" })}><RefreshCw /> Replace fee estimates with Etsy’s statement</Go>}
          </div>;
        }}</Async></TabsContent>
        <TabsContent value="cash" className="mt-4"><Async q={q}>{(d) => {
          const c = d.cash_flow, m = (v: Any) => money(v, c.currency);
          return <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4"><Stat label="Cash today" value={m(c.opening_balance)} note="From your recorded figures" /><Stat label="Available now" value={m(c.available_capital)} note="After open supplier orders" /><Stat label="Outstanding payouts" value={m(c.outstanding_payouts)} nature={c.nature} /><Stat label="Lowest forecast" value={m(c.lowest_balance)} nature={c.nature} note={c.shortfall ? <span className="font-medium text-destructive">Below zero on {c.lowest_on}</span> : `On ${c.lowest_on}`} /></div>
            <Panel title="Forecast balance" actions={<Nature v={c.nature} />}><Chart label="Forecast balance" kind="area" zero data={c.series} x="date" fmt={m} series={[{ key: "balance", label: "Balance", color: 1 }]} /><ul className="mt-3 list-disc pl-4 text-xs text-muted-foreground">{c.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul></Panel>
          </div>;
        }}</Async></TabsContent>
        <TabsContent value="sim" className="mt-4"><Simulator /></TabsContent>
        <TabsContent value="statement" className="mt-4"><StatementImport /></TabsContent>
        <TabsContent value="ledger" className="mt-4"><Ledger start={start} /></TabsContent>
        <TabsContent value="fees" className="mt-4"><Async q={q}>{(d) => <Fees rows={d.fees} />}</Async></TabsContent>
        <TabsContent value="fx" className="mt-4"><Async q={q}>{(d) => <Fx rows={d.fx} />}</Async></TabsContent>
      </Tabs>
      <SectionStatus section="finance" />
    </Page>
  );
}

function ExpenseForm() {
  const { act } = useAct();
  const [f, setF] = useState({ category: "software", amount: "", currency: "USD", occurred_on: isoDay(new Date()), description: "" });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <Panel title="Record an expense"><div className="grid grid-cols-2 gap-3">
      <Field label="Category"><Pick value={f.category} onChange={set("category")} options={["software", "advertising", "tax", "other", "refund", "production", "supplier_shipping", "fee_other"]} /></Field><Field label="Date"><Input type="date" value={f.occurred_on} onChange={set("occurred_on")} /></Field>
      <Field label="Amount"><Input inputMode="decimal" value={f.amount} onChange={set("amount")} /></Field><Field label="Currency"><Pick value={f.currency} onChange={set("currency")} options={CUR} /></Field>
      <Field label="Description" className="col-span-2"><Input value={f.description} onChange={set("description")} /></Field>
      <Go className="col-span-2" disabled={!Number(f.amount) || f.description.length < 2} run={async () => { if (await act("/finance/expense", { body: { ...f, amount: Number(f.amount) } }, { ok: "Recorded" })) setF({ ...f, amount: "", description: "" }); }}><Plus /> Record</Go>
    </div></Panel>
  );
}

function Ledger({ start }: { start: string }) {
  const q = useApi(`/finance/ledger?start=${start}&limit=1000`);
  const { act } = useAct();
  return <Async q={q}>{(d) => <Panel flush><DataTable rows={d} search={(r) => `${r.category} ${r.description} ${r.source}`} pageSize={25} empty={<Empty title="No entries" />} cols={[
    { key: "occurred_at", label: "Date", render: (r) => day(r.occurred_at) }, { key: "category", label: "Category", render: (r) => human(r.category) }, { key: "description", label: "Description", render: (r) => r.description || "—" }, { key: "source", label: "Source", render: (r) => human(r.source) }, { key: "nature", label: "Nature", render: (r) => <Nature v={r.nature} /> },
    { key: "amount", label: "Amount", num: true, render: (r) => money(r.amount, r.currency) }, { key: "x", label: "", render: (r) => r.source === "manual" && <Button size="icon-xs" variant="ghost" aria-label="Delete entry" onClick={() => act(`/finance/ledger/${r.id}`, { method: "DELETE" }, { confirm: { title: "Delete this entry?", message: "The deletion is recorded in the activity log.", confirm: "Delete", danger: true } })}><Trash2 /></Button> }]} /></Panel>}</Async>;
}

function Simulator() {
  const [f, setF] = useState<Record<string, string>>({ price: "25", shipping_charged: "0", production_cost: "9", shipping_cost: "4.5", discount_percent: "0", ad_cost_percent: "5", prices: "20, 25, 30", volumes: "10, 50, 100", monthly_fixed: "0", currency: "USD" });
  const [r, setR] = useState<Any>(null), [s, setS] = useState<Any>(null), [err, setErr] = useState("");
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  const econ = () => ({ currency: f.currency, ...Object.fromEntries(["price", "shipping_charged", "production_cost", "shipping_cost", "discount_percent", "ad_cost_percent"].map((k) => [k, Number(f[k] || 0)])) });
  const m = (v: Any) => money(v, f.currency);
  const L: [string, string][] = [["price", "Selling price"], ["shipping_charged", "Shipping charged"], ["production_cost", "Production cost"], ["shipping_cost", "Shipping cost"], ["discount_percent", "Discount %"], ["ad_cost_percent", "Ad cost %"]];
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <Panel title="Assumptions"><div className="grid grid-cols-2 gap-3">
        <Field label="Currency" className="col-span-2"><Pick value={f.currency} onChange={set("currency")} options={CUR} /></Field>
        {L.map(([k, l]) => <Field key={k} label={l}><Input inputMode="decimal" value={f[k]} onChange={set(k)} /></Field>)}
        <Field label="Prices to compare" className="col-span-2"><Input value={f.prices} onChange={set("prices")} /></Field><Field label="Monthly units"><Input value={f.volumes} onChange={set("volumes")} /></Field><Field label="Fixed costs / month"><Input inputMode="decimal" value={f.monthly_fixed} onChange={set("monthly_fixed")} /></Field>
        <Go className="col-span-2" run={async () => { setErr(""); const nums = (v: string) => v.split(",").map(Number).filter((x) => x > 0); try { setR(await api("/profitability", { body: econ() })); setS(await api("/profitability/simulate", { body: { economics: econ(), prices: nums(f.prices), volumes: nums(f.volumes), monthly_fixed: Number(f.monthly_fixed || 0) } })); } catch (e) { setErr((e as ApiError).message); } }}>Calculate</Go>
        {err && <p role="alert" className="col-span-2 text-sm text-destructive">{err}</p>}
      </div></Panel>
      <div className="space-y-4">
        {!r ? <Panel><Empty title="Enter assumptions and calculate">Uses your current fee rules and exchange rates.</Empty></Panel> : <>
          <Panel title="One unit" actions={<Nature v="estimated" />}><div className="grid gap-x-8 sm:grid-cols-2"><div><KV k="Revenue" v={m(r.revenue)} />{r.fees.map((x: Any) => <KV key={x.code} k={<span>{x.label} {x.verification !== "official" && x.verification !== "user" && <Tag tone="warn">{human(x.verification)}</Tag>}</span>} v={m(-x.amount)} />)}</div><div><KV k="Production" v={m(-r.production_cost)} /><KV k="Shipping" v={m(-r.shipping_cost)} /><KV k="Advertising" v={m(-r.advertising)} /><div className="border-t"><KV k="Contribution" v={`${m(r.contribution_profit)} (${pct(r.margin_percent)})`} /></div><KV k="Break-even price" v={m(r.break_even_price)} /><KV k="Minimum-margin price" v={m(r.price_for_minimum_margin)} /><KV k="Target-margin price" v={m(r.price_for_target_margin)} /></div></div></Panel>
          {s && <Panel title="Scenarios" sub={s.note} actions={<Nature v="simulated" />} flush><div className="overflow-x-auto"><table className="w-full text-sm tabular-nums"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="px-4 py-2 font-medium">Price</th><th className="px-3 font-medium">Per unit</th><th className="px-3 font-medium">Break-even units</th>{s.rows[0]?.scenarios.map((x: Any) => <th key={x.units} className="px-3 text-right font-medium">{x.units} units: profit (capital)</th>)}</tr></thead><tbody>{s.rows.map((x: Any) => <tr key={x.price} className="border-b last:border-0"><td className="px-4 py-2 font-medium">{m(x.price)}</td><td className="px-3">{m(x.unit_contribution)} <span className="text-muted-foreground">{pct(x.margin_percent)}</span></td><td className="px-3">{x.break_even_units ?? "never"}</td>{x.scenarios.map((y: Any) => <td key={y.units} className="px-3 text-right">{m(y.net_profit)} <span className="text-muted-foreground">({m(y.supplier_capital)})</span></td>)}</tr>)}</tbody></table></div></Panel>}
        </>}
      </div>
    </div>
  );
}

const BASES: [string, string][] = [["item_and_shipping", "Item and shipping"], ["order_total", "Order total with tax"], ["conversion", "Only when converting currency"], ["per_listing", "Per unit listed"], ["per_deposit", "Per deposit"], ["seller_fees", "On the other Etsy fees"]];

function Fees({ rows }: { rows: Any[] }) {
  const [edit, setEdit] = useState<Any | null>(null);
  return <>
    <Panel title="Fee rules" sub="Dated and sourced. New versions never change past orders. Confirm unverified rows in Shop Manager before live use." flush actions={<Button size="sm" variant="outline" onClick={() => setEdit({})}><Plus /> Add rule</Button>}>
      <DataTable rows={rows} onRow={setEdit} pageSize={30} cols={[
        { key: "label", label: "Fee", render: (r) => <div className="max-w-sm"><p className="font-medium">{r.label}</p><p className="text-xs text-muted-foreground">{r.notes}</p></div> }, { key: "amt", label: "Amount", render: (r) => [Number(r.percent) ? `${num(r.percent, 4)}%` : "", Number(r.fixed_amount) ? money(r.fixed_amount, r.fixed_currency) : ""].filter(Boolean).join(" + ") || "Not set" }, { key: "base", label: "Applies to", render: (r) => BASES.find((b) => b[0] === r.base)?.[1] ?? r.base },
        { key: "from", label: "Valid", render: (r) => `${day(r.effective_from)}${r.effective_to ? ` to ${day(r.effective_to)}` : ""}` }, { key: "enabled", label: "Used", render: (r) => r.enabled ? <Tag tone="good">On</Tag> : <Tag>Off</Tag> },
        { key: "v", label: "Verification", render: (r) => <div className="text-xs"><Tag tone={["official", "user"].includes(r.verification) ? "good" : "warn"}>{human(r.verification)}</Tag>{r.verified_on && <span className="block text-muted-foreground">{day(r.verified_on)}</span>}{r.source_url && <a onClick={(e) => e.stopPropagation()} className="text-primary underline" href={r.source_url} target="_blank" rel="noreferrer">Source</a>}</div> }]} />
    </Panel>
    {edit && <FeeForm r={edit} close={() => setEdit(null)} />}
  </>;
}

function FeeForm({ r, close }: { r: Any; close: () => void }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ code: r.code ?? "", label: r.label ?? "", percent: r.percent ?? 0, fixed_amount: r.fixed_amount ?? 0, fixed_currency: r.fixed_currency ?? "USD", base: r.base ?? "item_and_shipping", enabled: r.enabled ?? true, effective_from: isoDay(new Date()), source_url: r.source_url ?? "", notes: r.notes ?? "", verified: false });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <Dialog open onOpenChange={(x) => !x && close()}><DialogContent className="sm:max-w-lg"><DialogHeader><DialogTitle>{r.id ? `New version of ${r.label}` : "Add fee rule"}</DialogTitle></DialogHeader>
      <div className="grid grid-cols-2 gap-3">{!r.id && <Field label="Code"><Input value={f.code} onChange={set("code")} /></Field>}<Field label="Label" className={r.id ? "col-span-2" : ""}><Input value={f.label} onChange={set("label")} /></Field><Field label="Percent"><Input inputMode="decimal" value={f.percent} onChange={set("percent")} /></Field><Field label="Applies to"><Pick value={f.base} onChange={set("base")} options={BASES} /></Field><Field label="Fixed amount"><Input inputMode="decimal" value={f.fixed_amount} onChange={set("fixed_amount")} /></Field><Field label="Fixed currency"><Pick value={f.fixed_currency} onChange={set("fixed_currency")} options={CUR} /></Field><Field label="Valid from"><Input type="date" value={f.effective_from} onChange={set("effective_from")} /></Field><Field label="Source (https)"><Input value={f.source_url} onChange={set("source_url")} /></Field><Field label="Notes" className="col-span-2"><Input value={f.notes} onChange={set("notes")} /></Field></div>
      <Check checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })}>Use this rule in calculations</Check><Check checked={f.verified} onChange={(v) => setF({ ...f, verified: v })}>I verified this in Etsy Shop Manager or Etsy’s fee policy today</Check>
      <Go run={async () => { if (await act("/finance/fees", { body: { ...f, percent: Number(f.percent), fixed_amount: Number(f.fixed_amount), country: r.country ?? "MA", threshold_amount: r.threshold_amount ?? null } }, { ok: "Fee rule saved" })) close(); }}>Save version</Go>
    </DialogContent></Dialog>
  );
}

function Fx({ rows }: { rows: Any[] }) {
  const { act } = useAct();
  const [f, setF] = useState({ base: "USD", quote: "MAD", rate: "", as_of: isoDay(new Date()), source: "" });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
      <div className="space-y-4">
        <Panel title="Enter a rate"><div className="grid grid-cols-2 gap-3"><Field label="1 unit of"><Pick value={f.base} onChange={set("base")} options={CUR} /></Field><Field label="equals, in"><Pick value={f.quote} onChange={set("quote")} options={CUR} /></Field><Field label="Rate"><Input inputMode="decimal" value={f.rate} onChange={set("rate")} /></Field><Field label="As of"><Input type="date" value={f.as_of} onChange={set("as_of")} /></Field><Field label="Source" className="col-span-2"><Input placeholder="Bank Al-Maghrib" value={f.source} onChange={set("source")} /></Field><Go className="col-span-2" disabled={!Number(f.rate) || f.source.length < 3 || f.base === f.quote} run={async () => { if (await act("/finance/fx", { body: { ...f, rate: Number(f.rate) } }, { ok: "Rate saved" })) setF({ ...f, rate: "" }); }}>Save rate</Go></div></Panel>
        <Panel title="Today’s rates"><p className="mb-3 text-sm text-muted-foreground">Includes the dirham. Rates by <a className="underline" href="https://www.exchangerate-api.com" target="_blank" rel="noreferrer">Exchange Rate API</a>, updated daily.</p><Go className="mb-3" run={() => act("/finance/fx/auto", { method: "POST" }, { ok: "Today’s rates saved" })}><RefreshCw /> Get today’s rates</Go><p className="mb-2 text-xs text-muted-foreground">Or use European Central Bank rates (without MAD):</p><Go variant="outline" run={() => act("/finance/fx/ecb", { method: "POST" }, { ok: "ECB rates updated" })}><RefreshCw /> Refresh from ECB</Go></Panel>
      </div>
      <Panel title="Rates on record" flush><DataTable rows={rows} empty={<Empty title="No rates yet">Press “Get today’s rates”. The app never guesses one.</Empty>} cols={[{ key: "p", label: "Pair", render: (r) => `1 ${r.base} = ${num(r.rate, 6)} ${r.quote}` }, { key: "as_of", label: "As of", render: (r) => day(r.as_of) }, { key: "source", label: "Source" }]} /></Panel>
    </div>
  );
}
