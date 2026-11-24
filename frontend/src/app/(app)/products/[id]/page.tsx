"use client";

import { use } from "react";
import { Async, Page, Status, Tag, useApi, useTab } from "@/components/kit";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Any, human } from "@/lib/api";
import { Costs } from "@/components/product/costs";
import { DesignTab } from "@/components/product/design";
import { FilesTab } from "@/components/product/files";
import { ImagesTab } from "@/components/product/images";
import { ListingTab } from "@/components/product/listing";
import { LogTab } from "@/components/product/log";
import { cn } from "@/lib/utils";

const STEPS: [string, string, string][] = [["design", "Design", "design"], ["mockups", "Mockups", "images"], ["listing", "Listing", "listing"], ["compliance", "Compliance", "listing"], ["approval", "Approval", "listing"], ["ready", "Ready", "listing"], ["etsy_draft", "Etsy draft", "listing"], ["published", "Published", "listing"]];

export default function ProductPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const q = useApi(`/products/${id}`);
  const [tab, setTab] = useTab("design");
  return (
    <Async q={q}>{(p: Any) => {
      const at = STEPS.findIndex((s) => s[0] === p.stage);
      const digital = p.business_model === "digital";
      return (
        <Page title={p.name} sub={<span className="inline-flex flex-wrap items-center gap-2"><span>{p.type_label} · {p.sku}</span><Tag tone={p.environment === "live" ? "good" : "sim"}>{human(p.environment)}</Tag><Status v={p.stage} label={STEPS[at]?.[1] ?? human(p.stage)} /></span>}>
          <ol aria-label="Progress" className="flex gap-1 overflow-x-auto pb-1">
            {STEPS.map(([k, label, t], i) => (
              <li key={k} className="min-w-20 flex-1">
                <button className="w-full text-left" aria-current={i === at ? "step" : undefined} onClick={() => setTab(t)}>
                  <span className={cn("block h-1.5 rounded-full", i < at || p.stage === "published" ? "bg-primary" : i === at ? "bg-primary/50" : "bg-muted")} />
                  <span className={cn("mt-1 block text-xs", i === at ? "font-semibold" : "text-muted-foreground")}>{label}</span>
                </button>
              </li>
            ))}
          </ol>
          <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
            <div className="overflow-x-auto"><TabsList>
              <TabsTrigger value="design">Design</TabsTrigger>
              {digital && <TabsTrigger value="files">Files</TabsTrigger>}
              <TabsTrigger value="images">Images</TabsTrigger><TabsTrigger value="costs">Costs & supplier</TabsTrigger><TabsTrigger value="listing">Listing & approval</TabsTrigger><TabsTrigger value="log">Log</TabsTrigger>
            </TabsList></div>
            <TabsContent value="design" className="mt-4"><DesignTab p={p} /></TabsContent>
            {digital && <TabsContent value="files" className="mt-4"><FilesTab p={p} /></TabsContent>}
            <TabsContent value="images" className="mt-4"><ImagesTab p={p} /></TabsContent>
            <TabsContent value="costs" className="mt-4"><Costs key={p.updated_at} p={p} /></TabsContent>
            <TabsContent value="listing" className="mt-4"><ListingTab p={p} /></TabsContent>
            <TabsContent value="log" className="mt-4"><LogTab p={p} /></TabsContent>
          </Tabs>
        </Page>
      );
    }}</Async>
  );
}
