"use client";

import { SectionStatus } from "@/components/v2";

import { useState } from "react";
import { Copy, Plus, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Async, Check, Empty, Field, Go, Page, Panel, Pick, Stat, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, day, human, pct } from "@/lib/api";

export default function Marketing() {
  const q = useApi("/campaigns");
  const [add, setAdd] = useState(false), [gen, setGen] = useState<Any | null>(null);
  return (
    <Page title="Marketing" sub="Organic first: Etsy SEO, Pinterest, Instagram and TikTok posts that show what the product really does. Content is prepared and approved here, then posted by you. No social network is connected, nothing is posted automatically, and paid advertising is not suggested before sales prove conversion." actions={<Button onClick={() => setAdd(true)}><Plus /> New campaign</Button>}>
      <Async q={q}>{(d) => (
        <div className="grid gap-4 xl:grid-cols-[1fr_280px]">
          <div className="space-y-4">
            {d.campaigns.length === 0 && <Panel><Empty title="No campaigns yet">Create one for a launch, season or promotion.</Empty></Panel>}
            {d.campaigns.map((c: Any) => (
              <Panel key={c.id} title={c.name} sub={`${human(c.kind)}${c.starts_on ? ` · ${day(c.starts_on)} to ${day(c.ends_on)}` : ""}`} actions={<Go size="sm" variant="outline" run={() => setGen(c)}><Sparkles /> Create content</Go>}>
                {c.items.length === 0 ? <p className="text-sm text-muted-foreground">No content yet.</p> : <div className="grid gap-3 md:grid-cols-2">{c.items.map((i: Any) => <Item key={i.id + i.updated_at} i={i} />)}</div>}
                <Metrics key={c.updated_at} c={c} />
              </Panel>))}
          </div>
          <Panel title="Seasonal calendar" sub="Prepare-by is 45 days before">
            <ul className="space-y-2.5 text-sm">{d.calendar.map((e: Any) => <li key={e.name + e.date} className="flex justify-between gap-2"><span><span className="font-medium">{e.name}</span><span className="block text-xs text-muted-foreground">Prepare by {day(e.prepare_by)}</span></span><span className="text-right text-xs text-muted-foreground">{day(e.date)}<br />{e.days_away} days</span></li>)}</ul>
          </Panel>
        </div>)}</Async>
      {add && <NewCampaign close={() => setAdd(false)} />}
      {gen && <Generate c={gen} channels={q.data?.channels ?? []} close={() => setGen(null)} />}
    <SectionStatus section="growth" />
    </Page>
  );
}

function Item({ i }: { i: Any }) {
  const { act } = useAct();
  const [f, setF] = useState({ title: i.title, body: i.body, scheduled_for: i.scheduled_for ?? "" });
  const dirty = f.title !== i.title || f.body !== i.body || f.scheduled_for !== (i.scheduled_for ?? "");
  const patch = (body: Any) => act(`/content/${i.id}`, { method: "PATCH", body });
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <div className="flex items-center justify-between"><Tag tone="info">{human(i.channel)}</Tag><Status v={i.status} /></div>
      <Input aria-label="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
      <Textarea aria-label="Text" rows={5} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
      {i.hashtags.length > 0 && <p className="text-xs text-muted-foreground">{i.hashtags.map((h: string) => `#${h}`).join(" ")}</p>}
      {i.warnings.map((w: string) => <p key={w} className="text-xs text-amber-800 dark:text-amber-300">{w}</p>)}
      <div className="flex flex-wrap items-center gap-2">
        <Input aria-label="Planned date" type="date" className="h-7 w-36 text-xs" value={f.scheduled_for} onChange={(e) => setF({ ...f, scheduled_for: e.target.value })} />
        {dirty ? <Go size="xs" run={() => patch({ ...f, scheduled_for: f.scheduled_for || null })}>Save</Go> : <>
          {i.status === "draft" && <Go size="xs" run={() => patch({ status: "approved" })}>Approve</Go>}
          {i.status === "approved" && <><Button size="xs" variant="outline" onClick={async () => { await navigator.clipboard.writeText(`${i.title}\n\n${i.body}\n\n${i.hashtags.map((h: string) => `#${h}`).join(" ")}`); toast.success("Copied"); }}><Copy /> Copy</Button><Go size="xs" variant="outline" run={() => patch({ status: "published_manually" })}>I published it</Go></>}
          {i.status !== "rejected" && i.status !== "published_manually" && <Go size="xs" variant="ghost" run={() => patch({ status: "rejected" })}>Reject</Go>}</>}
      </div>
    </div>
  );
}

const KEYS = ["impressions", "clicks", "saves", "orders", "revenue", "spend"];

function Metrics({ c }: { c: Any }) {
  const { act } = useAct();
  const [m, setM] = useState<Record<string, string>>(Object.fromEntries(KEYS.map((k) => [k, c.metrics[k]?.toString() ?? ""])));
  const p = c.performance;
  return (
    <details className="mt-4 border-t pt-3"><summary className="cursor-pointer text-sm font-medium">Performance {p.roas != null && <Tag>{p.roas}× return</Tag>}</summary>
      <div className="mt-3 grid grid-cols-3 gap-2 md:grid-cols-6">{KEYS.map((k) => <Field key={k} label={human(k)}><Input inputMode="decimal" value={m[k]} onChange={(e) => setM({ ...m, [k]: e.target.value })} /></Field>)}</div>
      <Go size="xs" className="mt-2" variant="outline" run={() => act(`/campaigns/${c.id}/metrics`, { method: "PUT", body: Object.fromEntries(Object.entries(m).filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)])) }, { ok: "Saved" })}>Save figures</Go>
      {p.nature !== "none" && <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4"><Stat label="Click rate" value={pct(p.ctr_percent)} /><Stat label="Conversion" value={pct(p.conversion_percent)} /><Stat label="Return on spend" value={p.roas != null ? `${p.roas}×` : "—"} /><Stat label="Cost per order" value={p.cost_per_order ?? "—"} /></div>}
    </details>
  );
}

function NewCampaign({ close }: { close: () => void }) {
  const { act } = useAct();
  const [f, setF] = useState({ name: "", kind: "launch", starts_on: "", ends_on: "", budget: "0", brief: "" });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return (
    <Dialog open onOpenChange={(x) => !x && close()}><DialogContent><DialogHeader><DialogTitle>New campaign</DialogTitle></DialogHeader>
      <div className="grid grid-cols-2 gap-3"><Field label="Name" className="col-span-2"><Input value={f.name} onChange={set("name")} /></Field><Field label="Type"><Pick value={f.kind} onChange={set("kind")} options={["launch", "seasonal", "discount", "evergreen"]} /></Field><Field label="Ad budget" hint="Limited by Automations"><Input inputMode="decimal" value={f.budget} onChange={set("budget")} /></Field><Field label="Starts"><Input type="date" value={f.starts_on} onChange={set("starts_on")} /></Field><Field label="Ends"><Input type="date" value={f.ends_on} onChange={set("ends_on")} /></Field><Field label="Brief" className="col-span-2"><Textarea rows={3} value={f.brief} onChange={set("brief")} /></Field></div>
      <Go disabled={f.name.length < 3} run={async () => { if (await act("/campaigns", { body: { ...f, budget: Number(f.budget || 0), starts_on: f.starts_on || null, ends_on: f.ends_on || null } }, { ok: "Campaign created" })) close(); }}>Create</Go>
    </DialogContent></Dialog>
  );
}

function Generate({ c, channels, close }: { c: Any; channels: string[]; close: () => void }) {
  const { act } = useAct();
  const products = useApi("/products");
  const [ch, setCh] = useState<string[]>(["pinterest"]), [ids, setIds] = useState<string[]>([]);
  const go = async (use_ai: boolean) => { close(); await act(`/campaigns/${c.id}/generate`, { body: { product_ids: ids, channels: ch, use_ai } }, { ok: "Content created" }); };
  return (
    <Dialog open onOpenChange={(x) => !x && close()}><DialogContent><DialogHeader><DialogTitle>Create content</DialogTitle></DialogHeader>
      <Field label="Channels"><div className="grid grid-cols-2 gap-2">{channels.map((k) => <Check key={k} checked={ch.includes(k)} onChange={(v) => setCh(v ? [...ch, k] : ch.filter((x) => x !== k))}>{human(k)}</Check>)}</div></Field>
      <div className="space-y-1.5"><p className="text-xs font-medium">Products</p><div className="max-h-48 space-y-2 overflow-auto rounded-lg border p-3">{(products.data ?? []).map((p: Any) => <Check key={p.id} checked={ids.includes(p.id)} onChange={(v) => setIds(v ? [...ids, p.id] : ids.filter((x) => x !== p.id))}>{p.name}</Check>)}{products.data?.length === 0 && <p className="text-sm text-muted-foreground">No products yet</p>}</div></div>
      <div className="flex gap-2"><Go disabled={!ids.length || !ch.length} run={() => go(true)}><Sparkles /> Write with AI</Go><Go variant="outline" disabled={!ids.length || !ch.length} run={() => go(false)}>From recorded facts</Go></div>
    </DialogContent></Dialog>
  );
}
