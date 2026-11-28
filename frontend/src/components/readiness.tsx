"use client";

/** Business Launch Readiness and the Development / Commercial switch. Everything shown comes from /readiness and /business. */
import { useState } from "react";
import Link from "next/link";
import { CircleAlert, CircleCheck, CircleDashed, CircleHelp, Clock, KeyRound, Lock, MinusCircle, UserCheck } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Check, Go, Panel, Tag, type Tone, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { CopyButton } from "@/components/simple";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Any, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const ST: Record<string, { tone: Tone; icon: React.ElementType }> = {
  passed: { tone: "good", icon: CircleCheck }, failed: { tone: "bad", icon: CircleAlert }, not_tested: { tone: "mute", icon: CircleDashed },
  awaiting_credentials: { tone: "warn", icon: KeyRound }, owner_action: { tone: "warn", icon: UserCheck }, deferred: { tone: "info", icon: Clock },
  not_applicable: { tone: "mute", icon: MinusCircle },
};
const KIND: Record<string, Tone> = { development_test: "info", practice_run: "sim", live_read_only: "good", owner_reviewed: "good", real_reconciliation: "good", system_state: "mute", none: "warn" };
const STAGE: Record<string, string> = {
  development_incomplete: "Development incomplete: critical checks failed or were not tested",
  development_complete_owner_actions_pending: "Development checks pass; owner actions are still needed before controlled production verification",
  ready_for_controlled_verification: "Ready for controlled production verification (not commercially validated)",
};

export function StatusTag({ s, label }: { s: string; label: string }) {
  const x = ST[s] ?? { tone: "mute" as Tone, icon: CircleHelp };
  const Icon = x.icon;
  return <Tag tone={x.tone} className="shrink-0"><Icon />{label}</Tag>;
}

function StepAction({ a }: { a?: Any }) {
  if (!a) return null;
  if (a.href) return <Link href={a.href} className={buttonVariants({ size: "sm", variant: "outline" })}>{a.label}</Link>;
  return <span className="flex flex-wrap items-center gap-2"><code className="rounded bg-muted px-2 py-1 text-xs">{a.command}</code><CopyButton text={a.command} /></span>;
}

export function ReadinessSummary() {
  const q = useApi("/readiness", 60000);
  return (
    <Async q={q} rows={1}>{(r) => {
      const n = r.next, first = n.first;
      return (
        <Panel title="Before launch" sub={STAGE[r.summary.stage]} actions={<Link className="text-xs font-medium text-primary" href="/readiness">All checks</Link>}>
          {first ? (
            <div className="space-y-2">
              <p className="text-xs font-medium text-primary">Next required step</p>
              <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
                <div className="min-w-0 flex-1 basis-64"><p className="flex flex-wrap items-center gap-2 text-sm font-semibold">{first.title} <StatusTag s={first.status} label={first.status_label} /></p>
                  <p className="text-sm text-muted-foreground">{first.why}</p>{first.resolution && <p className="text-xs">{first.resolution}</p>}</div>
                <StepAction a={first.action} />
              </div>
            </div>
          ) : <p className="text-sm">No required step is open. Real-account verifications remain until you activate Commercial Mode.</p>}
          {(n.now.length > 1 || n.later.length > 0) && (
            <More label={`${Math.max(0, n.now.length - 1)} more required · ${n.later.length} not needed yet`} open={false} className="mt-3">
              <ul className="space-y-2 text-sm">{n.now.slice(1).map((s: Any) => <li key={s.key} className="flex flex-wrap items-center gap-2"><StatusTag s={s.status} label={s.status_label} /><span className="min-w-0 flex-1">{s.title}<span className="block text-xs text-muted-foreground">{s.why}</span></span><StepAction a={s.action} /></li>)}</ul>
              {n.later.length > 0 && <><p className="mt-3 text-xs font-medium text-muted-foreground">Not needed yet</p>
                <ul className="mt-1 space-y-1 text-xs text-muted-foreground">{n.later.map((s: Any) => <li key={s.key}><span className="font-medium text-foreground">{s.title}</span>: {s.why}</li>)}</ul></>}
            </More>
          )}
          <p className="mt-3 text-xs text-muted-foreground">{r.summary.passed} of {r.summary.applicable} checks passed · not commercially validated.</p>
        </Panel>
      );
    }}</Async>
  );
}

export function ReadinessCenter() {
  const q = useApi("/readiness");
  return (
    <Async q={q} rows={6}>{(r) => (
      <div className="space-y-4">
        <ReadinessSummary />
        {r.categories.map((c: Any) => (
          <Panel key={c.key} title={c.label} flush>
            <ul className="divide-y text-sm">{c.items.map((i: Any) => (
              <li key={i.key} className="grid gap-1 px-4 py-2.5 sm:grid-cols-[13rem_1fr]">
                <div className="flex flex-wrap items-center gap-1.5"><StatusTag s={i.status} label={i.status_label} />{i.critical && <Tag tone={i.blocking ? "bad" : "mute"}>Critical</Tag>}</div>
                <div className="min-w-0"><p className="font-medium">{i.label}</p><p className="text-xs text-muted-foreground">{i.evidence}</p>
                  {i.evidence_kind && <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs"><Tag tone={KIND[i.evidence_kind.kind] ?? "mute"}>{i.evidence_kind.label}</Tag>
                    {i.evidence_kind.at && <span className="text-muted-foreground">{when(i.evidence_kind.at)}</span>}{i.evidence_kind.scope && <span className="text-muted-foreground">· {i.evidence_kind.scope}</span>}</p>}
                  {i.resolution && <p className="text-xs"><span className="font-medium">To resolve:</span> {i.resolution}</p>}
                  {i.action && <div className="mt-1"><StepAction a={i.action} /></div>}
                  {i.risk && <p className="text-xs text-amber-700 dark:text-amber-300">Disclosed risk: {i.risk}</p>}</div>
              </li>))}</ul>
          </Panel>))}
        <Panel title="What kind of proof stands behind each check" sub="These are never merged: a practice run is not a live check, and a test with simulated responses proves the code, not the real integration.">
          <ul className="flex flex-wrap gap-1.5">{Object.entries(r.evidence_kinds).map(([k, l]) => <li key={k}><Tag tone={KIND[k] ?? "mute"}>{String(l)}</Tag></li>)}</ul>
          {r.digital_only && <p className="mt-2 text-xs text-muted-foreground">Your shop sells digital products only, so supplier checks are marked Not applicable.</p>}
        </Panel>
        <section id="smallest"><Panel title="The smallest real check, when you choose to launch" sub="Each step is yours to do; the app does none of them by itself. Steps 1 to 7 cost nothing.">
          <ol className="list-decimal space-y-1.5 pl-5 text-sm">{r.smallest_real_check.map((x: Any) => <li key={x.step}><span className="font-medium">{x.step}.</span> <span className="text-muted-foreground">{x.detail}</span></li>)}</ol>
        </Panel></section>
        <p className="text-xs text-muted-foreground">Evaluated {when(r.evaluated_at)}. Test evidence: {Object.keys(r.test_files).length ? Object.entries(r.test_files).map(([f, t]) => `${f} (${when(t)})`).join(", ") : "none recorded; run scripts\\verify.ps1"}.</p>
      </div>
    )}</Async>
  );
}

export function BusinessMode() {
  const q = useApi("/business");
  return <Async q={q} rows={2}>{(d) => <ModeBody key={d.mode} d={d} />}</Async>;
}

function ModeBody({ d }: { d: Any }) {
  const { act } = useAct();
  const me = useMe();
  const [ack, setAck] = useState<string[]>([]), [fees, setFees] = useState(false), [phrase, setPhrase] = useState("");
  const owner = me.user.role === "owner";
  const dev = d.mode === "development";
  return (
    <div className="max-w-3xl space-y-4">
      <section className={cn("flex flex-wrap items-center gap-4 rounded-2xl border p-5", dev ? "border-amber-600/40 bg-amber-500/5" : "border-sky-600/30 bg-sky-600/5")}>
        <Lock className="size-7 text-amber-700 dark:text-amber-300" />
        <div className="min-w-0 flex-1 basis-60">
          <p className="text-lg font-semibold">{dev ? "Development Mode (locked)" : "Commercial Mode"}</p>
          <p className="text-sm text-muted-foreground">{dev ? "Nothing real is published, ordered or charged, whatever the other settings say. Practice mode, free read-only connections and local AI work normally." : `Activated ${when(d.activated_at)} by ${d.activated_by}. Each publication and each charge still needs its own confirmation.`}</p>
        </div>
        {!dev && <Go variant="destructive" run={() => act("/business/lock", { method: "POST" }, { ok: "Back in Development Mode" })}><Lock /> Return to Development Mode</Go>}
      </section>
      {dev && (
        <Panel title="Activate Commercial Mode" sub="Only when the software is ready and you decide to start with real money. Activation itself publishes nothing and spends nothing.">
          {d.blockers.length > 0 && <div className="mb-3 rounded-lg border border-amber-600/40 bg-amber-500/5 p-3 text-sm"><p className="font-medium">Still blocking activation</p><ul className="mt-1 list-disc space-y-0.5 pl-5">{d.blockers.map((b: string) => <li key={b}>{b}</li>)}</ul><Link href="/readiness" className="mt-1 inline-block text-xs font-medium text-primary">Open the readiness checks</Link></div>}
          <p className="text-sm font-medium">Disclosed production risks</p>
          <div className="mt-1 space-y-1.5">{d.risks.map((r: Any) => <Check key={r.key} checked={ack.includes(r.key)} onChange={(v) => setAck(v ? [...ack, r.key] : ack.filter((x) => x !== r.key))}>{r.text}</Check>)}</div>
          <div className="mt-3"><Check checked={fees} onChange={setFees}>I reviewed the fee rules, exchange rates and payout conditions in Finance & Risk</Check></div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Input aria-label={`Type ${d.phrase}`} placeholder={`Type ${d.phrase}`} className="w-72" value={phrase} onChange={(e) => setPhrase(e.target.value)} disabled={!owner} />
            <Go disabled={!owner || !d.can_activate || phrase.trim().toUpperCase() !== d.phrase || !fees || ack.length < d.risks.length}
              run={() => act("/business/activate", { body: { phrase, acknowledged: ack, fees_reviewed: fees } }, { ok: "Commercial Mode is on. Nothing was published or spent." })}>Activate Commercial Mode</Go>
          </div>
          {!owner && <p className="mt-2 text-xs text-muted-foreground">Only the owner can activate Commercial Mode.</p>}
        </Panel>
      )}
    </div>
  );
}
