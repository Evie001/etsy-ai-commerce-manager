"use client";

/** The evidence around one idea: what supports it, what speaks against it, what is missing, and the evidence-quality gate. */
import { useAct } from "@/components/act";
import { Async, Empty, Panel, Pick, Tag, type Tone, useApi } from "@/components/kit";
import { Any, day } from "@/lib/api";

const KIND_TONE: Record<string, Tone> = { direct_marketplace: "good", third_party_estimate: "info", general_trend: "warn", own_business: "good", unknown: "sim" };
const GATE_TONE: Record<string, Tone> = { pass: "good", review: "warn", fail: "bad" };
/** A stored figure as people write it: 2700.0000 becomes 2,700; text stays as it is. */
const plain = (v: unknown) => (v != null && v !== "" && Number.isFinite(Number(v)) ? Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(v ?? "—"));

const STANCES: [string, string][] = [["supports", "Supports"], ["conflicts", "Speaks against"], ["context", "Context only"], ["ignored", "Not relevant"]];

export function GateTag({ g }: { g: Any }) {
  return <Tag tone={GATE_TONE[g.status]} title={g.message}>{g.label}</Tag>;
}

function Item({ i, idea, editable }: { i: Any; idea: string; editable: boolean }) {
  const { act } = useAct();
  if (i.type === "disagreement") return <li className="py-1.5 text-sm">{i.why}</li>;
  const note = i.type === "note";
  return (
    <li className="flex flex-wrap items-start gap-2 py-1.5 text-sm">
      <span className="min-w-0 flex-1">
        {note ? <><Tag tone={i.kind === "hypothesis" ? "sim" : "info"}>{i.kind_label}</Tag> “{i.text}”</>
          : <><Tag tone={KIND_TONE[i.directness]}>{i.directness_label}</Tag> <span className="font-medium">{i.metric.replace(/_/g, " ")}</span> for “{i.keyword}”: {plain(i.value)} {i.unit}</>}
        <span className="block text-xs text-muted-foreground">{i.source}{i.observed_on ? ` · ${day(i.observed_on)}` : ""}{!note && !i.fresh ? " · old" : ""}{i.why ? ` · ${i.why}` : ""}{i.chosen_by_you ? " · your choice" : ""}</span>
      </span>
      {editable && !i.deleted && <Pick label={`Stance for ${note ? "note" : i.metric}`} className="w-40" value={i.stance} options={STANCES}
        onChange={(v) => act(`/ideas/${idea}/evidence`, { body: { [note ? "need_id" : "observation_id"]: i.id, stance: v } }, { ok: "Saved" })} />}
    </li>
  );
}

export function IdeaEvidence({ id, editable = true }: { id: string; editable?: boolean }) {
  const q = useApi(`/ideas/${id}/evidence`);
  return (
    <Async q={q} rows={2}>{(e) => (
      <Panel title="Evidence for this idea" sub="Each figure says what kind of evidence it is. A search count is not a sale, an asking price is not a paid price, and a trend is not proof of purchases."
        actions={<GateTag g={e.gate} />}>
        <p className={`mb-3 rounded-lg p-2 text-sm ${e.gate.status === "pass" ? "bg-emerald-600/5" : "bg-amber-500/10"}`}>{e.gate.message}</p>
        <div className="grid gap-4 lg:grid-cols-2">
          <div><h3 className="text-xs font-semibold text-emerald-700 dark:text-emerald-400">Supports ({e.supports.length})</h3>
            {e.supports.length ? <ul className="divide-y">{e.supports.map((i: Any, n: number) => <Item key={i.id ?? n} i={i} idea={id} editable={editable} />)}</ul> : <p className="text-sm text-muted-foreground">Nothing yet.</p>}</div>
          <div><h3 className="text-xs font-semibold text-amber-800 dark:text-amber-300">Speaks against ({e.conflicts.length})</h3>
            {e.conflicts.length ? <ul className="divide-y">{e.conflicts.map((i: Any, n: number) => <Item key={i.id ?? n} i={i} idea={id} editable={editable} />)}</ul> : <p className="text-sm text-muted-foreground">Nothing yet.</p>}</div>
        </div>
        {e.context.length > 0 && <><h3 className="mt-4 text-xs font-semibold text-muted-foreground">Context only ({e.context.length})</h3>
          <ul className="divide-y">{e.context.map((i: Any, n: number) => <Item key={i.id ?? n} i={i} idea={id} editable={editable} />)}</ul></>}
        <h3 className="mt-4 text-xs font-semibold text-muted-foreground">Still missing</h3>
        {e.missing.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{e.missing.map((m: string) => <li key={m}>{m}</li>)}</ul> : <p className="text-sm">Nothing obvious.</p>}
        {e.expired.length > 0 && <p className="mt-3 text-xs text-muted-foreground">{e.expired.length} figure(s) expired under their source&apos;s retention limit and no longer count.</p>}
      </Panel>
    )}</Async>
  );
}

/** What the owner saw when deciding, as stored with the decision. */
export function DecisionSnapshot({ r }: { r?: Any }) {
  if (!r) return null;
  const line = (x: Any, i: number) => <li key={i}>{x.type === "figure" ? `${x.metric.replace(/_/g, " ")} for “${x.phrase}”: ${plain(x.value)} ${x.unit} (${x.kind}, ${x.source})` : x.text}</li>;
  return (
    <div className="mt-2 grid gap-2 rounded-lg bg-muted/50 p-2 text-xs sm:grid-cols-3">
      <div><p className="font-medium">Evidence at the time: {r.gate?.label}</p>{r.buyer && <p>For {r.buyer}</p>}</div>
      <div><p className="font-medium">Supported by</p>{r.supports?.length ? <ul className="list-disc pl-4">{r.supports.map(line)}</ul> : <p>nothing</p>}</div>
      <div><p className="font-medium">Against / missing</p><ul className="list-disc pl-4">{(r.conflicts ?? []).map(line)}{(r.missing ?? []).slice(0, 3).map((m: string) => <li key={m}>Missing: {m.split(":")[0]}</li>)}</ul></div>
    </div>
  );
}

export function NoEvidence() {
  return <Empty title="No evidence yet">Add figures in the Research Inbox: a file, or one observation typed in.</Empty>;
}
