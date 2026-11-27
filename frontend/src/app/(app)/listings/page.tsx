"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Download, Search, Tags } from "lucide-react";
import { Artwork } from "@/components/artwork";
import { Async, Empty, Page, Tag, type Tone, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SectionStatus } from "@/components/v2";
import { Any, download, money, when } from "@/lib/api";
import { cn } from "@/lib/utils";

// Listing states in the seller's words.
const STATE: Record<string, [string, Tone]> = {
  draft: ["Draft: waiting for your approval", "info"], approved: ["Approved, not published", "info"], etsy_draft: ["Draft on Etsy", "warn"],
  published: ["Published", "good"], rejected: ["Needs changes", "bad"],
};
const FILTERS: [string, string][] = [["", "All"], ["draft", "Drafts"], ["approved", "Approved"], ["etsy_draft", "Draft on Etsy"], ["published", "Published"]];

export default function Listings() {
  const me = useMe();
  const [st, setSt] = useState(""), [q, setQ] = useState("");
  const data = useApi(`/listings${st ? `?status=${st}` : ""}`);
  return (
    <Page title="Listings" sub={me.business_mode === "commercial"
      ? "How each product will look on Etsy. Publishing always waits for your confirmation and must fit your listing budget."
      : "How each product will look on Etsy. In Development Mode real publishing is locked; you can still check and preview every listing."}
      actions={<Button variant="outline" onClick={() => download("/listings/export.csv", "listings.csv")}><Download /> Export CSV</Button>}>
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Filter" className="flex flex-wrap gap-1.5">{FILTERS.map(([k, l]) => <button key={k} role="tab" aria-selected={st === k} onClick={() => setSt(k)} className={cn("rounded-full px-3.5 py-1.5 text-sm transition-colors", st === k ? "bg-foreground font-medium text-background" : "bg-muted text-muted-foreground hover:text-foreground")}>{l}</button>)}</div>
        <label className="relative ml-auto w-full sm:w-64"><span className="sr-only">Search listings</span><Search className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground" /><Input className="pl-8" placeholder="Search listings" value={q} onChange={(e) => setQ(e.target.value)} /></label>
      </div>
      <Async q={data}>{(rows: Any[]) => <Grid rows={rows} q={q} />}</Async>
      <SectionStatus section="listings" />
    </Page>
  );
}

function Grid({ rows, q }: { rows: Any[]; q: string }) {
  const shown = useMemo(() => rows.filter((r) => `${r.title} ${r.product_name} ${r.sku}`.toLowerCase().includes(q.trim().toLowerCase())), [rows, q]);
  if (!rows.length) return <Empty icon={Tags} title="No listings yet" action={<Link href="/products" className={buttonVariants()}>Go to Products</Link>}>A listing is written for you when you start a product.</Empty>;
  if (!shown.length) return <Empty title="No listing matches your search" />;
  return (
    <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{shown.map((r) => {
      const [label, tone] = STATE[r.status] ?? [r.status, "mute" as Tone];
      const toFix = (r.validation ?? []).filter((v: Any) => v.severity === "block").length;
      const href = `/products/${r.product_id}?tab=publish`;
      return (
        <li key={r.id} className="group flex flex-col gap-1 rounded-3xl p-2 transition-colors hover:bg-muted/60">
          <Link href={href} tabIndex={-1} aria-hidden className="block"><Artwork id={r.thumb} type={r.product_type} label={r.product_name} /></Link>
          <div className="flex flex-1 flex-col gap-1.5 px-2 pt-2 pb-2">
            <div className="flex flex-wrap items-center gap-1.5"><Tag tone={tone}>{label}</Tag>{toFix > 0 ? <Tag tone="bad">{toFix} to fix</Tag> : <Tag tone="good">Checks clear</Tag>}{(r.simulated || r.environment === "simulation") && <Tag tone="sim">Practice</Tag>}</div>
            <Link href={href} className="line-clamp-2 font-display text-lg leading-snug font-semibold hover:text-primary">{r.title || "Untitled listing"}</Link>
            <p className="text-sm text-muted-foreground">{r.product_name} · {r.price != null ? money(r.price, r.currency) : "no price yet"}</p>
            <p className="text-xs text-muted-foreground">Updated {when(r.updated_at)}</p>
            <div className="mt-auto pt-1"><Link href={href} className={buttonVariants({ size: "sm" })}>Open listing preview <ArrowRight /></Link></div>
          </div>
        </li>
      );
    })}</ul>
  );
}
