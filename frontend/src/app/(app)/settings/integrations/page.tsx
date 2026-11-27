"use client";

import { useAct } from "@/components/act";
import { More } from "@/components/friendly";
import { Async, Go, Page, Panel, Tag, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { Any, when } from "@/lib/api";

/** What each integration can do (implementation), whether it is set up, and whether a real request ever succeeded (live verification). */
export default function Integrations() {
  const q = useApi<Any[]>("/integrations");
  return (
    <Page title="Integrations" sub="Every integration is built and tested with simulated responses. It counts as verified only after a real read-only check with your own account succeeds. Writes stay locked in Development Mode.">
      <Panel title="What the first test needs" sub="Practice workspace, Development Mode, Free Mode: nothing real is published, ordered or charged.">
        <ul className="list-disc space-y-1 pl-5 text-sm">
          <li><span className="font-medium">Required: nothing.</span> The whole practice lifecycle works with free open data, local AI (or the built-in rules) and sample data.</li>
          <li><span className="font-medium">Useful, free:</span> Etsy developer key (read-only check now, shop connection later), Alura free plan (Etsy keyword figures within 100 credits a month), local AI (Ollama).</li>
          <li><span className="font-medium">Only for print on demand:</span> Printify or Printful (free accounts; orders stay locked).</li>
          <li><span className="font-medium">Not needed:</span> paid AI keys and paid data (DataForSEO). Free Mode and Development Mode block them anyway.</li>
        </ul>
      </Panel>
      <Async q={q} rows={6}>{(rows: Any[]) => <div className="grid gap-4 lg:grid-cols-2">{rows.map((x) => <Card key={x.key} x={x} />)}</div>}</Async>
    </Page>
  );
}

function Card({ x }: { x: Any }) {
  const { act } = useAct();
  const me = useMe();
  const v = x.verification;
  return (
    <Panel title={x.label} actions={<Go size="sm" variant="outline" disabled={!x.configured} run={() => act(`/integrations/${x.key}/check`, { method: "POST" }, {})}>Check connection</Go>}>
      <div className="space-y-2 text-sm">
        <div className="flex flex-wrap gap-1.5">
          {x.proof === "verified_real" ? <Tag tone="good">Verified with your real account {when(v.last_ok_at)}</Tag>
            : x.proof === "real_check_failed" ? <Tag tone="bad">Real check failed {when(v.at)}</Tag>
            : <Tag tone="info">Tested with simulated responses only</Tag>}
          {x.configured ? <Tag tone="good">Configured</Tag> : <Tag tone="warn">Not configured</Tag>}
          {x.writes_locked && <Tag tone="warn">Writes locked (Development Mode)</Tag>}
        </div>
        <p className="text-muted-foreground">{x.implemented}</p>
        {x.writes_proof && <p className="text-xs text-muted-foreground">{x.writes_proof}{x.proof === "verified_real" ? "; the real check above covers read access only." : "."}</p>}
        {v && <p className="text-xs">{v.ok ? "Last check" : "Last failure"} {when(v.at)}: {v.detail}</p>}
        {x.next && <p className="text-xs"><span className="font-medium">Next step:</span> {x.next}</p>}
        {x.shops?.map((s: Any) => (
          <div key={s.id} className="rounded-lg border p-2 text-xs">
            <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{s.name}</span>
              {s.active ? <Tag tone="good">Active shop</Tag> : me.user.role === "owner" && <Go size="xs" variant="outline" run={() => act(`/shops/${s.id}/select`, { method: "POST" }, { ok: "Active shop changed" })}>Use this shop</Go>}
              <Tag tone={s.scopes.read_only_ok ? "good" : "warn"}>{s.scopes.read_only_ok ? "Read access granted" : "Read access incomplete"}</Tag></div>
            <p className="mt-1">Granted: {s.scopes.granted.join(", ") || "none"}{s.scopes.missing.length > 0 && <> · Missing: {s.scopes.missing.map((m: string) => `${m} (${s.scopes.explain[m]})`).join("; ")}</>}</p>
            <p>Listings synced {s.listings_synced_at ? when(s.listings_synced_at) : "never"} · orders synced {s.orders_synced_at ? when(s.orders_synced_at) : "never"}</p>
            <Go size="xs" className="mt-1" run={() => act(`/shops/${s.id}/sync-listings`, { method: "POST" }, { ok: "Listings imported (read-only)" })}>Import listings (read-only)</Go>
          </div>))}
        <More label="How to set it up" open={false}><ol className="list-decimal space-y-1 pl-5">{x.setup.map((s: string) => <li key={s}>{s}</li>)}</ol></More>
        <More label="Manual fallback" open={false}><p>{x.fallback}</p></More>
      </div>
    </Panel>
  );
}
