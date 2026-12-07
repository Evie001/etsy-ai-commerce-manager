"use client";

/** Simple Mode product workspace: Product Information, Image Prompts, Upload Images & Files, Preview & Publish (+ Marketing). */
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowRight, ArrowUp, Check as Tick, CheckCircle2, Circle, ExternalLink, FileDown, ImageUp, Loader2, Megaphone, Rocket, Sparkles, Trash2, Upload, Wand2 } from "lucide-react";
import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Artwork } from "@/components/artwork";
import { Async, Check, Field, Figure, FigureKey, Go, Img, KV, Nature, Page, Panel, Tag, useApi, useTab } from "@/components/kit";
import { type Area, areaClass, Margin, Marks, pin } from "@/components/proof";
import { CopyButton, Progress, READY_TONE } from "@/components/simple";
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
  const published = w.publish?.status === "succeeded" || p.stage === "published";
  const [tab, setTab] = useTab(published ? "publish" : stepsOf(w, published).find((s) => !s.done)?.v ?? "publish");
  const fix = useFix(p.id, setTab);
  return (
    <Page title={p.name} sub={<span className="inline-flex flex-wrap items-center gap-2">{w.type_label}<Tag tone={p.environment === "live" ? "good" : "sim"}>{p.environment === "live" ? "Real shop" : "Practice"}</Tag>
      <Tag tone={published ? "good" : READY_TONE[r.status]}>{published ? "Published" : r.label}</Tag><Link href={`/products/${p.id}?view=advanced`} className="text-xs underline-offset-2 hover:underline">Advanced view</Link></span>}
      actions={<Link href="/products" className={buttonVariants({ variant: "ghost", size: "sm" })}>← All products</Link>}>
      {w.prepare?.running && <Progress wf={w.prepare} title="Preparing your product" />}
      {!w.prepare?.running && ["failed", "blocked"].includes(w.prepare?.status) && <Progress wf={w.prepare} title="Preparation stopped" />}
      {w.publish && (w.publish.running || w.publish.status !== "succeeded") && <Progress wf={w.publish} title="Publishing to Etsy" />}
      <Overview w={w} published={published} go={setTab} fix={fix} />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <Steps w={w} tab={tab} published={published} />
        <TabsContent value="info" className="mt-6 animate-in fade-in-0 slide-in-from-bottom-1"><Info w={w} /><NextStep go={setTab} to="prompts" label="Next: make the pictures" /></TabsContent>
        <TabsContent value="prompts" className="mt-6 animate-in fade-in-0 slide-in-from-bottom-1"><Prompts w={w} go={setTab} /><NextStep go={setTab} to="upload" label="Next: upload the pictures" /></TabsContent>
        <TabsContent value="upload" className="mt-6 animate-in fade-in-0 slide-in-from-bottom-1"><Uploads w={w} go={setTab} /><NextStep go={setTab} to="publish" label="Next: preview and publish" /></TabsContent>
        <TabsContent value="publish" className="mt-6 animate-in fade-in-0 slide-in-from-bottom-1"><Publish w={w} fix={fix} /></TabsContent>
        <TabsContent value="marketing" className="mt-6 animate-in fade-in-0 slide-in-from-bottom-1"><Marketing w={w} /></TabsContent>
      </Tabs>
    </Page>
  );
}

/** The four steps as a tracker: each card says what the step is and how far it is, ticked once done. */
function stepsOf(w: Any, published: boolean) {
  const p = w.product, need = (w.checklist ?? []).filter((c: Any) => c.required), got = need.filter((c: Any) => c.done).length;
  return [
    { v: "info", n: 1, title: "Details", sub: w.listing ? "Title, price and profit" : w.prepare?.running ? "Being written…" : "Listing not written yet", done: !!w.listing && p.price != null },
    { v: "prompts", n: 2, title: "Picture prompts", sub: w.prompts ? "Copy into ChatGPT" : "Being written…", done: !!w.prompts && w.images.length > 0 },
    { v: "upload", n: 3, title: "Pictures & files", sub: need.length ? `${got} of ${need.length} needed` : `${w.images.length} uploaded`, done: need.length > 0 && got === need.length },
    { v: "publish", n: 4, title: "Listing preview", sub: published ? "Published" : w.readiness?.label ?? "Check and publish", done: published },
  ];
}

function Steps({ w, tab, published }: { w: Any; tab: string; published: boolean }) {
  const steps = stepsOf(w, published);
  const doneCount = steps.filter((s) => s.done).length;
  return (
    <div className="space-y-2">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-semibold">Steps <span className="font-normal text-muted-foreground tabular-nums">· {doneCount} of 4 done</span></h2>
      </div>
      <TabsList variant="line" className="grid h-auto w-full grid-cols-2 gap-2 p-0 group-data-horizontal/tabs:h-auto md:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
        {steps.map((s) => {
          const on = tab === s.v;
          return (
            <TabsTrigger key={s.v} value={s.v} className={cn("h-auto justify-start gap-3 rounded-lg border-0 bg-card/55 px-3 py-3 text-left whitespace-normal after:hidden hover:bg-card hover:shadow-sheet",
              "data-active:bg-card data-active:shadow-[var(--shadow-paper)] data-active:ring-2 data-active:ring-primary dark:data-active:border-transparent dark:data-active:bg-card")}>
              <span aria-hidden className={cn("flex size-8 shrink-0 items-center justify-center rounded-md text-sm font-bold tabular-nums transition-colors",
                s.done ? "bg-primary text-primary-foreground" : on ? "bg-foreground text-background" : "bg-muted text-muted-foreground")}>
                {s.done ? <Tick className="size-4.5" strokeWidth={3} /> : s.n}
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-semibold text-foreground"><span className="sr-only">{s.n}. </span>{s.title}{s.done && <span className="sr-only"> (done)</span>}</span>
                <span className="block text-xs font-normal text-pretty text-muted-foreground">{s.sub}</span>
              </span>
            </TabsTrigger>
          );
        })}
        <TabsTrigger value="marketing" className="h-auto justify-start gap-2 rounded-lg border-0 px-3 py-3 text-sm font-medium whitespace-normal text-muted-foreground after:hidden hover:bg-card/70 hover:text-foreground data-active:bg-card data-active:text-foreground data-active:shadow-[var(--shadow-paper)] data-active:ring-2 data-active:ring-primary max-md:col-span-2">
          <Megaphone className="size-4" aria-hidden /> Marketing
        </TabsTrigger>
      </TabsList>
    </div>
  );
}

function NextStep({ go, to, label }: { go: (t: string) => void; to: string; label: string }) {
  return (
    <div className="mt-8 flex justify-end border-t pt-5">
      <Button size="lg" variant="outline" className="group h-11 gap-2 px-5 max-sm:w-full" onClick={() => { go(to); window.scrollTo({ top: 0, behavior: "smooth" }); }}>
        {label} <ArrowRight className="transition-transform group-hover:translate-x-0.5" />
      </Button>
    </div>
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
    <section aria-label="Product overview" className="sheet grid gap-5 p-4 sm:grid-cols-[minmax(0,16rem)_1fr]">
      <Artwork id={pic?.asset_id} type={p.product_type} label={pic ? undefined : "No picture yet"} alt={pic ? `${p.name}: ${pic.kind}` : ""} size="lg" />
      <div className="flex min-w-0 flex-col justify-center gap-2">
        {missing && !published && missing.fix ? <>
          <h2 className="font-display text-xl font-bold tracking-[-0.01em] text-pretty">Still needed: {missing.label.charAt(0).toLowerCase() + missing.label.slice(1)}</h2>
          <p className="text-sm text-muted-foreground">{missing.message}</p>
          <div className="flex flex-wrap items-center gap-3 pt-1"><Button onClick={() => fix(missing.fix)}>{missing.fix.label}</Button>
            <button className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline" onClick={() => go("publish")}>See all checks</button></div>
        </> : <>
          <h2 className="font-display text-xl font-bold tracking-[-0.01em] text-pretty">Next: {next[1].charAt(0).toLowerCase() + next[1].slice(1)}</h2>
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
  const [more, setMore] = useState(false);
  return (
    <div className="space-y-5">
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Panel title={<span className="flex items-center gap-2"><Sparkles className="size-4 text-primary" /> Your listing</span>} sub={li ? (li.origin === "ai" ? "Written by AI from your product facts. Change anything you like." : "Written from your product facts. Change anything you like.") : w.prepare?.running ? "Being written" : "Not written yet"} actions={li && li.status !== "published" && (edit ? <><Button size="sm" variant="ghost" onClick={() => setEdit(false)}>Cancel</Button><Go size="sm" run={save}>Save</Go></> : <Button size="sm" variant="outline" onClick={() => setEdit(true)}>Edit</Button>)}>
          {!li ? (w.prepare?.running ? <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Writing the title, description and tags…</p> : (
            <div className="space-y-3 text-sm">
              <p className="text-muted-foreground">No listing yet. The app writes the title, description and tags from your product details with free tools. Nothing is published or spent.</p>
              <Go variant="outline" run={() => act(`/simple/products/${p.id}/prepare`, { body: {} }, { ok: "Writing the listing" })}><Wand2 /> Write the listing</Go>
            </div>
          )) : edit ? (
            <div className="space-y-3">
              <Field label={`Title (${f.title.length}/140)`}><Input value={f.title} maxLength={140} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
              <Field label="Description"><Textarea rows={10} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
              <Field label="Tags (comma separated, up to 13)"><Input value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></Field>
              <Field label={`Price (${p.currency})`}><Input type="number" step="0.01" min="0.2" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} className="w-40" /></Field>
            </div>
          ) : (
            <div className="space-y-4 text-sm">
              <div>
                <p className="text-xs font-medium text-muted-foreground">Title</p>
                <p className="mt-1 font-display text-xl leading-snug font-semibold text-pretty md:text-2xl">{li.title}</p>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">Description</p>
                <p className={cn("mt-1 whitespace-pre-wrap text-muted-foreground", !more && "line-clamp-4")}>{li.description}</p>
                <button className="mt-1 text-sm font-medium text-primary hover:underline" onClick={() => setMore(!more)}>{more ? "Show less" : "Read the whole description"}</button>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground">Search tags · {li.tags.length} of 13</p>
                <div className="mt-1.5 flex flex-wrap gap-1.5">{li.tags.map((t: string) => <span key={t} className="rounded-full bg-primary/8 px-2.5 py-1 text-xs font-medium text-primary dark:bg-primary/12">#{t}</span>)}</div>
              </div>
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
      </div>
      <div className="space-y-5">
        <Profit p={p} c={c} error={pr?.error} />
        {c && <More label="Full price breakdown" open={false}>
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
        </More>}
        {p.business_model !== "digital" && <Supplier w={w} />}
      </div>
    </div>
      <section aria-label="About this product" className="space-y-3">
        <h2 className="font-display text-lg font-semibold">About this product</h2>
        <div className="grid gap-3 sm:grid-cols-3">
          {([["The idea", p.meta.concept], ["Who it is for", p.meta.audience], ["Why it stands out", p.meta.positioning]] as const).map(([k, v]) => (
            <div key={k} className="rounded-2xl bg-card p-4 ring-1 ring-border/70"><p className="text-xs font-medium text-muted-foreground">{k}</p><p className="mt-1 text-sm text-pretty">{v || "—"}</p></div>))}
        </div>
        {(p.meta.specs || p.personalization?.length > 0 || w.evidence?.length > 0) && <More label="Specifications and market research" open={false}>
          <div className="space-y-2 text-sm">
            {p.meta.specs && <KV k="Specifications" v={Object.entries(p.meta.specs).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k.replaceAll("_", " ")}: ${v === true ? "yes" : v === false ? "no" : v}`).join(" · ")} />}
            {p.personalization?.length > 0 && <KV k="Personalization" v={`${p.personalization[0].question_text}${p.meta.personalization_suggested ? " (suggested because the idea is personalised; change it in Advanced view)" : ""}`} />}
            {w.evidence?.length > 0 && <ul className="space-y-1 text-xs">{w.evidence.map((e: Any) => <li key={e.id}><span className="font-medium">{e.keyword}</span>: {e.metric.replaceAll("_", " ")} = {num(e.value)} {e.unit} <span className="text-muted-foreground">({e.source}, {e.nature})</span></li>)}</ul>}
          </div>
        </More>}
      </section>
    </div>
  );
}

/** The selling price as one coloured bar: what goes to making it, to Etsy, to ads, and what you keep. */
function Profit({ p, c, error }: { p: Any; c: Any; error?: string }) {
  const m = (v: Any) => money(v, p.currency);
  if (error) return <Panel title="Price and profit"><p className="text-sm text-destructive">{error}</p></Panel>;
  if (!c) return <Panel title="Price and profit"><p className="text-sm text-muted-foreground">No price yet. Production and shipping costs are needed first.</p></Panel>;
  const price = Number(p.price) + Number(p.shipping_price || 0) || 1;
  const parts = [
    { k: "Making and shipping", v: Number(c.production_cost) + Number(c.shipping_cost), cls: "bg-amber-500" },
    { k: "Etsy fees", v: c.fees.reduce((s: number, x: Any) => s + Number(x.amount), 0), cls: "bg-sky-500" },
    { k: "Ads", v: Number(c.advertising), cls: "bg-slate-500" },
    { k: "You keep", v: Math.max(0, Number(c.contribution_profit)), cls: "bg-primary" },
  ].filter((x) => x.v > 0);
  const loss = Number(c.contribution_profit) <= 0;
  return (
    <section aria-label="Price and profit" className="relative overflow-hidden rounded-2xl bg-card p-5 ring-1 ring-border/70">
      <div aria-hidden className="pointer-events-none absolute -top-16 -right-16 size-48 rounded-full bg-primary/10 blur-2xl" />
      <div className="relative flex items-start justify-between gap-2">
        <p className="text-xs font-medium text-muted-foreground">You earn per sale</p><Nature v="estimated" />
      </div>
      <p className={cn("relative mt-1 font-display text-4xl font-semibold tabular-nums", loss ? "text-destructive" : "text-primary")}>{m(c.contribution_profit)}</p>
      <p className="relative text-sm text-muted-foreground">Sold at <span className="font-medium text-foreground">{m(p.price)}</span> · {pct(c.margin_percent)} margin</p>
      <div className="relative mt-4 flex h-3 overflow-hidden rounded-full bg-muted" aria-hidden>
        {parts.map((x) => <div key={x.k} className={cn("h-full first:rounded-l-full last:rounded-r-full", x.cls)} style={{ width: `${(x.v / price) * 100}%` }} />)}
      </div>
      <ul className="relative mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 text-xs">
        {parts.map((x) => <li key={x.k} className="flex items-center gap-1.5"><span className={cn("size-2.5 shrink-0 rounded-full", x.cls)} /><span className="text-muted-foreground">{x.k}</span><span className="ml-auto font-medium tabular-nums">{m(x.v)}</span></li>)}
      </ul>
      {loss && <p className="relative mt-3 text-xs text-destructive">This price loses money. Raise it with Edit on the listing.</p>}
    </section>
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
  if (!ps && w.phase === "preparing") return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Writing the image prompts…</p>;
  if (!ps) return (
    <div className="space-y-2">
      <p className="text-sm text-muted-foreground">This product has no picture prompts yet.</p>
      <Go run={() => act(`/simple/products/${w.product.id}/prompts`, { body: { direction: "" } }, { ok: "Picture prompts made" })}><Wand2 /> Write the picture prompts</Go>
    </div>
  );
  const all = ps.prompts.map((x: Any, i: number) => `--- Image ${i + 1}: ${x.title} ---\n${x.prompt}`).join("\n\n");
  const b = ps.brief;
  return (
    <div className="space-y-4">
      <section aria-labelledby="make-pictures" className="sheet p-5 md:p-7">
        <h2 id="make-pictures" className="font-display text-2xl font-bold tracking-[-0.015em] md:text-3xl">Make the pictures with ChatGPT</h2>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">Free with a ChatGPT account. Everything here is saved: if ChatGPT stops at its picture limit, come back later and carry on.</p>
        <ol className="mt-5 divide-y divide-border/80 border-y border-border/80">
          {([
            ["Copy the prompt", "One prompt asks ChatGPT for all the pictures.", <CopyButton key="c" text={ps.master} label="Copy the prompt" variant="default" />],
            ["Paste it into ChatGPT", "Download each picture it makes. Keep its file name (01-artwork.png…) so the app knows which is which.", <a key="o" href={w.chatgpt_url} target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline" })}>Open ChatGPT <ExternalLink /></a>],
            ["Upload the pictures", "Drop them all in at once. The app sorts and checks them.", <Button key="u" variant="outline" onClick={() => go("upload")}>Upload pictures <ArrowRight /></Button>],
          ] as const).map(([title, text, action], n) => (
            <li key={title} className="grid items-center gap-x-5 gap-y-2 py-4 sm:grid-cols-[2rem_minmax(0,1fr)_auto]">
              <span aria-hidden className="font-display text-2xl leading-none font-extrabold text-muted-foreground tabular-nums">{n + 1}</span>
              <div className="min-w-0"><p className="font-semibold">{title}</p><p className="mt-0.5 max-w-prose text-sm text-muted-foreground">{text}</p></div>
              <div>{action}</div>
            </li>
          ))}
        </ol>
      </section>
      <section aria-label="Pictures this product needs" className="space-y-3">
        <h2 className="font-display text-lg font-semibold">The pictures you will get</h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{w.checklist.map((c: Any) => (
          <li key={c.key} className={cn("flex items-start gap-3 rounded-2xl p-4 ring-1 transition-colors", c.done ? "bg-emerald-600/6 ring-emerald-600/25" : "bg-card ring-border/70")}>
            {c.done ? <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-600" aria-label="Done" /> : <Circle className="mt-0.5 size-5 shrink-0 text-muted-foreground/60" aria-label="Missing" />}
            <span className="min-w-0 text-sm"><span className="font-medium">{c.title}</span>
              <span className="mt-1 flex flex-wrap gap-1">{c.required ? <Tag tone="warn">Required</Tag> : <Tag>Nice to have</Tag>}{c.generated && <Tag tone="good">Made by the app</Tag>}</span>
              <span className="mt-1 block text-xs text-muted-foreground">{c.why}</span></span></li>))}</ul>
      </section>
      <More label="See each prompt on its own" open={false}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-xs text-muted-foreground">Version {ps.version} · {ps.origin === "ai" ? "brief refined by AI" : "brief built from your product facts"}</p><CopyButton text={all} label="Copy all prompts" /></div>
        <div className="space-y-3">{ps.prompts.map((x: Any, i: number) => (
          <article key={x.key} className="rounded-xl border p-3">
            <div className="flex flex-wrap items-center gap-2"><p className="min-w-0 flex-1 text-sm font-medium">{i + 1}. {x.title} <span className="font-normal text-muted-foreground">· {x.size}</span> {x.production && <Tag tone="info">Production artwork</Tag>}{x.key === "social" && <Tag>Marketing only</Tag>}</p>
              <CopyButton text={x.prompt} label="Copy" /><Go size="sm" variant="ghost" run={() => act(`/simple/products/${w.product.id}/prompts/${x.key}/regenerate`, { method: "POST" }, { ok: "New wording saved as a new version" })}>Regenerate</Go></div>
            <pre className="mt-2 max-h-48 overflow-auto rounded-lg bg-muted p-2 text-xs whitespace-pre-wrap">{x.prompt}</pre>
          </article>))}</div>
      </div>
      </More>
      <More label="Change the style of the pictures" open={false}>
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
  const [ai, setAi] = useState(true), [busy, setBusy] = useState(false), [last, setLast] = useState<Any[]>([]), [over, setOver] = useState(false);
  const send = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length || busy) return;
    const fd = new FormData();
    list.forEach((f) => fd.append("files", f));
    // Uploading is the confirmation: the drop zone states it in plain words right under the button.
    fd.append("rights", "true");
    fd.append("ai_made", String(ai));
    setBusy(true);
    try { const r = await act(`/simple/products/${p.id}/upload`, { form: fd }); if (r) setLast(r.files); } finally { setBusy(false); }
  };
  const imgs = w.images.filter((i: Any) => i.kind !== "social"), social = w.images.filter((i: Any) => i.kind === "social");
  const needed = w.checklist.filter((c: Any) => c.required && !c.done);
  const move = async (i: number, d: number) => {
    const ids = w.images.map((x: Any) => x.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    await act(`/products/${p.id}/images/order`, { body: { ids } });
  };
  return (
    <div className="space-y-4">
      <section className="space-y-3">
        {needed.length > 0
          ? <div className="space-y-2">
              <p className="text-sm"><span className="font-medium">Still needed:</span> <span className="text-muted-foreground">{needed.map((c: Any) => c.title).join(", ")}</span></p>
              <ul className="flex flex-wrap gap-2" aria-hidden>{w.checklist.filter((c: Any) => c.required).map((c: Any) => (
                <li key={c.key} className={cn("flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1", c.done ? "bg-emerald-600/10 text-emerald-700 ring-emerald-600/25 dark:text-emerald-300" : "bg-card text-muted-foreground ring-border")}>
                  {c.done ? <Tick className="size-3.5" strokeWidth={3} /> : <Circle className="size-3" />}{c.title}</li>))}</ul>
            </div>
          : <div className="flex flex-wrap items-center gap-3 rounded-xl border border-emerald-600/30 bg-emerald-600/8 p-3 text-sm"><CheckCircle2 className="size-4 text-emerald-600" /><span className="min-w-0 flex-1">All the pictures needed are here. You can add more any time.</span><Button size="sm" onClick={() => go("publish")}>Next: listing preview</Button></div>}
        <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}
          className={cn("group flex cursor-pointer flex-col items-center gap-2 rounded-lg border-2 border-dashed p-10 text-center transition-colors", over ? "border-primary bg-primary/8" : "border-input hover:border-primary/60 hover:bg-card/50")}>
          <span className={cn("mb-1 flex size-16 items-center justify-center rounded-full bg-primary/12 transition-transform", !busy && "group-hover:-translate-y-0.5", over && "-translate-y-1")}>
            {busy ? <Loader2 className="size-8 animate-spin text-primary" /> : <ImageUp className="size-8 text-primary" />}
          </span>
          <span className="font-display text-xl font-semibold">{busy ? "Uploading and checking your files…" : over ? "Let go to upload" : "Drop your pictures here"}</span>
          <span className="text-sm text-muted-foreground">All at once is fine. The app works out which picture is which.</span>
          <input type="file" multiple disabled={busy} className="sr-only" aria-label="Choose files" accept={p.business_model === "digital" ? ".png,.jpg,.jpeg,.webp,.pdf,.zip,.xlsx" : ".png,.jpg,.jpeg,.webp"} onChange={(e) => { if (e.target.files) send(e.target.files); e.target.value = ""; }} />
          <span className={buttonVariants({ size: "lg" })}><Upload /> Choose pictures</span>
          <span className="text-xs text-muted-foreground">By uploading, you confirm you made these files (for example with ChatGPT) or may use them commercially.</span>
        </label>
        <Check checked={ai} onChange={setAi}>Made or edited with AI (adds Etsy’s required note to the listing)</Check>
      </section>
      {last.length > 0 && <Panel title="Last upload"><ul className="space-y-1 text-sm">{last.map((f: Any, i: number) => <li key={f.filename + i} className="flex flex-wrap items-center gap-2"><span className="font-medium">{f.filename}</span>
        <Tag tone={f.status === "applied" ? "good" : f.status === "pending" ? "warn" : "bad"}>{f.status === "applied" ? `Used as ${f.label}` : f.status === "pending" ? "Please confirm below" : f.status === "duplicate" ? "Already uploaded" : "Not accepted"}</Tag>
        {f.message && <span className="text-muted-foreground">{f.message}</span>}{(f.problems ?? []).filter((x: Any) => x.status !== "info").map((x: Any) => <span key={x.message} className="w-full text-xs text-amber-700 dark:text-amber-300">{x.message}</span>)}</li>)}</ul></Panel>}
      {w.pending.length > 0 && <Panel title="Please confirm what these are" sub="The app was not sure. Your answer is used straight away.">
        <ul className="space-y-3">{w.pending.map((a: Any) => <Pending key={a.asset_id} a={a} pid={p.id} digital={p.business_model === "digital"} />)}</ul>
      </Panel>}
      <div className="space-y-4">
          {w.artwork && <Panel title="Production artwork" sub={`Version ${w.artwork.number}`}>
            <div className="flex flex-wrap gap-4"><Img id={w.artwork.asset_id} w={300} className="size-36" />
              <div className="min-w-0 flex-1 space-y-1 text-sm"><Tag tone={w.artwork.validation.status === "pass" ? "good" : w.artwork.validation.status === "warn" ? "warn" : "bad"}>{w.artwork.validation.status === "pass" ? "Print-ready" : w.artwork.validation.status === "warn" ? "Usable, with warnings" : "Not print-ready"}</Tag>
                <p>{w.artwork.asset.width} × {w.artwork.asset.height} px</p>
                {w.artwork.validation.checks?.filter((c: Any) => c.status !== "pass").map((c: Any) => <p key={c.name} className="text-xs text-muted-foreground">{c.name}: {c.message}</p>)}</div></div>
          </Panel>}
          <Panel title="Listing pictures" sub="The first one is the main image buyers see in search."
            actions={w.artwork && <Link href={`/mockups?product=${p.id}`} className={buttonVariants({ variant: "outline", size: "sm" })}>Make pictures on the 3D bench</Link>}>
            {imgs.length === 0 ? <p className="text-sm text-muted-foreground">No pictures yet.</p> : <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{imgs.map((i: Any) => {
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
      <section className="sheet flex flex-wrap items-center gap-5 p-6 md:p-8">
        <span aria-hidden className="stamp flex size-16 shrink-0 -rotate-6 items-center justify-center rounded-full border-[3px] border-primary text-[11px] leading-none font-extrabold text-primary">PUBLISHED</span>
        <div className="min-w-0 flex-1"><p className="text-2xl font-extrabold tracking-[-0.02em]">Published</p><p className="text-sm text-muted-foreground">{url ? "Your listing is live on Etsy." : "Practice mode: published on the local stand-in, nothing was sent to Etsy."}</p></div>
        {url && <a href={url} target="_blank" rel="noreferrer" className={buttonVariants({ size: "lg" })}>View on Etsy <ExternalLink /></a>}
        <Link href="/opportunities" className={buttonVariants({ variant: "outline", size: "lg" })}>Create another</Link>
      </section>
    );
  }
  const todo = (r.items ?? []).filter((i: Any) => i.status === "blocked" || i.status === "action");
  const first = todo[0];
  return (
    <div className="space-y-5">
      {/* One line on whether it is ready; every check is pinned beside the part of the listing it is about. */}
      {first ? (
        <section aria-label="Before you can publish" className="sheet flex flex-wrap items-center gap-x-4 gap-y-2 border border-proof/45 p-4">
          <div className="min-w-0 flex-1 basis-72">
            <p className="flex flex-wrap items-center gap-2 font-semibold">Before you can publish <Tag tone={READY_TONE[r.status]}>{r.label}</Tag></p>
            <p className="text-sm text-muted-foreground">{todo.length === 1 ? "One thing to fix. Its numbered mark sits beside the part of the listing it is about." : `${todo.length} things to fix. Each numbered mark sits beside the part of the listing it is about.`}</p>
          </div>
          {first.fix && <Button variant="outline" onClick={() => fix(first.fix)}>{first.fix.label}</Button>}
        </section>
      ) : (
        <section aria-label="Ready" className="sheet flex items-center gap-3 border border-primary/40 p-4">
          <CheckCircle2 className="size-5 shrink-0 text-primary" />
          <div className="min-w-0 flex-1"><p className="font-semibold">{r.label}</p><p className="text-sm text-muted-foreground">Look over the listing, then publish at the bottom.</p></div>
        </section>
      )}
      <Preview w={w} ready={!first} fix={fix} />
    </div>
  );
}

function Preview({ w, ready, fix }: { w: Any; ready: boolean; fix: (f: Any) => void }) {
  const { act, ask } = useAct();
  const p = w.product;
  const q = useApi(`/simple/products/${p.id}/preview?v=${encodeURIComponent(w.product.updated_at)}-${w.images.length}-${w.listing?.updated_at ?? ""}`);
  const [contribution, setContribution] = useState(""), [ack, setAck] = useState(false), [i, setI] = useState(0), [hot, setHot] = useState<Area | null>(null);
  const pins = pin(w.readiness?.items ?? []);
  const note = <p className="text-xs text-muted-foreground">Checked again automatically after every change. Automated screening only, not legal advice.</p>;
  if ((q.error as Any)?.code === "no_listing")
    return (
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_19rem] lg:items-start">
        <section aria-label="What buyers will see" className="sheet grid gap-5 p-5 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
          <Artwork type={p.product_type} label="The buyer view appears once the listing is written" size="lg" />
          <div className="flex flex-col justify-center gap-2">
            <h2 className="text-2xl font-bold tracking-[-0.015em]">No listing yet</h2>
            <p className="text-sm text-muted-foreground">This is where you will see the listing as buyers see it on Etsy. The app writes the title, description and tags from your product details with free tools. Nothing is published or spent.</p>
            <div className="pt-1"><Go run={() => act(`/simple/products/${p.id}/prepare`, { body: {} }, { ok: "Preparing the listing" })}>Write the listing</Go></div>
          </div>
        </section>
        <div className="space-y-3"><Margin pins={pins} onFix={fix} hot={hot} setHot={setHot} />{note}</div>
      </div>
    );
  return (
    <Async q={q}>{(d) => {
      const cur = d.currency, m = (v: Any) => money(v, cur);
      const text = contribution || d.contribution || "";
      const canPublish = d.readiness.status === "ready" && text.trim().length >= d.min_contribution && (!d.warnings.length || ack) && !w.publish?.running;
      const img = d.images[Math.min(i, d.images.length - 1)];
      return (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_19rem] lg:items-start">
          <div className="min-w-0 space-y-5">
            <section aria-label="What buyers will see" className="sheet">
              <p className="px-5 pt-4 text-xs font-semibold text-muted-foreground">How it will look on Etsy</p>
              <div className="grid gap-6 p-5 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
                <div className={areaClass(hot, "pictures")}>
                  <Marks pins={pins} area="pictures" />
                  <Artwork id={img?.asset_id} type={p.product_type} label={img ? undefined : "No listing picture yet"} alt={img?.alt ?? ""} size="lg" />
                  {d.images.length > 1 && <div className="mt-2 flex gap-2 overflow-x-auto pb-1">{d.images.map((x: Any, n: number) => <button key={x.id} aria-label={`Show picture ${n + 1}`} aria-pressed={n === i} onClick={() => setI(n)} className={cn("w-16 shrink-0 rounded-md", n === i && "ring-2 ring-primary")}><Artwork id={x.asset_id} size="sm" ratio="aspect-square" /></button>)}</div>}
                </div>
                <div className="min-w-0 space-y-4">
                  <div className={cn(areaClass(hot, "price"), "w-fit")}>
                    <Marks pins={pins} area="price" />
                    <p className="text-3xl font-extrabold tracking-[-0.02em] tabular-nums">{m(d.price)}</p>
                  </div>
                  <div className={areaClass(hot, "text")}>
                    <Marks pins={pins} area="text" />
                    <h3 className="text-lg leading-snug font-medium text-pretty">{d.title}</h3>
                    {d.personalization?.length > 0 && <p className="mt-1 text-xs text-muted-foreground">Personalization: {d.personalization.map((x: Any) => x.question_text).join("; ")}</p>}
                    <p className="mt-1 text-xs text-muted-foreground">{d.shipping || (p.business_model === "digital" ? "Digital download" : "Shipping from your Etsy shipping profile")}</p>
                  </div>
                  {p.business_model === "digital" && <div className={areaClass(hot, "files")}>
                    <Marks pins={pins} area="files" />
                    <p className="text-xs">{d.files.length > 0 ? <>Buyers download: {d.files.map((f: Any) => f.name).join(", ")}</> : <span className="text-muted-foreground">No download file yet</span>}</p>
                  </div>}
                </div>
              </div>
              <div className="border-t p-4"><More label="Description and tags" open={false}>
                <p className="text-sm whitespace-pre-wrap">{d.description}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">{d.tags.map((t: string) => <Tag key={t}>{t}</Tag>)}</div>
                {d.production_partner?.name && <p className="mt-2 text-xs"><span className="font-medium">Production partner:</span> {d.production_partner.name}</p>}
                {d.ai_disclosure && <p className="mt-1 text-xs"><span className="font-medium">AI disclosure:</span> {d.ai_disclosure}</p>}
              </More></div>
            </section>
            {/* Money in one sentence, every figure marked by how sure it is; the breakdown is folded away. */}
            <section aria-label="Money" className="sheet p-4 text-sm">
              <p className="text-xs font-semibold text-muted-foreground">Only you see this</p>
              {d.money ? <p className="mt-1 text-base">You earn about <Figure v={d.money.contribution_profit} cur={cur} kind="estimate" className="font-semibold" /> per sale <span className="text-muted-foreground">({pct(d.money.margin_percent)} of the price, after Etsy fees and costs)</span>.</p>
                : <p className="mt-1 text-muted-foreground">Profit cannot be worked out yet.</p>}
              {d.publication_cost && <p className="mt-1">Publishing now costs <Figure v={d.publication_cost.amount} cur={cur} kind="estimate" className="font-medium" />.{d.free_mode ? " This app itself charges nothing." : ""}</p>}
              <More className="mt-3" label="Money details" open={false}>
                <div className="space-y-2">
                  <FigureKey />
                  {d.money && <div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><KV k="Price" v={m(d.price)} /><KV k="Profit per sale" v={<Figure v={d.money.contribution_profit} cur={cur} kind="estimate" />} /><KV k="Margin" v={<Figure v={d.money.margin_percent} kind="estimate" fmt={pct} />} /><KV k="Etsy fees per sale" v={<Figure v={d.money.fees_total} cur={cur} kind="estimate" />} /></div>}
                  {d.publication_cost?.note && <p className="text-xs text-muted-foreground">{d.publication_cost.note}</p>}
                  {d.commitments.length > 0 && <div><p className="font-medium">When you publish</p><ul className="list-disc pl-5 text-muted-foreground">{d.commitments.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}
                  {d.after_sale?.length > 0 && <div><p className="font-medium">Charges after each sale</p><ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">{d.after_sale.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}
                </div>
              </More>
            </section>
            {/* Publish: the owner's own words, then one button. */}
            <section aria-label="Publish" className={cn("sheet relative p-6", hot === "shop" && "ring-2 ring-proof/70")}>
              <Marks pins={pins} area="shop" />
              <div className="mb-4 flex items-center gap-3">
                <span className="flex size-10 items-center justify-center rounded-md bg-foreground text-background"><Rocket className="size-5" /></span>
                <div><h2 className="text-xl font-bold tracking-[-0.015em]">Last step: publish</h2><p className="text-sm text-muted-foreground">{d.environment === "live" ? "Your listing goes live on Etsy." : "Practice mode: nothing is sent to Etsy."}</p></div>
              </div>
              <div className="space-y-3">
                <Field label="What did you decide or change yourself?" hint={`A sentence or two in your own words (at least ${d.min_contribution} characters). Etsy needs this, so the app never writes it for you.`}>
                  <Textarea rows={3} value={text} onChange={(e) => setContribution(e.target.value)} placeholder="For example: I chose the idea, directed the style and colours in ChatGPT, picked the best of six versions and adjusted the wording." />
                </Field>
                {d.warnings.length > 0 && <div className="rounded-md border border-amber-600/40 bg-amber-500/8 p-3 text-sm"><p className="font-medium">Please read</p><ul className="mt-1 list-disc pl-5">{d.warnings.map((x: Any) => <li key={x.code + x.message}>{x.message}</li>)}</ul>
                  <div className="mt-2"><Check checked={ack} onChange={setAck}>I have read these points</Check></div></div>}
                <Go size="lg" disabled={!canPublish} className="h-11 w-full" run={async () => {
                  const ok = await ask({ title: d.environment === "live" ? "Publish on Etsy?" : "Publish in practice mode?", message: d.environment === "live" ? "The listing becomes public on Etsy and Etsy charges its listing fee. Exactly what you see here is published." : "Nothing is sent to Etsy in practice mode.", list: d.commitments, confirm: "Publish", danger: d.environment === "live" });
                  if (!ok) return;
                  await act(`/simple/products/${p.id}/publish`, { body: { hash: d.hash, contribution: text, acknowledge: ack } }, { ok: "Publishing started" });
                }}><Rocket /> {d.environment === "live" ? "Publish to Etsy" : "Publish (practice)"}</Go>
                {!ready ? <p className="text-center text-xs text-muted-foreground">Available once the marked points are fixed.</p>
                  : text.trim().length < d.min_contribution ? <p className="text-center text-xs text-muted-foreground">Write a sentence or two above to publish.</p> : null}
              </div>
            </section>
          </div>
          <div className="space-y-3 lg:sticky lg:top-20"><Margin pins={pins} onFix={fix} hot={hot} setHot={setHot} />{note}</div>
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
