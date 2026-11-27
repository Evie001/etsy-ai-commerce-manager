"use client";

import Link from "next/link";
import { Async, Page, Panel, Status, useApi } from "@/components/kit";
import { buttonVariants } from "@/components/ui/button";
import { FeatureTag } from "@/components/v2";
import { Any } from "@/lib/api";

/** Honest status of every feature: what works, what uses real data, what needs setup, what is unfinished. */
export default function SystemStatus() {
  const f = useApi<Any[]>("/system/features");
  const health = useApi("/health");
  return (
    <Page title="System status" sub="What each part of the application really does today. Nothing is shown as working unless it has been implemented and tested."
      actions={<Link href="/activity" className={buttonVariants({ variant: "outline" })}>Activity log</Link>}>
      <Panel title="Server"><Async q={health} rows={1}>{(h) => <Status v={h.ok ? "ok" : "error"} label={h.ok ? "API and database answering" : "Problem"} />}</Async></Panel>
      <Async q={f}>{(rows: Any[]) => {
        const sections = [...new Map(rows.map((r) => [r.section, r.section_label])).entries()];
        return <div className="grid gap-4 lg:grid-cols-2">{sections.map(([k, label]) => (
          <Panel key={k} title={label}>
            <ul className="space-y-2 text-sm">{rows.filter((r) => r.section === k).map((r) => <li key={r.label} className="flex items-start gap-2"><FeatureTag s={r.status} label={r.status_label} /><span className="min-w-0"><span className="font-medium">{r.label}</span>{r.detail && <span className="block text-xs text-muted-foreground">{r.detail}</span>}</span></li>)}</ul>
          </Panel>))}</div>;
      }}</Async>
    </Page>
  );
}
