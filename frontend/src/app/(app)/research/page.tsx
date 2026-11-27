"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Sparkles, Trash2 } from "lucide-react";
import { useAct } from "@/components/act";
import { More, Tip } from "@/components/friendly";
import { FetchPanel } from "@/components/market";
import { Chart } from "@/components/charts";
import { Async, Check, Conf, DataTable, Empty, Field, FileDrop, Go, KV, Nature, Page, Panel, Pick, Tag, useApi, useTab } from "@/components/kit";
import { useMe } from "@/components/me";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Any, day, human, num, pct, when } from "@/lib/api";

const M = ({ m }: { m?: Any }) => m ? <span className="inline-flex items-center justify-end gap-1.5" title={`${m.source_detail} · retrieved ${when(m.retrieved_at)}`}>{num(m.value, 2)} <Nature v={m.nature} /></span> : <span className="text-muted-foreground">—</span>;

export default function Research() {
  const q = useApi("/research");
  const [tab, setTab] = useTab("keywords");
  const { act } = useAct();
  const me = useMe();
  const router = useRouter();
  const [open, setOpen] = useState<string | null>(null);
  return (
    <Page title="Market Intelligence" sub="What buyers search for, and how many sellers compete. One click collects it. The app never invents numbers: each keeps its source and date."
      actions={<Go variant="outline" run={async () => { const r = await act("/opportunities/generate", { body: { count: 5 } }, { ok: "Opportunities generated" }); if (r) router.push("/opportunities"); }}><Sparkles /> Find product ideas</Go>}>
      <FetchPanel />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList><TabsTrigger value="keywords">Keywords</TabsTrigger><TabsTrigger value="import">Add by hand</TabsTrigger><TabsTrigger value="reviews">Review insights</TabsTrigger></TabsList>
        <TabsContent value="keywords" className="mt-4">
          <Async q={q}>{(d) => (
            <Panel flush>
              <DataTable rows={d.keywords} search={(r) => r.keyword} onRow={(r) => setOpen(r.keyword)}
                empty={<Empty title="No market data yet" action={<span className="flex flex-wrap justify-center gap-2"><Button onClick={() => setTab("import")}>Add a file</Button>{me.workspace === "simulation" && <Go variant="outline" run={() => act("/guide/sample", { method: "POST" }, { ok: "Sample data added" })}>Use sample data</Go>}</span>}>Add a keyword file from eRank or Google Trends, or try the sample data first.</Empty>}
                cols={[
                  { key: "keyword", label: "Keyword", render: (r) => <span className="font-medium">{r.keyword}</span> },
                  { key: "vol", label: "Etsy searches / month", num: true, sort: (r) => Number(r.metrics.search_volume?.value ?? NaN) || null, render: (r) => <M m={r.metrics.search_volume} /> },
                  { key: "goog", label: "Google searches / month", num: true, sort: (r) => Number(r.metrics.google_searches?.value ?? NaN) || null, render: (r) => <M m={r.metrics.google_searches} /> },
                  { key: "comp", label: "Competing listings", num: true, sort: (r) => Number(r.metrics.competition_listings?.value ?? NaN) || null, render: (r) => <M m={r.metrics.competition_listings} /> },
                  { key: "ratio", label: "Demand ÷ supply", num: true, sort: (r) => r.demand_supply_ratio, render: (r) => r.demand_supply_ratio ?? "—" },
                  { key: "price", label: "Market price", num: true, render: (r) => <M m={r.metrics.price_median ?? r.metrics.price_average} /> },
                  { key: "trend", label: "Interest, vs last year", num: true, sort: (r) => r.trend?.year_percent, render: (r) => r.trend ? <span title={`${r.trend.measures}, through ${r.trend.through}`}>{r.trend.year_percent != null ? `${r.trend.year_percent > 0 ? "+" : ""}${pct(r.trend.year_percent, 0)}` : `${r.trend.points} points`} <span className="text-xs text-muted-foreground">{r.trend.measures.split(" ")[0]}</span></span> : "—" },
                  { key: "flag", label: "Flags", render: (r) => r.saturated ? <Tag tone="warn">Possibly saturated</Tag> : null },
                ]} />
            </Panel>
          )}</Async>
        </TabsContent>
        <TabsContent value="import" className="mt-4"><Import data={q.data} /></TabsContent>
        <TabsContent value="reviews" className="mt-4"><Reviews /></TabsContent>
      </Tabs>
      {open && <Keyword k={open} row={q.data?.keywords.find((x: Any) => x.keyword === open)} close={() => setOpen(null)} />}
    </Page>
  );
}

function Keyword({ k, row, close }: { k: string; row: Any; close: () => void }) {
  const t = useApi(`/research/trend?keyword=${encodeURIComponent(k)}`);
  const { act } = useAct();
  return (
    <Dialog open onOpenChange={(o) => !o && close()}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>{k}</DialogTitle></DialogHeader>
        {Object.entries(row?.metrics ?? {}).map(([name, m]: Any) => (
          <div key={name} className="rounded-lg border p-3">
            <div className="flex flex-wrap items-center gap-2 text-sm"><span className="font-medium">{human(name)}: {num(m.value, 2)} {m.unit}</span><Nature v={m.nature} /><Conf v={m.confidence} />
              <Button size="icon-xs" variant="ghost" className="ml-auto" aria-label={`Delete ${human(name)}`} onClick={() => act(`/research/observation/${m.id}`, { method: "DELETE" }, { ok: "Deleted" })}><Trash2 /></Button></div>
            <p className="mt-1 text-xs text-muted-foreground">{m.source_detail || m.source} {m.country && ` · ${m.country}`}{m.observed_on && ` · describes ${day(m.observed_on)}`} · retrieved {when(m.retrieved_at)}{m.expires_at && ` · deleted ${when(m.expires_at)} under its licence`}</p>
          </div>
        ))}
        {t.data?.series.length > 0 && (
          <div className="rounded-lg border p-3">
            <p className="mb-2 text-sm font-medium">{t.data.measures}{t.data.measures.startsWith("Google Trends") && ": relative, 0–100, not search volume"}</p>
            <Chart label="Trend" kind="area" height={200} data={t.data.series} x="period" fmt={(v) => num(v)} series={[{ key: "value", label: "Interest", color: 1 }]} />
            {t.data.seasonality ? <KV k="Peak month" v={`${new Date(2026, t.data.seasonality.peak_month - 1).toLocaleString("en", { month: "long" })} (${t.data.seasonality.peak_ratio}× average)`} /> : <p className="text-xs text-muted-foreground">About a year of data is needed for seasonality.</p>}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Import({ data }: { data: Any }) {
  const { act } = useAct();
  const [src, setSrc] = useState("erank"), [country, setCountry] = useState("US"), [busy, setBusy] = useState(false);
  const [m, setM] = useState({ keyword: "", metric: "search_volume", value: "", source_detail: "", nature: "observed", confidence: "medium", country: "US" });
  const [kw, setKw] = useState("");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Add a file" sub="Download it from eRank, Google Trends or Pinterest Trends, then drop it here.">
        <div className="space-y-3">
          <More label="How do I get this file?" open={false}><ul className="list-disc space-y-1.5 pl-4 text-sm"><li><span className="font-medium">eRank:</span> open Keyword Tool, search a phrase, then choose Export or Download CSV.</li><li><span className="font-medium">Google Trends:</span> search a phrase, set the period to 5 years, then use the download arrow on the chart.</li><li><span className="font-medium">Your own spreadsheet:</span> any CSV with a “Keyword” column and a “Searches” or “Competition” column.</li></ul></More>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Source"><Pick value={src} onChange={setSrc} options={Object.entries(data?.presets ?? { erank: { label: "eRank CSV export" } }).map(([k, v]: Any) => [k, v.label] as [string, string])} /></Field>
            <Field label="Country"><Input value={country} maxLength={8} onChange={(e) => setCountry(e.target.value.toUpperCase())} /></Field>
          </div>
          <FileDrop accept=".csv,text/csv" disabled={busy} label={busy ? "Importing…" : "Drop a CSV here or choose a file"} onFile={async (f) => {
            const form = new FormData();
            form.set("file", f); form.set("source", src); form.set("country", country);
            setBusy(true);
            await act("/research/import", { form }, { ok: "Imported" });
            setBusy(false);
          }} />
          <Tip>Numbers shown only as a limit, such as “&lt; 20”, are skipped rather than guessed.</Tip>
        </div>
      </Panel>
      <Panel title="Enter a verified figure">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Keyword" className="col-span-2"><Input value={m.keyword} onChange={(e) => setM({ ...m, keyword: e.target.value })} /></Field>
          <Field label="Metric"><Pick value={m.metric} onChange={(v) => setM({ ...m, metric: v })} options={data?.metrics ?? ["search_volume"]} /></Field>
          <Field label="Value"><Input inputMode="decimal" value={m.value} onChange={(e) => setM({ ...m, value: e.target.value })} /></Field>
          <Field label="Where does it come from?" className="col-span-2"><Input placeholder="For example: Etsy search results page, 24 Nov" value={m.source_detail} onChange={(e) => setM({ ...m, source_detail: e.target.value })} /></Field>
          <Field label="Nature"><Pick value={m.nature} onChange={(v) => setM({ ...m, nature: v })} options={["observed", "estimated"]} /></Field>
          <Field label="Confidence"><Pick value={m.confidence} onChange={(v) => setM({ ...m, confidence: v })} options={["low", "medium", "high"]} /></Field>
          <Go className="col-span-2" disabled={!m.keyword || !m.value || !m.source_detail} run={async () => { if (await act("/research/manual", { body: { ...m, value: Number(m.value) } }, { ok: "Saved" })) setM({ ...m, value: "" }); }}>Save figure</Go>
        </div>
      </Panel>
      <Panel title="Etsy search snapshot" sub="Uses your Etsy API key. Stores only totals and a price median, never competitors’ listings.">
        <div className="flex gap-2">
          <Input aria-label="Keywords" placeholder="Keywords, separated by commas" value={kw} onChange={(e) => setKw(e.target.value)} />
          <Go disabled={!kw.trim()} run={() => act("/research/etsy", { body: { keywords: kw.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 20) } }, { ok: "Snapshot saved" })}>Retrieve</Go>
        </div>
      </Panel>
      <Panel title="Recent imports" flush>
        {data?.imports.length ? (
          <ul className="divide-y">{data.imports.map((i: Any) => (
            <li key={i.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <span className="min-w-0 flex-1 truncate">{i.filename}</span><span className="text-xs text-muted-foreground">{human(i.source)} · {i.rows} rows, {i.skipped} skipped · {when(i.created_at)}</span>
              <Button size="icon-xs" variant="ghost" aria-label={`Delete ${i.filename}`} onClick={() => act(`/research/import/${i.id}`, { method: "DELETE" }, { ok: "Import removed", confirm: { title: "Delete this import?", message: "All figures from this file are removed.", confirm: "Delete", danger: true } })}><Trash2 /></Button>
            </li>))}</ul>
        ) : <Empty title="No imports yet" />}
      </Panel>
    </div>
  );
}

function Reviews() {
  const q = useApi("/research/documents");
  const { act } = useAct();
  const [f, setF] = useState({ topic: "", source: "", body: "" }), [ok, setOk] = useState(false);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Analyse reviews" sub="Paste reviews you are allowed to use, such as your own shop’s. The text is treated as untrusted data.">
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Topic"><Input value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} /></Field>
            <Field label="Source"><Input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} /></Field>
          </div>
          <Field label="Review text"><Textarea rows={8} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
          <Check checked={ok} onChange={setOk}>I am allowed to use this text</Check>
          <Go disabled={!ok || f.body.length < 20 || !f.topic || f.source.length < 3} run={async () => { if (await act("/research/documents", { body: f }, { ok: "Analysis finished" })) setF({ topic: "", source: "", body: "" }); }}>Analyse</Go>
        </div>
      </Panel>
      <Async q={q}>{(d) => d.length === 0 ? <Panel><Empty title="No analyses yet">Insights appear only when their quote is found in the text you supplied.</Empty></Panel> : (
        <div className="space-y-4">{d.map((x: Any) => (
          <Panel key={x.id} title={x.topic} sub={`${x.source} · ${when(x.created_at)}`} actions={<Nature v={x.analysis.simulated ? "simulated" : x.analysis.nature} />}>
            {!x.analysis.insights ? <p className="text-sm text-muted-foreground">Not analysed yet.</p> : (
              <div className="space-y-3 text-sm">
                {x.analysis.insights.map((i: Any, n: number) => <div key={n}><p className="font-medium">{i.need}</p><p className="text-muted-foreground">“{i.excerpt}”</p></div>)}
                {x.analysis.insights.length === 0 && <p className="text-muted-foreground">No supported insights.</p>}
                {x.analysis.personalization_ideas?.length > 0 && <p><span className="font-medium">Personalization ideas:</span> {x.analysis.personalization_ideas.join("; ")}</p>}
                {x.analysis.underserved_groups?.length > 0 && <p><span className="font-medium">Underserved groups:</span> {x.analysis.underserved_groups.join("; ")}</p>}
                {x.analysis.discarded_unsupported > 0 && <p className="text-xs text-muted-foreground">{x.analysis.discarded_unsupported} insight(s) discarded because the quote was not in your text.</p>}
              </div>
            )}
          </Panel>))}</div>
      )}</Async>
    </div>
  );
}
