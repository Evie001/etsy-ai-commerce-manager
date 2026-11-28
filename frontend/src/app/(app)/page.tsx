"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, CircleAlert, ClipboardCheck, Info, Plus, Sparkles, TriangleAlert } from "lucide-react";
import { useAct } from "@/components/act";
import { Artwork } from "@/components/artwork";
import { Chart } from "@/components/charts";
import { More } from "@/components/friendly";
import { Async, Go, Nature, Panel, Tag, useApi } from "@/components/kit";
import { Journey } from "@/components/journey";
import { useMe } from "@/components/me";
import { PHASE, Progress } from "@/components/simple";
import { StudioIllustration } from "@/components/studio-art";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Provenance, SectionStatus, Signed } from "@/components/v2";
import { Any, money, num, when } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Home answers one question: what should I do today? The work itself leads; numbers and checklists step back. */
export default function Home() {
  const me = useMe();
  const q = useApi("/command", (d: Any) => (d?.discover?.running ? 3000 : 30000));
  const products = useApi<Any[]>("/simple/products");
  const first = me.user.name ? me.user.name.split(" ")[0] : "";
  const h = new Date().getHours();
  const hello = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  return (
    <div className="mx-auto w-full max-w-7xl space-y-8 px-4 pt-3 pb-10 md:px-8 md:pt-4">
      <header>
        <p className="text-sm text-muted-foreground">{new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</p>
        <h1 className="mt-1 text-[2rem] leading-tight font-semibold md:text-[2.6rem]">{hello}{first ? `, ${first}` : ""}.</h1>
      </header>
      <Async q={q} rows={3}>{(d) => <Body d={d} products={products.data} loadingProducts={products.isPending} />}</Async>
    </div>
  );
}

function Body({ d, products, loadingProducts }: { d: Any; products?: Any[]; loadingProducts: boolean }) {
  const { act } = useAct();
  const router = useRouter();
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
  return (
    <>
      {urgent.map((a: Any, i: number) => (
        <p key={i} role="alert" className="flex items-start gap-2 rounded-2xl bg-red-600/10 px-4 py-3 text-sm text-red-900 dark:text-red-100"><CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600" />{a.text}</p>
      ))}
      {running && <Progress wf={d.discover} title="Looking for ideas" compact />}

      {empty ? <EmptyStudio running={running} find={find} idea={top} go={go} /> : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
          {top ? <Feature a={top} go={go} /> : <FindIdea running={running} find={find} />}
          <aside className="space-y-6" aria-label="Up next and status">
            {rest.length > 0 && (
              <section aria-labelledby="up-next">
                <h2 id="up-next" className="mb-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase">Up next</h2>
                <ul className="space-y-1">{rest.map((a: Any, i: number) => (
                  <li key={a.title + i}>
                    <button onClick={() => go(a)} className="flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-muted">
                      {a.item ? <Artwork id={a.item.image} type={a.item.product_type} size="sm" className="w-14 shrink-0" ratio="aspect-square" />
                        : <span className={cn("flex size-14 shrink-0 items-center justify-center rounded-xl", a.urgent ? "bg-amber-500/15 text-amber-700 dark:text-amber-300" : "bg-muted text-muted-foreground")}>{a.urgent ? <TriangleAlert className="size-5" /> : <ArrowRight className="size-5" />}</span>}
                      <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-pretty">{a.title}</span>
                        <span className="block text-xs text-muted-foreground">{a.item?.action ?? a.button}{a.provenance && " · practice data"}</span></span>
                    </button>
                  </li>))}</ul>
              </section>
            )}
            <StatusStrip d={d} />
            {top && !running && <button onClick={find} className="flex w-full items-center gap-2 rounded-xl px-2 py-2 text-sm font-medium text-primary hover:bg-muted"><Sparkles className="size-4" /> Find a new idea</button>}
          </aside>
        </div>
      )}

      <Journey />

      <Shelf products={shop} loading={loadingProducts} />

      <More label="Money details, budgets and activity" open={false}>
        <Numbers d={d} />
      </More>
    </>
  );
}

/** The featured task. For a product, the product itself leads: its picture, name, stage and one specific action. */
function Feature({ a, go }: { a: Any; go: (a: Any) => Promise<void> }) {
  const it = a.item;
  const product = it?.type === "product";
  const label = product ? it.action ?? a.button : a.button;
  if (!it) {
    return (
      <section aria-label="Do this next" className={cn("flex flex-col justify-center gap-3 rounded-3xl p-7 md:p-9", a.urgent ? "bg-amber-500/12" : "bg-card ring-1 ring-border/70")}>
        <p className="flex items-center gap-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase">{a.urgent && <TriangleAlert className="size-4 text-amber-600" />}{a.urgent ? "Needs you now" : "Do this next"}</p>
        <h2 className="font-display text-2xl font-semibold text-pretty md:text-3xl">{a.title}</h2>
        <p className="max-w-xl text-[15px] text-muted-foreground">{a.why}</p>
        <div className="pt-2"><Go size="lg" run={() => go(a)}>{label} <ArrowRight /></Go></div>
      </section>
    );
  }
  return (
    <section aria-label="Do this next" className="grid overflow-hidden rounded-3xl bg-card ring-1 ring-border/70 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <Artwork id={it.image} type={it.product_type} label={it.image ? undefined : "No picture yet"} alt={it.image ? `${it.name}` : ""} size="lg" className="rounded-none" ratio="aspect-[4/3] md:aspect-auto md:min-h-[22rem]" />
      <div className="flex flex-col justify-center gap-3 p-6 md:p-8">
        <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Do this next</p>
        <div className="flex flex-wrap gap-1.5">
          {it.stage && <Tag tone="info">{it.stage.label}</Tag>}
          {it.type_label && <Tag>{it.type_label}</Tag>}
          {it.image_status === "draft" && <Tag tone="warn" title="This picture was made by the app and has not been approved">Draft picture</Tag>}
          <Provenance p={a.provenance} />
        </div>
        <h2 className="font-display text-[1.9rem] leading-tight font-semibold text-pretty md:text-[2.3rem]">{it.name}</h2>
        {it.missing ? <p className="text-[15px]"><span className="font-semibold">Still needed: </span><span className="text-muted-foreground">{it.missing}</span></p>
          : <p className="text-[15px] text-muted-foreground">{a.why}</p>}
        <div className="flex flex-wrap items-center gap-4 pt-2">
          <Go size="lg" className="max-sm:w-full" run={() => go({ ...a, href: it.href ?? a.href })}>{label} <ArrowRight /></Go>
          {product && <Link href={`/products/${it.id}`} className="text-sm font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">Open product</Link>}
        </div>
      </div>
    </section>
  );
}

function FindIdea({ running, find }: { running: boolean; find: () => Promise<void> }) {
  return (
    <section aria-label="Find an idea" className="flex flex-col justify-center gap-3 rounded-3xl bg-card p-7 ring-1 ring-border/70 md:p-9">
      <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Nothing waiting</p>
      <h2 className="font-display text-3xl font-semibold">What will you make next?</h2>
      <p className="max-w-xl text-[15px] text-muted-foreground">Find an idea looks at your results, your budget and free market data, then shows only ideas that pass every check. Finding none is a valid answer.</p>
      <div className="pt-2"><Go size="lg" disabled={running} run={find}><Sparkles /> {running ? "Looking…" : "Find an idea"}</Go></div>
    </section>
  );
}

/** A brand-new shop: an inviting, accurate empty studio with one way in. */
function EmptyStudio({ running, find, idea, go }: { running: boolean; find: () => Promise<void>; idea?: Any; go: (a: Any) => Promise<void> }) {
  return (
    <section aria-label="Your studio" className="grid items-center gap-6 overflow-hidden rounded-3xl bg-card ring-1 ring-border/70 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <StudioIllustration className="h-full max-h-80 w-full bg-[var(--desk)]" />
      <div className="space-y-3 p-6 md:p-8">
        <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">Your studio is empty</p>
        <h2 className="font-display text-3xl font-semibold">Start your first product</h2>
        <p className="text-[15px] text-muted-foreground">Pick an idea backed by evidence, or start from your own. The app prepares the listing, picture prompts and files; you add the pictures and decide.</p>
        {idea && <p className="text-sm">There {idea.title.match(/^\d+/) ? "are ideas" : "is an idea"} waiting: <button className="font-medium text-primary underline-offset-2 hover:underline" onClick={() => go(idea)}>{idea.title}</button> <Provenance p={idea.provenance} /></p>}
        <div className="flex flex-wrap items-center gap-4 pt-2">
          <Go size="lg" disabled={running} run={find}><Sparkles /> {running ? "Looking…" : "Find an idea"}</Go>
          <Link href="/create?manual=1" className="text-sm font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">Start from my own idea</Link>
        </div>
      </div>
    </section>
  );
}

/** Every product being worked on, recognisable by its picture. */
function Shelf({ products, loading }: { products: Any[]; loading: boolean }) {
  if (loading) return <div className="grid grid-cols-2 gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="aspect-[4/3] rounded-2xl" />)}</div>;
  if (!products.length) return null;
  return (
    <section aria-labelledby="shelf">
      <div className="mb-3 flex items-end justify-between gap-2">
        <h2 id="shelf" className="font-display text-xl font-semibold">Your products</h2>
        <Link href="/products" className="text-sm font-medium text-primary">All products</Link>
      </div>
      <ul className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
        {products.slice(0, 7).map((p) => {
          const ph = PHASE[p.phase] ?? PHASE.preparing;
          return (
            <li key={p.id}>
              <Link href={`/products/${p.id}?tab=${ph.tab}`} className="group block rounded-2xl p-1.5 hover:bg-muted">
                <Artwork id={p.thumb} type={p.product_type} label={p.type_label} />
                <span className="mt-2 block px-1 text-sm font-semibold text-pretty group-hover:text-primary">{p.name}</span>
                <span className="block px-1 text-xs text-muted-foreground">{ph.label}{p.environment === "simulation" ? " · practice" : ""}</span>
              </Link>
            </li>
          );
        })}
        <li>
          <Link href="/create?manual=1" className="flex aspect-[4/3] flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-border text-sm text-muted-foreground hover:border-primary hover:text-primary">
            <Plus className="size-6" /> New product
          </Link>
        </li>
      </ul>
    </section>
  );
}

/** Money and launch status in one quiet line each; details live on their own pages. */
function StatusStrip({ d }: { d: Any }) {
  const p = d.position, cur = p.currency, sim = d.environment === "simulation";
  const r = useApi("/readiness", 60000);
  const next = r.data?.next?.first;
  return (
    <div className="space-y-1 rounded-2xl bg-muted/60 p-4 text-sm">
      <Link href="/finance" className="flex items-baseline justify-between gap-2 rounded-lg hover:text-primary">
        <span className="text-muted-foreground">{sim ? "Can spend (practice)" : "Can spend now"}</span>
        <span className="font-display text-xl font-semibold tabular-nums">{money(p.spendable, cur)}</span>
      </Link>
      <p className="text-xs text-muted-foreground">{sim ? "Simulated money: no real deposit, nothing real spent." : p.capital_status === "planned" ? "No deposit recorded yet." : `Above your ${money(p.reserve_minimum, cur)} reserve.`}</p>
      {d.mode === "development" && (
        <Link href="/readiness" className="mt-3 flex items-start gap-2 border-t border-border/70 pt-3 hover:text-primary">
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
      {d.alerts.filter((a: Any) => a.level !== "bad").map((a: Any, i: number) => <p key={i} className="flex items-start gap-2 text-sm text-muted-foreground"><Info className="mt-0.5 size-4 shrink-0 text-sky-600" />{a.text}</p>)}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Figure label="Available cash" value={<Signed v={p.available_cash} cur={cur} />} note={p.explain.available_cash} nature={p.nature} />
        <Figure label={p.capital_status === "recorded" ? "Recorded capital" : sim ? "Simulated capital" : "Planned capital"} value={money(p.capital_status === "planned" && !sim ? p.planned_capital : p.starting_capital, cur)}
          note={p.capital_status === "recorded" ? `Deposits${Number(p.withdrawals) ? `, ${money(p.withdrawals, cur)} withdrawn` : ""}.` : sim ? "Your planned amount, used as simulated money for practice. No real deposit is recorded and no real money is spent." : "A plan only: no deposit is recorded, so nothing here can be spent yet."}
          nature={p.capital_status === "planned" && !sim ? "planned" : p.nature} />
        <Figure label="Waiting or set aside" value={money(Number(p.pending_payouts) + Number(p.committed) + Number(p.reserved), cur)} note={`${money(p.pending_payouts, cur)} not yet paid out by Etsy, ${money(p.committed, cur)} committed, ${money(p.reserved, cur)} reserved for approved charges. None of it can be spent.`} nature={sim ? "simulated" : "estimated"} />
        <Figure label="Profit so far" value={<Signed v={p.realized_profit} cur={cur} />} note={`${money(p.revenue, cur)} sales, ${money(p.expenses, cur)} costs`} nature={p.nature} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Money over 90 days" sub="Starting amount plus results. Payouts not received yet are not counted." className="lg:col-span-2" actions={<Nature v={p.nature === "planned" ? "estimated" : p.nature} />}>
          <Chart label="Money over 90 days" data={d.capital_series} x="date" kind="area" fmt={(v) => money(v, cur)} series={[{ key: "capital", label: "Money", color: 1 }]} />
        </Panel>
        <Panel title="Spending limits" sub={`Kept in reserve: ${money(p.reserve_minimum, cur)} · can be spent now: ${money(p.spendable, cur)}`} actions={<Link className="text-xs font-medium text-primary" href="/finance?tab=capital">Change limits</Link>}>
          <ul className="space-y-2.5 text-sm">{p.budgets.map((b: Any) => (
            <li key={b.key}><div className="flex justify-between gap-2"><span>{b.label}</span><span className={cn("tabular-nums", b.over && "font-semibold text-destructive")}>{money(b.used, cur)} / {money(b.limit, cur)}</span></div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label={b.label} aria-valuenow={Math.min(100, b.percent ?? (Number(b.used) > 0 ? 100 : 0))} aria-valuemin={0} aria-valuemax={100}>
                <div className={cn("h-full", b.over ? "bg-red-600" : (b.percent ?? 0) >= 80 ? "bg-amber-500" : "bg-primary")} style={{ width: `${Math.min(100, b.percent ?? (Number(b.used) > 0 ? 100 : 0))}%` }} /></div></li>))}</ul>
        </Panel>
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

function Figure({ label, value, note, nature }: { label: string; value: React.ReactNode; note?: string; nature?: string }) {
  return (
    <div className="rounded-2xl bg-card p-4 ring-1 ring-border/70">
      <div className="flex items-center justify-between gap-2"><p className="text-xs text-muted-foreground">{label}</p>{nature === "planned" ? <Tag tone="warn" title="A plan, not proof that money was deposited">Planned</Tag> : <Nature v={nature} />}</div>
      <p className="mt-1 text-xl font-semibold tabular-nums">{value}</p>
      {note && <p className="mt-1 text-xs text-muted-foreground">{note}</p>}
    </div>
  );
}

function Count({ label, v, note, href }: { label: string; v: number; note?: string; href: string }) {
  return (
    <Link href={href} className="rounded-2xl bg-card p-3 ring-1 ring-border/70 hover:bg-muted/50">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-lg font-semibold tabular-nums">{num(v)}</p>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </Link>
  );
}
