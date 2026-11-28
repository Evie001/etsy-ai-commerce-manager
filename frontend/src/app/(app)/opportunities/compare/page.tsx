"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Trophy } from "lucide-react";
import { useAct } from "@/components/act";
import { GateTag } from "@/components/evidence";
import { Async, Go, Page, Panel, Tag, useApi } from "@/components/kit";
import { buttonVariants } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { DECISION_LABEL } from "@/components/v2";
import { Any, money, pct } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Two to four ideas side by side, on the same evidence rules, then a reasoned decision for each. */
export default function Compare() {
  const ids = useSearchParams().get("ids") ?? "";
  const q = useApi(ids ? `/ideas/compare?ids=${ids}` : null);
  return (
    <Page title="Compare ideas" sub="Which idea deserves your time, and why. The same rules apply to each: what kind of evidence, what speaks against it, what is missing."
      actions={<Link href="/research/inbox" className={buttonVariants({ variant: "ghost", size: "sm" })}><ArrowLeft /> Research Inbox</Link>}>
      <Async q={q} rows={3}>{(d) => (
        <>
          <p className="flex items-start gap-2 rounded-xl bg-primary/5 p-3 text-sm ring-1 ring-primary/30"><Trophy className="mt-0.5 size-4 shrink-0 text-primary" />
            <span><span className="font-semibold">Strongest so far: {d.ideas.find((x: Any) => x.id === d.leader.id)?.name}</span> ({d.leader.why}). <span className="text-muted-foreground">{d.explain}</span></span></p>
          <div className={cn("grid gap-4", d.ideas.length > 2 ? "lg:grid-cols-3" : "lg:grid-cols-2")}>{d.ideas.map((x: Any) => <Column key={x.id} x={x} lead={x.id === d.leader.id} />)}</div>
        </>
      )}</Async>
    </Page>
  );
}

function Column({ x, lead }: { x: Any; lead: boolean }) {
  const { act } = useAct();
  const router = useRouter();
  const [reason, setReason] = useState("");
  const closed = ["approved", "rejected"].includes(x.status);
  const decide = async (decision: string) => {
    const r = await act(`/intel/opportunities/${x.id}/decide`, { body: { decision, reason } }, { ok: "Decision saved with your reason" });
    if (r?.product_id) router.push(`/products/${r.product_id}`);
  };
  return (
    <Panel title={<span className="flex flex-wrap items-center gap-2">{x.name}{lead && <Tag tone="good">Strongest</Tag>}</span>} sub={`${x.product_type} for ${x.buyer || "an unnamed buyer"}`} actions={<GateTag g={x.evidence_gate} />}>
      <dl className="space-y-1.5 text-sm">
        {x.problem && <D k="Buyer problem" v={x.problem} />}
        <D k="Phrases" v={x.phrases.join(", ")} />
        <D k="Demand" v={x.demand ?? <span className="text-muted-foreground">No demand evidence</span>} />
        <D k="Competition" v={x.competition ?? <span className="text-muted-foreground">Unknown</span>} />
        <D k="Price" v={x.price ? `${money(x.price, x.currency ?? "USD")} · ${x.price_source ?? ""}` : <span className="text-muted-foreground">Unknown</span>} />
        <D k="Margin / profit per sale" v={x.margin != null ? `${pct(x.margin)} · ${money(x.profit, x.currency)}` : "Unknown"} />
        <D k="Score" v={`${x.score} (${x.coverage ?? 0}% backed by data, ${x.confidence ?? "low"} confidence)`} />
      </dl>
      <h3 className="mt-3 text-xs font-semibold text-emerald-700 uppercase dark:text-emerald-400">Supports ({x.supports.length})</h3>
      <ul className="list-disc pl-5 text-sm">{x.supports.slice(0, 5).map((i: Any, n: number) => <li key={n}>{i.type === "note" ? `“${i.text}” (${i.kind_label})` : `${i.why} · ${i.directness_label}`}</li>)}</ul>
      <h3 className="mt-3 text-xs font-semibold text-red-700 uppercase dark:text-red-400">Speaks against ({x.conflicts.length + x.gates.filter((g: Any) => g.status === "fail").length})</h3>
      <ul className="list-disc pl-5 text-sm">{x.gates.filter((g: Any) => g.status === "fail").map((g: Any) => <li key={g.name}>{g.name}: {g.message}</li>)}
        {x.conflicts.slice(0, 5).map((i: Any, n: number) => <li key={n}>{i.type === "note" ? `“${i.text}”` : i.why}</li>)}</ul>
      <h3 className="mt-3 text-xs font-semibold text-muted-foreground uppercase">Missing</h3>
      <ul className="list-disc pl-5 text-sm">{x.missing.map((m: string) => <li key={m}>{m}</li>)}</ul>
      <p className="mt-3 text-sm"><span className="text-muted-foreground">Suggested by the rules: </span><span className="font-medium">{DECISION_LABEL[x.recommended.decision]}</span> · {x.recommended.why}</p>
      {!closed ? (
        <div className="mt-3 space-y-2">
          <Textarea aria-label={`Reason for ${x.name}`} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Your reason (kept with the decision and the evidence you saw)" />
          <div className="flex flex-wrap gap-1.5">
            <Go size="sm" disabled={reason.trim().length < 3} run={() => decide("investigate")}>Investigate</Go>
            <Go size="sm" variant="outline" disabled={reason.trim().length < 3} run={() => decide("monitor")}>Monitor</Go>
            <Go size="sm" variant="outline" disabled={reason.trim().length < 3} run={() => decide("approve")}>Approve: make it</Go>
            <Go size="sm" variant="ghost" disabled={reason.trim().length < 3} run={() => decide("reject")}>Reject</Go>
          </div>
        </div>
      ) : <p className="mt-2 text-sm"><Tag>{x.status}</Tag></p>}
      <Link href={`/opportunities?open=${x.id}`} className="mt-3 inline-block text-xs font-medium text-primary">All details and history</Link>
    </Panel>
  );
}

const D = ({ k, v }: { k: string; v: React.ReactNode }) => <div className="grid grid-cols-[8.5rem_1fr] gap-2"><dt className="text-xs text-muted-foreground">{k}</dt><dd className="min-w-0">{v}</dd></div>;
