"use client";

import { useState } from "react";
import { BadgeCheck, Cpu, ShieldCheck, TriangleAlert } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Go, Nature, Page, Panel, Tag, type Tone, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { CopyButton } from "@/components/simple";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any, money, pct, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const CLS: Record<string, Tone> = { free: "good", quota: "info", chargeable: "warn", paid: "bad", unknown: "bad" };
const KIND: Record<string, string> = { service: "Service charges", marketplace: "Etsy fees (after a sale or when publishing)", business: "Business costs after a sale" };

export default function Costs() {
  const q = useApi("/costs", 30000);
  return (
    <Page title="Costs & Free Mode" sub="Free Mode blocks everything that could cost money unless you allow it. Etsy fees and supplier bills are shown, never hidden.">
      <Async q={q}>{(d) => <Body d={d} />}</Async>
    </Page>
  );
}

function Body({ d }: { d: Any }) {
  const { act } = useAct();
  const me = useMe();
  const owner = me.user.role === "owner";
  const [phrase, setPhrase] = useState("");
  const groups = ["service", "marketplace", "business"];
  return (
    <>
      <section className={cn("flex flex-wrap items-center gap-4 rounded-2xl border p-5", d.no_service_charges ? "border-emerald-600/30 bg-emerald-600/8" : "border-amber-600/40 bg-amber-500/5")}>
        {d.no_service_charges ? <ShieldCheck className="size-8 text-emerald-700 dark:text-emerald-300" /> : <TriangleAlert className="size-8 text-amber-600" />}
        <div className="min-w-0 flex-1 basis-60">
          <p className="text-lg font-semibold">{d.free_mode ? (d.no_service_charges ? "Free Mode is on: no service charges this month" : "Free Mode is on, but service charges were recorded this month") : "Free Mode is off"}</p>
          <p className="text-sm text-muted-foreground">{d.free_mode ? "Local AI, open data, local storage. Paid APIs, paid data, image APIs and automatic supplier spending are blocked on the server. Publishing on Etsy and sending an order to a supplier happen only when you confirm them." : "Paid services may run within your budgets."}</p>
        </div>
        {owner && (d.free_mode
          ? <More label="Switch Free Mode off"><div className="flex flex-wrap items-center gap-2"><Input aria-label="Type ALLOW COSTS" placeholder="Type ALLOW COSTS" value={phrase} onChange={(e) => setPhrase(e.target.value)} className="w-48" /><Go variant="destructive" disabled={phrase.trim().toUpperCase() !== "ALLOW COSTS"} run={() => act("/costs/free-mode", { method: "PUT", body: { enabled: false, phrase } }, { ok: "Free Mode is off" })}>Switch off</Go></div></More>
          : <Go run={() => act("/costs/free-mode", { method: "PUT", body: { enabled: true } }, { ok: "Free Mode is on" })}><ShieldCheck /> Switch Free Mode on</Go>)}
      </section>
      {d.infrastructure.length > 0 && <div role="alert" className="rounded-xl border border-amber-600/40 bg-amber-500/5 p-3 text-sm">{d.infrastructure.join(" ")}</div>}

      <Panel title="This month" sub={`Since ${when(d.month_start)}`} actions={<Tag tone="info">{d.environment === "simulation" ? "Practice workspace" : "Real shop"}</Tag>}>
        <div className="grid gap-4 md:grid-cols-3">{groups.map((g) => (
          <div key={g}><p className="text-xs font-medium text-muted-foreground">{KIND[g]}</p>
            <ul className="mt-1 space-y-1 text-sm">{d.lines.filter((x: Any) => x.kind === g).map((x: Any) => (
              <li key={x.key} className="flex justify-between gap-2"><span>{x.label}{x.note && <span className="block text-xs text-muted-foreground">{x.note}</span>}</span>
                <span className="tabular-nums">{x.amount == null ? "?" : money(x.amount, x.currency)}</span></li>))}</ul></div>))}</div>
        <p className="mt-3 text-sm">App service charges this month: <span className="font-semibold tabular-nums">{money(d.service_total_usd, "USD")}</span> <Nature v="actual" /></p>
      </Panel>

      {d.quotas.length > 0 && <Panel title="Free quotas">
        <ul className="space-y-2 text-sm">{d.quotas.map((x: Any) => <li key={x.source}><div className="flex justify-between"><span>{x.label}</span><span className="tabular-nums">{String(x.used)} of {String(x.allowance)} used{x.resets && ` · resets ${when(x.resets)}`}</span></div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className={cn("h-full", (x.percent ?? 0) >= 80 ? "bg-amber-500" : "bg-primary")} style={{ width: `${Math.min(100, x.percent ?? 0)}%` }} /></div></li>)}</ul>
        <p className="mt-2 text-xs text-muted-foreground">You are warned at 80%. When a quota runs out, that source pauses until it resets; nothing is bought.</p>
      </Panel>}

      <LocalAi />

      <Panel title="Every outside service the app can use" sub="Classified on the server. Free Mode refuses anything that is not free unless you allow it here (never for scheduled jobs).">
        <ul className="divide-y">{d.services.map((s: Any) => (
          <li key={s.key} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
            <span className="min-w-0 flex-1 basis-56"><span className="font-medium">{s.label}</span><span className="block text-xs text-muted-foreground">{s.note}</span></span>
            <Tag tone={CLS[s.class]}>{s.class_label}</Tag>
            {s.status !== "available" && <Tag>{s.status}</Tag>}
            {s.needs_confirmation ? <Tag tone="info">You confirm each time</Tag> : d.free_mode && !["free", "quota"].includes(s.class) ? (
              s.exception ? <Button size="sm" variant="outline" disabled={!owner} onClick={() => act("/costs/exceptions", { method: "PUT", body: { operation: s.key, allow: false } }, { ok: "Blocked again" })}>Block again</Button>
                : <Tag tone="bad">Blocked</Tag>) : null}
          </li>))}</ul>
        {owner && d.free_mode && <More label="Allow one paid service anyway"><Allow services={d.services} /></More>}
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Etsy fees that cannot be switched off" sub="Charged by Etsy, not by this app">
          <ul className="space-y-1 text-sm">{d.marketplace_fees.map((f: Any) => <li key={f.label} className="flex justify-between gap-2"><span>{f.label}{f.verification !== "official" && <span className="text-xs text-amber-700 dark:text-amber-300"> · not confirmed by Etsy</span>}</span><span className="tabular-nums">{[Number(f.percent) ? pct(f.percent) : "", Number(f.fixed) ? money(f.fixed, f.currency) : ""].filter(Boolean).join(" + ")}</span></li>)}</ul>
          <p className="mt-2 text-xs text-muted-foreground">Automatic renewal is off for listings the app creates. Etsy Ads and Etsy Plus are never switched on. Offsite Ads can be declined while your shop sells under US$10,000 a year.</p>
        </Panel>
        <Panel title="Blocked this month">
          {d.blocked.length === 0 ? <p className="text-sm text-muted-foreground">Nothing needed blocking.</p> : <ul className="space-y-1.5 text-sm">{d.blocked.map((b: Any, i: number) => <li key={i}><span className="text-xs text-muted-foreground">{when(b.at)}</span> {b.why}</li>)}</ul>}
        </Panel>
      </div>
    </>
  );
}

function Allow({ services }: { services: Any[] }) {
  const { act } = useAct();
  const [op, setOp] = useState(""), [phrase, setPhrase] = useState("");
  const options = services.filter((s) => !["free", "quota"].includes(s.class) && !s.needs_confirmation && !s.exception);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select aria-label="Service to allow" className="h-9 rounded-md border bg-background px-2 text-sm" value={op} onChange={(e) => setOp(e.target.value)}>
        <option value="">Choose a service</option>{options.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
      </select>
      <Input aria-label="Type ALLOW COSTS to allow" placeholder="Type ALLOW COSTS" value={phrase} onChange={(e) => setPhrase(e.target.value)} className="w-48" />
      <Go variant="destructive" disabled={!op || phrase.trim().toUpperCase() !== "ALLOW COSTS"} run={() => act("/costs/exceptions", { method: "PUT", body: { operation: op, allow: true, phrase } }, { ok: "Allowed. It still never runs from a schedule." })}>Allow</Go>
    </div>
  );
}

function LocalAi() {
  const q = useApi("/costs/local-ai");
  return (
    <Panel title="Local AI on this computer" sub="Free, private, no account. Used for ideas, listings, captions and replies.">
      <Async q={q} rows={2}>{(d) => (
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap gap-2"><Tag tone="info"><Cpu />{d.hardware.ram_gb} GB memory</Tag><Tag>{d.hardware.cpu_threads} CPU threads</Tag><Tag>{d.hardware.gpu}</Tag>
            {d.ollama_running ? <Tag tone="good"><BadgeCheck />Ollama running</Tag> : <Tag tone="warn">Ollama not running</Tag>}</div>
          <p className="text-muted-foreground">{d.hardware.advice}</p>
          <ul className="space-y-1">{Object.entries(d.tasks).map(([tier, what]) => <li key={tier}><span className="font-medium">{String(what)}:</span> {d.choice[tier] ?? <span className="text-amber-700 dark:text-amber-300">no suitable model installed, the app uses its built-in rules</span>}</li>)}</ul>
          {d.installed.length > 0 && <p className="text-xs text-muted-foreground">Installed: {d.installed.map((m: Any) => `${m.name} (${m.size_gb} GB)`).join(", ")}</p>}
          {d.suggested_pulls.length > 0 && <div><p className="font-medium">Recommended for this computer (free download)</p>
            <ul className="mt-1 space-y-1">{d.suggested_pulls.map((p: string) => <li key={p} className="flex items-center gap-2"><code className="rounded bg-muted px-2 py-1 text-xs">ollama pull {p}</code><CopyButton text={`ollama pull ${p}`} /></li>)}</ul>
            <p className="mt-1 text-xs text-muted-foreground">{d.note}</p></div>}
          <More label="Making pictures locally instead of ChatGPT"><p className="text-muted-foreground">Optional. On a computer without a dedicated graphics card, local image models (for example through ComfyUI) take several minutes per picture and need 10–20 GB of disk space. See docs/FREE_MODE.md for options and their licences. ChatGPT by hand stays the recommended way.</p></More>
        </div>
      )}</Async>
    </Panel>
  );
}

