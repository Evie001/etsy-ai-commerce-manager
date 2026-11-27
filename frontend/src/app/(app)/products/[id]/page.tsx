"use client";

import { use, useState } from "react";
import { ArrowRight, CheckCircle2, Circle, PartyPopper, Wand2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMe } from "@/components/me";
import { SimpleWorkspace } from "@/components/workspace";
import { useAct } from "@/components/act";
import { Help } from "@/components/friendly";
import { Async, Go, Page, Tag, useApi, useTab } from "@/components/kit";
import { Button, buttonVariants } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any } from "@/lib/api";
import { STAGE, STAGES } from "@/lib/words";
import { Costs } from "@/components/product/costs";
import { DesignTab } from "@/components/product/design";
import { FilesTab } from "@/components/product/files";
import { ImagesTab } from "@/components/product/images";
import { ListingTab } from "@/components/product/listing";
import { LogTab } from "@/components/product/log";
import { cn } from "@/lib/utils";

const FIX_TAB: Record<string, string> = { design_missing: "design", human_contribution: "design", print_quality: "design", simulated_design: "design", files_missing: "files", images_missing: "images", image_rights: "images", stale_mockup: "images", simulated_image: "images", production_partner: "listing", price_missing: "costs" };

export default function ProductPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const me = useMe();
  const advanced = useSearchParams().get("view") === "advanced";
  return me.simple && !advanced ? <SimpleWorkspace id={id} /> : <AdvancedProduct id={id} />;
}

function AdvancedProduct({ id }: { id: string }) {
  const q = useApi(`/products/${id}`);
  return <Async q={q}>{(p: Any) => <Product p={p} />}</Async>;
}

function Product({ p }: { p: Any }) {
  const st = STAGE[p.stage] ?? STAGE.design;
  const digital = p.business_model === "digital";
  // Chosen once: finishing a step must not throw the owner onto another tab.
  const [initial] = useState(digital && !p.designs.length ? "files" : st.tab);
  const [tab, setTab] = useTab(initial);
  const pages = [["design", "1. Design"], ...(digital ? [["files", "2. Files"]] : []), ["images", `${digital ? 3 : 2}. Pictures`], ["costs", `${digital ? 4 : 3}. Price and costs`], ["listing", `${digital ? 5 : 4}. Listing and approval`], ["log", "History"]];
  return (
    <Page title={p.name} sub={<span className="inline-flex flex-wrap items-center gap-2">{p.type_label}<Tag tone={p.environment === "live" ? "good" : "sim"}>{p.environment === "live" ? "Real shop" : "Practice"}</Tag><span className="text-xs">{p.sku}</span></span>}>
      <NextStep p={p} go={setTab} digital={digital} tab={tab} />
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <div className="overflow-x-auto"><TabsList>{pages.map(([k, l]) => <TabsTrigger key={k} value={k} aria-label={l.replace(/^\d\. /, "")}>{l}</TabsTrigger>)}</TabsList></div>
        <TabsContent value="design" className="mt-4"><DesignTab p={p} /></TabsContent>
        {digital && <TabsContent value="files" className="mt-4"><FilesTab p={p} /></TabsContent>}
        <TabsContent value="images" className="mt-4"><ImagesTab p={p} /></TabsContent>
        <TabsContent value="costs" className="mt-4"><Costs key={p.updated_at} p={p} /></TabsContent>
        <TabsContent value="listing" className="mt-4"><ListingTab p={p} /></TabsContent>
        <TabsContent value="log" className="mt-4"><LogTab p={p} /></TabsContent>
      </Tabs>
    </Page>
  );
}

function NextStep({ p, go, digital, tab }: { p: Any; go: (t: string) => void; digital: boolean; tab: string }) {
  const { act } = useAct();
  const list = useApi(`/products/${p.id}/checklist`);
  const [show, setShow] = useState(false);
  const st = STAGE[p.stage] ?? STAGE.design, at = STAGES.indexOf(p.stage);
  const approved = p.designs.some((d: Any) => d.status === "approved");
  const canPrepare = ["mockups", "listing", "compliance"].includes(p.stage) && (approved || (digital && p.files.length > 0)) && !p.listings.some((l: Any) => ["approved", "etsy_draft", "published"].includes(l.status)) && (p.images.length === 0 || p.listings.length === 0);
  const need = p.stage === "design" && digital && !p.designs.length ? "files" : st.tab;
  const rep = p.compliance, must: Any[] = p.stage === "compliance" && rep?.current && rep.verdict === "fail" ? rep.findings.filter((f: Any) => f.severity === "block") : [];
  const li = p.listings.find((l: Any) => l.id === rep?.listing_id) ?? p.listings.at(-1);
  const drafts = p.images.filter((i: Any) => i.status === "draft" && !i.simulated).length;
  // Steps that are a single safe click are done right here.
  const direct: [string, () => Promise<Any>] | null = p.stage === "mockups" && drafts ? [`Approve ${drafts} picture${drafts > 1 ? "s" : ""}`, () => act(`/products/${p.id}/images/approve-all`, { method: "POST" }, { ok: "Pictures approved" })]
    : p.stage === "compliance" && !must.length && li ? ["Check now", () => act(`/listings/${li.id}/review`, { body: {} }, { ok: "Checked" })] : null;
  const title = need === "files" ? "Add the files buyers will download" : must.length ? `Fix ${must.length} thing${must.length > 1 ? "s" : ""} before you can approve it` : st.next;
  const todo = (list.data ?? []).filter((c: Any) => !c.done && !c.optional).length;
  if (p.stage === "published")
    return <section className="flex flex-wrap items-center gap-4 rounded-2xl border border-emerald-600/30 bg-emerald-600/8 p-5"><PartyPopper className="size-7 text-emerald-700 dark:text-emerald-300" /><div className="min-w-0 flex-1"><p className="text-lg font-semibold">{st.next}</p><p className="text-sm text-muted-foreground">{st.help}</p></div><Link href="/create" className={buttonVariants()}>Create another</Link></section>;
  return (
    <section aria-label="Next step" className="rounded-2xl border border-primary/40 bg-primary/5 p-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="min-w-0 flex-1 basis-60"><p className="text-xs font-medium text-primary">Next step</p><p className="text-lg font-semibold text-pretty">{title}</p><p className="text-sm text-muted-foreground">{need === "files" ? "The app can build a planner or a budget workbook for you." : st.help}</p></div>
        {canPrepare && <Go size="lg" run={() => act(`/products/${p.id}/prepare`, { body: {} }, { ok: "Ready for you to check" })}><Wand2 /> Prepare everything for me</Go>}
        {direct && !canPrepare && <Go size="lg" run={direct[1]}>{direct[0]}</Go>}
        {tab !== need ? <Button size="lg" variant={canPrepare || direct ? "outline" : "default"} onClick={() => go(need)}>{canPrepare ? "Do it myself" : direct ? "Look first" : "Take me there"} <ArrowRight /></Button> : !direct && !canPrepare && <span className="text-sm text-muted-foreground">You are in the right place. Continue below.</span>}
      </div>
      {must.length > 0 && <ul className="mt-3 space-y-1.5">{must.map((f: Any) => <li key={f.code + f.evidence} className="flex items-start gap-2 text-sm"><Tag tone="bad">Must fix</Tag><span>{f.message}</span>{FIX_TAB[f.code] && FIX_TAB[f.code] !== tab && <button className="font-medium text-primary underline underline-offset-2" onClick={() => go(FIX_TAB[f.code])}>Fix it</button>}</li>)}</ul>}
      <div className="mt-4 flex items-center gap-1" role="img" aria-label={`Step ${at + 1} of ${STAGES.length}: ${st.label}`}>{STAGES.map((s, i) => <span key={s} className={cn("h-1.5 flex-1 rounded-full", i < at ? "bg-primary" : i === at ? "bg-primary/50" : "bg-muted")} />)}</div>
      <button className="mt-2 text-sm font-medium underline-offset-2 hover:underline" aria-expanded={show} onClick={() => setShow(!show)}>{show ? "Hide checklist" : todo ? `${todo} thing${todo > 1 ? "s" : ""} left before it is on Etsy` : "Show checklist"}</button>
      {show && <ul className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-2">{(list.data ?? []).map((c: Any) => (
        <li key={c.label}><button onClick={() => go(c.tab)} className="flex w-full items-start gap-2 rounded-lg p-1 text-left text-sm hover:bg-muted">{c.done ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Done" /> : <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="To do" />}<span><span className={c.done ? "text-muted-foreground" : "font-medium"}>{c.label}</span>{c.optional && <span className="text-xs text-muted-foreground"> (recommended)</span>}<span className="block text-xs text-muted-foreground">{c.hint}</span></span></button></li>))}
        <li className="flex items-center gap-1.5 p-1 text-xs text-muted-foreground">Why so many checks? <Help text="Etsy can remove listings, or close shops, that break its rules. These checks catch the common problems before buyers or Etsy see them." /></li></ul>}
    </section>
  );
}
