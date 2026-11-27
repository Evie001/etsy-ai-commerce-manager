"use client";

/** Building blocks of the simple workflow: progress of background work, idea cards, readiness lists, product tiles. */
import { useState } from "react";
import Link from "next/link";
import { Ban, Bookmark, CheckCircle2, ChevronDown, Circle, CircleAlert, Loader2, Minus, Sparkles, ThumbsDown, TrendingDown, TrendingUp, TriangleAlert, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useAct } from "@/components/act";
import { Go, Img, Tag, type Tone } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Any, money, num, pct, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEP_ICON: Record<string, React.ReactNode> = {
  done: <CheckCircle2 className="size-4 text-emerald-600" aria-label="Done" />,
  skipped: <Minus className="size-4 text-muted-foreground" aria-label="Not needed" />,
  running: <Loader2 className="size-4 animate-spin text-primary" aria-label="Running" />,
  failed: <XCircle className="size-4 text-red-600" aria-label="Failed" />,
  waiting: <Circle className="size-4 text-muted-foreground/50" aria-label="Waiting" />,
};

/** Steps of a background workflow, with Continue or Stop where useful. */
export function Progress({ wf, title, compact }: { wf: Any; title?: string; compact?: boolean }) {
  const { act } = useAct();
  const [open, setOpen] = useState(!compact);
  if (!wf) return null;
  const tone = wf.running ? "border-primary/40 bg-primary/5" : ["failed", "blocked"].includes(wf.status) ? "border-amber-600/40 bg-amber-500/5" : "bg-card";
  const head = wf.running ? (wf.steps.find((s: Any) => s.status === "running")?.label ?? "Starting…") : wf.status === "succeeded" ? "Finished" : wf.status === "partial" ? "Finished, one optional part did not work" : wf.message;
  return (
    <section aria-label={title ?? "Progress"} className={cn("rounded-xl border p-4", tone)}>
      <div className="flex flex-wrap items-center gap-3">
        {wf.running ? <Loader2 className="size-5 animate-spin text-primary" /> : ["failed", "blocked"].includes(wf.status) ? <TriangleAlert className="size-5 text-amber-600" /> : <CheckCircle2 className="size-5 text-emerald-600" />}
        <div className="min-w-0 flex-1">
          {title && <p className="text-xs font-medium text-muted-foreground">{title}</p>}
          <p className="text-sm font-medium text-pretty">{head}</p>
        </div>
        {wf.running && <div className="h-1.5 w-28 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={wf.progress} aria-valuemin={0} aria-valuemax={100}><div className="h-full bg-primary transition-all" style={{ width: `${Math.max(6, wf.progress)}%` }} /></div>}
        {["failed", "blocked", "cancelled"].includes(wf.status) && <Go size="sm" run={() => act(`/simple/workflows/${wf.id}/resume`, { method: "POST" }, { ok: "Continuing" })}>Continue</Go>}
        {wf.running && <Button size="sm" variant="ghost" onClick={() => act(`/simple/workflows/${wf.id}/cancel`, { method: "POST" })}>Stop</Button>}
        <button className="text-xs text-muted-foreground underline-offset-2 hover:underline" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide steps" : "Show steps"}</button>
      </div>
      {open && (
        <ol className="mt-3 grid gap-1.5 sm:grid-cols-2">
          {wf.steps.map((s: Any) => (
            <li key={s.key} className="flex items-start gap-2 text-sm">
              <span className="mt-0.5">{STEP_ICON[s.status] ?? STEP_ICON.waiting}</span>
              <span className="min-w-0"><span className={s.status === "waiting" ? "text-muted-foreground" : ""}>{s.label}</span>{s.optional && <span className="text-xs text-muted-foreground"> (optional)</span>}
                {s.detail && <span className={cn("block text-xs", s.status === "failed" ? "text-red-700 dark:text-red-300" : "text-muted-foreground")}>{s.detail}</span>}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

const COMP: Record<string, Tone> = { low: "good", medium: "warn", high: "bad" };

/** One researched, costed product idea. */
export function IdeaCard({ c, compact }: { c: Any; compact?: boolean }) {
  const { act } = useAct();
  const router = useRouter();
  const [more, setMore] = useState(false);
  const cur = c.currency ?? "USD";
  const Trend = c.trend === "rising" ? TrendingUp : c.trend === "falling" ? TrendingDown : Minus;
  return (
    <article className={cn("flex flex-col rounded-2xl border bg-card p-5", c.eligible ? "" : "opacity-90")} aria-label={c.name}>
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold text-pretty">{c.name}</h3>
          <p className="text-xs text-muted-foreground">{c.type} · for {c.audience}</p>
        </div>
        <div className="text-right"><p className="text-2xl font-semibold tabular-nums">{num(c.score)}</p><p className="text-[11px] text-muted-foreground">score / 100</p></div>
      </div>
      <p className="mt-2 text-sm text-pretty">{c.concept}</p>
      {c.why && c.why !== c.concept && <p className="mt-1 text-sm text-muted-foreground"><span className="font-medium text-foreground">Why buyers might choose it: </span>{c.why}</p>}
      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
        <Fig k="Selling price" v={c.price != null ? money(c.price, cur) : "Unknown"} note={c.price_from_market ? "market price" : c.price != null ? "from your target" : undefined} />
        <Fig k="Total cost" v={c.cost != null ? money(c.cost, cur) : "Unknown"} note={c.business_model === "digital" ? "digital" : undefined} />
        <Fig k="Profit per sale" v={c.profit != null ? money(c.profit, cur) : "Unknown"} strong />
        <Fig k="Margin" v={c.margin != null ? pct(c.margin) : "Unknown"} />
      </dl>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {c.competition ? <Tag tone={COMP[c.competition]}>{c.competition} competition</Tag> : <Tag>Competition unknown</Tag>}
        {c.trend ? <Tag tone={c.trend === "rising" ? "good" : c.trend === "falling" ? "bad" : "mute"}><Trend />{c.trend}</Tag> : <Tag>Trend unknown</Tag>}
        {c.supplier && <Tag tone="info">Made by {c.supplier}</Tag>}
        {c.confidence && <Tag tone={c.confidence === "high" ? "good" : c.confidence === "low" ? "mute" : "info"}>{c.confidence} confidence</Tag>}
        {c.eligible ? <Tag tone="good"><CheckCircle2 />Passes every check</Tag> : <Tag tone="bad"><Ban />Does not pass</Tag>}
      </div>
      <p className="mt-2 text-xs text-muted-foreground"><span className="font-medium text-foreground">Evidence: </span>{c.evidence_level}{c.free_tools && <> · <span className="text-emerald-700 dark:text-emerald-300">Can be made with free tools</span> ({c.free_tools_note})</>}</p>
      {c.capital_warning && <p className="mt-2 rounded-lg border border-amber-600/30 bg-amber-500/5 p-2 text-xs">{c.capital_warning}</p>}
      {c.blockers?.length > 0 && <ul className="mt-3 space-y-1 text-sm text-red-800 dark:text-red-300">{c.blockers.map((b: string) => <li key={b} className="flex gap-1.5"><XCircle className="mt-0.5 size-4 shrink-0" />{b}</li>)}</ul>}
      {c.risks?.length > 0 && <ul className="mt-3 space-y-1 text-sm text-muted-foreground">{c.risks.slice(0, compact ? 2 : 4).map((r: string) => <li key={r} className="flex gap-1.5"><CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" />{r}</li>)}</ul>}
      <button className="mt-3 inline-flex items-center gap-1 self-start text-sm font-medium text-primary" aria-expanded={more} onClick={() => setMore(!more)}><ChevronDown className={cn("size-4 transition-transform", more && "rotate-180")} />{more ? "Hide the research" : "Show the research and scoring"}</button>
      {more && (
        <div className="mt-2 space-y-3 rounded-xl bg-muted/50 p-3 text-sm">
          <div><p className="font-medium">Evidence</p>
            {c.evidence?.length ? <ul className="mt-1 space-y-1">{c.evidence.map((e: Any) => <li key={e.id} className="text-xs"><span className="font-medium">{e.keyword}</span>: {e.metric.replaceAll("_", " ")} = {num(e.value)} {e.unit} <span className="text-muted-foreground">({e.source}, {when(e.retrieved_at)}, {e.nature})</span></li>)}</ul> : <p className="text-xs text-muted-foreground">No direct figure: the idea rests on general interest only.</p>}</div>
          <div><p className="font-medium">How the score was made ({c.coverage ?? 0}% of it is backed by data)</p>
            <ul className="mt-1 space-y-1">{(c.components ?? []).map((x: Any) => <li key={x.key} className="text-xs"><span className="font-medium capitalize">{x.key}</span> ({x.weight}%): {x.value == null ? "missing, counts as zero" : `${num(x.value)}/100`}. <span className="text-muted-foreground">{x.evidence}</span></li>)}</ul></div>
          {c.price_source && <p className="text-xs text-muted-foreground">Price: {c.price_source}. Cost: {c.cost_source || "unknown"}.</p>}
        </div>
      )}
      {c.status !== "approved" && (
        <div className="mt-auto flex flex-wrap gap-2 pt-4">
          <Go disabled={!c.eligible} title={c.eligible ? undefined : "Fix the problems above first"} run={async () => {
            const r = await act(`/simple/ideas/${c.id}/create`, { method: "POST" }, { ok: "Preparing your product" });
            if (r?.product_id) router.push(`/products/${r.product_id}`);
          }}><Sparkles /> Create this product</Go>
          {c.status === "saved" ? <Button variant="outline" onClick={() => act(`/simple/ideas/${c.id}/restore`, { method: "POST" })}>Move back to ideas</Button>
            : <Button variant="outline" onClick={() => act(`/simple/ideas/${c.id}/save`, { method: "POST" }, { ok: "Saved for later" })}><Bookmark /> Save for later</Button>}
          <Button variant="ghost" onClick={() => act(`/simple/ideas/${c.id}/reject`, { method: "POST" }, { ok: "Rejected. It will not be suggested again." })}><ThumbsDown /> Reject</Button>
        </div>
      )}
    </article>
  );
}

function Fig({ k, v, note, strong }: { k: string; v: React.ReactNode; note?: string; strong?: boolean }) {
  return <div><dt className="text-xs text-muted-foreground">{k}</dt><dd className={cn("tabular-nums", strong && "font-semibold")}>{v}{note && <span className="block text-[11px] font-normal text-muted-foreground">{note}</span>}</dd></div>;
}

const R_ICON: Record<string, React.ReactNode> = {
  ok: <CheckCircle2 className="size-4 text-emerald-600" aria-label="OK" />, warn: <TriangleAlert className="size-4 text-amber-600" aria-label="Worth a look" />,
  action: <CircleAlert className="size-4 text-amber-700" aria-label="Action required" />, blocked: <Ban className="size-4 text-red-600" aria-label="Blocked" />,
  confirm: <Circle className="size-4 text-primary" aria-label="Your confirmation" />,
};

export const READY_TONE: Record<string, Tone> = { ready: "good", action: "warn", blocked: "bad" };

/** Plain-language checks with a direct fix for each. */
export function Readiness({ r, onFix, hideOk }: { r: Any; onFix: (fix: Any) => void; hideOk?: boolean }) {
  const items = (r?.items ?? []).filter((i: Any) => !hideOk || i.status !== "ok");
  return (
    <ul className="divide-y rounded-xl border">
      {items.map((i: Any, n: number) => (
        <li key={i.key + n} className="flex flex-wrap items-start gap-3 p-3 text-sm">
          <span className="mt-0.5">{R_ICON[i.status]}</span>
          <div className="min-w-0 flex-1 basis-56"><p className="font-medium">{i.label}</p><p className="text-muted-foreground">{i.message}</p></div>
          {i.fix && i.status !== "ok" && <Button size="sm" variant={i.status === "action" || i.status === "confirm" ? "default" : "outline"} onClick={() => onFix(i.fix)}>{i.fix.label}</Button>}
        </li>
      ))}
      {items.length === 0 && <li className="p-3 text-sm text-muted-foreground">Nothing to show.</li>}
    </ul>
  );
}

export const PHASE: Record<string, { label: string; tone: Tone; tab: string }> = {
  preparing: { label: "Being prepared", tone: "info", tab: "info" }, images: { label: "Needs pictures", tone: "warn", tab: "prompts" },
  review: { label: "Ready to check", tone: "info", tab: "publish" }, publishing: { label: "Publishing", tone: "info", tab: "publish" },
  published: { label: "Published", tone: "good", tab: "publish" },
};

export function ProductTile({ p }: { p: Any }) {
  const ph = PHASE[p.phase] ?? PHASE.preparing;
  return (
    <Link href={`/products/${p.id}?tab=${ph.tab}`} className="group flex items-center gap-3 rounded-xl border bg-card p-3 hover:border-primary/40">
      <Img id={p.thumb} w={160} className="size-14 shrink-0" />
      <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium group-hover:text-primary">{p.name}</p><p className="truncate text-xs text-muted-foreground">{p.type_label ?? p.type}</p></div>
      <Tag tone={ph.tone}>{ph.label}</Tag>
    </Link>
  );
}

/** Copies text and briefly says so. */
export function CopyButton({ text, label = "Copy", variant = "outline", size = "sm" }: { text: string; label?: string; variant?: "outline" | "default" | "ghost"; size?: "sm" | "default" | "lg" }) {
  const [done, setDone] = useState(false);
  return (
    <Button variant={variant} size={size} onClick={async () => {
      try { await navigator.clipboard.writeText(text); } catch {
        const t = Object.assign(document.createElement("textarea"), { value: text });
        document.body.append(t); t.select(); document.execCommand("copy"); t.remove();
      }
      setDone(true); setTimeout(() => setDone(false), 1800);
    }}>{done ? <CheckCircle2 /> : null}{done ? "Copied" : label}</Button>
  );
}
