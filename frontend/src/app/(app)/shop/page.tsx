"use client";

import { useSearchParams } from "next/navigation";
import { Async, Page, useApi, useTab } from "@/components/kit";
import { DataPanel, Listings, Profit, ShopForm, ShopSteps, StatementImport, Traffic } from "@/components/shopdata";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

/** My shop data: one place to go from an empty workspace to a profit figure traced to the Etsy statement. */
export default function ShopData() {
  const [tab, setTab] = useTab("start");
  const product = useSearchParams().get("product");
  const q = useApi("/shopdata");
  return (
    <Page title="My shop data" sub="Your shop, its listings, what shoppers did and what you earned. No API key needed: copy figures from Shop Manager and import your statement. Nothing is ever sent to Etsy from here.">
      <Async q={q} rows={4}>{(d) => (
        <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
          <div className="overflow-x-auto"><TabsList>
            <TabsTrigger value="start">Steps</TabsTrigger><TabsTrigger value="shop">1. Shop</TabsTrigger><TabsTrigger value="listings">2. Listings</TabsTrigger>
            <TabsTrigger value="traffic">3. Traffic</TabsTrigger><TabsTrigger value="statement">4. Statement</TabsTrigger><TabsTrigger value="profit">5. Profit</TabsTrigger>
          </TabsList></div>
          <TabsContent value="start" className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="rounded-2xl bg-card p-5 ring-1 ring-border/70"><ShopSteps d={d} onPick={setTab} /></div>
            <DataPanel d={d} />
          </TabsContent>
          <TabsContent value="shop" className="mt-4"><ShopForm d={d} /></TabsContent>
          <TabsContent value="listings" className="mt-4"><Listings d={d} /></TabsContent>
          <TabsContent value="traffic" className="mt-4"><Traffic d={d} product={product} /></TabsContent>
          <TabsContent value="statement" className="mt-4"><StatementImport listings={d.listings} /></TabsContent>
          <TabsContent value="profit" className="mt-4"><Profit /></TabsContent>
        </Tabs>
      )}</Async>
    </Page>
  );
}
