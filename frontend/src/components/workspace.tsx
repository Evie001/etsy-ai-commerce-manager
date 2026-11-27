"use client";

/** Simple Mode product workspace: Product Information, Image Prompts, Upload Images & Files, Preview & Publish (+ Marketing). */
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, CheckCircle2, Circle, ExternalLink, FileDown, ImageUp, Loader2, PartyPopper, Rocket, Trash2, Upload, Wand2 } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Artwork } from "@/components/artwork";
import { Async, Check, Field, Go, Img, KV, Nature, Page, Panel, Tag, useApi, useTab } from "@/components/kit";
import { CopyButton, Progress, READY_TONE, Readiness } from "@/components/simple";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Any, money, num, pct } from "@/lib/api";
import { cn } from "@/lib/utils";

const ROLES: [string, string][] = [["artwork", "Production artwork"], ["main", "Main listing image"], ["mockup", "Product mockup"], ["lifestyle", "Lifestyle picture"], ["closeup", "Close-up"],
  ["feature", "Feature picture"], ["contents", "What is included"], ["personalization", "Personalization example"], ["variation", "Colour or option preview"], ["size_guide", "Size guide"],
  ["social", "Social media picture"], ["file", "File buyers download"], ["ignore", "Do not use"]];

export function SimpleWorkspace({ id }: { id: string }) {
  const q = useApi(`/simple/products/${id}`, (d: Any) => (d?.prepare?.running || d?.publish?.running ? 2000 : 0));
  return <Async q={q}>{(w) => <Workspace w={w} />}</Async>;
}

function Workspace({ w }: { w: Any }) {
  const p = w.product;
  const r = w.readiness;
  const [tab, setTab] = useTab(w.phase === "images" ? "prompts" : w.phase === "review" || w.phase === "published" ? "publish" : "info");
  const fix = useFix(p.id, setTab);
  const published = w.publish?.status === "succeeded" || p.stage === "published";
  return (
    <Page title={p.name} sub={<span className="inline-flex flex-wrap items-center gap-2">{w.type_label}<Tag tone={p.environment === "live" ? "good" : "sim"}>{p.environment === "live" ? "Real shop" : "Practice"}</Tag>
      <Tag tone={published ? "good" : READY_TONE[r.status]}>{published ? "Published" : r.label}</Tag><Link href={`/products/${p.id}?view=advanced`} className="text-xs underline-offset-2 hover:underline">Advanced view</Link></span>}
      actions={<Link href="/products" className={buttonVariants({ variant: "ghost", size: "sm" })}>← All products</Link>}>
      {w.prepare?.running && <Progress wf={w.prepare} title="Preparing your product" />}
      {!w.prepare?.running && ["failed", "blocked"].includes(w.prepare?.status) && <Progress wf={w.prepare} title="Preparation stopped" />}
      {w.publish && (w.publish.running || w.publish.status !== "succeeded") && <Progress wf={w.publish} title="Publishing to Etsy" />}
      <Overview w={w} published={published} go={setTab} fix={fix} />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <div className="overflow-x-auto"><TabsList>
          <TabsTrigger value="info">1. Details</TabsTrigger>
          <TabsTrigger value="prompts">2. Picture prompts</TabsTrigger>
          <TabsTrigger value="upload">3. Pictures & files</TabsTrigger>
          <TabsTrigger value="publish">4. Listing preview</TabsTrigger>
          <TabsTrigger value="marketing">Marketing</TabsTrigger>
        </TabsList></div>
        <TabsContent value="info" className="mt-4"><Info w={w} /></TabsContent>
        <TabsContent value="prompts" className="mt-4"><Prompts w={w} go={setTab} /></TabsContent>
        <TabsContent value="upload" className="mt-4"><Uploads w={w} go={setTab} /></TabsContent>
        <TabsContent value="publish" className="mt-4"><Publish w={w} fix={fix} /></TabsContent>
        <TabsContent value="marketing" className="mt-4"><Marketing w={w} /></TabsContent>
      </Tabs>
    </Page>
  );
}

/** The product's own picture and the one next step, so the seller recognises the product and knows what to do. */
function Overview({ w, published, go, fix }: { w: Any; published: boolean; go: (t: string) => void; fix: (f: Any) => void }) {
  const p = w.product, imgs: Any[] = w.images ?? [];
  const ok = imgs.filter((i) => i.status === "approved");
  const pic = ok.find((i) => i.kind === "main") ?? ok.find((i) => i.kind === "artwork") ?? ok[0] ?? imgs.find((i) => i.kind !== "file") ?? null;
  const missing = (w.readiness?.items ?? []).find((i: Any) => i.status === "action" || i.status === "blocked");
  const next: [string, string, string] = published ? ["publish", "Open listing preview", "Published. Check how the listing looks and follow its results."]
    : w.phase === "preparing" ? ["info", "See the details", "The listing, picture prompts and files are being prepared for you."]
    : w.phase === "images" ? ["prompts", "Add pictures", "Copy the picture prompts into ChatGPT, then upload the pictures it makes."]
    : ["publish", "Open listing preview", "Check how it will look on Etsy and confirm when you are ready."];
  return (
    <section aria-label="Product overview" className="grid gap-5 rounded-2xl border bg-card p-4 sm:grid-cols-[minmax(0,16rem)_1fr]">
      <Artwork id={pic?.asset_id} type={p.product_type} label={pic ? undefined : "No picture yet"} alt={pic ? `${p.name}: ${pic.kind}` : ""} size="lg" />
      <div className="flex min-w-0 flex-col justify-center gap-2">
        <p className="text-xs font-medium tracking-wide text-primary uppercase">Next step</p>
        {missing && !published && missing.fix ? <>
          <p className="font-display text-xl font-semibold">{missing.label}</p>
          <p className="text-sm text-muted-foreground">{missing.message}</p>
          <div className="flex flex-wrap items-center gap-3 pt-1"><Button onClick={() => fix(missing.fix)}>{missing.fix.label}</Button>
            <button className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline" onClick={() => go("publish")}>See all checks</button></div>
        </> : <>
          <p className="font-display text-xl font-semibold">{next[1]}</p>
          <p className="text-sm text-muted-foreground">{missing && !published ? <><span className="font-medium text-foreground">Still needed: </span>{missing.message}</> : next[2]}</p>
          <div className="pt-1"><Button onClick={() => go(next[0])}>{next[1]}</Button></div>
        </>}
      </div>
    </section>
  );
}

function useFix(pid: string, go: (t: string) => void) {
  const { act } = useAct();
  const router = useRouter();
  return async (f: Any) => {
    if (!f) return;
    if (f.tab) return go(f.tab);
    if (f.href) return router.push(f.href);
    if (f.action === "supplier_ref") {
      const v = window.prompt("Product or sync variant id shown by the supplier");
      if (v) await act(`/simple/products/${pid}/fix`, { body: { action: "supplier_ref", product_id_at_supplier: v } }, { ok: "Saved" });
      return;
    }
    if (f.action === "prepare") return act(`/simple/products/${pid}/prepare`, { body: {} }, { ok: "Preparing" });
    await act(`/simple/products/${pid}/fix`, { body: { action: f.action, price: f.price, version_id: f.version_id } }, { ok: "Done" });
  };
}

// ---- A. information ------------------------------------------------------------------------------
function Info({ w }: { w: Any }) {
  const { act } = useAct();
  const p = w.product, li = w.listing, pr = w.pricing, c = pr?.current;
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ title: li?.title ?? "", description: li?.description ?? "", tags: (li?.tags ?? []).join(", "), price: p.price ?? "" });
  const save = () => act(`/simple/products/${p.id}`, { method: "PATCH", body: { title: f.title, description: f.description, tags: f.tags.split(",").map((t: string) => t.trim()).filter(Boolean), price: f.price || undefined } }, { ok: "Saved. Checks updated." }).then((x) => x && setEdit(false));
  const m = (v: Any) => money(v, p.currency);
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="space-y-4 lg:col-span-2">
        <Panel title="Listing" sub={li ? (li.origin === "ai" ? "Written by AI from your facts" : "Written from your facts") : "Being written"} actions={li && li.status !== "published" && (edit ? <><Button size="sm" variant="ghost" onClick={() => setEdit(false)}>Cancel</Button><Go size="sm" run={save}>Save</Go></> : <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>)}>
          {!li ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Writing the title, description and tags…</p> : edit ? (
            <div className="space-y-3">
              <Field label={`Title (${f.title.length}/140)`}><Input value={f.title} maxLength={140} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
              <Field label="Description"><Textarea rows={10} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
              <Field label="Tags (comma separated, up to 13)"><Input value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></Field>
              <Field label={`Price (${p.currency})`}><Input type="number" step="0.01" min="0.2" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} className="w-40" /></Field>
            </div>
          ) : (
            <div className="space-y-3 text-sm">
              <p className="text-base font-medium text-pretty">{li.title}</p>
              <p className="whitespace-pre-wrap text-muted-foreground">{li.description}</p>
              <div className="flex flex-wrap gap-1.5">{li.tags.map((t: string) => <Tag key={t}>{t}</Tag>)}</div>
              {li.faqs?.length > 0 && <More label={`Frequently asked questions (${li.faqs.length})`}><dl className="space-y-2">{li.faqs.map((x: Any) => <div key={x.q}><dt className="font-medium">{x.q}</dt><dd className="text-muted-foreground">{x.a}</dd></div>)}</dl></More>}
              <More label="Category, materials, shipping and disclosures">
                <div className="grid gap-x-6 sm:grid-cols-2">
                  <KV k="Category" v={li.category || "—"} /><KV k="Etsy category id" v={li.taxonomy_id ?? "Chosen when Etsy is connected"} />
                  <KV k="Materials" v={li.materials?.length ? li.materials.join(", ") : "Only added when the supplier confirms them"} /><KV k="Type" v={li.listing_type === "download" ? "Digital download" : "Physical, made to order"} />
                  <KV k="Quantity" v={li.quantity} /><KV k="Shipping" v={li.shipping_info || "From your Etsy shipping profile"} />
                  <KV k="Production partner" v={li.production_partner?.name || "—"} /><KV k="Personalization" v={li.personalization?.length ? li.personalization.map((x: Any) => x.question_text).join("; ") : "None"} />
                </div>
                {li.ai_disclosure && <p className="mt-2 rounded-lg bg-muted p-2 text-xs"><span className="font-medium">AI disclosure: </span>{li.ai_disclosure}</p>}
              </More>
            </div>
          )}
        </Panel>
        <Panel title="Product" sub="Prepared from the idea and its research">
          <div className="space-y-2 text-sm">
            <KV k="Concept" v={p.meta.concept || "—"} /><KV k="For" v={p.meta.audience || "—"} /><KV k="Positioning" v={p.meta.positioning || "—"} />
            {p.meta.specs && <KV k="Specifications" v={Object.entries(p.meta.specs).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v === true ? "yes" : v === false ? "no" : v}`).join(" · ")} />}
            {p.personalization?.length > 0 && <KV k="Personalization" v={`${p.personalization[0].question_text}${p.meta.personalization_suggested ? " (suggested because the idea is personalised; change it in Advanced view)" : ""}`} />}
          </div>
          {w.evidence?.length > 0 && <More label="Market evidence behind this product"><ul className="space-y-1 text-xs">{w.evidence.map((e: Any) => <li key={e.id}><span className="font-medium">{e.keyword}</span>: {e.metric.replaceAll("_", " ")} = {num(e.value)} {e.unit} <span className="text-muted-foreground">({e.source}, {e.nature})</span></li>)}</ul></More>}
        </Panel>
      </div>
      <div className="space-y-4">
        <Panel title="Price and profit" actions={<Nature v="estimated" />}>
          {pr?.error ? <p className="text-sm text-destructive">{pr.error}</p> : !c ? <p className="text-sm text-muted-foreground">No price yet. Production and shipping costs are needed first.</p> : (
            <div className="space-y-1.5 text-sm">
              <Row k="Selling price" v={m(p.price)} strong />
              {Number(p.shipping_price) > 0 && <Row k="Shipping charged to buyer" v={m(p.shipping_price)} />}
              <Row k="Production cost" v={`− ${m(c.production_cost)}`} /><Row k="Supplier shipping" v={`− ${m(c.shipping_cost)}`} />
              {c.fees.map((x: Any) => <Row key={x.code} k={x.label} v={`− ${m(x.amount)}`} small />)}
              <Row k="Advertising allowance" v={`− ${m(c.advertising)}`} small />
              <div className="border-t pt-1.5"><Row k="Profit per sale" v={m(c.contribution_profit)} strong /><Row k="Margin" v={pct(c.margin_percent)} /><Row k="Break-even price" v={m(c.break_even_price)} /></div>
              {pr.market_median && <p className="text-xs text-muted-foreground">Market price: {money(pr.market_median.value, pr.market_median.currency)} ({pr.market_median.source})</p>}
              <p className="text-xs text-muted-foreground">{p.meta.price_basis}</p>
              {c.unverified_fees?.length > 0 && <p className="text-xs text-amber-700 dark:text-amber-300">Not confirmed by Etsy: {c.unverified_fees.join(", ")}</p>}
            </div>
          )}
        </Panel>
        {p.business_model !== "digital" && <Supplier w={w} />}
      </div>
    </div>
  );
}

function Row({ k, v, strong, small }: { k: string; v: React.ReactNode; strong?: boolean; small?: boolean }) {
  return <div className={cn("flex justify-between gap-3", small && "text-xs text-muted-foreground", strong && "font-semibold")}><span>{k}</span><span className="tabular-nums">{v}</span></div>;
}

function Supplier({ w }: { w: Any }) {
  const { act } = useAct();
  const s = w.supplier, p = w.product;
  return (
    <Panel title="Who makes and ships it">
      {!s ? <p className="text-sm text-muted-foreground">Being chosen…</p> : !s.ok ? <p className="text-sm">{s.why} <Link className="font-medium text-primary" href="/suppliers">Open suppliers</Link></p> : (
        <div className="space-y-2 text-sm">
          <p className="font-medium">{s.provider} <span className="font-normal text-muted-foreground">· {s.title}</span></p>
          <p className="text-muted-foreground">Why: {s.why}</p>
          <p className="text-xs text-muted-foreground">Costs: {p.cost_source} ({p.cost_nature === "actual" ? "from the supplier" : "estimate"})</p>
          {s.alternatives?.length > 1 && <More label="Choose another supplier"><ul className="space-y-1.5">{s.alternatives.map((a: Any) => (
            <li key={a.id} className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate">{a.provider} · {a.title}</span><span className="tabular-nums text-xs">{a.landed_cost != null ? money(a.landed_cost, p.currency) : "cost unknown"}</span>
              {p.supplier_ref?.offer_id === a.id ? <Tag tone="good">Chosen</Tag> : <Button size="sm" variant="outline" onClick={() => act(`/simple/products/${p.id}`, { method: "PATCH", body: { offer_id: a.id } }, { ok: "Supplier changed" })}>Use</Button>}</li>))}</ul></More>}
        </div>
      )}
    </Panel>
  );
}

// ---- B. prompts ----------------------------------------------------------------------------------
function Prompts({ w, go }: { w: Any; go: (t: string) => void }) {
  const { act } = useAct();
  const ps = w.prompts;
  const [dir, setDir] = useState(ps?.direction ?? "");
  if (!ps) return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Writing the image prompts…</p>;
  const all = ps.prompts.map((x: Any, i: number) => `--- Image ${i + 1}: ${x.title} ---\n${x.prompt}`).join("\n\n");
  const b = ps.brief;
  return (
    <div className="space-y-4">
      <section className="rounded-2xl border border-primary/40 bg-primary/5 p-5">
        <h2 className="text-lg font-semibold">Make the pictures in ChatGPT</h2>
        <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
          <li>Copy the master prompt and paste it into ChatGPT.</li>
          <li>Download each picture ChatGPT makes. Keep the suggested file names (01-artwork.png, 02-main.png…) so the app recognises them.</li>
          <li>Reached ChatGPT’s picture limit? Stop any time and come back later: everything here is saved.</li>
          <li>Drop all the pictures into <button className="font-medium text-primary underline" onClick={() => go("upload")}>Upload images & files</button>.</li>
        </ol>
        <div className="mt-4 flex flex-wrap gap-2">
          <CopyButton text={ps.master} label="Copy master prompt" variant="default" size="lg" />
          <a href={w.chatgpt_url} target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline", size: "lg" })}>Open ChatGPT <ExternalLink /></a>
          <CopyButton text={all} label="Copy all prompts" size="lg" />
          <Button variant="outline" size="lg" onClick={() => go("upload")}><Upload /> Upload generated images</Button>
        </div>
      </section>
      <Panel title="Pictures this product needs" sub="Production files are printed or delivered as they are. The others are for the listing or promotion.">
        <ul className="grid gap-2 sm:grid-cols-2">{w.checklist.map((c: Any) => (
          <li key={c.key} className="flex items-start gap-2 text-sm">{c.done ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Done" /> : <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Missing" />}
            <span><span className="font-medium">{c.title}</span> {c.required ? <Tag tone="warn">Required</Tag> : <Tag>Recommended</Tag>} {c.production && <Tag tone="info">Production</Tag>}{c.generated && <Tag tone="good">Made by the app</Tag>}
              <span className="block text-xs text-muted-foreground">{c.width ? `${c.width} × ${c.height} px${c.transparent ? ", transparent background" : ""}. ` : ""}{c.why}</span></span></li>))}</ul>
      </Panel>
      <Panel title="Individual prompts" sub={`Version ${ps.version} · ${ps.origin === "ai" ? "brief refined by AI" : "brief built from your product facts"}`}>
        <div className="space-y-3">{ps.prompts.map((x: Any, i: number) => (
          <article key={x.key} className="rounded-xl border p-3">
            <div className="flex flex-wrap items-center gap-2"><p className="min-w-0 flex-1 text-sm font-medium">{i + 1}. {x.title} <span className="font-normal text-muted-foreground">· {x.size}</span> {x.production && <Tag tone="info">Production artwork</Tag>}{x.key === "social" && <Tag>Marketing only</Tag>}</p>
              <CopyButton text={x.prompt} label="Copy" /><Go size="sm" variant="ghost" run={() => act(`/simple/products/${w.product.id}/prompts/${x.key}/regenerate`, { method: "POST" }, { ok: "New wording saved as a new version" })}>Regenerate</Go></div>
            <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-muted p-2 text-xs whitespace-pre-wrap">{x.prompt}</pre>
          </article>))}</div>
      </Panel>
      <More label="Creative brief and creative direction">
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="space-y-1.5 text-sm">{(["visual_concept", "audience", "art_direction", "composition", "palette", "typography", "mood", "positioning", "identity"] as const).map((k) => <KV key={k} k={k.replace("_", " ")} v={b[k]} />)}</div>
          <div className="space-y-2">
            <Field label="Change creative direction" hint="For example: watercolour, muted colours, vintage botanical. A new version is made; old ones are kept."><Textarea rows={4} value={dir} onChange={(e) => setDir(e.target.value)} /></Field>
            <Go run={() => act(`/simple/products/${w.product.id}/prompts`, { body: { direction: dir } }, { ok: "New prompts made" })}><Wand2 /> Make new prompts</Go>
            <p className="text-xs text-muted-foreground">{w.prompt_versions} version{w.prompt_versions === 1 ? "" : "s"} kept.</p>
          </div>
        </div>
      </More>
    </div>
  );
}

// ---- C. uploads ----------------------------------------------------------------------------------
function Uploads({ w, go }: { w: Any; go: (t: string) => void }) {
  const { act } = useAct();
  const p = w.product;
  const [rights, setRights] = useState(false), [ai, setAi] = useState(true), [busy, setBusy] = useState(false), [last, setLast] = useState<Any[]>([]), [over, setOver] = useState(false);
  const send = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    const fd = new FormData();
    list.forEach((f) => fd.append("files", f));
    fd.append("rights", String(rights));
    fd.append("ai_made", String(ai));
    setBusy(true);
    try { const r = await act(`/simple/products/${p.id}/upload`, { form: fd }); if (r) setLast(r.files); } finally { setBusy(false); }
  };
  const imgs = w.images.filter((i: Any) => i.kind !== "social"), social = w.images.filter((i: Any) => i.kind === "social");
  const move = async (i: number, d: number) => {
    const ids = w.images.map((x: Any) => x.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    await act(`/products/${p.id}/images/order`, { body: { ids } });
  };
  return (
    <div className="space-y-4">
      <section className="space-y-3">
        <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); if (rights) send(e.dataTransfer.files); }}
          className={cn("flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 border-dashed p-8 text-center transition-colors", over ? "border-primary bg-primary/5" : "hover:border-foreground/30", !rights && "opacity-60")}>
          {busy ? <Loader2 className="size-7 animate-spin text-primary" /> : <ImageUp className="size-7 text-primary" />}
          <span className="font-medium">{busy ? "Checking your files…" : "Drop all your pictures and files here"}</span>
          <span className="text-sm text-muted-foreground">PNG, JPG or WebP pictures{p.business_model === "digital" ? "; PDF, ZIP or XLSX files buyers download" : ""}. Several at once is fine.</span>
          <input type="file" multiple disabled={!rights || busy} className="sr-only" aria-label="Choose files" accept={p.business_model === "digital" ? ".png,.jpg,.jpeg,.webp,.pdf,.zip,.xlsx" : ".png,.jpg,.jpeg,.webp"} onChange={(e) => { if (e.target.files) send(e.target.files); e.target.value = ""; }} />
          <span className={buttonVariants({ variant: "outline", size: "sm" })}><Upload /> Choose files</span>
        </label>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <Check checked={rights} onChange={setRights}>I made these files (for example with ChatGPT) or may use them commercially</Check>
          <Check checked={ai} onChange={setAi}>Made or edited with AI (adds Etsy’s required disclosure)</Check>
        </div>
      </section>
      {last.length > 0 && <Panel title="Last upload"><ul className="space-y-1 text-sm">{last.map((f: Any, i: number) => <li key={f.filename + i} className="flex flex-wrap items-center gap-2"><span className="font-medium">{f.filename}</span>
        <Tag tone={f.status === "applied" ? "good" : f.status === "pending" ? "warn" : "bad"}>{f.status === "applied" ? `Used as ${f.label}` : f.status === "pending" ? "Please confirm below" : f.status === "duplicate" ? "Already uploaded" : "Not accepted"}</Tag>
        {f.message && <span className="text-muted-foreground">{f.message}</span>}{(f.problems ?? []).filter((x: Any) => x.status !== "info").map((x: Any) => <span key={x.message} className="w-full text-xs text-amber-700 dark:text-amber-300">{x.message}</span>)}</li>)}</ul></Panel>}
      {w.pending.length > 0 && <Panel title="Please confirm what these are" sub="The app was not sure. Your answer is used straight away.">
        <ul className="space-y-3">{w.pending.map((a: Any) => <Pending key={a.asset_id} a={a} pid={p.id} digital={p.business_model === "digital"} />)}</ul>
      </Panel>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Checklist" className="lg:order-2">
          <ul className="space-y-1.5">{w.checklist.map((c: Any) => <li key={c.key} className="flex items-start gap-2 text-sm">{c.done ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Done" /> : <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Missing" />}<span className={c.done ? "text-muted-foreground" : ""}>{c.title}{c.required && !c.done && <span className="text-xs text-amber-700 dark:text-amber-300"> · required</span>}</span></li>)}</ul>
          <Button className="mt-3 w-full" variant="outline" onClick={() => go("publish")}>Check and preview</Button>
        </Panel>
        <div className="space-y-4 lg:col-span-2">
          {w.artwork && <Panel title="Production artwork" sub={`Version ${w.artwork.number}`}>
            <div className="flex flex-wrap gap-4"><Img id={w.artwork.asset_id} w={300} className="size-36" />
              <div className="min-w-0 flex-1 space-y-1 text-sm"><Tag tone={w.artwork.validation.status === "pass" ? "good" : w.artwork.validation.status === "warn" ? "warn" : "bad"}>{w.artwork.validation.status === "pass" ? "Print-ready" : w.artwork.validation.status === "warn" ? "Usable, with warnings" : "Not print-ready"}</Tag>
                <p>{w.artwork.asset.width} × {w.artwork.asset.height} px</p>
                {w.artwork.validation.checks?.filter((c: Any) => c.status !== "pass").map((c: Any) => <p key={c.name} className="text-xs text-muted-foreground">{c.name}: {c.message}</p>)}</div></div>
          </Panel>}
          <Panel title="Listing pictures" sub="The first one is the main image buyers see in search.">
            {imgs.length === 0 ? <p className="text-sm text-muted-foreground">No pictures yet.</p> : <ul className="grid gap-3 sm:grid-cols-2">{imgs.map((i: Any) => {
              const n = w.images.indexOf(i);
              return <li key={i.id} className="flex gap-3 rounded-xl border p-2">
                <Img id={i.asset_id} w={240} className="size-24 shrink-0" alt={i.alt_text} />
                <div className="min-w-0 flex-1 space-y-1.5">
                  <select aria-label="What this picture shows" className="h-8 w-full rounded-md border bg-background px-2 text-sm" value={i.kind} onChange={(e) => act(`/simple/images/${i.id}/role`, { body: { role: e.target.value } }, { ok: "Updated" })}>
                    {ROLES.filter(([k]) => !["artwork", "file", "ignore"].includes(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    {!ROLES.some(([k]) => k === i.kind) && <option value={i.kind}>{i.label}</option>}
                  </select>
                  <p className="text-xs text-muted-foreground">{i.asset.width} × {i.asset.height} px{Math.min(i.asset.width, i.asset.height) < 2000 && " · Etsy recommends 2000 px"}</p>
                  <div className="flex gap-1">
                    <Button size="icon-sm" variant="ghost" aria-label="Move earlier" disabled={n === 0} onClick={() => move(n, -1)}><ArrowUp /></Button>
                    <Button size="icon-sm" variant="ghost" aria-label="Move later" disabled={n === w.images.length - 1} onClick={() => move(n, 1)}><ArrowDown /></Button>
                    {p.business_model === "digital" && !i.params?.watermarked && <Button size="sm" variant="ghost" onClick={() => act(`/simple/products/${p.id}/fix`, { body: { action: "watermark", image_id: i.id } }, { ok: "Watermark added; the original is kept" })}>Add “preview” watermark</Button>}
                    <Button size="icon-sm" variant="ghost" aria-label="Remove picture" onClick={() => act(`/images/${i.id}`, { method: "DELETE" }, { ok: "Removed. Upload a replacement any time.", confirm: { title: "Remove this picture?", message: "The original file stays stored.", confirm: "Remove" } })}><Trash2 /></Button>
                  </div>
                </div>
              </li>;
            })}</ul>}
          </Panel>
          {p.business_model === "digital" && <Panel title="Files buyers download">
            {w.files.length === 0 ? <p className="text-sm text-muted-foreground">None yet.{w.artwork ? "" : " Upload them, or upload the artwork and the app makes them."}</p> :
              <ul className="space-y-1 text-sm">{w.files.map((f: Any) => <li key={f.id} className="flex items-center gap-2"><FileDown className="size-4 text-muted-foreground" /><a className="min-w-0 flex-1 truncate hover:underline" href={`/api/assets/${f.asset_id}?download=true`}>{f.asset.filename}</a><span className="text-xs text-muted-foreground">{Math.ceil(f.asset.size / 1024)} KB · {f.generator === "upload" ? "uploaded" : "made by the app"}</span></li>)}</ul>}
            {w.artwork && <Go className="mt-3" size="sm" variant="outline" run={() => act(`/simple/products/${p.id}/fix`, { body: { action: "make_files" } }, { ok: "Files made from your artwork" })}>Make files from the artwork</Go>}
          </Panel>}
          {social.length > 0 && <More label={`Social media pictures (${social.length}) · not sent to Etsy`}><div className="flex flex-wrap gap-2">{social.map((i: Any) => <Img key={i.id} id={i.asset_id} w={200} className="size-24" />)}</div></More>}
        </div>
      </div>
    </div>
  );
}

function Pending({ a, pid, digital }: { a: Any; pid: string; digital: boolean }) {
  const { act } = useAct();
  const [role, setRole] = useState(a.role);
  return (
    <li className="flex flex-wrap items-center gap-3">
      {a.mime?.startsWith("image/") ? <Img id={a.asset_id} w={160} className="size-16" /> : <FileDown className="size-8 text-muted-foreground" />}
      <div className="min-w-0 flex-1 basis-48 text-sm"><p className="truncate font-medium">{a.filename}</p><p className="text-xs text-muted-foreground">{a.why}</p>
        {(a.problems ?? []).filter((x: Any) => x.status !== "info").map((x: Any) => <p key={x.message} className="text-xs text-amber-700 dark:text-amber-300">{x.message}</p>)}</div>
      <select aria-label={`Use ${a.filename} as`} className="h-9 rounded-md border bg-background px-2 text-sm" value={role} onChange={(e) => setRole(e.target.value)}>
        {ROLES.filter(([k]) => digital || k !== "file").map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      <Go size="sm" run={() => act(`/simple/products/${pid}/assign`, { body: { asset_id: a.asset_id, role } }, { ok: "Done" })}>Confirm</Go>
    </li>
  );
}

// ---- D. preview & publish ------------------------------------------------------------------------
function Publish({ w, fix }: { w: Any; fix: (f: Any) => void }) {
  const p = w.product, r = w.readiness;
  const done = w.publish?.status === "succeeded" || p.stage === "published";
  if (done) {
    const url = w.publish?.result?.etsy_url ?? p.meta.etsy_url;
    return (
      <section className="flex flex-wrap items-center gap-4 rounded-2xl border border-emerald-600/30 bg-emerald-600/8 p-6">
        <PartyPopper className="size-8 text-emerald-700 dark:text-emerald-300" />
        <div className="min-w-0 flex-1"><p className="text-lg font-semibold">Published</p><p className="text-sm text-muted-foreground">{url ? "Your listing is live on Etsy." : "Practice mode: published on the local stand-in, nothing was sent to Etsy."}</p></div>
        {url && <a href={url} target="_blank" rel="noreferrer" className={buttonVariants({ size: "lg" })}>View on Etsy <ExternalLink /></a>}
        <Link href="/opportunities" className={buttonVariants({ variant: "outline", size: "lg" })}>Create another</Link>
      </section>
    );
  }
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
      <div className="min-w-0"><Preview w={w} /></div>
      <aside className="space-y-3 lg:sticky lg:top-20 lg:self-start" aria-label="Only you see these">
        <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Only you see these</p>
        <div className="flex items-center gap-2"><h2 className="font-display text-xl font-semibold">Checks</h2><Tag tone={READY_TONE[r.status]}>{r.label}</Tag></div>
        {(() => {
          const first = (r.items ?? []).find((i: Any) => i.status === "blocked" || i.status === "action");
          return first ? (
            <div className={cn("rounded-2xl p-4", first.status === "blocked" ? "bg-red-600/10" : "bg-amber-500/12")}>
              <p className="text-xs font-semibold tracking-wider uppercase">Fix this first</p>
              <p className="mt-1 font-medium">{first.label}</p>
              <p className="text-sm text-muted-foreground">{first.message}</p>
              {first.fix && <Button size="sm" className="mt-2" onClick={() => fix(first.fix)}>{first.fix.label}</Button>}
            </div>
          ) : null;
        })()}
        <Readiness r={r} onFix={fix} />
        <p className="text-xs text-muted-foreground">Checked again automatically after every change. Automated screening only, not legal advice.</p>
      </aside>
    </div>
  );
}

function Preview({ w }: { w: Any }) {
  const { act, ask } = useAct();
  const p = w.product;
  const q = useApi(`/simple/products/${p.id}/preview?v=${encodeURIComponent(w.product.updated_at)}-${w.images.length}-${w.listing?.updated_at ?? ""}`);
  const [contribution, setContribution] = useState(""), [ack, setAck] = useState(false), [i, setI] = useState(0);
  if ((q.error as Any)?.code === "no_listing")
    return (
      <section aria-label="What buyers will see" className="grid gap-5 rounded-3xl bg-card p-5 ring-1 ring-border/70 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <Artwork type={p.product_type} label="The buyer view appears once the listing is written" size="lg" />
        <div className="flex flex-col justify-center gap-2">
          <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">What buyers will see on Etsy</p>
          <p className="font-display text-2xl font-semibold">No listing yet</p>
          <p className="text-sm text-muted-foreground">The app writes the title, description and tags from your product details with free tools. Nothing is published or spent.</p>
          <div className="pt-1"><Go run={() => act(`/simple/products/${p.id}/prepare`, { body: {} }, { ok: "Preparing the listing" })}>Write the listing</Go></div>
        </div>
      </section>
    );
  return (
    <Async q={q}>{(d) => {
      const cur = d.currency, m = (v: Any) => money(v, cur);
      const text = contribution || d.contribution || "";
      const canPublish = d.readiness.status === "ready" && text.trim().length >= d.min_contribution && (!d.warnings.length || ack) && !w.publish?.running;
      const img = d.images[Math.min(i, d.images.length - 1)];
      return (
        <div className="space-y-4">
          <section aria-label="What buyers will see" className="overflow-hidden rounded-3xl bg-card ring-1 ring-border/70">
            <p className="px-5 pt-4 text-xs font-semibold tracking-wider text-muted-foreground uppercase">What buyers will see on Etsy</p>
            <div className="grid gap-5 p-5 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
              <div>
                <Artwork id={img?.asset_id} type={p.product_type} label={img ? undefined : "No listing picture yet"} alt={img?.alt ?? ""} size="lg" />
                {d.images.length > 1 && <div className="mt-2 flex gap-2 overflow-x-auto pb-1">{d.images.map((x: Any, n: number) => <button key={x.id} aria-label={`Show picture ${n + 1}`} aria-pressed={n === i} onClick={() => setI(n)} className={cn("w-16 shrink-0 rounded-lg", n === i && "ring-2 ring-primary")}><Artwork id={x.asset_id} size="sm" ratio="aspect-square" /></button>)}</div>}
              </div>
              <div className="min-w-0 space-y-2">
                <p className="font-display text-3xl font-semibold tabular-nums">{m(d.price)}</p>
                <h3 className="text-lg leading-snug font-medium text-pretty">{d.title}</h3>
                {d.personalization?.length > 0 && <p className="text-xs text-muted-foreground">Personalization: {d.personalization.map((x: Any) => x.question_text).join("; ")}</p>}
                <p className="text-xs text-muted-foreground">{d.shipping || (p.business_model === "digital" ? "Digital download" : "Shipping from your Etsy shipping profile")}</p>
                {d.files.length > 0 && <p className="text-xs">Buyers download: {d.files.map((f: Any) => f.name).join(", ")}</p>}
              </div>
            </div>
            <div className="border-t p-4"><More label="Full description, tags and disclosures">
              <p className="text-sm whitespace-pre-wrap">{d.description}</p>
              <div className="mt-2 flex flex-wrap gap-1.5">{d.tags.map((t: string) => <Tag key={t}>{t}</Tag>)}</div>
            </More>
              {d.production_partner?.name && <p className="mt-2 text-xs"><span className="font-medium">Production partner:</span> {d.production_partner.name}</p>}
              {d.ai_disclosure && <p className="mt-1 text-xs"><span className="font-medium">AI disclosure:</span> {d.ai_disclosure}</p>}</div>
          </section>
          <p className="pt-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase">Only you see the money and the confirmation</p>
          <Panel title="Money" actions={<Nature v="estimated" />}>
            {d.money ? <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4"><KV k="Price" v={m(d.price)} /><KV k="Profit per sale" v={m(d.money.contribution_profit)} /><KV k="Margin" v={pct(d.money.margin_percent)} /><KV k="Etsy fees per sale" v={m(d.money.fees_total)} /></div> : <p className="text-sm text-muted-foreground">Profit cannot be worked out yet.</p>}
            {d.publication_cost && <div className="mt-3 rounded-lg border p-3 text-sm"><div className="flex justify-between font-medium"><span>Cost of publishing now</span><span className="tabular-nums">{d.publication_cost.amount != null ? m(d.publication_cost.amount) : "unknown"}</span></div>
              <p className="text-xs text-muted-foreground">{d.publication_cost.note}{d.free_mode ? " This app itself charges nothing (Free Mode)." : ""}</p></div>}
            {d.commitments.length > 0 && <div className="mt-3 text-sm"><p className="font-medium">When you publish</p><ul className="list-disc pl-5 text-muted-foreground">{d.commitments.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}
            {d.after_sale?.length > 0 && <More label="Charges after each sale"><ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">{d.after_sale.map((c: string) => <li key={c}>{c}</li>)}</ul></More>}
          </Panel>
          <Panel title="Your confirmation">
            <div className="space-y-3">
              <Field label="What did you decide or change yourself?" hint={`At least ${d.min_contribution} characters, in your own words. Etsy does not allow fully automated listings, so the app never writes this for you.`}>
                <Textarea rows={3} value={text} onChange={(e) => setContribution(e.target.value)} placeholder="For example: I chose the idea, directed the style and colours in ChatGPT, picked the best of six versions and adjusted the wording." />
              </Field>
              {d.warnings.length > 0 && <div className="rounded-lg border border-amber-600/30 bg-amber-500/5 p-3 text-sm"><p className="font-medium">Please read</p><ul className="mt-1 list-disc pl-5">{d.warnings.map((x: Any) => <li key={x.code + x.message}>{x.message}</li>)}</ul>
                <div className="mt-2"><Check checked={ack} onChange={setAck}>I have read these points</Check></div></div>}
              <Go size="lg" disabled={!canPublish} className="w-full" run={async () => {
                const ok = await ask({ title: d.environment === "live" ? "Publish on Etsy?" : "Publish in practice mode?", message: d.environment === "live" ? "The listing becomes public on Etsy and Etsy charges its listing fee. Exactly what you see here is published." : "Nothing is sent to Etsy in practice mode.", list: d.commitments, confirm: "Publish", danger: d.environment === "live" });
                if (!ok) return;
                await act(`/simple/products/${p.id}/publish`, { body: { hash: d.hash, contribution: text, acknowledge: ack } }, { ok: "Publishing started" });
              }}><Rocket /> Publish to Etsy</Go>
              {d.readiness.status !== "ready" && <p className="text-center text-xs text-muted-foreground">Available when every check on the left is done.</p>}
            </div>
          </Panel>
        </div>
      );
    }}</Async>
  );
}

// ---- marketing -----------------------------------------------------------------------------------
function Marketing({ w }: { w: Any }) {
  if (!w.marketing.length) return <p className="text-sm text-muted-foreground">{w.prepare?.running ? "Being written…" : "No posts yet. They are made while the product is prepared; this never delays publishing."}</p>;
  return (
    <div className="space-y-4">
      {w.hooks?.length > 0 && <Panel title="Promotional hooks"><ul className="space-y-1 text-sm">{w.hooks.map((h: string) => <li key={h} className="flex items-center gap-2"><span className="flex-1">{h}</span><CopyButton text={h} /></li>)}</ul></Panel>}
      <div className="grid gap-3 md:grid-cols-2">{w.marketing.map((c: Any) => {
        const text = [c.title, c.body, c.hashtags?.length ? c.hashtags.map((h: string) => `#${h}`).join(" ") : ""].filter(Boolean).join("\n\n");
        return <article key={c.id} className="rounded-xl border bg-card p-4"><div className="flex items-center gap-2"><Tag tone="info">{c.channel === "video_script" ? "Short video idea" : c.channel === "tiktok" ? "TikTok" : c.channel}</Tag>{c.scheduled_for && <span className="text-xs text-muted-foreground">Suggested for {c.scheduled_for}</span>}<span className="flex-1" /><CopyButton text={text} /></div>
          {c.title && <p className="mt-2 text-sm font-medium">{c.title}</p>}<p className="mt-1 text-sm whitespace-pre-wrap text-muted-foreground">{c.body}</p>
          {c.hashtags?.length > 0 && <p className="mt-1 text-xs text-primary">{c.hashtags.map((h: string) => `#${h}`).join(" ")}</p>}
          {c.warnings?.length > 0 && <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">{c.warnings.join("; ")}</p>}</article>;
      })}</div>
    </div>
  );
}
