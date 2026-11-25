"use client";

import { useState } from "react";
import { Check as CheckIcon, Download, FileSearch, Plus, Send, ShieldCheck, Sparkles, Trash2, Upload } from "lucide-react";
import { useAct } from "@/components/act";
import { Help, More } from "@/components/friendly";
import { Async, Bar, Check, Empty, Field, Findings, Go, Nature, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, download, human, when } from "@/lib/api";
import { cn } from "@/lib/utils";

export function ListingTab({ p }: { p: Any }) {
  const { act } = useAct();
  const [sel, setSel] = useState<string | null>(null), [count, setCount] = useState("2"), [cmp, setCmp] = useState(false);
  const li = p.listings.find((x: Any) => x.id === sel) ?? p.listings.find((x: Any) => ["published", "etsy_draft", "approved"].includes(x.status)) ?? p.listings.at(-1);
  const gen = (use_ai: boolean) => act(`/products/${p.id}/listings/generate`, { body: { count: Number(count), use_ai } }, { ok: "Listing written" });
  return (
    <div className="space-y-4">
      <Panel title="Listing text" sub="Create a version, then change anything you like" actions={<><Pick label="How many" className="w-28" value={count} onChange={setCount} options={[["1", "1 version"], ["2", "2 versions"], ["3", "3 versions"], ["4", "4 versions"]]} /><Go size="sm" run={() => gen(true)}><Sparkles /> Write with AI</Go><Go size="sm" variant="outline" run={() => gen(false)}>Write from my details</Go>{p.listings.length > 1 && <Button size="sm" variant="ghost" aria-pressed={cmp} onClick={() => setCmp(!cmp)}>{cmp ? "Hide comparison" : "Compare"}</Button>}</>}>
        {!p.listings.length ? <Empty title="No listing yet">AI writes from your idea and details only. “Write from my details” is instant and needs no AI.</Empty> : cmp ? (
          <div className="grid gap-3 overflow-x-auto" style={{ gridTemplateColumns: `repeat(${Math.min(4, p.listings.length)}, minmax(240px, 1fr))` }}>
            {p.listings.slice(-4).map((x: Any) => (
              <div key={x.id} className="space-y-2 rounded-lg border p-3 text-sm">
                <div className="flex items-center justify-between"><span className="font-semibold">Version {x.variant}</span><span className="tabular-nums">{x.quality.score}/100</span></div>
                <p className="font-medium">{x.title}</p><p className="line-clamp-6 text-xs text-muted-foreground">{x.description}</p>
                <div className="flex flex-wrap gap-1">{x.tags.map((t: string) => <Tag key={t}>{t}</Tag>)}</div>
                {Object.values(x.quality.parts ?? {}).map((q: Any) => <div key={q.label} className="text-xs"><div className="flex justify-between"><span>{q.label}</span><span>{q.score ?? "—"}</span></div><Bar v={q.score} /></div>)}
                <Button size="xs" variant="outline" onClick={() => { setSel(x.id); setCmp(false); }}>Open</Button>
              </div>))}
          </div>
        ) : (
          <div className="flex gap-2 overflow-x-auto">{p.listings.map((x: Any) => (
            <button key={x.id} aria-pressed={x.id === li.id} onClick={() => setSel(x.id)} className={cn("w-56 shrink-0 rounded-lg border p-2.5 text-left text-xs", x.id === li.id && "border-primary ring-2 ring-primary/25")}>
              <span className="flex items-center justify-between gap-2"><span className="font-semibold">Version {x.variant}</span><Status v={x.status} /></span><span className="mt-1 line-clamp-2 text-muted-foreground">{x.title}</span><span className="mt-1.5 flex items-center gap-2"><Bar v={x.quality.score} /><span className="tabular-nums">{x.quality.score}</span></span>
            </button>))}</div>
        )}
      </Panel>
      {li && <Editor key={li.id + li.updated_at} li={li} p={p} />}
    </div>
  );
}

function Editor({ li, p }: { li: Any; p: Any }) {
  const { act } = useAct();
  const [f, setF] = useState<Any>({ title: li.title, description: li.description, tags: li.tags.join(", "), materials: li.materials.join(", "), price: li.price ?? "", quantity: li.quantity, taxonomy_id: li.taxonomy_id ?? "", category: li.category, who_made: li.who_made, when_made: li.when_made, shipping_info: li.shipping_info, ai_disclosure: li.ai_disclosure, faqs: li.faqs, partner: li.production_partner.name ?? "", about: li.production_partner.about ?? "", var_name: li.variations[0]?.name ?? "", var_values: (li.variations[0]?.values ?? []).map((v: Any) => (v.price ? `${v.value}=${v.price}` : v.value)).join(", ") });
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  const locked = ["published", "etsy_draft"].includes(li.status);
  const list = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);
  const tags = list(f.tags);
  const save = () => act(`/listings/${li.id}`, { method: "PATCH", body: {
    title: f.title, description: f.description, tags, materials: list(f.materials), price: f.price ? Number(f.price) : undefined, quantity: Number(f.quantity), taxonomy_id: f.taxonomy_id ? Number(f.taxonomy_id) : null, category: f.category, who_made: f.who_made, when_made: f.when_made, shipping_info: f.shipping_info, faqs: f.faqs.filter((x: Any) => x.q && x.a),
    ai_disclosure: f.ai_disclosure, production_partner: f.partner ? { name: f.partner, about: f.about } : {},
    variations: f.var_name && f.var_values ? [{ name: f.var_name, values: list(f.var_values).map((x) => { const [value, price] = x.split("="); return price ? { value: value.trim(), price: Number(price) } : { value: value.trim() }; }) }] : [],
  } }, { ok: "Saved" });
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
      <Panel title={<span className="inline-flex items-center gap-2">Version {li.variant} <Status v={li.status} />{li.simulated && <Nature v="simulated" />}<Tag>{li.origin === "ai" ? "AI draft" : li.origin === "template" ? "From your details" : "Manual"}</Tag></span>} actions={!locked && <Go size="sm" run={save}>Save changes</Go>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Title" hint={<span className={f.title.length > 140 ? "text-destructive" : ""}>{f.title.length} of 140</span>} className="sm:col-span-2"><Textarea rows={2} value={f.title} onChange={set("title")} /></Field>
          <Field label="Description" className="sm:col-span-2"><Textarea rows={12} value={f.description} onChange={set("description")} /></Field>
          <Field label="Tags" hint={<>{tags.length} of 13. {tags.filter((t) => t.length > 20).map((t) => <span key={t} className="text-destructive">“{t}” is too long. </span>)}</>} className="sm:col-span-2"><Textarea rows={2} value={f.tags} onChange={set("tags")} /></Field>
          <Field label={`Price (${li.currency})`}><Input inputMode="decimal" value={f.price} onChange={set("price")} /></Field>
          <Field label="Quantity"><Input type="number" value={f.quantity} onChange={set("quantity")} /></Field>
          <Category value={f.taxonomy_id} text={f.category} onPick={(id, path) => setF({ ...f, taxonomy_id: id, category: path })} onId={set("taxonomy_id")} />
          <More label="More details (variations, partner, materials)" className="sm:col-span-2"><div className="grid gap-3 pt-1 sm:grid-cols-2"><Field label="Materials" hint="Only what the supplier confirms"><Input value={f.materials} onChange={set("materials")} /></Field>
          <Field label="Who made it"><Pick value={f.who_made} onChange={set("who_made")} options={[["i_did", "I did"], ["collective", "A member of my shop"], ["someone_else", "Another company or person"]]} /></Field>
          <Field label="When made"><Pick value={f.when_made} onChange={set("when_made")} options={[["made_to_order", "Made to order"], ["2020_2026", "2020–2026"]]} /></Field>
          {p.business_model !== "digital" && <><Field label="Variation name" hint="For example: Size"><Input value={f.var_name} onChange={set("var_name")} /></Field><Field label="Variation values" hint="S, M, L=27.00 (optional price)"><Input value={f.var_values} onChange={set("var_values")} /></Field>
            <Field label="Production partner"><Input value={f.partner} onChange={set("partner")} /></Field><Field label="About the partner"><Input value={f.about} onChange={set("about")} /></Field></>}
          <Field label="Shipping note" className="sm:col-span-2"><Input value={f.shipping_info} onChange={set("shipping_info")} /></Field></div></More>
          {li.ai_disclosure && <Field label="AI disclosure" hint={f.ai_disclosure ? "Required because AI was used. You may reword it but not remove it." : "No AI use recorded for this product."} className="sm:col-span-2"><Textarea rows={2} value={f.ai_disclosure} onChange={set("ai_disclosure")} /></Field>}
          <div className="space-y-2 sm:col-span-2">
            <div className="flex items-center justify-between"><span className="text-xs font-medium">Frequently asked questions</span><Button size="xs" variant="ghost" onClick={() => setF({ ...f, faqs: [...f.faqs, { q: "", a: "" }] })}><Plus /> Add</Button></div>
            {f.faqs.map((x: Any, i: number) => <div key={i} className="grid grid-cols-[1fr_auto] gap-2"><div className="space-y-1"><Input aria-label="Question" value={x.q} placeholder="Question" onChange={(e) => setF({ ...f, faqs: f.faqs.map((y: Any, j: number) => (j === i ? { ...y, q: e.target.value } : y)) })} /><Input aria-label="Answer" value={x.a} placeholder="Answer" onChange={(e) => setF({ ...f, faqs: f.faqs.map((y: Any, j: number) => (j === i ? { ...y, a: e.target.value } : y)) })} /></div><Button size="icon" variant="ghost" aria-label="Remove question" onClick={() => setF({ ...f, faqs: f.faqs.filter((_: Any, j: number) => j !== i) })}><Trash2 /></Button></div>)}
          </div>
        </div>
      </Panel>
      <div className="space-y-4">
        <Release li={li} p={p} />
        <More label={`Listing quality: ${li.quality.score ?? "—"} of 100`}>
          <p className="mb-3 text-xs text-muted-foreground">Our own guide to a complete listing, not an Etsy ranking. Improve the shortest bars first.</p>
          <div className="space-y-2.5">{Object.entries(li.quality.parts ?? {}).map(([k, q]: Any) => <div key={k} className="text-xs"><div className="flex justify-between"><span className="font-medium">{q.label}</span><span className="tabular-nums">{q.score ?? "no data"}</span></div><Bar v={q.score} /><p className="mt-0.5 text-muted-foreground">{q.note}</p></div>)}</div>
        </More>
        {li.validation.length > 0 && p.compliance?.listing_id !== li.id && <Panel title="Quick checks"><Findings items={li.validation} /></Panel>}
      </div>
    </div>
  );
}

function Category({ value, text, onPick, onId }: { value: Any; text: string; onPick: (id: number, path: string) => void; onId: (e: Any) => void }) {
  const [q, setQ] = useState(""), [go, setGo] = useState("");
  const r = useApi(go ? `/taxonomy?q=${encodeURIComponent(go)}` : null);
  return (
    <Field label="Etsy category" hint={text ? `Suggested: ${text}` : "Search and pick one"}>
      <div className="flex gap-2"><Input className="w-24" inputMode="numeric" value={value} onChange={onId} /><Input placeholder="Search categories" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setGo(q); } }} /><Button type="button" variant="outline" size="icon" aria-label="Search" onClick={() => setGo(q)}><FileSearch /></Button></div>
      {r.error && <span className="text-xs text-destructive">{r.error.message}</span>}
      {r.data && <span className="mt-1 block max-h-36 overflow-auto rounded-lg border">{r.data.map((x: Any) => <button type="button" key={x.id} className="block w-full px-2 py-1 text-left text-xs hover:bg-muted" onClick={() => { onPick(x.id, x.path); setGo(""); }}>{x.path}</button>)}</span>}
    </Field>
  );
}

function Release({ li, p }: { li: Any; p: Any }) {
  const { act } = useAct();
  const [ai, setAi] = useState(false), [show, setShow] = useState(false);
  const rep = p.compliance?.listing_id === li.id ? p.compliance : null;
  const pre = useApi(["approved", "etsy_draft"].includes(li.status) ? `/listings/${li.id}/preflight` : null);
  return (
    <Panel title={<span className="inline-flex items-center gap-1.5">Check, approve and send <Help text="1. Check Etsy's rules. 2. Approve. 3. Create a private draft on Etsy. 4. Publish. You can stop after any step." /></span>}>
      <div className="space-y-3 text-sm">
        {rep ? <>
          <div className="flex flex-wrap items-center gap-2"><Status v={rep.verdict} label={rep.verdict === "pass" ? "No problems found" : rep.verdict === "review" ? "A few things to check" : "Some things must be fixed"} />{!rep.current && <Tag tone="warn">Outdated: product changed</Tag>}<span className="text-xs text-muted-foreground">{when(rep.created_at)}</span></div>
          <Findings items={rep.findings} />
        </> : <p className="text-muted-foreground">Not checked yet. Start here.</p>}
        <p className="text-xs text-muted-foreground">{p.disclaimer}</p>
        <Check checked={ai} onChange={setAi}>Add an AI second opinion</Check>
        <div className="flex flex-wrap gap-2">
          <Go size="sm" variant="outline" run={() => act(`/listings/${li.id}/review`, { body: { use_ai: ai } })}><ShieldCheck /> Check Etsy’s rules</Go>
          {["draft", "rejected"].includes(li.status) && <Go size="sm" run={() => act(`/listings/${li.id}/approve`, { body: {} }, { ok: "Approved" })}><CheckIcon /> Approve</Go>}
          {["draft", "approved"].includes(li.status) && <Go size="sm" variant="ghost" run={() => act(`/listings/${li.id}/reject`, { method: "POST" })}>Reject</Go>}
          <Go size="sm" variant="outline" run={() => download(`/listings/${li.id}/export`, `${p.sku}.zip`)}><Download /> Download everything</Go>
        </div>
        {li.approved_at && <p className="text-xs text-muted-foreground">Approved by {li.approved_by}, {when(li.approved_at)}</p>}
        {["approved", "etsy_draft"].includes(li.status) && (
          <div className="space-y-2 border-t pt-3">
            <Async q={pre} rows={1}>{(d) => <>
              {d.environment === "simulation" ? <p className="text-xs text-muted-foreground">Practice: nothing is sent to Etsy.</p> : d.problems.length > 0 && <Findings items={d.problems.map((m: string) => ({ severity: "block", message: m }))} />}
              <button className="text-xs font-medium underline" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"} what would be sent</button>
              {show && <pre className="max-h-60 overflow-auto rounded-lg bg-muted p-2 text-[11px]">{d.payload}</pre>}
            </>}</Async>
            {li.status === "approved" && <Go size="sm" run={() => act(`/listings/${li.id}/etsy-draft`, { method: "POST" }, { ok: "Etsy draft created" })}><Upload /> Create {p.environment === "simulation" ? "practice " : ""}Etsy draft</Go>}
            {li.status === "etsy_draft" && <Go size="sm" variant="destructive" run={() => act(`/listings/${li.id}/publish`, { body: {} }, { ok: "Published" })}><Send /> Publish</Go>}
          </div>
        )}
        {li.etsy_listing_id && <p className="text-xs text-muted-foreground">Etsy listing {li.etsy_listing_id} · {human(li.status)}</p>}
        {["etsy_draft", "published"].includes(li.status) && <PriceChange li={li} />}
      </div>
    </Panel>
  );
}

function PriceChange({ li }: { li: Any }) {
  const { act } = useAct();
  const [v, setV] = useState("");
  return <div className="flex gap-2 border-t pt-3"><Input aria-label="New price" className="w-28" inputMode="decimal" placeholder={String(li.price)} value={v} onChange={(e) => setV(e.target.value)} /><Go size="sm" variant="outline" disabled={!Number(v)} run={async () => { if (await act(`/listings/${li.id}/price`, { body: { price: Number(v) } }, { ok: "Price updated", confirm: { title: "Change the price?", message: `${li.price} → ${v} ${li.currency}`, confirm: "Change price" } })) setV(""); }}>Change price</Go></div>;
}
