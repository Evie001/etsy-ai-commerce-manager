"use client";

import { useState } from "react";
import { Copy, Plus, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Async, Empty, Field, Go, Page, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Any, human, when } from "@/lib/api";
import { cn } from "@/lib/utils";

export default function CustomerService() {
  const q = useApi("/cases"), orders = useApi("/orders?limit=200");
  const { act } = useAct();
  const [sel, setSel] = useState<string | null>(null), [f, setF] = useState({ category: "general", customer_message: "", order_id: "" }), [add, setAdd] = useState(false);
  return (
    <Page title="Customer Service" sub="Etsy offers no messaging API, so replies are drafted here and you send them in Etsy. Drafts use recorded facts and are checked for invented details." actions={<Button onClick={() => setAdd(!add)}><Plus /> New case</Button>}>
      {add && (
        <Panel title="New case"><div className="grid gap-3 sm:grid-cols-2">
          <Field label="Category"><Pick value={f.category} onChange={(v) => setF({ ...f, category: v })} options={q.data?.categories ?? ["general"]} /></Field>
          <Field label="Order"><Pick value={f.order_id} onChange={(v) => setF({ ...f, order_id: v })} options={[["", "Not about an order"], ...((orders.data ?? []).map((o: Any) => [o.id, `${o.external_id}: ${o.items[0]?.title ?? ""}`.slice(0, 60)]) as [string, string][])]} /></Field>
          <Field label="Customer’s message" className="sm:col-span-2"><Textarea rows={4} value={f.customer_message} onChange={(e) => setF({ ...f, customer_message: e.target.value })} /></Field>
          <Go disabled={f.customer_message.length < 2} run={async () => { const r = await act("/cases", { body: { ...f, order_id: f.order_id || null } }, { ok: "Case created" }); if (r) { setSel(r.id); setAdd(false); setF({ ...f, customer_message: "" }); } }}>Create case</Go>
        </div></Panel>
      )}
      <Async q={q}>{(d) => d.cases.length === 0 ? <Panel><Empty title="No cases yet">Paste a customer’s message to prepare a reply.</Empty></Panel> : (
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <ul className="max-h-[70vh] space-y-2 overflow-y-auto">{d.cases.map((c: Any) => (
            <li key={c.id}><button onClick={() => setSel(c.id)} className={cn("w-full rounded-lg border bg-card p-3 text-left text-sm hover:border-foreground/25", (sel ?? d.cases[0].id) === c.id && "border-primary ring-2 ring-primary/20")}><span className="flex items-center justify-between gap-2"><span className="font-medium">{human(c.category)}</span><Status v={c.status} /></span><span className="mt-1 line-clamp-2 text-xs text-muted-foreground">{c.customer_message}</span><span className="mt-1 block text-[11px] text-muted-foreground">{c.order_number ? `Order ${c.order_number} · ` : ""}{when(c.created_at)}</span></button></li>))}</ul>
          <Case key={(d.cases.find((c: Any) => c.id === sel) ?? d.cases[0]).id + (d.cases.find((c: Any) => c.id === sel) ?? d.cases[0]).updated_at} c={d.cases.find((c: Any) => c.id === sel) ?? d.cases[0]} />
        </div>)}</Async>
    </Page>
  );
}

function Case({ c }: { c: Any }) {
  const { act } = useAct();
  const [draft, setDraft] = useState(c.draft);
  const dirty = draft !== c.draft;
  const patch = (body: Any, ok?: string) => act(`/cases/${c.id}`, { method: "PATCH", body }, { ok });
  return (
    <Panel title={human(c.category)} sub={c.order_number ? `Order ${c.order_number}` : undefined} actions={<><Go size="sm" variant="outline" run={() => act(`/cases/${c.id}/draft`, { body: { use_ai: true } }, { ok: "Draft ready" })}><Sparkles /> Draft with AI</Go><Go size="sm" variant="outline" run={() => act(`/cases/${c.id}/draft`, { body: { use_ai: false } }, { ok: "Draft ready" })}>Use template</Go></>}>
      <div className="space-y-3">
        <div className="rounded-lg bg-muted p-3 text-sm whitespace-pre-wrap">{c.customer_message}</div>
        {c.warnings.length > 0 && <ul className="space-y-1.5 rounded-lg border border-amber-600/40 bg-amber-500/10 p-3 text-sm">{c.warnings.map((w: string) => <li key={w}>{w}</li>)}</ul>}
        <Field label="Reply draft"><Textarea rows={10} value={draft} onChange={(e) => setDraft(e.target.value)} /></Field>
        <div className="flex flex-wrap items-center gap-2">
          {dirty && <Go size="sm" run={() => patch({ draft }, "Saved and checked")}>Save and check</Go>}
          {!dirty && c.status === "drafted" && <Go size="sm" run={() => patch({ status: "approved" }, "Approved")}>Approve</Go>}
          {c.status === "approved" && <><Button size="sm" onClick={async () => { await navigator.clipboard.writeText(draft); toast.success("Copied. Paste it into Etsy Messages"); }}><Copy /> Copy</Button><Go size="sm" variant="outline" run={() => patch({ status: "sent_manually" }, "Marked as sent")}>I sent this in Etsy</Go></>}
          {c.status !== "closed" && <Go size="sm" variant="ghost" run={() => patch({ status: "closed" })}>Close case</Go>}
          {c.origin && <Tag tone={c.origin === "simulated" ? "sim" : "mute"}>{c.origin === "ai" ? "AI draft" : human(c.origin)}</Tag>}
        </div>
        {c.facts_used.length > 0 && <p className="text-xs text-muted-foreground">Facts used: {c.facts_used.join(", ")}</p>}
      </div>
    </Panel>
  );
}
