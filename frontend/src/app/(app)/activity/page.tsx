"use client";

import { useState } from "react";
import { useAct } from "@/components/act";
import { Async, DataTable, Empty, Go, Page, Panel, Pick, Stat, Status, Tag, useApi, useTab } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any, human, money, num, when } from "@/lib/api";

export default function Activity() {
  const [tab, setTab] = useTab("audit");
  return (
    <Page title="Activity Logs" sub="Every decision, external action, background job and AI call.">
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList><TabsTrigger value="audit">Audit log</TabsTrigger><TabsTrigger value="jobs">Jobs</TabsTrigger><TabsTrigger value="ai">AI usage</TabsTrigger><TabsTrigger value="ops">External operations</TabsTrigger></TabsList>
        <TabsContent value="audit" className="mt-4"><Audit /></TabsContent><TabsContent value="jobs" className="mt-4"><Jobs /></TabsContent><TabsContent value="ai" className="mt-4"><Ai /></TabsContent><TabsContent value="ops" className="mt-4"><Ops /></TabsContent>
      </Tabs>
    </Page>
  );
}

function Audit() {
  const [cat, setCat] = useState(""), [out, setOut] = useState(""), [text, setText] = useState(""), [page, setPage] = useState(0);
  const q = useApi(`/audit?category=${cat}&outcome=${out}&q=${encodeURIComponent(text)}&limit=50&offset=${page * 50}`);
  return (
    <Panel flush>
      <div className="flex flex-wrap gap-2 border-b p-3"><Input aria-label="Search" className="w-60" placeholder="Search" value={text} onChange={(e) => { setText(e.target.value); setPage(0); }} /><Pick label="Category" className="w-44" value={cat} onChange={(v) => { setCat(v); setPage(0); }} options={[["", "All categories"], "auth", "settings", "credentials", "research", "opportunity", "product", "design", "mockup", "listing", "compliance", "etsy", "supplier", "order", "finance", "customer_service", "marketing", "analyst", "automation", "guard"]} /><Pick label="Outcome" className="w-36" value={out} onChange={setOut} options={[["", "Any outcome"], "ok", "blocked", "error"]} /></div>
      <Async q={q}>{(d) => d.rows.length === 0 ? <Empty title="No matching entries" /> : <><ul className="divide-y">{d.rows.map((r: Any) => <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 px-4 py-2 text-sm"><span className="w-32 shrink-0 text-xs text-muted-foreground tabular-nums">{when(r.created_at)}</span><Tag>{human(r.category)}</Tag><span className="font-medium">{human(r.action)}</span><span className="min-w-0 flex-1 text-muted-foreground">{r.summary}</span>{r.outcome !== "ok" && <Status v={r.outcome} />}<span className="text-xs text-muted-foreground">{r.actor}</span></li>)}</ul><div className="flex items-center justify-between border-t px-4 py-2 text-xs text-muted-foreground"><span>{d.total} entries</span><span className="flex gap-1"><Button size="xs" variant="outline" disabled={!page} onClick={() => setPage(page - 1)}>Newer</Button><Button size="xs" variant="outline" disabled={(page + 1) * 50 >= d.total} onClick={() => setPage(page + 1)}>Older</Button></span></div></>}</Async>
    </Panel>
  );
}

function Jobs() {
  const q = useApi("/jobs?limit=200", 4000);
  const { act } = useAct();
  return <Async q={q}>{(d) => <Panel flush><DataTable rows={d} search={(r) => `${r.kind} ${r.message}`} empty={<Empty title="No jobs yet" />} cols={[
    { key: "kind", label: "Job", render: (r) => <span className="font-medium">{human(r.kind)}</span> }, { key: "status", label: "Status", render: (r) => <Status v={r.status} /> }, { key: "progress", label: "Progress", num: true, render: (r) => `${r.progress}%` }, { key: "message", label: "Message", render: (r) => <details className="max-w-md"><summary className="line-clamp-2 cursor-pointer">{r.message || "—"}</summary><ul className="mt-1 text-xs text-muted-foreground">{r.log.map((l: Any, i: number) => <li key={i}>{when(l.at)}: {l.msg}</li>)}</ul></details> }, { key: "trigger", label: "Started by", render: (r) => human(r.trigger) }, { key: "created_at", label: "When", render: (r) => when(r.created_at) },
    { key: "x", label: "", render: (r) => ["queued", "running"].includes(r.status) && <Go size="xs" variant="outline" run={() => act(`/jobs/${r.id}/cancel`, { method: "POST" })}>Cancel</Go> }]} /></Panel>}</Async>;
}

function Ai() {
  const q = useApi("/ai"), c = useApi("/ai/calls?limit=300");
  return (
    <div className="space-y-4">
      <Async q={q} rows={1}>{(d) => <div className="grid grid-cols-2 gap-3 lg:grid-cols-4"><Stat label="Today" value={money(d.budget.today)} note={`of ${money(d.budget.daily_limit)}`} /><Stat label="This month" value={money(d.budget.month)} note={`of ${money(d.budget.monthly_limit)}`} /><Stat label="Calls in 30 days" value={num(d.by_agent.reduce((a: number, x: Any) => a + x.calls, 0))} /><Stat label="Answered from cache" value={num(d.cached)} note="No charge" /></div>}</Async>
      <Async q={c}>{(d) => <Panel title="Calls" flush><DataTable rows={d} search={(r) => `${r.agent} ${r.task} ${r.model}`} empty={<Empty title="No AI calls yet" />} cols={[
        { key: "created_at", label: "When", render: (r) => when(r.created_at) }, { key: "agent", label: "Agent", render: (r) => human(r.agent) }, { key: "task", label: "Task" }, { key: "model", label: "Model", render: (r) => `${r.provider}/${r.model}` }, { key: "input_tokens", label: "Input", num: true, render: (r) => num(r.input_tokens) }, { key: "output_tokens", label: "Output", num: true, render: (r) => num(r.output_tokens) }, { key: "cost_usd", label: "Cost", num: true, render: (r) => `$${Number(r.cost_usd).toFixed(4)}${r.cost_nature === "estimated" && Number(r.cost_usd) ? " est." : ""}` }, { key: "latency_ms", label: "Time", num: true, render: (r) => `${(r.latency_ms / 1000).toFixed(1)} s` }, { key: "status", label: "Status", render: (r) => <span title={r.error}><Status v={r.status === "cached" ? "done" : r.status} label={human(r.status)} /></span> }]} /></Panel>}</Async>
    </div>
  );
}

function Ops() {
  const q = useApi("/operations");
  const { act } = useAct();
  const [id, setId] = useState<Record<string, string>>({});
  return <Async q={q}>{(d) => <Panel title="External operations" sub="One row per side effect. Unconfirmed rows block a repeat until you state what really happened." flush>{d.length === 0 ? <Empty title="Nothing has left this application yet" /> : <ul className="divide-y">{d.map((o: Any) => <li key={o.id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm"><Status v={o.status} /><span className="font-medium">{human(o.action)}</span><code className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{o.key}</code><span className="text-xs text-muted-foreground">{when(o.created_at)}</span>{["pending", "unknown"].includes(o.status) && <span className="flex gap-2"><Input aria-label="Provider id" className="h-7 w-32" placeholder="Provider id" value={id[o.key] ?? ""} onChange={(e) => setId({ ...id, [o.key]: e.target.value })} /><Go size="sm" variant="outline" disabled={!id[o.key]} run={() => act("/operations/resolve", { body: { key: o.key, outcome: "done", provider_id: id[o.key] } })}>It happened</Go><Go size="sm" variant="outline" run={() => act("/operations/resolve", { body: { key: o.key, outcome: "failed" } }, { confirm: { title: "Certain it did not happen?", message: "The operation may be attempted again.", confirm: "It did not happen", danger: true } })}>It did not</Go></span>}</li>)}</ul>}</Panel>}</Async>;
}
