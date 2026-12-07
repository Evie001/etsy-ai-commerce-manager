"use client";

/** Shared pieces of the redesigned sections: honest feature status, information nature, lifecycle and money lines. */
import { CircleCheck, CircleDashed, CircleHelp, FlaskConical, Hammer, PlugZap } from "lucide-react";
import { More } from "@/components/friendly";
import { Figure, Tag, type Tone, useApi } from "@/components/kit";
import { Any, money } from "@/lib/api";
import { cn } from "@/lib/utils";

const FEATURE: Record<string, { tone: Tone; icon: React.ElementType }> = {
  functional: { tone: "good", icon: CircleCheck }, real_data: { tone: "good", icon: PlugZap }, mock_tested: { tone: "info", icon: FlaskConical },
  partial: { tone: "warn", icon: CircleDashed },
  needs_setup: { tone: "warn", icon: CircleHelp }, in_development: { tone: "mute", icon: Hammer }, demo: { tone: "sim", icon: FlaskConical },
};

/** What in this section really works. Shown on every main page so nothing looks more finished than it is. */
export function SectionStatus({ section }: { section: string }) {
  const q = useApi<Any[]>("/system/features", 60000);
  const rows = (q.data ?? []).filter((f) => f.section === section);
  if (!rows.length) return null;
  const worst = rows.some((r) => ["needs_setup", "in_development", "partial"].includes(r.status)) ? "Some parts need setup or are unfinished"
    : rows.some((r) => r.status === "mock_tested") ? "Some parts are tested with simulated responses only" : rows.some((r) => r.status === "demo") ? "Practice data" : "Working";
  return (
    <More label={`What works here: ${worst}`} className="text-sm" open={false}>
      <ul className="grid gap-1.5 sm:grid-cols-2">{rows.map((r) => <li key={r.label} className="flex items-start gap-2"><FeatureTag s={r.status} label={r.status_label} /><span className="min-w-0"><span className="font-medium">{r.label}</span>{r.detail && <span className="block text-xs text-muted-foreground">{r.detail}</span>}</span></li>)}</ul>
    </More>
  );
}

export function FeatureTag({ s, label }: { s: string; label: string }) {
  const f = FEATURE[s] ?? FEATURE.partial;
  const Icon = f.icon;
  return <Tag tone={f.tone} className="shrink-0"><Icon />{label}</Tag>;
}

const NATURE: Record<string, [string, Tone]> = {
  observed: ["Observed", "good"], calculated: ["Calculated", "info"], estimate: ["Estimate", "warn"], hypothesis: ["Hypothesis", "sim"],
  entered: ["Entered", "mute"], missing: ["Unknown", "bad"],
};

export function NatureTag({ n }: { n: string }) {
  const [label, tone] = NATURE[n] ?? [n, "mute"];
  return <Tag tone={tone} title={n === "hypothesis" ? "Written by AI or rules: an idea to verify, not a fact" : n === "estimate" ? "A rule of thumb or derived figure, not a measurement" : undefined}>{label}</Tag>;
}

const STAGE_TONE: Record<string, Tone> = {
  discovered: "mute", investigating: "info", monitoring: "mute", insufficient_evidence: "warn", validated: "good", approved: "info", in_development: "info",
  quality_review: "warn", ready_to_publish: "good", published: "good", under_evaluation: "info", profitable: "good", paused: "mute", rejected: "bad", discontinued: "bad",
};

export function Stage({ s }: { s: Any }) {
  if (!s) return null;
  return <Tag tone={STAGE_TONE[s.key] ?? "mute"} title={s.meaning}>{s.label}</Tag>;
}

/** A money figure coloured by sign: profit green, loss red. With a nature it follows the figure rule
 *  (an estimate is outlined, a practice figure is blue, a missing one is a dash). */
export function Signed({ v, cur, className, nature }: { v: Any; cur: string; className?: string; nature?: string | null }) {
  if (nature) return <Figure v={v} cur={cur} nature={nature} signed className={className} />;
  const n = Number(v);
  return <span className={cn("tabular-nums", n > 0 && "text-emerald-700 dark:text-emerald-400", n < 0 && "text-red-700 dark:text-red-400", className)}>{money(v, cur)}</span>;
}

/** Where the evidence behind a claim comes from, shown beside the claim (practice data only; real evidence has its own labels). */
export function Provenance({ p }: { p?: Any }) {
  if (!p) return null;
  return <Tag tone="sim" title={p.note}>{p.label}</Tag>;
}

export const DECISION_LABEL: Record<string, string> = { investigate: "Look into it more", approve: "Make this product", reject: "Reject", monitor: "Keep an eye on it", insufficient: "Not enough evidence yet" };
