"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, CheckCircle2, Circle } from "lucide-react";
import { useAct } from "@/components/act";
import { Cred } from "@/components/cred";
import { Steps } from "@/components/friendly";
import { Async, Check, Field, Go, Page, Panel, Pick, Tag, useApi } from "@/components/kit";
import { Sources } from "@/components/market";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any } from "@/lib/api";

const LABELS = ["Etsy", "AI", "Market data", "Suppliers", "Business", "Limits", "Research", "Automation"];
const CUR: [string, string][] = [["USD", "USD"], ["EUR", "EUR"], ["GBP", "GBP"], ["MAD", "MAD"]];

export default function Setup() {
  const q = useApi("/simple/setup");
  return <Page title="Complete setup (optional)" sub="Not needed to start practising. Connect services and fine-tune limits when you are ready: each step can be skipped and changed later.">
    <Async q={q}>{(d) => <Wizard d={d} />}</Async>
  </Page>;
}

function Done({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return <p className="flex items-center gap-2 text-sm">{ok ? <CheckCircle2 className="size-4 text-emerald-600" /> : <Circle className="size-4 text-muted-foreground" />}{children}</p>;
}

function Wizard({ d }: { d: Any }) {
  const { act } = useAct();
  const [at, setAt] = useState(0);
  const p = d.preferences, g = d.general, a = d.automation, m = d.market_settings;
  const [f, setF] = useState<Any>({
    business_models: p.business_models, target_countries: p.target_countries.join(", "), reporting_currency: g.reporting_currency, payout_currency: g.payout_currency,
    listing_currency: g.listing_currency, planned_capital: d.planned_capital, min_profit: p.min_profit, min_margin_percent: p.min_margin_percent, max_order_cost: a.max_order_cost,
    daily_supplier_limit: a.daily_supplier_limit, ai_monthly_limit: a.ai_monthly_limit, opportunities_per_run: a.opportunities_per_run,
    research_schedule: m.schedule_enabled ? (m.every_hours >= 168 ? "weekly" : "daily") : "off", stale_after_hours: m.stale_after_hours,
    auto_prepare_fulfillment: a.auto_prepare_fulfillment, auto_submit_fulfillment: a.auto_submit_fulfillment, auto_sync_tracking: a.auto_sync_tracking,
  });
  const set = (k: string) => (v: Any) => setF((x: Any) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  const save = () => act("/simple/setup", { method: "PUT", body: { ...f, target_countries: String(f.target_countries).split(/[ ,]+/).filter(Boolean) } }, { ok: "Saved" });
  const nav = (
    <div className="flex justify-between pt-2">
      <Button variant="ghost" disabled={at === 0} onClick={() => setAt(at - 1)}><ArrowLeft /> Back</Button>
      {at < LABELS.length - 1 ? <Go run={async () => { if (at >= 4) await save(); setAt(at + 1); }}>{at >= 4 ? "Save and continue" : "Next"} <ArrowRight /></Go>
        : <Go run={async () => { await save(); }}>Save</Go>}
    </div>
  );
  const model = (k: string) => (on: boolean) => set("business_models")(on ? [...new Set([...f.business_models, k])] : f.business_models.filter((x: string) => x !== k));
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Steps labels={LABELS} at={at} onPick={setAt} />
      {at === 0 && <Panel title="Connect your Etsy shop" sub="Optional for now: only needed for a real shop. Practice mode works without it.">
        <Done ok={d.etsy.credential}>Etsy developer key {d.etsy.credential ? "saved" : "not saved yet"}</Done>
        <Done ok={!!d.etsy.shop}>{d.etsy.shop ? `Shop connected: ${d.etsy.shop}` : "No shop connected"}</Done>
        <Link href="/settings?tab=etsy" className={buttonVariants({ variant: "outline", className: "mt-3" })}>Open Etsy connection</Link>
      </Panel>}
      {at === 1 && <div className="space-y-3"><p className="text-sm text-muted-foreground">Writes listings and refines ideas. Optional: without it, text is built from your product facts. ChatGPT pictures do not need a key here.</p>
        <div className="grid gap-3 sm:grid-cols-3">{["anthropic", "openai", "gemini"].map((x) => <Cred key={x} provider={x} />)}</div></div>}
      {at === 2 && <div className="space-y-3"><p className="text-sm text-muted-foreground">Free open sources work at once. Alura (free plan) adds Etsy searches, competition and prices.</p><Sources /></div>}
      {at === 3 && <div className="space-y-3"><p className="text-sm text-muted-foreground">Needed for costs, shipping and production of printed products.</p>
        <div className="grid gap-3 sm:grid-cols-3">{["printify", "printful", "gelato"].map((x) => <Cred key={x} provider={x} />)}</div></div>}
      {at === 4 && <Panel title="Your business">
        <div className="space-y-3">
          <div><p className="text-sm font-medium">What you sell</p><div className="mt-1 flex flex-wrap gap-4"><Check checked={f.business_models.includes("pod")} onChange={model("pod")}>Print on demand</Check><Check checked={f.business_models.includes("digital")} onChange={model("digital")}>Digital downloads</Check><Check checked={f.business_models.includes("craft_supply")} onChange={model("craft_supply")}>Craft supplies</Check></div></div>
          <Field label="Countries you sell to" hint="Two-letter codes, for example US, GB, DE"><Input value={f.target_countries} onChange={set("target_countries")} /></Field>
          <div className="grid gap-3 sm:grid-cols-3"><Field label="Listing currency"><Pick value={f.listing_currency} onChange={set("listing_currency")} options={CUR} /></Field><Field label="Reporting currency"><Pick value={f.reporting_currency} onChange={set("reporting_currency")} options={CUR} /></Field><Field label="Payout currency"><Pick value={f.payout_currency} onChange={set("payout_currency")} options={CUR} /></Field></div>
          <Field label={`Planned starting capital (${f.reporting_currency})`} hint="A plan, not a deposit. Reserve and budgets are in Settings > Capital policy."><Input inputMode="decimal" value={f.planned_capital} onChange={set("planned_capital")} /></Field>
        </div>{nav}</Panel>}
      {at === 5 && <Panel title="Profit and spending limits" sub="Ideas below your minimums are never recommended. Spending stops at your limits.">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={`Minimum profit per sale (${f.listing_currency})`}><Input inputMode="decimal" value={f.min_profit} onChange={set("min_profit")} /></Field>
          <Field label="Minimum margin %"><Input inputMode="decimal" value={f.min_margin_percent} onChange={set("min_margin_percent")} /></Field>
          <Field label="Most a single supplier order may cost"><Input inputMode="decimal" value={f.max_order_cost} onChange={set("max_order_cost")} /></Field>
          <Field label="Most supplier spending per day"><Input inputMode="decimal" value={f.daily_supplier_limit} onChange={set("daily_supplier_limit")} /></Field>
          <Field label="Most AI spending per month (USD)"><Input inputMode="decimal" value={f.ai_monthly_limit} onChange={set("ai_monthly_limit")} /></Field>
        </div>{nav}</Panel>}
      {at === 6 && <Panel title="Research schedule">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Refresh market data automatically"><Pick value={f.research_schedule} onChange={set("research_schedule")} options={[["off", "Only when I click"], ["daily", "Every day"], ["weekly", "Every week"]]} /></Field>
          <Field label="Ideas per click" hint="Quality over quantity: 5 is a good start"><Input type="number" min={1} max={20} value={f.opportunities_per_run} onChange={set("opportunities_per_run")} /></Field>
          <Field label="Reuse market data younger than (hours)" hint="Older data is refreshed before ideas are made, within your budgets"><Input type="number" min={1} max={720} value={f.stale_after_hours} onChange={set("stale_after_hours")} /></Field>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">Scheduled research runs only in Semi-automatic or Autonomous mode and while the app is running.</p>{nav}</Panel>}
      {at === 7 && <Panel title="What may run on its own" sub="Publishing always needs you. Supplier orders and tracking run on their own only if you allow them here and in Autonomous mode.">
        <div className="space-y-2">
          <Check checked={f.auto_prepare_fulfillment} onChange={set("auto_prepare_fulfillment")}>Prepare supplier orders for new Etsy orders</Check>
          <Check checked={f.auto_submit_fulfillment} onChange={set("auto_submit_fulfillment")}>Send prepared orders to the supplier within my limits <Tag tone="warn">spends money</Tag></Check>
          <Check checked={f.auto_sync_tracking} onChange={set("auto_sync_tracking")}>Send tracking numbers to Etsy</Check>
          <p className="text-sm text-muted-foreground">Current mode: <span className="font-medium">{a.mode}</span>. <Link className="text-primary" href="/automations">Change mode or the emergency stop</Link></p>
        </div>{nav}</Panel>}
      {at < 4 && nav}
    </div>
  );
}
