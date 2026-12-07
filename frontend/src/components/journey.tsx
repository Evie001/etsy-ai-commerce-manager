"use client";

/** Home guidance in two quiet parts: where the owner is in research → product → listing → results → decision (a progress line,
 *  never a second call to action), and the shop data and this week's lead, which sit below today's task. */
import Link from "next/link";
import { ArrowRight, Check, CircleAlert } from "lucide-react";
import { Tag, useApi } from "@/components/kit";
import { Any, day } from "@/lib/api";
import { cn } from "@/lib/utils";

function useStages() {
  const shop = useApi("/shopdata");
  const week = useApi("/review/weekly");
  const ideas = useApi("/intel/opportunities");
  const products = useApi<Any[]>("/simple/products");
  if (!shop.data || !week.data) return null;
  const s = shop.data, w = week.data;
  const nIdeas = ideas.data?.items?.length ?? 0, nProducts = products.data?.length ?? 0;
  const listed = s.listings.filter((l: Any) => l.on_etsy).length;
  const step = (k: string) => s.steps.find((x: Any) => x.key === k)?.done;
  const stages = [
    { key: "research", label: "Research", href: "/research/inbox", done: nIdeas > 0, detail: nIdeas ? `${nIdeas} idea(s)` : "Compare ideas for one buyer" },
    { key: "product", label: "Product", href: "/products", done: nProducts > 0 || listed > 0, detail: nProducts ? `${nProducts} product(s)` : "Make the product you chose" },
    { key: "listing", label: "Listing", href: "/shop?tab=listings", done: listed > 0, detail: listed ? `${listed} on Etsy` : "Add the listing that is on Etsy" },
    { key: "results", label: "Results", href: s.next ? `/shop?tab=${s.next.tab}` : "/shop?tab=profit", done: !!(step("traffic") && step("statement")),
      detail: step("statement") ? "Traffic and money recorded" : "Record traffic and import a statement" },
    { key: "decision", label: "Decision", href: "/performance?tab=review", done: !!w.items.length && !w.lead, detail: w.lead ? `${w.lead.product.name}: ${w.lead.diagnosis.title}` : "Weekly review" },
  ];
  return { s, w, stages, current: stages.find((x) => !x.done) ?? stages[4] };
}

/** Where the owner stands, as one line of text. It orients; today's task above the fold is the only thing that asks for a click. */
export function Workflow() {
  const j = useStages();
  if (!j) return <div className="h-5" aria-hidden />;
  return (
    <nav aria-labelledby="workflow-title">
      <h2 id="workflow-title" className="sr-only">Your workflow</h2>
      <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[13px] text-muted-foreground sm:gap-x-1">
        {j.stages.map((x, n) => {
          const now = x === j.current;
          return (
            <li key={x.key} className="flex items-center gap-1">
              {n > 0 && <span aria-hidden className="mx-1 hidden h-px w-5 bg-border sm:block" />}
              <Link href={x.href} aria-current={now ? "step" : undefined} title={x.detail}
                className={cn("inline-flex min-h-8 items-center gap-1.5 rounded-md px-1 sm:px-1.5 underline-offset-4 transition-colors hover:text-foreground hover:underline",
                  now && "font-semibold text-foreground")}>
                {x.done ? <Check aria-hidden className="size-3.5 text-primary" strokeWidth={3} /> : now && <span aria-hidden className="size-1.5 rounded-full bg-foreground" />}
                {x.label}
                {x.done && <span className="sr-only">(done)</span>}
                {now && <span className="sr-only">(you are here: {x.detail})</span>}
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/** The shop's records and this week's lead: worth a look, never competing with today's task. Details live on their own pages. */
export function ShopAndWeek() {
  const j = useStages();
  if (!j) return null;
  const { s, w } = j;
  const done = s.steps.filter((x: Any) => x.done).length;
  return (
    <div className="grid gap-x-10 gap-y-8 border-t border-border/80 pt-8 lg:grid-cols-2">
      <section aria-labelledby="shop-data-title" className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="shop-data-title" className="text-lg font-bold tracking-[-0.015em]">My shop data</h2>
          <Tag tone={s.environment === "live" ? "good" : "info"}>{s.environment === "live" ? "Real shop" : "Practice workspace"}</Tag>
        </div>
        <h3 className="text-base font-semibold text-pretty">{s.complete ? `${s.shop.name}: data complete` : s.next ? s.next.title : "Set up your shop data"}</h3>
        <p className="max-w-prose text-sm text-muted-foreground">
          {s.complete ? "Listings, traffic, orders and fees are recorded and reconciled." : <>{s.next?.where} {done} of {s.steps.length} steps done.</>}
        </p>
        <Link href={s.next ? `/shop?tab=${s.next.tab}` : "/shop?tab=profit"} className="ink-link inline-flex items-center gap-1.5 text-sm font-medium text-primary">
          {s.next ? "Continue" : "See profit"} <ArrowRight aria-hidden className="size-4" />
        </Link>
      </section>
      <section aria-label="This week" className="space-y-2">
        <h2 className="text-lg font-bold tracking-[-0.015em]">This week <span className="text-sm font-normal text-muted-foreground">{day(w.period.from)} – {day(w.period.to)}</span></h2>
        {w.alerts.slice(0, 2).map((a: Any, i: number) => <p key={i} className="flex items-start gap-2 text-sm"><CircleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-proof" />{a.text}</p>)}
        {w.lead ? <>
          <h3 className="text-base font-semibold text-pretty">{w.lead.product.name}: {w.lead.diagnosis.title}</h3>
          <p className="max-w-prose text-sm">{w.lead.diagnosis.observation}</p>
          <p className="max-w-prose text-sm"><span className="font-medium">Next: </span>{w.lead.diagnosis.action.label}. <span className="text-muted-foreground">Look again on {day(w.lead.diagnosis.review_on)}.</span></p>
        </> : <p className="max-w-prose text-sm text-muted-foreground">{w.items.length ? "No listing needs attention this week." : "Once a listing is live and has figures, the weekly review shows what to look at first."}</p>}
        <Link href="/performance?tab=review" className="ink-link inline-flex items-center gap-1.5 text-sm font-medium text-primary">Open the weekly review <ArrowRight aria-hidden className="size-4" /></Link>
      </section>
    </div>
  );
}
