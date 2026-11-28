"use client";

/** Command Center guidance: research → product → listing → results → decision, the shop data entry point and this week's lead. */
import Link from "next/link";
import { ArrowRight, ChartLine, CircleAlert, Database, FlaskConical, Lightbulb, Package, Tags } from "lucide-react";
import { useApi } from "@/components/kit";
import { ShopSteps } from "@/components/shopdata";
import { buttonVariants } from "@/components/ui/button";
import { Any, day } from "@/lib/api";
import { cn } from "@/lib/utils";

export function Journey() {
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
    { key: "research", label: "Research", icon: Lightbulb, href: "/research/inbox", done: nIdeas > 0, detail: nIdeas ? `${nIdeas} idea(s)` : "Compare ideas for one buyer" },
    { key: "product", label: "Product", icon: Package, href: "/products", done: nProducts > 0 || listed > 0, detail: nProducts ? `${nProducts} product(s)` : "Make the product you chose" },
    { key: "listing", label: "Listing", icon: Tags, href: "/shop?tab=listings", done: listed > 0, detail: listed ? `${listed} on Etsy` : "Add the listing that is on Etsy" },
    { key: "results", label: "Results", icon: ChartLine, href: s.next ? `/shop?tab=${s.next.tab}` : "/shop?tab=profit", done: !!(step("traffic") && step("statement")),
      detail: step("statement") ? "Traffic and money recorded" : "Record traffic and import a statement" },
    { key: "decision", label: "Decision", icon: FlaskConical, href: "/performance?tab=review", done: !!w.items.length && !w.lead, detail: w.lead ? `${w.lead.product.name}: ${w.lead.diagnosis.title}` : "Weekly review" },
  ];
  const current = stages.find((x) => !x.done) ?? stages[4];
  return (
    <div className="space-y-6">
      <nav aria-label="Your workflow" className="grid grid-cols-5 gap-1 rounded-2xl bg-card p-2 ring-1 ring-border/70">
        {stages.map((x, i) => {
          const Icon = x.icon;
          return (
            <Link key={x.key} href={x.href} aria-current={x === current ? "step" : undefined}
              className={cn("flex min-w-0 flex-col gap-0.5 rounded-xl px-2 py-2 text-xs hover:bg-muted", x === current && "bg-primary/10 ring-1 ring-primary/40")}>
              <span className="flex items-center gap-1.5 font-semibold"><Icon className={cn("size-4", x.done ? "text-emerald-600" : "text-muted-foreground")} />{i + 1}. {x.label}</span>
              <span className="truncate text-muted-foreground">{x.detail}</span>
            </Link>
          );
        })}
      </nav>
      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-label="My shop data" className="rounded-3xl bg-card p-6 ring-1 ring-border/70">
          <p className="flex items-center gap-2 text-xs font-semibold tracking-wider text-muted-foreground uppercase"><Database className="size-4" /> My shop data · {s.environment === "live" ? "Real shop" : "Practice workspace"}</p>
          <h2 className="mt-1 text-xl font-semibold">{s.complete ? `${s.shop.name}: data complete` : s.next ? s.next.title : "Set up your shop data"}</h2>
          <p className="mb-3 text-sm text-muted-foreground">{s.complete ? "Listings, traffic, orders and fees are recorded and reconciled." : s.next?.where}</p>
          <ShopSteps d={s} compact />
          <Link href={s.next ? `/shop?tab=${s.next.tab}` : "/shop?tab=profit"} className={cn(buttonVariants(), "mt-3")}>{s.next ? "Continue" : "See profit"} <ArrowRight /></Link>
        </section>
        <section aria-label="This week" className={cn("rounded-3xl p-6 ring-1", w.alerts.length ? "bg-red-600/5 ring-red-600/30" : "bg-card ring-border/70")}>
          <p className="text-xs font-semibold tracking-wider text-muted-foreground uppercase">This week · {day(w.period.from)} – {day(w.period.to)}</p>
          {w.alerts.slice(0, 2).map((a: Any, i: number) => <p key={i} className="mt-2 flex items-start gap-2 text-sm text-red-900 dark:text-red-100"><CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600" />{a.text}</p>)}
          {w.lead ? <>
            <h2 className="mt-1 text-xl font-semibold">{w.lead.product.name}: {w.lead.diagnosis.title}</h2>
            <p className="mt-1 text-sm">{w.lead.diagnosis.observation}</p>
            <p className="mt-2 text-sm"><span className="font-medium">Next: </span>{w.lead.diagnosis.action.label}. <span className="text-muted-foreground">Look again on {day(w.lead.diagnosis.review_on)}.</span></p>
          </> : <p className="mt-2 text-sm text-muted-foreground">{w.items.length ? "No listing needs attention this week." : "Once a listing is live and has figures, the weekly review shows what to look at first."}</p>}
          <Link href="/performance?tab=review" className={cn(buttonVariants({ variant: "outline" }), "mt-3")}>Open the weekly review <ArrowRight /></Link>
        </section>
      </div>
    </div>
  );
}
