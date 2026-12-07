"use client";

/** Money position, optional money limits and scenario testing (Money). Nothing here assumes a starting budget. */
import { useState } from "react";
import { useAct } from "@/components/act";
import { Async, Check, Field, Go, Nature, Panel, Pick, Tag, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { Input } from "@/components/ui/input";
import { Signed } from "@/components/v2";
import { Any, money, pct } from "@/lib/api";
import { cn } from "@/lib/utils";

export function CapitalTab() {
  const q = useApi("/capital");
  return <Async q={q}>{(d) => <CapitalBody d={d} />}</Async>;
}

function CapitalBody({ d }: { d: Any }) {
  const cur = d.currency;
  const rows: [string, Any, string, boolean?][] = [
    ["Money put in", d.starting_capital, d.capital_status === "recorded" ? "Deposits you recorded" : "None recorded. No starting amount is assumed."],
    ["Revenue", d.revenue, "Recorded sales and shipping charged"],
    ["Actual expenses", -Number(d.expenses), "Fees, suppliers, refunds, software and AI", true],
    ["Realized profit", d.realized_profit, d.explain.realized_profit, true],
    ["Total", d.total_capital, "Money put in plus realized profit, minus withdrawals", true],
    ["Pending Etsy payouts", -Number(d.pending_payouts), d.explain.pending_payouts],
    ["Withdrawals", -Number(d.withdrawals), "Money you took out of the business (not an expense)"],
    ["Committed", -Number(d.committed), "Supplier orders in progress and charges started or with an unknown outcome"],
    ["Reserved", -Number(d.reserved), "Held for approved charges that have not happened yet"],
    ["Available cash", d.available_cash, d.explain.available_cash, true],
    ...(d.reserve_minimum != null ? [["Minimum reserve", -Number(d.reserve_minimum), "Never spent: a limit you set"] as [string, Any, string]] : []),
    ...(d.spendable != null ? [["Can spend now", d.spendable, d.explain.spendable, true] as [string, Any, string, boolean]] : []),
  ];
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-5">
        <Panel title="Money position" className="lg:col-span-3" actions={<Nature v={d.nature} />} flush>
          <table className="w-full text-sm"><tbody>{rows.map(([k, v, note, signed]) => (
            <tr key={k} className={cn("border-b last:border-0", ["Total", "Available cash", "Can spend now"].includes(k) && "bg-muted/40 font-semibold")}>
              <td className="px-4 py-2"><span>{k}</span><span className="block text-xs font-normal text-muted-foreground">{note}</span></td>
              <td className="px-4 py-2 text-right">{signed ? <Signed v={v} cur={cur} /> : <span className="tabular-nums">{money(v, cur)}</span>}</td>
            </tr>))}</tbody></table>
        </Panel>
        <div className="space-y-4 lg:col-span-2">
          <Deposit d={d} />
          <Panel title="Spending by kind" sub="Spent since the start. A limit shows only where you set one.">
            <ul className="space-y-2 text-sm">{d.budgets.map((b: Any) => <li key={b.key} className="flex justify-between gap-2"><span>{b.label}</span><span className={cn("tabular-nums", b.over && "font-semibold text-destructive")}>{money(b.used, cur)}{b.limit != null ? ` of ${money(b.limit, cur)}` : <span className="text-muted-foreground"> · no limit</span>}</span></li>)}</ul>
            {Number(d.reinvestable_profit) > 0 && d.budgets.some((b: Any) => b.limit != null) && <p className="mt-2 text-xs text-muted-foreground">Profit you may reinvest beyond your limits: {money(d.reinvestable_profit, cur)}</p>}
          </Panel>
        </div>
      </div>
      <Commitments rows={d.commitments} cur={cur} />
      <PolicyForm v={d.policy} cur={cur} />
    </div>
  );
}

function Commitments({ rows, cur }: { rows: Any[]; cur: string }) {
  const { act } = useAct();
  const me = useMe();
  const [note, setNote] = useState("");
  if (!rows.length) return null;
  return (
    <Panel title="Money held for approved charges" sub="Reserved before a charge, committed while it runs, settled when it happened, released when it did not. An unknown outcome keeps the money held until you check the provider." flush>
      <ul className="divide-y text-sm">{rows.map((c: Any) => (
        <li key={c.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5">
          <Tag tone={c.state === "unknown" ? "bad" : c.state === "committed" ? "warn" : "info"}>{c.state}</Tag>
          <span className="min-w-0 flex-1">{c.description}<span className="block text-xs text-muted-foreground">{c.budget ? `Kind: ${c.budget}` : "Cash check only"}</span></span>
          <span className="tabular-nums">{money(c.amount, cur)}</span>
          {c.state === "unknown" && me.user.role === "owner" && <span className="flex flex-wrap items-center gap-1.5">
            <Input aria-label="What you found" placeholder="What you found at the provider" className="h-8 w-56" value={note} onChange={(e) => setNote(e.target.value)} />
            <Go size="sm" variant="outline" disabled={note.trim().length < 3} run={() => act(`/capital/commitments/${c.id}/resolve`, { body: { state: "settled", note } }, { ok: "Marked as charged" })}>It was charged</Go>
            <Go size="sm" variant="outline" disabled={note.trim().length < 3} run={() => act(`/capital/commitments/${c.id}/resolve`, { body: { state: "released", note } }, { ok: "Released" })}>It was not charged</Go></span>}
        </li>))}</ul>
    </Panel>
  );
}

function Deposit({ d }: { d: Any }) {
  const { act } = useAct();
  const me = useMe();
  const [amount, setAmount] = useState(""), [ok, setOk] = useState(false);
  if (me.user.role !== "owner") return null;
  return (
    <Panel title="Record money put in" sub="Optional. Only for money you really set aside for the business. Nothing is transferred.">
      <div className="space-y-2">
        <Field label={`Amount (${d.currency})`}><Input type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
        <Check checked={ok} onChange={setOk}>This money has really been set aside for the business</Check>
        <Go disabled={!ok || !(Number(amount) > 0)} run={() => act("/capital/deposit", { body: { amount, confirm: ok } }, { ok: "Deposit recorded in the ledger" })}>Record deposit</Go>
      </div>
    </Panel>
  );
}

const LIMITS = ["reserve_minimum", "listing_budget", "experiment_budget", "contingency_budget", "advertising_budget", "software_budget"];
const POLICY: [string, string, string][] = [
  ["reserve_minimum", "Minimum reserve", "money"], ["listing_budget", "Listing fees limit", "money"],
  ["experiment_budget", "Experiments limit", "money"], ["contingency_budget", "Fees and contingency limit", "money"], ["advertising_budget", "Advertising limit", "money"],
  ["software_budget", "Software, data and AI limit", "money"], ["min_margin_digital", "Minimum margin, digital", "%"], ["min_margin_pod", "Minimum margin, print on demand", "%"],
  ["min_contribution", "Minimum contribution per sale", "money"], ["max_reinvest_percent", "Maximum reinvestment of profit", "%"],
  ["min_visits_for_decision", "Visits before judging a product", "n"], ["min_days_for_decision", "Days before judging a product", "n"],
];

export function PolicyForm({ v, cur }: { v: Any; cur: string }) {
  const { act } = useAct();
  const me = useMe();
  const [f, setF] = useState<Any>(v);
  // An empty money limit means "no limit", never zero.
  const body = Object.fromEntries(Object.entries(f).map(([k, x]) => [k, LIMITS.includes(k) && (x === "" || x == null) ? null : x]));
  return (
    <Panel title="Money limits and minimums" sub="Every money limit is optional: leave it empty for no limit. Limits you set are enforced on the server, and ideas below your minimums are not recommended.">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{POLICY.map(([k, label, kind]) => (
        <Field key={k} label={`${label}${kind === "money" ? ` (${cur})` : kind === "%" ? " (%)" : ""}`}>
          <Input type="number" min="0" step={kind === "n" ? "1" : "0.01"} placeholder={LIMITS.includes(k) ? "No limit" : undefined} value={f[k] ?? ""} disabled={me.user.role !== "owner"} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
        </Field>))}</div>
      {me.user.role === "owner" && <Go className="mt-3" run={() => act("/capital/policy", { method: "PUT", body }, { ok: "Money limits saved" })}>Save</Go>}
    </Panel>
  );
}

export function Scenarios() {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ price: "12", units_per_month: "5", production_cost: "0", shipping_cost: "0", shipping_charged: "0", ad_percent: "0", refund_percent: "2", fee_change_percent: "0", monthly_fixed: "0", business_model: "digital" });
  const [r, setR] = useState<Any>(null);
  const fields: [string, string][] = [["price", "Selling price"], ["units_per_month", "Sales per month"], ["production_cost", "Production cost per unit"], ["shipping_cost", "Shipping cost per order"],
    ["shipping_charged", "Shipping charged to buyer"], ["ad_percent", "Advertising (% of revenue)"], ["refund_percent", "Refund rate (%)"], ["fee_change_percent", "Marketplace fee change (%)"], ["monthly_fixed", "Monthly fixed costs"]];
  return (
    <div className="space-y-4">
      <Panel title="Your assumptions" sub="Optimistic, conservative and adverse months are derived from these. Nothing here is revenue.">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Product kind"><Pick value={f.business_model} onChange={(v) => setF({ ...f, business_model: v })} options={[["digital", "Digital"], ["pod", "Print on demand"]]} /></Field>
          {fields.map(([k, label]) => <Field key={k} label={label}><Input type="number" min="0" step="0.01" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></Field>)}
        </div>
        <Go className="mt-3" run={async () => setR(await act("/capital/scenarios", { body: f }))}>Compare scenarios</Go>
      </Panel>
      {r && (
        <div className="grid gap-3 lg:grid-cols-3">{r.cases.map((c: Any) => (
          <Panel key={c.case} title={c.case[0].toUpperCase() + c.case.slice(1)} sub={r.assumptions[c.case]} actions={<Nature v="simulated" />}>
            <dl className="space-y-1.5 text-sm">
              <div className="flex justify-between"><dt>Price × sales</dt><dd className="tabular-nums">{money(c.price, r.currency)} × {c.units}</dd></div>
              <div className="flex justify-between"><dt>Revenue</dt><dd className="tabular-nums">{money(c.revenue, r.currency)}</dd></div>
              <div className="flex justify-between"><dt>Marketplace fees</dt><dd className="tabular-nums">{money(c.fees, r.currency)}</dd></div>
              <div className="flex justify-between"><dt>Refunds</dt><dd className="tabular-nums">{money(c.refunds, r.currency)}</dd></div>
              <div className="flex justify-between"><dt>Contribution per sale</dt><dd><Signed v={c.unit_contribution} cur={r.currency} /> ({pct(c.margin_percent)})</dd></div>
              <div className="flex justify-between border-t pt-1.5 font-semibold"><dt>Month result</dt><dd><Signed v={c.monthly_result} cur={r.currency} /></dd></div>
              {Number(c.supplier_capital) > 0 && <div className="flex justify-between text-xs text-muted-foreground"><dt>Paid to suppliers before payouts</dt><dd>{money(c.supplier_capital, r.currency)}</dd></div>}
              {c.break_even_units != null && Number(f.monthly_fixed) > 0 && <div className="flex justify-between text-xs text-muted-foreground"><dt>Break-even sales</dt><dd>{c.break_even_units}</dd></div>}
            </dl>
            <p className="mt-2">{c.meets_policy ? <Tag tone="good">Meets your margin policy</Tag> : <Tag tone="bad">Below your margin policy</Tag>}</p>
          </Panel>))}</div>
      )}
      {r && <p className="text-xs text-muted-foreground">{r.note}</p>}
    </div>
  );
}

/** The figures a seller reads first: profit from recorded results, then where the money is. No budget is assumed. */
export function MoneyHero() {
  const q = useApi("/capital");
  if (!q.data) return <div aria-hidden className="sheet h-[26rem] animate-pulse md:h-48" />; // holds the space, so the page does not jump
  const d = q.data, cur = d.currency, sim = d.environment === "simulation";
  const items: [string, Any, string][] = [
    ["Sales", d.revenue, "Recorded sales and shipping charged"],
    ["Costs", -Number(d.expenses), "Fees, suppliers, refunds, software and AI"],
    ["Available cash", d.available_cash, d.capital_status === "recorded" ? "From the money you put in and your results" : "From your recorded results only"],
    ["Waiting or set aside", Number(d.pending_payouts) + Number(d.committed) + Number(d.reserved), "Payouts not received, commitments, holds"],
  ];
  return (
    <section aria-label="Your money" className="sheet grid gap-6 p-6 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] md:p-8">
      <div>
        <p className="text-sm font-medium text-muted-foreground">{sim ? "Profit so far (practice)" : "Profit so far"}</p>
        <p className="mt-1"><Signed v={d.realized_profit} cur={cur} nature={d.nature} className="font-display text-5xl leading-none font-extrabold tracking-[-0.02em] normal-nums" /></p>
        <p className="mt-2 text-sm text-muted-foreground">{sim ? "Practice figures: nothing real was sold or spent. " : ""}{d.spendable != null ? `You can spend ${money(d.spendable, cur)} within the limits you set.` : "No spending limit is set. Every real charge still needs your confirmation."}</p>
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 self-center">
        {items.map(([k, v, note]) => (
          <div key={k}><dt className="text-sm text-muted-foreground">{k}</dt><dd className="text-xl font-semibold"><Signed v={v} cur={cur} nature={d.nature} className="normal-nums" /></dd><dd className="text-xs text-muted-foreground">{note}</dd></div>
        ))}
      </dl>
    </section>
  );
}
