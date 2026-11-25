"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, CircleDollarSign, Compass, HeartHandshake, Lightbulb, MessageSquare, Package, PartyPopper, Settings2, ShoppingBag, TriangleAlert } from "lucide-react";
import { useAct } from "@/components/act";
import { Chart } from "@/components/charts";
import { Help, More } from "@/components/friendly";
import { Async, Empty, Go, Nature, Page, Panel, Pick, Stat, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any, isoDay, money, num, pct } from "@/lib/api";
import { cn } from "@/lib/utils";

const ago = (n: number) => isoDay(new Date(Date.now() - n * 864e5));
const ICON: Record<string, React.ElementType> = { orders: ShoppingBag, messages: MessageSquare, setup: Settings2, product: Package, ideas: Lightbulb, advice: HeartHandshake, research: Compass, money: CircleDollarSign, check: TriangleAlert };

export default function Overview() {
  const me = useMe();
  const guide = useApi("/guide", 20000);
  const [hello] = useState(() => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; });
  const name = me.user.name ? `, ${me.user.name.split(" ")[0]}` : "";
  return (
    <Page title={`${hello}${name}`} sub="Here is what to do next.">
      <Async q={guide} rows={3}>{(g) => (
        <>
          {g.journey.some((j: Any) => !j.done) && <Journey items={g.journey} />}
          <section aria-label="What to do next" className="space-y-2.5">
            {g.steps.length === 0 && <div className="flex items-center gap-4 rounded-2xl border bg-card p-6"><PartyPopper className="size-7 text-primary" /><div><p className="font-semibold">You’re all caught up</p><p className="text-sm text-muted-foreground">New orders and suggestions will appear here. Fancy making another product?</p></div><Link href="/create" className={cn(buttonVariants(), "ml-auto")}>Create a product</Link></div>}
            {g.steps.map((s: Any, i: number) => <Step key={s.href + s.title} s={s} main={i === 0} />)}
          </section>
        </>
      )}</Async>
      <Numbers />
    </Page>
  );
}

function Step({ s, main }: { s: Any; main: boolean }) {
  const { act } = useAct();
  const router = useRouter();
  const Icon = ICON[s.kind] ?? ArrowRight;
  const go = () => (s.href === "action:fx" ? act("/finance/fx/auto", { method: "POST" }, { ok: "Today’s rate saved" }) : router.push(s.href));
  return (
    <article className={cn("flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl border bg-card p-4", main && "border-primary/40 bg-primary/5 p-5")}>
      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", s.urgent ? "bg-amber-500/15 text-amber-700 dark:text-amber-300" : "bg-primary/10 text-primary")}><Icon className="size-5" aria-hidden /></span>
      <div className="min-w-0 flex-1 basis-48">
        {main && <p className="text-xs font-medium text-primary">Do this first</p>}
        <h2 className={cn("font-semibold text-pretty", main ? "text-lg" : "text-sm")}>{s.title}</h2>
        <p className="text-sm text-muted-foreground">{s.why}</p>
      </div>
      <Go size={main ? "lg" : "default"} variant={main ? "default" : "outline"} className="max-sm:w-full" run={async () => { await go(); }}>{s.button} <ArrowRight /></Go>
    </article>
  );
}

function Journey({ items }: { items: Any[] }) {
  const next = items.findIndex((j) => !j.done);
  return (
    <ol aria-label="Your first sale" className="grid grid-cols-5 gap-1.5">
      {items.map((j, i) => (
        <li key={j.key}><Link href={j.href} className="block rounded-lg p-1 text-center hover:bg-muted" aria-current={i === next ? "step" : undefined}>
          <span className={cn("mx-auto flex size-8 items-center justify-center rounded-full border-2 text-sm font-semibold", j.done ? "border-primary bg-primary text-primary-foreground" : i === next ? "border-primary text-primary" : "border-border text-muted-foreground")}>{j.done ? <Check className="size-4" aria-label="Done" /> : i + 1}</span>
          <span className={cn("mt-1 block text-xs", i === next ? "font-semibold" : "text-muted-foreground")}>{j.label}</span></Link></li>
      ))}
    </ol>
  );
}

function Numbers() {
  const me = useMe();
  const [preset, setPreset] = useState("30");
  const [range, setRange] = useState(() => ({ start: ago(29), end: ago(0) }));
  const q = useApi(`/dashboard?start=${range.start}&end=${range.end}`);
  const pick = (v: string) => { setPreset(v); if (v !== "custom") setRange({ start: ago(Number(v) - 1), end: ago(0) }); };
  return (
    <section className="space-y-3" aria-label="Your numbers">
      <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
        <h2 className="flex items-center gap-2 text-base font-semibold">Your numbers {me.workspace === "simulation" && <Nature v="simulated" />}<Help k="nature" /></h2>
        <div className="flex flex-wrap gap-2">
          <Pick label="Period" value={preset} onChange={pick} className="w-36" options={[["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"], ["custom", "Custom range"]]} />
          {preset === "custom" && <><Input aria-label="Start date" type="date" className="w-36" value={range.start} max={range.end} onChange={(e) => e.target.value && setRange({ ...range, start: e.target.value })} /><Input aria-label="End date" type="date" className="w-36" value={range.end} min={range.start} onChange={(e) => e.target.value && setRange({ ...range, end: e.target.value })} /></>}
        </div>
      </div>
      <Async q={q}>{(d) => {
        const c = d.current, p = d.previous, cur = d.currency, m = (v: Any) => money(v, cur);
        return <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Sales" value={m(c.revenue)} cur={c.revenue} prev={p.revenue} nature={d.nature} href="/finance" />
            <Stat label="You keep" value={m(c.net_profit)} cur={c.net_profit} prev={p.net_profit} nature={d.nature} href="/finance" note={Number(c.net_profit) < 0 ? <span className="font-medium text-destructive">You lost money in this period</span> : undefined} />
            <Stat label="Orders" value={num(c.orders)} cur={c.orders} prev={p.orders} href="/orders" note={c.orders === 0 ? "None in this period" : undefined} />
            <Stat label="Cash available" value={m(d.cash.available_capital)} href="/finance?tab=cash" note={d.cash.shortfall ? <span className="font-medium text-destructive">May run short on {d.cash.lowest_on}</span> : `${m(d.cash.outstanding_payouts)} on its way from Etsy`} />
          </div>
          <More label="More numbers and charts" open={me.simple ? false : undefined}>
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label="Contribution profit" value={m(c.contribution_profit)} cur={c.contribution_profit} prev={p.contribution_profit} nature={d.nature} />
                <Stat label="Paid to suppliers" value={m(c.supplier_expenses)} cur={c.supplier_expenses} prev={p.supplier_expenses} invert nature={d.nature} />
                <Stat label="Advertising" value={m(c.advertising)} cur={c.advertising} prev={p.advertising} invert nature={d.nature} />
                <Stat label="Visitors who buy" value={pct(d.conversion.current, 2)} cur={d.conversion.current} prev={d.conversion.previous} note={d.conversion.current == null ? "Enter visits under AI Business Analyst" : undefined} href="/analyst?tab=visits" />
                <Stat label="Live listings" value={num(d.active_listings)} href="/listings" note="Published through this app" />
                <Stat label="Waiting for your approval" value={num(d.pending_approvals.opportunities + d.pending_approvals.designs + d.pending_approvals.listings)} note={`${d.pending_approvals.opportunities} ideas, ${d.pending_approvals.designs} designs, ${d.pending_approvals.listings} listings`} href="/pipeline" />
                <Stat label="Open orders" value={num(d.pending_orders)} href="/orders?status=open" />
                <Stat label="Lowest cash in 30 days" value={m(d.cash.lowest_balance)} nature={d.cash.nature} href="/finance?tab=cash" />
              </div>
              <div className="grid gap-4 lg:grid-cols-3">
                <Panel title="Sales and profit" sub={cur} className="lg:col-span-2" actions={<Nature v={d.nature} />}><Chart label="Sales and profit per day" data={d.series} x="date" fmt={(v) => money(v, cur)} zero series={[{ key: "revenue", label: "Sales", color: 1 }, { key: "profit", label: "Profit before overheads", color: 2 }]} /></Panel>
                <Panel title="Orders per day"><Chart kind="bar" whole label="Orders per day" data={d.series} x="date" fmt={(v) => num(v)} series={[{ key: "orders", label: "Orders", color: 1 }]} /></Panel>
              </div>
              <div className="grid gap-4 lg:grid-cols-2"><Panel title="Best sellers" flush><Perf rows={d.best} m={m} empty="No sales in this period" /></Panel><Panel title="Weakest sellers" flush><Perf rows={d.worst} m={m} empty="No weak sellers to show" /></Panel></div>
            </div>
          </More>
        </>;
      }}</Async>
    </section>
  );
}

function Perf({ rows, m, empty }: { rows: Any[]; m: (v: Any) => string; empty: string }) {
  if (!rows.length) return <Empty title={empty} />;
  return <ul className="divide-y">{rows.map((r) => <li key={r.id}><Link href={`/products/${r.id}`} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm hover:bg-muted/50"><span className="min-w-0 truncate">{r.name}</span><span className="shrink-0 text-right tabular-nums"><span className="font-medium">{m(r.profit)}</span> <span className="text-xs text-muted-foreground">profit · {r.units} sold</span></span></Link></li>)}</ul>;
}
