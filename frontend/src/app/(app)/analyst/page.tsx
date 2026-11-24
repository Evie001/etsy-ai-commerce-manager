"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ChartLine, Sparkles } from "lucide-react";
import { useAct } from "@/components/act";
import { Async, Conf, DataTable, Empty, Field, Go, Nature, Page, Panel, Pick, Status, Tag, useApi, useTab } from "@/components/kit";
import { useMe } from "@/components/shell";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any, human, isoDay, money, num, pct, when } from "@/lib/api";

export default function Analyst() {
  const me = useMe();
  const [st, setSt] = useState("open"), [tab, setTab] = useTab("recs");
  const q = useApi(`/analyst?status=${st}`);
  const { act } = useAct();
  const router = useRouter();
  return (
    <Page title="AI Business Analyst" sub="Rules evaluate your recorded data; AI can add a second opinion, capped at medium confidence. Nothing is changed without you." actions={<><Go variant="outline" run={() => act("/analyst/run", { body: { use_ai: true } }, { ok: "Analysis finished" })}><Sparkles /> Analyse with AI</Go><Go run={() => act("/analyst/run", { body: {} }, { ok: "Analysis finished" })}><ChartLine /> Analyse</Go></>}>
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList><TabsTrigger value="recs">Recommendations</TabsTrigger><TabsTrigger value="perf">Product performance</TabsTrigger><TabsTrigger value="visits">Enter visits</TabsTrigger></TabsList>
        <TabsContent value="recs" className="mt-4 space-y-3">
          <Pick label="Status" className="w-40" value={st} onChange={setSt} options={["open", "accepted", "dismissed", "done"]} />
          <Async q={q}>{(d) => d.recommendations.length === 0 ? <Panel><Empty title="No recommendations here">The analyst only speaks up when recorded data supports it.</Empty></Panel> : (
            <div className="grid gap-4 lg:grid-cols-2">{d.recommendations.map((r: Any) => (
              <Panel key={r.id} title={r.title} actions={<><Conf v={r.confidence} /><Tag tone={r.origin === "ai" ? "info" : "mute"}>{r.origin === "ai" ? "AI opinion" : "Rule"}</Tag><Nature v={r.environment === "simulation" ? "simulated" : undefined} /></>}>
                <dl className="space-y-2.5 text-sm">
                  <div><dt className="text-xs font-medium text-muted-foreground">Supporting data</dt><dd className="mt-1 flex flex-wrap gap-1.5">{Object.entries(r.supporting_data).flatMap(([k, v]) => Array.isArray(v) ? v.map((x) => <Tag key={String(x)}>{String(x)}</Tag>) : [<Tag key={k}>{human(k)}: {typeof v === "number" ? num(v, 2) : String(v)}</Tag>])}</dd></div>
                  {[["Reasoning", r.reasoning], ["Expected benefit", r.expected_benefit], ["Risks", r.risks], ["Recommended action", r.action]].map(([k, v]) => <div key={k}><dt className="text-xs font-medium text-muted-foreground">{k}</dt><dd>{v}</dd></div>)}
                </dl>
                <div className="mt-3 flex flex-wrap gap-2 border-t pt-3">{r.status === "open" ? <><Go size="sm" run={() => act(`/recommendations/${r.id}?status=accepted`, { method: "POST" }, { ok: "Accepted. Carry it out when ready" })}>Accept</Go><Go size="sm" variant="outline" run={() => act(`/recommendations/${r.id}?status=dismissed`, { method: "POST" })}>Dismiss</Go></> : <Status v={r.status} />}{r.product_id && <Go size="sm" variant="ghost" run={() => router.push(`/products/${r.product_id}?tab=costs`)}>Open product</Go>}<span className="ml-auto self-center text-xs text-muted-foreground">{when(r.created_at)}</span></div>
              </Panel>))}</div>)}</Async>
        </TabsContent>
        <TabsContent value="perf" className="mt-4"><Async q={q}>{(d) => <Panel title="Last 30 days" flush><DataTable rows={d.performance} search={(r) => r.name} onRow={(r) => router.push(`/products/${r.id}`)} empty={<Empty title="No products yet" />} cols={[
          { key: "name", label: "Product", render: (r) => <span className="font-medium">{r.name}</span> }, { key: "stage", label: "Stage", render: (r) => <Status v={r.stage} /> }, { key: "units", label: "Units", num: true }, { key: "revenue", label: "Revenue", num: true, render: (r) => money(r.revenue, me.currency) }, { key: "profit", label: "Profit", num: true, render: (r) => money(r.profit, me.currency) }, { key: "margin", label: "Margin", num: true, render: (r) => pct(r.margin) }, { key: "visits", label: "Visits", num: true, render: (r) => num(r.visits) }, { key: "conversion", label: "Conversion", num: true, render: (r) => pct(r.conversion, 2) }]} /></Panel>}</Async></TabsContent>
        <TabsContent value="visits" className="mt-4"><Visits products={q.data?.performance ?? []} /></TabsContent>
      </Tabs>
    </Page>
  );
}

function Visits({ products }: { products: Any[] }) {
  const { act } = useAct();
  const [f, setF] = useState({ product_id: "", day: isoDay(new Date()), visits: "", favorites: "" });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <Panel title="Daily visits" sub="Etsy’s API has no visits endpoint. Copy the figure from Shop Manager > Stats." className="max-w-xl"><div className="grid grid-cols-2 gap-3">
      <Field label="Product" className="col-span-2"><Pick value={f.product_id} onChange={set("product_id")} options={[["", "Choose a product"], ...(products.map((p) => [p.id, p.name]) as [string, string][])]} /></Field><Field label="Day"><Input type="date" value={f.day} onChange={set("day")} /></Field><Field label="Visits"><Input inputMode="numeric" value={f.visits} onChange={set("visits")} /></Field><Field label="Favourites"><Input inputMode="numeric" value={f.favorites} onChange={set("favorites")} /></Field>
      <Go className="col-span-2" disabled={!f.product_id || f.visits === ""} run={async () => { if (await act("/stats", { method: "PUT", body: { ...f, visits: Number(f.visits), favorites: Number(f.favorites || 0) } }, { ok: "Saved" })) setF({ ...f, visits: "", favorites: "" }); }}>Save</Go>
    </div></Panel>
  );
}
