"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, BookOpen, Coffee, FileText, Frame, Loader2, Mail, Shirt, ShoppingBag, Sparkles, Type, Upload } from "lucide-react";
import { useAct } from "@/components/act";
import { Choice, Help, Steps, Tip } from "@/components/friendly";
import { Async, Empty, Field, Go, KV, Nature, Page, useApi } from "@/components/kit";
import { ProductTile } from "@/components/simple";
import { useMe } from "@/components/me";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, api, ApiError, money } from "@/lib/api";
import { cn } from "@/lib/utils";

const ICON: Record<string, React.ElementType> = { tshirt: Shirt, hoodie: Shirt, sweatshirt: Shirt, mug: Coffee, tote: ShoppingBag, poster: Frame, wall_art: Frame, planner: BookOpen, template: FileText, invitation: Mail };
const PALETTES: [string, string, string, string][] = [["Classic", "#1f2937", "#b45309", "#faf7f2"], ["Ocean", "#0f3d5c", "#0e8a8a", "#f3f8fa"], ["Berry", "#7a1f4b", "#c2410c", "#fdf5f7"], ["Forest", "#1f4d36", "#a16207", "#f6f8f1"], ["Night", "#f5f5f5", "#fbbf24", "#1f2937"], ["Rose", "#9f3a52", "#6b4f4f", "#fff7f5"]];
const FONT: Record<string, string> = { bebas: "Bold", pacifico: "Script", poppins: "Clean", poppins_bold: "Strong", abril: "Elegant", cardo: "Classic" };
const LAYOUT: Record<string, string> = { stacked: "Stacked", arch: "Arch", badge: "Badge", frame: "Frame" };
const SWATCH = ["#ffffff", "#f3efe6", "#d9d9d9", "#1f2937", "#26323f", "#7a1f2b", "#2f5d46", "#e8b4b8"];
const NEEDS_DESIGN = (t?: Any) => t && !["planner", "craft_supply"].includes(t.key);
const DRAFT = "acm-create-draft";

export default function Create() {
  const me = useMe();
  const manual = useSearchParams().get("manual") === "1";
  return me.simple && !manual ? <CreateHub /> : <ManualCreate />;
}

/** Simple Mode: every product on its way to Etsy, grouped by what it needs next. */
function CreateHub() {
  const q = useApi("/simple/products", (d: Any) => (d?.some((p: Any) => ["preparing", "publishing"].includes(p.phase)) ? 3000 : 0));
  const groups: [string, string, string][] = [["review", "Ready to review and publish", "Everything is checked. Look once and publish."], ["images", "Waiting for your pictures", "Copy the master prompt into ChatGPT, then upload the pictures."],
    ["preparing", "Being prepared", "Listing, price and prompts are being written."], ["publishing", "Publishing", "Being sent to Etsy."]];
  return (
    <Page title="Create & Publish" sub="Products move through four simple steps: information, image prompts, upload, publish."
      actions={<><Link href="/create?manual=1" className={buttonVariants({ variant: "outline" })}>Start from my own idea</Link><Link href="/opportunities" className={buttonVariants()}><Sparkles /> Find a product</Link></>}>
      <Async q={q}>{(rows: Any[]) => {
        const open = rows.filter((p) => p.phase !== "published");
        if (!open.length) return <Empty icon={Sparkles} title="Nothing in progress" action={<Link href="/opportunities" className={buttonVariants()}>Find an opportunity</Link>}>Choose an opportunity in Opportunity Intelligence. The app prepares everything for you.</Empty>;
        return <div className="space-y-6">{groups.map(([k, title, help]) => {
          const g = open.filter((p) => p.phase === k);
          return g.length ? <section key={k} aria-label={title} className="space-y-2"><h2 className="text-base font-semibold">{title} <span className="text-sm font-normal text-muted-foreground">· {help}</span></h2>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{g.map((p) => <ProductTile key={p.id} p={p} />)}</div></section> : null;
        })}</div>;
      }}</Async>
    </Page>
  );
}

function ManualCreate() {
  const me = useMe();
  const { act } = useAct();
  const router = useRouter();
  const types = useApi("/product-types"), settings = useApi("/settings");
  const models: string[] = settings.data?.preferences.business_models ?? ["pod", "digital"];
  const [at, setAt] = useState(0);
  const [f, setF] = useState<Any>({ product_type: "tshirt", name: "", concept: "", keywords: "", mode: "type", text: "", subtext: "", layout: "badge", font: "pacifico", pal: 0, color: "#f3efe6", price: "", production_cost: "", shipping_cost: "", supplier: "", contribution: "" });
  const set = (k: string) => (v: Any) => setF((x: Any) => ({ ...x, [k]: v?.target ? v.target.value : v }));
  // A half-finished product survives a closed tab.
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- browser storage is only available after mount
    try { const d = localStorage.getItem(DRAFT); if (d) setF((x: Any) => ({ ...x, ...JSON.parse(d) })); } catch { /* storage blocked */ }
  }, []);
  useEffect(() => { const id = setTimeout(() => { try { localStorage.setItem(DRAFT, JSON.stringify(f)); } catch { /* storage blocked */ } }, 400); return () => clearTimeout(id); }, [f]);
  const t = (types.data ?? []).find((x: Any) => x.key === f.product_type);
  const digital = t?.model === "digital", design = NEEDS_DESIGN(t);
  const labels = ["Product", "Idea", design ? "Design" : "Details", "Price", "Finish"];
  const typo = () => ({ text: f.text, subtext: f.subtext, layout: f.layout, font: f.font, font2: "poppins", color: PALETTES[f.pal][1], color2: PALETTES[f.pal][2], background: PALETTES[f.pal][3] });
  const n = (v: string) => (v === "" ? null : Number(v));
  const ok = [!!t, f.name.trim().length >= 3, !design || f.mode !== "type" || !!f.text.trim(), true, true][at];
  const need = ["", "Give it a name (at least 3 letters)", "Type the text for your design", "", ""][at];

  const create = async (prepare: boolean) => {
    const p = await act("/guide/quick-product", { body: { name: f.name.trim(), product_type: f.product_type, concept: f.concept, keywords: f.keywords.split(",").map((x: string) => x.trim()).filter(Boolean), price: n(f.price), production_cost: digital ? null : n(f.production_cost), shipping_cost: digital ? null : n(f.shipping_cost), typography: design && f.mode === "type" ? typo() : null, color: f.color, supplier: t.model === "pod" ? f.supplier : "" } });
    if (!p) return;
    try { localStorage.removeItem(DRAFT); } catch { /* storage blocked */ }
    if (!prepare) return router.push(`/products/${p.id}?tab=${digital && !design ? "files" : "design"}`);
    const full = await api(`/products/${p.id}`);
    const d = full.designs[0];
    const a = await act(`/designs/${d.id}/decide`, { body: { status: "approved", version_id: d.versions[0].id, contribution: f.contribution } });
    if (a) await act(`/products/${p.id}/prepare`, { body: {} }, { ok: "Pictures and listing are ready for you to check" });
    router.push(`/products/${p.id}?tab=${a ? "images" : "design"}`);
  };

  return (
    <Page title="Create a product" sub="Nothing is published until you approve it at the end.">
      <Steps labels={labels} at={at} onPick={setAt} />
      <div className={cn("grid gap-6", design && at >= 2 && "lg:grid-cols-[1fr_380px]")}>
        <div className="space-y-5">
          {at === 0 && <>
            <h2 className="text-lg font-semibold">What would you like to sell?</h2>
            {[["pod", "Printed and shipped for you", "A supplier makes each item when someone buys it. You hold no stock."], ["digital", "Digital downloads", "Buyers download a file. No production cost and no shipping."], ["craft_supply", "Craft supplies", "Materials bought from others. Etsy does not allow reselling finished goods."]].filter(([m]) => models.includes(m)).map(([m, title, text]) => (
              <section key={m}><h3 className="text-sm font-semibold">{title}</h3><p className="mb-2 text-sm text-muted-foreground">{text}</p>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">{(types.data ?? []).filter((x: Any) => x.model === m).map((x: Any) => <Choice key={x.key} icon={ICON[x.key] ?? Sparkles} on={f.product_type === x.key} onClick={() => set("product_type")(x.key)} title={x.label} />)}</div></section>))}
          </>}
          {at === 1 && <div className="max-w-xl space-y-4">
            <h2 className="text-lg font-semibold">What is your idea?</h2>
            <Field label="Name" hint="For you. You can change it later."><Input autoFocus value={f.name} placeholder={digital ? "Calm daily planner" : "Retro teacher tee"} onChange={set("name")} /></Field>
            <Field label="Describe it in a sentence or two" hint="Who is it for and what makes it special? The listing is written from this."><Textarea rows={3} value={f.concept} placeholder="A warm, retro badge design for teachers at the end of the school year." onChange={set("concept")} /></Field>
            <Field label="What would a buyer type to find it?" hint="A few phrases, separated by commas. Optional."><Input value={f.keywords} placeholder="teacher shirt, teacher gift" onChange={set("keywords")} /></Field>
            <Tip>Not sure? <Link className="font-medium underline" href="/opportunities">Choose one of the app’s ideas</Link> instead. They come with price and demand worked out.</Tip>
          </div>}
          {at === 2 && design && <div className="space-y-5">
            <h2 className="text-lg font-semibold">Make the design</h2>
            <div className="grid gap-3 sm:grid-cols-3">
              <Choice icon={Type} on={f.mode === "type"} onClick={() => set("mode")("type")} title="Words" text="Instant and free" />
              <Choice icon={Sparkles} on={f.mode === "ai"} onClick={() => set("mode")("ai")} title="AI picture" text="On the next screen" />
              <Choice icon={Upload} on={f.mode === "upload"} onClick={() => set("mode")("upload")} title="My own picture" text="On the next screen" />
            </div>
            {f.mode === "type" ? <>
              <div className="grid gap-4 sm:grid-cols-2"><Field label="Main text"><Textarea rows={2} maxLength={160} value={f.text} placeholder="Best Teacher Ever" onChange={set("text")} /></Field><Field label="Small line below" hint="Optional"><Input maxLength={120} value={f.subtext} onChange={set("subtext")} /></Field></div>
              <Chips label="Shape" value={f.layout} onPick={set("layout")} options={LAYOUT} /><Chips label="Lettering" value={f.font} onPick={set("font")} options={FONT} />
              <div><p className="mb-1.5 text-xs font-medium">Colours</p><div className="flex flex-wrap gap-2">{PALETTES.map(([l, a, b, c], i) => <button key={l} type="button" aria-pressed={f.pal === i} onClick={() => set("pal")(i)} className={cn("flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm", f.pal === i && "border-primary ring-2 ring-primary/25")}><span className="flex">{[a, b, c].map((x) => <span key={x} className="-ml-1 size-4 rounded-full border first:ml-0" style={{ background: x }} />)}</span>{l}</button>)}</div></div>
            </> : <Tip>{f.mode === "ai" ? "After this, describe the picture and the app shows the cost before making it." : "After this, add a PNG or JPEG. It should be large enough to print sharply; the app checks it for you."}</Tip>}
            {!digital && <div><p className="mb-1.5 text-xs font-medium">Product colour in the preview</p><div className="flex flex-wrap gap-2">{SWATCH.map((c) => <button key={c} type="button" aria-label={`Colour ${c}`} aria-pressed={f.color === c} onClick={() => set("color")(c)} className={cn("size-8 rounded-full border-2", f.color === c ? "border-primary ring-2 ring-primary/30" : "border-border")} style={{ background: c }} />)}</div></div>}
          </div>}
          {at === 2 && !design && <div className="max-w-xl space-y-4"><h2 className="text-lg font-semibold">{digital ? "The files come next" : "About the supply"}</h2><Tip>{digital ? "After this step you choose what the file contains, such as monthly pages or habit trackers, and the app builds the PDF." : "You will add a real photo of the item. Etsy requires it for supplies."}</Tip></div>}
          {at === 3 && <PriceStep f={f} set={set} digital={digital} pod={t?.model === "pod"} />}
          {at === 4 && <div className="max-w-xl space-y-4">
            <h2 className="text-lg font-semibold">Almost done</h2>
            <div className="rounded-2xl border bg-card p-5"><KV k="Product" v={f.name} /><KV k="Type" v={t?.label} /><KV k="Price" v={f.price ? money(f.price) : "Not set"} />{t?.model === "pod" && <KV k="Printed by" v={f.supplier ? f.supplier.charAt(0).toUpperCase() + f.supplier.slice(1) : "Your best supplier offer, if any"} />}</div>
            {design && f.mode === "type" ? <>
              <Field label="Your creative part" hint={`${f.contribution.trim().length} of 40 characters. Etsy does not allow products made entirely by a machine, so this is kept as your record.`}><Textarea rows={3} value={f.contribution} placeholder="I wrote the words, chose the badge shape and the warm colours, and adjusted the layout." onChange={set("contribution")} /></Field>
              <Go size="lg" disabled={f.contribution.trim().length < 40} run={() => create(true)}><Sparkles /> Create and prepare everything</Go>
              <p className="text-sm text-muted-foreground">The app saves the print file, draws pictures, writes two listing versions and checks Etsy’s rules. You then look at it all.</p>
              <Button variant="ghost" onClick={() => create(false)}>Just create it, I’ll continue by hand</Button>
            </> : <Go size="lg" run={() => create(false)}>Create and continue</Go>}
          </div>}
          <div className="flex flex-wrap items-center gap-3 border-t pt-4">
            {at > 0 && <Button variant="ghost" onClick={() => setAt(at - 1)}><ArrowLeft /> Back</Button>}
            {at < 4 && <><Button size="lg" disabled={!ok} onClick={() => setAt(at + 1)}>Continue <ArrowRight /></Button>{!ok && <span className="text-sm text-muted-foreground">{need}</span>}</>}
          </div>
        </div>
        {design && at >= 2 && <Preview key={f.product_type} body={{ ...typo(), text: f.mode === "type" ? f.text : "", product_type: f.product_type, product_color: f.color }} empty={f.mode !== "type" || !f.text.trim()} />}
      </div>
      {me.workspace === "live" && <p className="text-xs text-muted-foreground">You are in your real shop. Creating a product here still publishes nothing.</p>}
    </Page>
  );
}

function Chips({ label, value, onPick, options }: { label: string; value: string; onPick: (v: string) => void; options: Record<string, string> }) {
  return <div>{label && <p className="mb-1.5 text-xs font-medium">{label}</p>}<div className="flex flex-wrap gap-2">{Object.entries(options).map(([k, l]) => <button key={k} type="button" aria-pressed={value === k} onClick={() => onPick(k)} className={cn("min-h-9 rounded-full border px-3.5 text-sm", value === k ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:border-foreground/30")}>{l}</button>)}</div></div>;
}

/** Shows the design on the product while typing. Uses the same renderer as the print file. */
function Preview({ body, empty }: { body: Any; empty: boolean }) {
  const [src, setSrc] = useState(""), [busy, setBusy] = useState(false);
  const key = JSON.stringify(body);
  const last = useRef("");
  useEffect(() => {
    let live = true;
    const id = setTimeout(async () => {
      setBusy(true);
      try {
        const tok = document.cookie.match(/(?:^|; )acm_csrf=([^;]+)/)?.[1] ?? "";
        const r = await fetch("/api/guide/preview", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": tok }, body: key });
        if (r.ok && live) {
          const u = URL.createObjectURL(await r.blob());
          if (last.current) URL.revokeObjectURL(last.current);
          last.current = u;
          setSrc(u);
        }
      } finally { if (live) setBusy(false); }
    }, 350);
    return () => { live = false; clearTimeout(id); };
  }, [key]);
  return (
    <aside className="lg:sticky lg:top-20 lg:self-start">
      <div className="relative aspect-square overflow-hidden rounded-2xl border bg-muted/40">
        {/* eslint-disable-next-line @next/next/no-img-element -- generated preview */}
        {src && <img src={src} alt="Preview of your design on the product" className="size-full object-cover" />}
        {busy && <Loader2 className="absolute top-3 right-3 size-5 animate-spin text-muted-foreground" aria-label="Updating preview" />}
      </div>
      <p className="mt-2 text-center text-xs text-muted-foreground">{empty ? "Your design will appear here" : "Live preview. A drawing, not a photo."}</p>
    </aside>
  );
}

function PriceStep({ f, set, digital, pod }: { f: Any; set: (k: string) => (v: Any) => void; digital: boolean; pod: boolean }) {
  const cmp = useApi(digital ? null : `/suppliers/compare?product_type=${f.product_type}`);
  const best = cmp.data?.find((x: Any) => x.landed_cost != null);
  const prod = f.production_cost !== "" ? Number(f.production_cost) : digital ? 0 : best?.production_cost, ship = f.shipping_cost !== "" ? Number(f.shipping_cost) : digital ? 0 : best?.shipping_cost;
  const [r, setR] = useState<Any>(null), [err, setErr] = useState<ApiError | null>(null);
  const { act } = useAct();
  const [again, setAgain] = useState(0);
  useEffect(() => {
    if (prod == null || ship == null) return;
    let live = true;
    const id = setTimeout(() => api("/profitability", { body: { price: Number(f.price) || 0, production_cost: prod, shipping_cost: ship } }).then((x) => { if (live) { setR(x); setErr(null); } }).catch((e) => live && setErr(e)), 300);
    return () => { live = false; clearTimeout(id); };
  }, [f.price, prod, ship, again]);
  const profit = r ? Number(r.contribution_profit) : 0, has = Number(f.price) > 0;
  return (
    <div className="max-w-xl space-y-4">
      <h2 className="text-lg font-semibold">Set your price</h2>
      {pod && <div><p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium">Who prints and ships it? <Help k="partner" /></p><Chips label="" value={f.supplier || (best?.provider ?? "")} onPick={set("supplier")} options={{ ...(best ? { [best.provider]: best.provider.charAt(0).toUpperCase() + best.provider.slice(1) } : {}), printify: "Printify", printful: "Printful", gelato: "Gelato" }} /></div>}
      {!digital && (best && f.production_cost === "" ? <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">Cost from {best.provider}: {money(best.production_cost, best.currency)} to make and {money(best.shipping_cost, best.currency)} to ship. <Nature v={best.nature} /></p>
        : <div className="grid grid-cols-2 gap-3"><Field label="Cost to make" hint="From your supplier"><Input inputMode="decimal" value={f.production_cost} onChange={set("production_cost")} /></Field><Field label="Cost to ship"><Input inputMode="decimal" value={f.shipping_cost} onChange={set("shipping_cost")} /></Field></div>)}
      <Field label="Your price in US dollars"><Input autoFocus inputMode="decimal" className="h-11 text-lg" value={f.price} onChange={set("price")} /></Field>
      {err ? <div className="flex flex-wrap items-center gap-3 rounded-2xl border bg-card p-4 text-sm">{err.code === "fx_missing" ? <>An exchange rate is needed to work out Etsy’s fees. <Go size="sm" run={async () => { if (await act("/finance/fx/auto", { method: "POST" }, { ok: "Rate saved" })) setAgain(again + 1); }}>Get today’s rate</Go></> : err.message}</div>
        : r && <div className={cn("rounded-2xl border p-5", !has ? "bg-card" : profit > 0 ? "border-emerald-600/30 bg-emerald-600/8" : "border-red-600/30 bg-red-600/8")}>
          {has ? <><p className="text-sm">{profit > 0 ? "You keep about" : "You would lose about"}</p><p className="text-3xl font-semibold tracking-tight">{money(Math.abs(profit))} <span className="text-base font-normal text-muted-foreground">per sale{profit > 0 && ` (${Number(r.margin_percent).toFixed(0)}%)`}</span></p></> : <p className="text-sm">Enter a price to see what you would keep.</p>}
          <div className="mt-3 flex flex-wrap gap-2">{[["Lowest without losing money", r.break_even_price], ["Your minimum profit", r.price_for_minimum_margin], ["A healthy profit", r.price_for_target_margin]].map(([l, v]) => v != null && <Button key={l} size="sm" variant="outline" onClick={() => set("price")(Number(v).toFixed(2))}>{l}: {money(v)}</Button>)}</div>
          {has && <details className="mt-3 text-sm"><summary className="cursor-pointer text-muted-foreground">Where the money goes</summary><div className="mt-2">{r.fees.map((x: Any) => <KV key={x.code} k={x.label} v={money(x.amount)} />)}<KV k="Making it" v={money(r.production_cost)} /><KV k="Shipping it" v={money(r.shipping_cost)} /></div></details>}
          <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground"><Nature v="estimated" /> Before advertising <Help k="contribution" /></p>
        </div>}
      <p className="text-sm text-muted-foreground">You can skip this and decide later.</p>
    </div>
  );
}
