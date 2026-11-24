"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Circle } from "lucide-react";
import { Chart } from "@/components/charts";
import { Async, Conf, Empty, Nature, Page, Panel, Pick, Stat, Tag, useApi } from "@/components/kit";
import { useMe } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any, isoDay, money, num, pct } from "@/lib/api";

const ago = (n: number) => isoDay(new Date(Date.now() - n * 864e5));

export default function Overview() {
  const me = useMe();
  const [preset, setPreset] = useState("30");
  const [range, setRange] = useState(() => ({ start: ago(29), end: ago(0) }));
  const q = useApi(`/dashboard?start=${range.start}&end=${range.end}`);
  const pickPreset = (v: string) => {
    setPreset(v);
    if (v !== "custom") setRange({ start: ago(Number(v) - 1), end: ago(0) });
  };
  return (
    <Page
      title="Overview"
      sub={me.workspace === "simulation" ? "Every figure below is simulated practice data." : "Figures marked Actual come from recorded transactions."}
      actions={
        <>
          <Pick label="Date range" value={preset} onChange={pickPreset} className="w-36" options={[["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"], ["custom", "Custom range"]]} />
          {preset === "custom" && (
            <>
              <Input aria-label="Start date" type="date" className="w-36" value={range.start} max={range.end} onChange={(e) => e.target.value && setRange({ ...range, start: e.target.value })} />
              <Input aria-label="End date" type="date" className="w-36" value={range.end} min={range.start} onChange={(e) => e.target.value && setRange({ ...range, end: e.target.value })} />
            </>
          )}
        </>
      }
    >
      <Setup />
      <Async q={q}>
        {(d) => {
          const c = d.current, p = d.previous, cur = d.currency, m = (v: Any) => money(v, cur);
          return (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
                <Stat label="Revenue" value={m(c.revenue)} cur={c.revenue} prev={p.revenue} nature={d.nature} href="/finance" />
                <Stat label="Contribution profit" value={m(c.contribution_profit)} cur={c.contribution_profit} prev={p.contribution_profit} nature={d.nature} href="/finance" />
                <Stat label="Net profit" value={m(c.net_profit)} cur={c.net_profit} prev={p.net_profit} nature={d.nature} href="/finance" />
                <Stat label="Orders" value={num(c.orders)} cur={c.orders} prev={p.orders} href="/orders" note={c.orders === 0 ? "None in this period" : undefined} />
                <Stat label="Store conversion" value={pct(d.conversion.current, 2)} cur={d.conversion.current} prev={d.conversion.previous} note={d.conversion.current == null ? "Enter visits in Analyst" : undefined} href="/analyst" />
                <Stat label="Advertising" value={m(c.advertising)} cur={c.advertising} prev={p.advertising} invert nature={d.nature} />
                <Stat label="Supplier expenses" value={m(c.supplier_expenses)} cur={c.supplier_expenses} prev={p.supplier_expenses} invert nature={d.nature} />
                <Stat label="Active listings" value={num(d.active_listings)} href="/listings" note="Published through this app" />
                <Stat label="Available working capital" value={m(d.cash.available_capital)} note={`${m(d.cash.outstanding_payouts)} awaiting payout`} href="/finance?tab=cash" />
                <Stat label="Lowest 30-day cash" value={m(d.cash.lowest_balance)} nature={d.cash.nature} note={d.cash.shortfall ? <span className="font-medium text-destructive">Shortfall on {d.cash.lowest_on}</span> : "No shortfall forecast"} href="/finance?tab=cash" />
                <Stat label="Pending approvals" value={num(d.pending_approvals.opportunities + d.pending_approvals.designs + d.pending_approvals.listings)} note={`${d.pending_approvals.opportunities} ideas, ${d.pending_approvals.designs} designs, ${d.pending_approvals.listings} listings`} href="/pipeline" />
                <Stat label="Open orders" value={num(d.pending_orders)} note="New, ready or needing attention" href="/orders" />
              </div>
              <div className="grid gap-4 lg:grid-cols-3">
                <Panel title="Revenue and profit" sub={cur} className="lg:col-span-2" actions={<Nature v={d.nature} />}>
                  <Chart label="Revenue and profit per day" data={d.series} x="date" fmt={(v) => money(v, cur)} zero series={[{ key: "revenue", label: "Revenue", color: 1 }, { key: "profit", label: "Profit before overheads", color: 2 }]} />
                </Panel>
                <Panel title="Orders per day">
                  <Chart kind="bar" whole label="Orders per day" data={d.series} x="date" fmt={(v) => num(v)} series={[{ key: "orders", label: "Orders", color: 1 }]} />
                </Panel>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Best performers" flush><Perf rows={d.best} m={m} empty="No sales in this period" /></Panel>
                <Panel title="Weakest performers" flush><Perf rows={d.worst} m={m} empty="No weak sellers to show" /></Panel>
              </div>
              <Panel title="Recommendations" actions={<Link className="inline-flex items-center gap-1 text-xs font-medium text-primary" href="/analyst">All recommendations <ArrowRight className="size-3" /></Link>}>
                {d.recommendations.length === 0 ? <Empty title="No open recommendations">Run the analyst to evaluate your latest data.</Empty> : (
                  <ul className="grid gap-3 md:grid-cols-2">
                    {d.recommendations.map((r: Any) => (
                      <li key={r.id} className="rounded-lg border p-3 text-sm">
                        <div className="flex items-start justify-between gap-2"><span className="font-medium">{r.title}</span><Conf v={r.confidence} /></div>
                        <p className="mt-1 text-muted-foreground">{r.reasoning}</p>
                        <p className="mt-1.5">{r.action}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </>
          );
        }}
      </Async>
    </Page>
  );
}

function Perf({ rows, m, empty }: { rows: Any[]; m: (v: Any) => string; empty: string }) {
  if (!rows.length) return <Empty title={empty} />;
  return (
    <ul className="divide-y">
      {rows.map((r) => (
        <li key={r.id}>
          <Link href={`/products/${r.id}`} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-muted/50">
            <span className="min-w-0 truncate">{r.name}</span>
            <span className="shrink-0 text-right tabular-nums"><span className="font-medium">{m(r.profit)}</span> <span className="text-xs text-muted-foreground">profit · {r.units} sold</span></span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Setup() {
  const q = useApi("/setup");
  const [hide, setHide] = useState(false);
  const items: Any[] = q.data?.items ?? [];
  const left = items.filter((i) => !i.done);
  if (!left.length || hide) return null;
  return (
    <Panel title="Getting started" sub={`${items.length - left.length} of ${items.length} done`} actions={<Button size="xs" variant="ghost" onClick={() => setHide(true)}>Hide</Button>}>
      <ul className="grid gap-x-6 gap-y-2 md:grid-cols-2">
        {items.map((i) => (
          <li key={i.key} className="flex items-start gap-2 text-sm">
            {i.done ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" /> : <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
            <span>
              {i.done ? <span className="text-muted-foreground">{i.label}</span> : <Link className="font-medium underline-offset-2 hover:underline" href={i.link}>{i.label}</Link>}
              {i.done && <span className="ml-2"><Tag tone="good">Done</Tag></span>}
              {!i.done && i.note && <span className="block text-xs text-muted-foreground">{i.note}</span>}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
