"use client";

import Link from "next/link";
import { ArrowRight, ExternalLink, Package } from "lucide-react";
import { useState } from "react";
import { Artwork } from "@/components/artwork";
import { Async, Empty, Page, Tag, useApi } from "@/components/kit";
import { PHASE } from "@/components/simple";
import { SectionStatus } from "@/components/v2";
import { buttonVariants } from "@/components/ui/button";
import { Any, money } from "@/lib/api";
import { cn } from "@/lib/utils";

const FILTERS: [string, string][] = [["", "All"], ["images", "Needs pictures"], ["review", "Ready to check"], ["preparing", "Being prepared"], ["published", "Published"]];
// One clear next step per product, in the seller's words.
const NEXT: Record<string, string> = { preparing: "See progress", images: "Add pictures", review: "Check and publish", publishing: "See progress", published: "Open listing preview" };

export default function Products() {
  const [f, setF] = useState("");
  const q = useApi(`/simple/products${f ? `?phase=${f}` : ""}`, (d: Any) => (d?.some((p: Any) => ["preparing", "publishing"].includes(p.phase)) ? 4000 : 0));
  return (
    <Page title="Products" sub="Everything you are making or selling. Open a product to add its pictures, check it and preview its listing."
      actions={<><Link href="/create?manual=1" className={buttonVariants({ variant: "ghost" })}>Start from my own idea</Link><Link href="/opportunities" className={buttonVariants({ variant: "outline" })}>Find an idea</Link></>}>
      <div role="tablist" aria-label="Filter" className="flex flex-wrap gap-1.5">{FILTERS.map(([k, l]) => <button key={k} role="tab" aria-selected={f === k} onClick={() => setF(k)} className={cn("rounded-full px-3.5 py-1.5 text-sm transition-colors", f === k ? "bg-foreground font-medium text-background" : "bg-muted text-muted-foreground hover:text-foreground")}>{l}</button>)}</div>
      <Async q={q}>{(rows: Any[]) => rows.length === 0 ? (f ? (
        <div className="rounded-2xl bg-muted/50 p-8 text-center"><p className="font-medium">No product is “{FILTERS.find(([k]) => k === f)?.[1]}” right now.</p>
          <button className="mt-2 text-sm font-medium text-primary underline-offset-2 hover:underline" onClick={() => setF("")}>Show all products</button></div>
      ) : (
        <Empty icon={Package} title="No products yet" action={<Link href="/opportunities" className={buttonVariants()}>Find an idea</Link>}>
          Pick an idea and choose “Make this product”: its listing, picture prompts and files are prepared for you.
        </Empty>
      )) : (
        <ul className={cn("grid gap-6", rows.length === 1 ? "max-w-4xl" : "sm:grid-cols-2 xl:grid-cols-3")}>{rows.map((p) => {
          const ph = PHASE[p.phase] ?? PHASE.preparing;
          const href = `/products/${p.id}?tab=${ph.tab}`;
          return (
            <li key={p.id} className={cn("group flex flex-col gap-1 rounded-3xl p-2 transition-colors hover:bg-muted/60", rows.length === 1 && "md:grid md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] md:items-center md:gap-6")}>
              <Link href={href} tabIndex={-1} aria-hidden className="block">
                <Artwork id={p.thumb} type={p.product_type} label={p.thumb ? undefined : "No picture yet"} alt="" size={rows.length === 1 ? "lg" : "md"} />
              </Link>
              <div className="flex flex-1 flex-col gap-1.5 px-2 pt-2 pb-2">
                <div className="flex flex-wrap items-center gap-1.5"><Tag tone={ph.tone}>{ph.label}</Tag>{p.environment === "simulation" && <Tag tone="sim">Practice</Tag>}</div>
                <Link href={href} className={cn("line-clamp-2 font-display font-semibold hover:text-primary", rows.length === 1 ? "text-3xl" : "text-xl")}>{p.name}</Link>
                {p.title && p.title !== p.name && <p className="line-clamp-1 text-xs text-muted-foreground">Listing: {p.title}</p>}
                <p className="text-sm text-muted-foreground">{p.type_label} · {p.price ? money(p.price, p.currency) : "no price yet"}</p>
                <div className="mt-auto flex flex-wrap items-center gap-3 pt-1">
                  <Link href={href} className={buttonVariants({ size: "sm", variant: p.phase === "published" ? "outline" : "default" })}>{NEXT[p.phase] ?? "Continue product"} <ArrowRight /></Link>
                  {p.etsy_url && <a href={p.etsy_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-primary">View on Etsy <ExternalLink className="size-3" /></a>}
                </div>
              </div>
            </li>
          );
        })}</ul>
      )}</Async>
      <SectionStatus section="studio" />
    </Page>
  );
}
