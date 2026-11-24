"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Async, DataTable, Empty, Img, Nature, Page, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { money, when } from "@/lib/api";

export default function Listings() {
  const [st, setSt] = useState("");
  const q = useApi(`/listings${st ? `?status=${st}` : ""}`);
  const router = useRouter();
  return (
    <Page title="Listings" sub="Every variant across your products. Open one to edit, compare, approve or publish.">
      <Async q={q}>{(d) => (
        <Panel flush>
          <DataTable rows={d} search={(r) => `${r.title} ${r.product_name} ${r.sku}`} onRow={(r) => router.push(`/products/${r.product_id}?tab=listing`)}
            toolbar={<Pick label="Status" className="w-40" value={st} onChange={setSt} options={[["", "All statuses"], "draft", "approved", "etsy_draft", "published", "rejected"]} />}
            empty={<Empty title="No listings yet">Generate listing copy from a product’s Listing tab.</Empty>}
            cols={[
              { key: "thumb", label: "", render: (r) => <Img id={r.thumb} w={100} className="size-10" /> },
              { key: "title", label: "Title", className: "max-w-md", render: (r) => <div><p className="line-clamp-2 font-medium">{r.title}</p><p className="text-xs text-muted-foreground">{r.product_name} · {r.sku} · variant {r.variant}</p></div> },
              { key: "status", label: "Status", render: (r) => <span className="inline-flex gap-1"><Status v={r.status} />{r.simulated && <Nature v="simulated" />}</span> },
              { key: "q", label: "Quality", num: true, sort: (r) => r.quality.score, render: (r) => r.quality.score ?? "—" },
              { key: "issues", label: "Checks", sort: (r) => r.validation.length, render: (r) => { const b = r.validation.filter((v: { severity: string }) => v.severity === "block").length; return b ? <Tag tone="bad">{b} to fix</Tag> : <Tag tone="good">Clear</Tag>; } },
              { key: "price", label: "Price", num: true, sort: (r) => r.price, render: (r) => money(r.price, r.currency) },
              { key: "updated_at", label: "Updated", render: (r) => when(r.updated_at) },
            ]} />
        </Panel>)}</Async>
    </Page>
  );
}
