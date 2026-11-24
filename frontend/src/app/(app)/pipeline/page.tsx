"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowRight, Plus } from "lucide-react";
import { NewProduct } from "@/components/gallery";
import { Async, Img, Page, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Any } from "@/lib/api";

const STAGES: [string, string, string, string][] = [
  ["design", "Design", "Create and approve artwork or files", "design"], ["mockups", "Mockups", "Approve at least one image", "images"],
  ["listing", "Listing", "Generate listing variants", "listing"], ["compliance", "Compliance", "Run checks and fix blockers", "listing"],
  ["approval", "Your approval", "Review and approve the final listing", "listing"], ["ready", "Ready", "Create the Etsy draft or export", "listing"],
  ["etsy_draft", "Etsy draft", "Check on Etsy, then publish", "listing"], ["published", "Published", "Monitor orders and performance", "listing"],
];

export default function Pipeline() {
  const q = useApi("/pipeline", 15000);
  const [add, setAdd] = useState(false);
  return (
    <Page title="Product Pipeline" sub="Stages are worked out from recorded facts. Editing anything after approval moves the product back." actions={<Button onClick={() => setAdd(true)}><Plus /> New product</Button>}>
      <Async q={q}>{(d) => (
        <>
          {d.awaiting_decision > 0 && <Link href="/opportunities" className="flex items-center gap-2 rounded-xl border bg-card px-4 py-3 text-sm hover:border-foreground/25"><span className="font-medium">{d.awaiting_decision} product ideas await your decision</span><ArrowRight className="size-4" /></Link>}
          <div className="flex gap-3 overflow-x-auto pb-3">
            {STAGES.map(([k, label, hint, tab]) => {
              const items = d.stages[k] ?? [];
              return (
                <section key={k} aria-label={label} className="flex w-60 shrink-0 flex-col rounded-xl border bg-muted/30">
                  <div className="border-b px-3 py-2"><h2 className="flex items-center justify-between text-sm font-semibold">{label}<Tag>{items.length}</Tag></h2><p className="text-xs text-muted-foreground">{hint}</p></div>
                  <ul className="flex-1 space-y-2 p-2">
                    {items.map((p: Any) => (
                      <li key={p.id}><Link href={`/products/${p.id}?tab=${tab}`} className="flex gap-2.5 rounded-lg border bg-card p-2 hover:border-foreground/25">
                        <Img id={p.thumb} w={120} className="size-12 shrink-0" /><div className="min-w-0 text-sm"><p className="line-clamp-2 font-medium">{p.name}</p><p className="text-xs text-muted-foreground">{p.type_label}{p.counts.quality != null && ` · quality ${p.counts.quality}`}</p></div></Link></li>))}
                    {items.length === 0 && <li className="py-6 text-center text-xs text-muted-foreground">Empty</li>}
                  </ul>
                </section>
              );
            })}
          </div>
        </>
      )}</Async>
      {add && <NewProduct close={() => setAdd(false)} />}
    </Page>
  );
}
