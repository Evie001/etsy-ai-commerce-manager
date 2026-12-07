"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AnimatePresence, motion, MotionConfig } from "motion/react";
import { ArrowRight, CircleAlert, ClipboardCheck, Info, Plus, Sparkles, TriangleAlert } from "lucide-react";
import { useAct } from "@/components/act";
import { Artwork } from "@/components/artwork";
import { More } from "@/components/friendly";
import { Async, FigureKey, figureClass, figureKind, Go, Nature, Panel, Tag, useApi } from "@/components/kit";
import { Desk } from "@/components/home/desk";
import type { Proof } from "@/components/home/proof-desk";

type DeskProof = Proof & { id?: string; title?: string };
import { ShopAndWeek, Workflow } from "@/components/journey";
import { PHASE, Progress } from "@/components/simple";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Provenance, SectionStatus, Signed } from "@/components/v2";
import { Any, asset, money, num, when } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Home answers one question: what should I do today? One task leads, with one action; the pictures waiting for the owner lie
 *  on the desk beside it. Where the owner stands is a quiet line above; shop data, the week and numbers step back below. */
export default function Home() {
  const q = useApi("/command", (d: Any) => (d?.discover?.running ? 3000 : 30000));
  const products = useApi<Any[]>("/simple/products");
  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.45, ease: EASE }}>
      <div className="mx-auto w-full max-w-7xl space-y-10 px-4 pt-5 pb-10 md:px-8 md:pt-7 xl:px-10">
        <Workflow />
        <Async q={q} loading={<HomeLoading />}>{(d) => <Body d={d} products={products.data} loadingProducts={products.isPending} />}</Async>
      </div>
    </MotionConfig>
  );
}

const EASE = [0.2, 0.8, 0.2, 1] as const;
// One orchestrated entrance for the hero: label, heading, sentence, action, in reading order. Nothing else enters on load.
const enter = { hidden: { opacity: 0, y: 10 }, shown: { opacity: 1, y: 0 } };
const cascade = { hidden: {}, shown: { transition: { staggerChildren: 0.07, delayChildren: 0.05 } } };

function Body({ d, products, loadingProducts }: { d: Any; products?: Any[]; loadingProducts: boolean }) {
  const { act } = useAct();
  const router = useRouter();
  const [focus, setFocus] = useState<number | null>(null);
  const running = !!d.discover?.running;
  const urgent = d.alerts.filter((a: Any) => a.level === "bad");
  // Background reminders (readiness) and "no strong idea" are not today's work; the latter is answered by Find an idea.
  const work = d.actions.filter((a: Any) => !(a.kind === "check" && a.href === "/readiness") && a.kind !== "preserve");
  const top = work[0];
  const rest = work.slice(1, 5);
  const find = async () => { const r = await act("/simple/discover", { body: {} }); if (r) router.push("/opportunities"); };
  const go = async (a: Any) => { if (a.href === "action:fx") await act("/finance/fx/auto", { method: "POST" }, { ok: "Today’s rate saved" }); else router.push(a.href); };
  const shop = products ?? [];
  const empty = !loadingProducts && shop.length === 0 && (!top || top.kind === "opportunity");
  // The prints on the desk: today's task on top, then up to two waiting products. A product with no picture yet is a blank
  // proof that names it, so the desk always shows the real work and never a stand-in.
  // Beneath today's print, real pictures come first; a blank proof beneath the stack shows only its crop marks.
  const beneath = rest.filter((a: Any) => a.item).sort((x: Any, y: Any) => Number(!!y.item.image) - Number(!!x.item.image));
  const proofs: DeskProof[] = top?.item ? [top, ...beneath].slice(0, 3)
    .map((a: Any, i: number) => ({ key: `${i}-${a.title}`, id: a.item.image ?? undefined, url: a.item.image ? asset(a.item.image, 1400) : undefined,
      cover: i === 0 ? { title: a.item.name ?? ideaName(a.title), note: a.item.type_label ? `${a.item.type_label} · no picture yet` : "No picture yet" } : { title: "", note: "" }, title: a.title as string })) : [];
  const printOf = (a: Any) => proofs.findIndex((p) => p.title === a.title);
  return (
    <>
      {urgent.map((a: Any, i: number) => (
        <p key={i} role="alert" className="sheet flex items-start gap-2 border border-proof/50 px-4 py-3 text-sm"><CircleAlert className="mt-0.5 size-4 shrink-0 text-proof" />{a.text}</p>
      ))}
      {running && <Progress wf={d.discover} title="Looking for ideas" compact />}

      {empty ? <EmptyStudio running={running} find={find} idea={top} go={go} /> : (
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={top?.title ?? "find"} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.18 } }}>
            {top ? <Feature a={top} go={go} proofs={proofs} focus={focus} setFocus={setFocus} /> : <FindIdea running={running} find={find} />}
          </motion.div>
        </AnimatePresence>
      )}

      {!empty && (
        <div className="grid gap-x-10 gap-y-8 lg:grid-cols-12">
          {rest.length > 0 && (
            <section aria-labelledby="up-next" className="lg:col-span-7">
              <div className="mb-1 flex items-baseline justify-between gap-3">
                <h2 id="up-next" className="text-lg font-bold tracking-[-0.015em]">Up next</h2>
                {top && !running && <button onClick={find} className="ink-link inline-flex items-center gap-1.5 text-sm font-medium text-primary"><Sparkles aria-hidden className="size-4" /> Find a new idea</button>}
              </div>
              <ul className="divide-y divide-border/80 border-y border-border/80">
                <AnimatePresence initial={false}>
                  {rest.map((a: Any) => {
                    const n = printOf(a);
                    const lift = n > 0 ? { onPointerEnter: () => setFocus(n), onPointerLeave: () => setFocus(null), onFocus: () => setFocus(n), onBlur: () => setFocus(null) } : {};
                    return (
                      <motion.li key={a.title} layout="position" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                        <button onClick={() => go(a)} {...lift} className="group -mx-2 flex w-[calc(100%+1rem)] items-center gap-4 rounded-md px-2 py-2.5 text-left transition-colors hover:bg-card/70 focus-visible:bg-card/70">
                          {a.item ? <Artwork id={a.item.image} type={a.item.product_type} size="sm" className="w-14 shrink-0 transition-transform duration-200 group-hover:-translate-y-0.5" ratio="aspect-square" />
                            : <span className={cn("flex size-14 shrink-0 items-center justify-center rounded-md", a.urgent ? "bg-proof/12 text-proof" : "bg-muted text-muted-foreground")}>{a.urgent ? <TriangleAlert className="size-5" /> : <ArrowRight className="size-5" />}</span>}
                          <span className="min-w-0 flex-1"><span className="block font-medium text-pretty">{a.title}</span>
                            <span className="block text-[13px] text-muted-foreground">{a.item?.action ?? a.button}{a.provenance && " · practice data"}</span></span>
                          <ArrowRight aria-hidden className="size-4 shrink-0 -translate-x-1 text-muted-foreground opacity-0 transition-[opacity,transform] duration-200 group-hover:translate-x-0 group-hover:opacity-100" />
                        </button>
                      </motion.li>
                    );
                  })}
                </AnimatePresence>
              </ul>
            </section>
          )}
          <div className={cn("space-y-4", rest.length > 0 ? "lg:col-span-5" : "lg:col-span-5 lg:col-start-8")}>
            <StatusStrip d={d} />
          </div>
        </div>
      )}

      <Shelf products={shop} loading={loadingProducts} />

      <ShopAndWeek />

      <More label="Money details and activity" open={false}>
        <Numbers d={d} />
      </More>
    </>
  );
}

/** The featured task. For a product with a picture, its print lies on the desk and the words sit beside it. */
function Feature({ a, go, proofs, focus, setFocus }: { a: Any; go: (a: Any) => Promise<void>; proofs: DeskProof[]; focus: number | null; setFocus: (n: number | null) => void }) {
  const it = a.item;
  const product = it?.type === "product";
  const label = product ? it.action ?? a.button : a.button;
  // Pointing at the main action picks up today's print.
  const lift = { onPointerEnter: () => setFocus(0), onPointerLeave: () => setFocus(null), onFocus: () => setFocus(0), onBlur: () => setFocus(null) };
  const words = (
    <motion.div variants={cascade} initial="hidden" animate="shown" className="flex min-w-0 flex-col justify-center gap-4">
      <motion.h1 variants={enter} className="text-[2.6rem] leading-[0.95] text-balance sm:text-5xl xl:text-[4.1rem]">{it?.name ?? a.title}</motion.h1>
      {(a.urgent || it?.stage || it?.type_label || it?.image_status === "draft" || a.provenance) && (
        <motion.p variants={enter} className="-mt-1 flex flex-wrap items-center gap-2">
          {a.urgent && <Tag tone="bad"><TriangleAlert aria-hidden /> Needs you now</Tag>}
          {it?.stage && <Tag tone="info">{it.stage.label}</Tag>}
          {it?.type_label && <Tag>{it.type_label}</Tag>}
          {it?.image_status === "draft" && <Tag tone="warn" title="This picture was made by the app and has not been approved">Draft picture</Tag>}
          <Provenance p={a.provenance} />
        </motion.p>
      )}
      <motion.p variants={enter} className="max-w-[46ch] text-base leading-relaxed text-pretty text-muted-foreground">
        {it?.missing ? <><span className="font-semibold text-foreground">Still needed: </span>{it.missing}</> : a.why}
      </motion.p>
      <motion.div variants={enter} className="flex flex-wrap items-center gap-x-5 gap-y-3 pt-1">
        <Go size="lg" className="h-12 px-5 text-[15px] max-sm:w-full" run={() => go({ ...a, href: it?.href ?? a.href })} {...(proofs.length ? lift : {})}>{label} <ArrowRight /></Go>
        {product && <Link href={`/products/${it.id}`} className="ink-link text-sm font-medium text-muted-foreground hover:text-foreground">Open product</Link>}
      </motion.div>
    </motion.div>
  );
  if (!proofs.length)
    return (
      <section aria-label="Do this next" className="max-w-4xl py-4 md:py-8">{words}</section>
    );
  return (
    <section aria-label="Do this next" className="grid items-center gap-x-10 gap-y-2 lg:grid-cols-12">
      <Desk proofs={proofs} focus={focus} alt={it.name} type={it.product_type} className="-mx-4 aspect-[4/3] sm:aspect-[16/9] md:-mx-6 lg:col-span-7 lg:mx-0 lg:-ml-6 lg:aspect-[4/3]" />
      <div className="lg:col-span-5">{words}</div>
    </section>
  );
}

function FindIdea({ running, find }: { running: boolean; find: () => Promise<void> }) {
  return (
    <section aria-label="Find an idea" className="flex max-w-3xl flex-col justify-center gap-4 py-4 md:py-8">
      <h1 className="text-[2.6rem] leading-[0.95] text-balance sm:text-5xl xl:text-[4.1rem]">What will you make next?</h1>
      <p className="max-w-xl text-[15px] leading-relaxed text-muted-foreground">Find an idea looks at your results and free market data, then shows only ideas that pass every check. Finding none is a valid answer.</p>
      <div className="pt-2"><Go size="lg" className="h-11 px-4" disabled={running} run={find}><Sparkles /> {running ? "Looking…" : "Find an idea"}</Go></div>
    </section>
  );
}

/** A brand-new shop: the desk holds blank proofs, plainly marked as examples, and the words offer one way in. */
const EXAMPLES: DeskProof[] = [
  { key: "ex-1", cover: { title: "Your first product", note: "Example · nothing made yet" } },
  { key: "ex-2", cover: { title: "", note: "" } },
  { key: "ex-3", cover: { title: "", note: "" } },
];
function EmptyStudio({ running, find, idea, go }: { running: boolean; find: () => Promise<void>; idea?: Any; go: (a: Any) => Promise<void> }) {
  return (
    <section aria-label="Your studio" className="grid items-center gap-x-10 gap-y-2 lg:grid-cols-12">
      <Desk proofs={EXAMPLES} focus={null} alt="" className="-mx-4 aspect-[4/3] sm:aspect-[16/9] md:-mx-6 lg:col-span-7 lg:mx-0 lg:-ml-6 lg:aspect-[4/3]" />
      <div className="flex flex-col gap-4 lg:col-span-5">
        <h1 className="text-[2.6rem] leading-[0.95] text-balance sm:text-5xl xl:text-[4.1rem]">Start your first product</h1>
        <p className="max-w-[46ch] text-base leading-relaxed text-pretty text-muted-foreground">Pick an idea backed by evidence, or start from your own. The app prepares the listing, picture prompts and files. You add the pictures and decide.</p>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3 pt-1">
          <Go size="lg" className="h-12 px-5 text-[15px] max-sm:w-full" disabled={running} run={find}><Sparkles /> {running ? "Looking…" : "Find an idea"}</Go>
          <Link href="/create?manual=1" className="ink-link text-sm font-medium text-muted-foreground hover:text-foreground">Start from my own idea</Link>
        </div>
        {idea && <p className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-border/70 pt-3 text-sm text-muted-foreground">Idea waiting: <button className="font-medium text-foreground underline underline-offset-4 decoration-border hover:decoration-current" onClick={() => go(idea)}>{ideaName(idea.title)}</button> <Provenance p={idea.provenance} /></p>}
      </div>
    </section>
  );
}

/** "Look at a promising idea: “Name”" names the idea once the label beside it already says what it is. */
const ideaName = (t: string) => t.replace(/^Look at a promising idea:\s*/, "").replace(/^“(.*)”$/, "$1");

/** Every product being worked on, recognisable by its picture. */
function Shelf({ products, loading }: { products: Any[]; loading: boolean }) {
  if (loading) return <div className="grid grid-cols-2 gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="aspect-[4/3] rounded-2xl" />)}</div>;
  if (!products.length) return null;
  return (
    <section aria-labelledby="shelf">
      <div className="mb-3 flex items-end justify-between gap-2">
        <h2 id="shelf" className="text-xl font-bold tracking-[-0.015em]">Your products</h2>
        <Link href="/products" className="text-sm font-medium text-primary">All products</Link>
      </div>
      <ul className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
        {products.slice(0, 7).map((p) => {
          const ph = PHASE[p.phase] ?? PHASE.preparing;
          return (
            <li key={p.id}>
              <Link href={`/products/${p.id}?tab=${ph.tab}`} className="group block rounded-lg p-1.5 transition-colors hover:bg-card hover:shadow-sheet">
                <Artwork id={p.thumb} type={p.product_type} label={p.type_label} />
                <span className="mt-2 block px-1 text-sm font-semibold text-pretty group-hover:text-primary">{p.name}</span>
                <span className="block px-1 text-xs text-muted-foreground">{ph.label}{p.environment === "simulation" ? " · practice" : ""}</span>
              </Link>
            </li>
          );
        })}
        <li>
          <Link href="/create?manual=1" className="m-1.5 flex aspect-[4/3] flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-input text-sm text-muted-foreground transition-colors hover:border-primary hover:text-primary">
            <Plus className="size-6" /> New product
          </Link>
        </li>
      </ul>
    </section>
  );
}

/** Results and launch status in one quiet line each: what the shop has earned, from recorded figures. Details live on their own pages. */
function StatusStrip({ d }: { d: Any }) {
  const p = d.position, cur = p.currency, sim = d.environment === "simulation";
  const r = useApi("/readiness", 60000);
  const next = r.data?.next?.first;
  return (
    <div className="sheet space-y-1 p-4 text-sm">
      <Link href="/finance" className="flex items-baseline justify-between gap-2 rounded-lg hover:text-primary">
        <span className="folio-label text-muted-foreground">{sim ? "Profit so far (practice)" : "Profit so far"}</span>
        <Signed v={p.realized_profit} cur={cur} nature={p.nature} className="text-[1.75rem] leading-none font-extrabold tracking-[-0.02em] normal-nums" />
      </Link>
      <p className="text-xs text-muted-foreground">{money(p.revenue, cur)} sales, {money(p.expenses, cur)} costs{sim ? ". Practice figures: nothing real was sold or spent." : "."}</p>
      {d.mode === "development" && (
        <Link href="/readiness" className="mt-3 flex items-start gap-2 border-t pt-3 underline-offset-4 hover:underline">
          <ClipboardCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <span className="min-w-0"><span className="block font-medium">Before launch</span><span className="block text-xs text-muted-foreground">{next ? `Next: ${next.title}` : "See what is left"}</span></span>
        </Link>
      )}
    </div>
  );
}

function Numbers({ d }: { d: Any }) {
  const p = d.position, cur = p.currency, sim = d.environment === "simulation";
  return (
    <div className="space-y-4">
      <FigureKey />
      {d.alerts.filter((a: Any) => a.level !== "bad").map((a: Any, i: number) => <p key={i} className="flex items-start gap-2 text-sm text-muted-foreground"><Info className="mt-0.5 size-4 shrink-0 text-sky-600" />{a.text}</p>)}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MoneyCard label="Profit so far" value={<Signed v={p.realized_profit} cur={cur} nature={p.nature} />} note="Sales minus costs, from recorded figures." nature={p.nature} />
        <MoneyCard label="Sales" value={money(p.revenue, cur)} note="Recorded orders." nature={p.nature} />
        <MoneyCard label="Costs" value={money(p.expenses, cur)} note="Fees, materials and other recorded costs." nature={p.nature} />
        <MoneyCard label="Waiting for payout" value={money(p.pending_payouts, cur)} note="Sold, not yet paid out by Etsy." nature={sim ? "simulated" : "estimated"} />
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Count label="Live products" v={d.products.active} href="/performance" />
        <Count label="Being made" v={d.products.in_development + d.products.quality_review} href="/products" />
        <Count label="Ready to publish" v={d.products.ready} href="/listings" />
        <Count label="Orders (all time)" v={d.orders.total} note={d.orders.open ? `${d.orders.open} open` : undefined} href="/orders" />
        <Count label="Experiments running" v={d.experiments.running} href="/performance?tab=experiments" />
        <Count label="Ideas passing checks" v={d.opportunities.passing} note={`${d.opportunities.validated} with measured demand${sim ? " (practice data)" : ""}`} href="/opportunities" />
      </div>
      {d.recent_decisions.length > 0 && (
        <Panel title="Recent decisions" flush actions={<Link className={buttonVariants({ size: "sm", variant: "ghost" })} href="/performance?tab=decisions">All decisions</Link>}>
          <ul className="divide-y text-sm">{d.recent_decisions.map((x: Any) => <li key={x.id} className="flex flex-wrap items-center gap-2 px-4 py-2"><Tag>{x.decision.replace(/_/g, " ")}</Tag><span className="min-w-0 flex-1 truncate">{x.name}</span><span className="text-xs text-muted-foreground">{when(x.at)}</span></li>)}</ul>
        </Panel>
      )}
      <SectionStatus section="command" />
    </div>
  );
}

function MoneyCard({ label, value, note, nature }: { label: string; value: React.ReactNode; note?: string; nature?: string }) {
  return (
    <div className="sheet p-4">
      <div className="flex items-center justify-between gap-2"><p className="text-xs text-muted-foreground">{label}</p><Nature v={nature} /></div>
      <p className="mt-1 text-xl font-semibold">{typeof value === "string" ? <span className={cn("inline-block", figureClass(figureKind(nature)))}>{value}</span> : value}</p>
      {note && <p className="mt-1 text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}

function Count({ label, v, note, href }: { label: string; v: number; note?: string; href: string }) {
  return (
    <Link href={href} className="sheet p-3 transition-colors hover:bg-muted/60">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-lg font-semibold tabular-nums">{num(v)}</p>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </Link>
  );
}

/** Loading in the shape of the page it becomes: the proofs on the left, the headline and its action on the right. */
function HomeLoading() {
  return (
    <div className="grid items-center gap-8 py-6 md:grid-cols-12">
      <Skeleton className="mx-auto aspect-[4/3] w-full max-w-lg rounded-2xl md:col-span-7" />
      <div className="space-y-4 md:col-span-5">
        <Skeleton className="h-12 w-4/5 rounded-lg" />
        <Skeleton className="h-12 w-3/5 rounded-lg" />
        <Skeleton className="h-4 w-full rounded" />
        <Skeleton className="h-4 w-11/12 rounded" />
        <Skeleton className="h-10 w-48 rounded-md" />
      </div>
    </div>
  );
}
