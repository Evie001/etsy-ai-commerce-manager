"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Pencil } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Check, Empty, Field, Go, Page, Panel, Pick, Tag, type Tone, useApi } from "@/components/kit";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, api, isoDay, when } from "@/lib/api";
import { cn } from "@/lib/utils";

const TYPES: [string, string][] = [["planner", "Digital planner"], ["template", "Printable template"], ["wall_art", "Printable wall art"], ["invitation", "Invitation"],
  ["tshirt", "T-shirt (print on demand)"], ["mug", "Mug (print on demand)"], ["poster", "Poster (print on demand)"], ["tote", "Tote bag (print on demand)"]];
const ROW: Record<string, [string, Tone]> = { ok: ["Ready", "good"], error: ["Fix this row", "bad"], duplicate: ["Duplicate: not stored", "mute"], skipped: ["Skipped", "mute"] };
const FIELD_LABEL: Record<string, string> = { phrase: "Phrase", problem: "Buyer problem", date: "Date", market: "Market", currency: "Currency", note: "Note",
  search_volume: "Searches per month", competition_listings: "Competing listings", asking_price: "Asking price", sales_estimate: "Sales per month (estimate)",
  clicks: "Clicks", google_searches: "Google searches", trend_index: "Trend index" };

export default function Inbox() {
  const q = useApi("/inbox");
  const [item, setItem] = useState<Any>(null);
  return (
    <Page title="Research Inbox" sub="Compare ideas for a specific buyer. Bring in what you found, check it, and see why one idea deserves your time. Nothing becomes evidence until you confirm it."
      actions={<Link href="/opportunities" className={buttonVariants({ variant: "outline" })}>All ideas</Link>}>
      <Candidates />
      <Async q={q} rows={2}>{(d) => (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Upload guide={d.guide} onItem={setItem} />
            <Manual guide={d.guide} />
          </div>
          {item && <Preview item={item} setItem={setItem} />}
          <Panel title="Recent imports" flush>
            {d.items.length === 0 ? <Empty title="Nothing imported yet" /> : (
              <ul className="divide-y text-sm">{d.items.map((i: Any) => (
                <li key={i.id} className="flex flex-wrap items-center gap-2 px-4 py-2">
                  <Tag tone={i.status === "verified" ? "good" : i.status === "rejected" ? "mute" : "warn"}>{i.status === "verified" ? "Imported" : i.status === "rejected" ? "Discarded" : "Waiting for you"}</Tag>
                  <span className="min-w-0 flex-1">{i.filename || "Typed in"} · {i.source} {i.evidence_label && <span className="text-xs text-muted-foreground">({i.evidence_label})</span>}</span>
                  <span className="text-xs text-muted-foreground">{i.rows} row(s) · {when(i.created_at)}</span>
                  {i.status === "needs_review" && <Go size="sm" variant="outline" run={async () => setItem(await api(`/inbox/${i.id}`))}>Open</Go>}
                </li>))}</ul>
            )}
          </Panel>
          <p className="text-xs text-muted-foreground">{d.guide.never} {d.guide.retention.alura}</p>
        </>
      )}</Async>
    </Page>
  );
}

function Candidates() {
  const { act } = useAct();
  const router = useRouter();
  const [f, setF] = useState({ buyer: "", problem: "", product_type: "planner", phrases: "" });
  const [made, setMade] = useState<Any[]>([]);
  const [pick, setPick] = useState<string[]>([]);
  return (
    <Panel title="1. Ideas for one buyer" sub="Paste the search phrases you want to compare, one per line. Each becomes an idea to investigate; a phrase alone is not evidence.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Who is the buyer?"><Input value={f.buyer} onChange={(e) => setF({ ...f, buyer: e.target.value })} placeholder="New primary school teachers" /></Field>
        <Field label="Product type"><Pick value={f.product_type} onChange={(v) => setF({ ...f, product_type: v })} options={TYPES} /></Field>
        <Field label="Their problem (optional)" className="sm:col-span-2"><Input value={f.problem} onChange={(e) => setF({ ...f, problem: e.target.value })} placeholder="Planning a week of lessons takes a whole Sunday" /></Field>
        <Field label="Phrases, one per line" className="sm:col-span-2"><Textarea rows={3} value={f.phrases} onChange={(e) => setF({ ...f, phrases: e.target.value })} placeholder={"teacher lesson planner\nundated teacher planner"} /></Field>
      </div>
      <Go className="mt-3" disabled={f.buyer.trim().length < 3 || !f.phrases.trim()} run={async () => { const r = await act("/ideas/candidates", { body: f }, { ok: "Ideas created" }); if (r) { setMade(r); setPick(r.slice(0, 2).map((x: Any) => x.id)); } }}>Create ideas</Go>
      {made.length > 0 && (
        <div className="mt-4 space-y-2">
          <ul className="space-y-1 text-sm">{made.map((o) => (
            <li key={o.id} className="flex items-center gap-2"><Check checked={pick.includes(o.id)} onChange={(v) => setPick(v ? [...pick, o.id] : pick.filter((x) => x !== o.id))}>{o.name}</Check>
              <Link href={`/opportunities?open=${o.id}`} className="text-xs text-primary">Open</Link></li>))}</ul>
          <Button variant="outline" disabled={pick.length < 2 || pick.length > 4} onClick={() => router.push(`/opportunities/compare?ids=${pick.join(",")}`)}>Compare selected <ArrowRight /></Button>
        </div>
      )}
    </Panel>
  );
}

function Upload({ guide, onItem }: { guide: Any; onItem: (x: Any) => void }) {
  const { act } = useAct();
  const [f, setF] = useState({ source: "", evidence_kind: "third_party", collected_on: isoDay(new Date()), country: "US", currency: "USD" });
  const kinds = guide.kinds.filter((k: Any) => ["etsy", "third_party", "indirect"].includes(k.key));
  return (
    <Panel title="2. Import a file (CSV or Excel)" sub="From eRank, Alura, EverBee, Etsy Marketplace Insights or your own notes. You will see every row and can correct it before anything is stored.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Where is it from?"><Input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} placeholder="eRank keyword tool" /></Field>
        <Field label="What kind of evidence?" hint={kinds.find((k: Any) => k.key === f.evidence_kind)?.explain}><Pick value={f.evidence_kind} onChange={(v) => setF({ ...f, evidence_kind: v })} options={kinds.map((k: Any) => [k.key, k.label] as [string, string])} /></Field>
        <Field label="Figures describe (date)"><Input type="date" value={f.collected_on} onChange={(e) => setF({ ...f, collected_on: e.target.value })} /></Field>
        <Field label="Market"><Input value={f.country} onChange={(e) => setF({ ...f, country: e.target.value.toUpperCase() })} placeholder="US" /></Field>
        <Field label="Currency of prices"><Pick value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={[["", "Stated in the file"], "USD", "EUR", "GBP", "MAD"]} /></Field>
        <Field label="File"><input aria-label="Research file" type="file" accept=".csv,.xlsx,text/csv" disabled={!f.source.trim()} className="text-sm" onChange={async (e) => {
          const file = e.target.files?.[0];
          if (!file) return;
          const form = new FormData();
          form.append("file", file);
          Object.entries(f).forEach(([k, v]) => form.append(k, v));
          const r = await act("/inbox/upload", { form });
          if (r) onItem(r);
          e.target.value = "";
        }} /></Field>
      </div>
      {!f.source.trim() && <p className="mt-2 text-xs text-muted-foreground">Say where the file comes from first.</p>}
    </Panel>
  );
}

function Manual({ guide }: { guide: Any }) {
  const { act } = useAct();
  const blank = { phrase: "", kind: "etsy", metric: "search_volume", value: "", currency: "USD", observed_on: isoDay(new Date()), market: "US", source: "", text: "" };
  const [f, setF] = useState<Any>(blank);
  const note = f.kind === "hypothesis" || f.kind === "customer";
  const m = guide.metrics.find((x: Any) => x.key === f.metric);
  return (
    <Panel title="Or type one observation" sub="Only the fields that matter for what you choose are shown.">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Phrase or idea"><Input value={f.phrase} onChange={(e) => setF({ ...f, phrase: e.target.value })} placeholder="teacher lesson planner" /></Field>
        <Field label="What is it?" hint={guide.kinds.find((k: Any) => k.key === f.kind)?.explain}><Pick value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={guide.kinds.map((k: Any) => [k.key, k.label] as [string, string])} /></Field>
        {note ? <Field label={f.kind === "hypothesis" ? "Your hypothesis" : "The buyer's words"} className="sm:col-span-2"><Textarea rows={2} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></Field> : <>
          <Field label="What does the figure measure?" hint={m?.explain}><Pick value={f.metric} onChange={(v) => setF({ ...f, metric: v })} options={guide.metrics.map((x: Any) => [x.key, x.label] as [string, string])} /></Field>
          <Field label={`Value${m?.unit && m.unit !== "currency" ? ` (${m.unit})` : ""}`}><Input inputMode="decimal" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} /></Field>
          {f.metric === "asking_price" && <Field label="Currency"><Pick value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={["USD", "EUR", "GBP", "MAD"]} /></Field>}
          <Field label="Date the figure describes"><Input type="date" value={f.observed_on} onChange={(e) => setF({ ...f, observed_on: e.target.value })} /></Field>
          <Field label="Market"><Input value={f.market} onChange={(e) => setF({ ...f, market: e.target.value.toUpperCase() })} /></Field>
        </>}
        <Field label="Source" className="sm:col-span-2"><Input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} placeholder={note ? "Reviews of a similar listing" : "Etsy Marketplace Insights"} /></Field>
      </div>
      <Go className="mt-3" disabled={!f.phrase.trim() || (note ? f.text.trim().length < 5 : !f.value || !f.source.trim())} run={async () => {
        const r = await act("/inbox/manual", { body: { ...f, observed_on: f.observed_on || null } }, { ok: "Saved as evidence" });
        if (r) setF({ ...blank, kind: f.kind, metric: f.metric, source: f.source, phrase: f.phrase });
      }}>Save observation</Go>
    </Panel>
  );
}

function Preview({ item, setItem }: { item: Any; setItem: (x: Any) => void }) {
  const { act } = useAct();
  const [edit, setEdit] = useState<number | null>(null);
  const fields = Object.keys(FIELD_LABEL);
  const ready = item.counts.ok ?? 0;
  if (item.status !== "needs_review") return null;
  return (
    <Panel title={`Check before importing: ${item.filename}`} sub={`${item.evidence_label} from ${item.source}. Correct or skip rows; duplicates and rows with errors are not stored.`}
      actions={<Go size="sm" variant="ghost" run={async () => { if (await act(`/inbox/${item.id}/discard`, { method: "POST" }, { ok: "Discarded" })) setItem(null); }}>Discard</Go>}>
      <More label="Columns: which column holds what" open={Object.values(item.mapping).indexOf("phrase") < 0} className="mb-3 text-sm">
        <div className="grid gap-2 sm:grid-cols-3">{item.headers.map((h: string, i: number) => (
          <Field key={i} label={`Column “${h}”`}><Pick value={item.mapping[String(i)] ?? ""} options={[["", "Not used"], ...fields.map((k) => [k, FIELD_LABEL[k]] as [string, string])]}
            onChange={async (v) => { const r = await act(`/inbox/${item.id}/mapping`, { method: "PUT", body: { mapping: { ...item.mapping, [String(i)]: v } } }); if (r) setItem(r); }} /></Field>))}</div>
      </More>
      <p className="mb-2 flex flex-wrap gap-1.5 text-sm">{Object.entries(item.counts).map(([k, v]) => <Tag key={k} tone={ROW[k]?.[1]}>{String(v)} {ROW[k]?.[0].toLowerCase()}</Tag>)}</p>
      <div className="overflow-x-auto"><table className="w-full text-sm">
        <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal">Row</th><th className="text-left font-normal">Phrase</th><th className="text-left font-normal">Figures</th><th className="text-left font-normal">Date</th><th className="text-left font-normal">Status</th><th /></tr></thead>
        <tbody>{item.rows.map((r: Any) => (
          <tr key={r.n} className={cn("border-t align-top", r.status === "error" && "bg-red-500/5")}>
            <td className="py-1.5 tabular-nums">{r.n}</td><td>{r.phrase || <span className="text-muted-foreground">none</span>}</td>
            <td>{Object.entries(r.values).map(([k, v]) => <span key={k} className="mr-2 inline-block">{FIELD_LABEL[k]}: <span className="tabular-nums">{String(v)}</span>{k === "asking_price" && (r.currency || item.currency) ? ` ${r.currency || item.currency}` : ""}</span>)}</td>
            <td>{r.observed_on ?? r.date}</td>
            <td><Tag tone={ROW[r.status][1]}>{ROW[r.status][0]}</Tag>{r.issues.map((x: string) => <span key={x} className="block text-xs text-red-700 dark:text-red-300">{x}</span>)}{r.duplicate && <span className="block text-xs text-muted-foreground">{r.duplicate}</span>}
              {edit === r.n && <RowEdit item={item} r={r} done={(x) => { setItem(x); setEdit(null); }} />}</td>
            <td className="text-right"><Button size="icon-sm" variant="ghost" aria-label={`Correct row ${r.n}`} onClick={() => setEdit(edit === r.n ? null : r.n)}><Pencil /></Button></td>
          </tr>))}</tbody>
      </table></div>
      <Go className="mt-3" disabled={!ready} run={async () => { const r = await act(`/inbox/${item.id}/confirm`, { method: "POST" }, { ok: "Imported" }); if (r) setItem({ ...item, status: "verified" }); }}>Import {ready} checked row(s)</Go>
    </Panel>
  );
}

function RowEdit({ item, r, done }: { item: Any; r: Any; done: (x: Any) => void }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ phrase: r.phrase, date: r.observed_on ?? r.date, currency: r.currency, values: { ...r.values }, skip: r.skip });
  return (
    <div className="mt-2 grid gap-2 rounded-lg border p-2 sm:grid-cols-2">
      <Field label="Phrase"><Input value={f.phrase} onChange={(e) => setF({ ...f, phrase: e.target.value })} /></Field>
      <Field label="Date"><Input value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} placeholder="2026-11-20" /></Field>
      {Object.keys(FIELD_LABEL).filter((k) => k in r.values || Object.values(item.mapping).includes(k)).filter((k) => !["phrase", "problem", "date", "market", "currency", "note"].includes(k)).map((k) => (
        <Field key={k} label={FIELD_LABEL[k]}><Input value={f.values[k] ?? ""} onChange={(e) => setF({ ...f, values: { ...f.values, [k]: e.target.value } })} /></Field>))}
      <Field label="Currency"><Input value={f.currency ?? ""} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></Field>
      <div className="flex items-end"><Check checked={!!f.skip} onChange={(v) => setF({ ...f, skip: v })}>Skip this row</Check></div>
      <Go size="sm" run={async () => { const x = await act(`/inbox/${item.id}/rows/${r.n}`, { method: "PATCH", body: f }, { ok: "Row updated" }); if (x) done(x); }}>Save row</Go>
    </div>
  );
}

