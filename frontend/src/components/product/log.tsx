"use client";

import { Async, Empty, Panel, Status, useApi } from "@/components/kit";
import { Any, human, when } from "@/lib/api";

export function LogTab({ p }: { p: Any }) {
  const a = useApi(`/audit?entity_id=${p.id}&limit=100`);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Background jobs" flush>
        {p.jobs.length === 0 ? <Empty title="No jobs yet" /> : <ul className="divide-y">{p.jobs.map((j: Any) => (
          <li key={j.id} className="px-4 py-2.5 text-sm"><div className="flex items-center justify-between gap-2"><span>{human(j.kind)}</span><Status v={j.status} /></div><p className="text-xs text-muted-foreground">{j.message} · {when(j.created_at)}</p>
            <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">Details</summary><ul className="mt-1 space-y-0.5">{j.log.map((l: Any, i: number) => <li key={i}>{when(l.at)}: {l.msg}</li>)}</ul></details></li>))}</ul>}
      </Panel>
      <Panel title="Activity" flush>
        <Async q={a}>{(d) => d.rows.length === 0 ? <Empty title="No activity yet" /> : <ul className="divide-y">{d.rows.map((r: Any) => <li key={r.id} className="px-4 py-2 text-sm"><span className="font-medium">{human(r.action)}</span> <span className="text-muted-foreground">{r.summary}</span><span className="block text-xs text-muted-foreground">{r.actor} · {when(r.created_at)}</span></li>)}</ul>}</Async>
      </Panel>
    </div>
  );
}
