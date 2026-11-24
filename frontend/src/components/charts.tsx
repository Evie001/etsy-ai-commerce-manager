"use client";

import { useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Table2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Any } from "@/lib/api";

export type Series = { key: string; label: string; color: 1 | 2 | 3 };
const C = (n: number) => `var(--viz-${n})`;
const axis = { stroke: "var(--viz-axis)", tick: { fill: "var(--viz-muted)", fontSize: 11 }, tickLine: false } as const;
const shortDay = (v: string) => (/^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : v);

function Tip({ active, payload, label, fmt, series }: Any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-md">
      <div className="mb-1 font-medium">{shortDay(String(label))}</div>
      {payload.map((p: Any) => (
        <div key={p.dataKey} className="flex items-center gap-2">
          <span className="size-2 rounded-full" style={{ background: p.color }} aria-hidden />
          <span className="text-muted-foreground">{series.find((s: Series) => s.key === p.dataKey)?.label}</span>
          <span className="ml-auto pl-3 font-medium tabular-nums">{fmt(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

/** One y-axis, hover crosshair, legend for two or more series, and a table view. */
export function Chart({ data, x, series, fmt, kind = "line", height = 240, zero, whole, label }: { data: Any[]; x: string; series: Series[]; fmt: (v: Any) => string; kind?: "line" | "bar" | "area"; height?: number; zero?: boolean; whole?: boolean; label: string }) {
  const [table, setTable] = useState(false);
  const rows = data.map((d) => ({ ...d, ...Object.fromEntries(series.map((s) => [s.key, d[s.key] == null ? null : Number(d[s.key])])) }));
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
      <XAxis dataKey={x} {...axis} tickFormatter={(v) => shortDay(String(v))} minTickGap={36} />
      <YAxis {...axis} axisLine={false} width={64} allowDecimals={!whole} tickFormatter={(v) => fmt(v)} />
      {zero && <ReferenceLine y={0} stroke="var(--viz-axis)" />}
      <Tooltip content={<Tip fmt={fmt} series={series} />} cursor={kind === "bar" ? { fill: "var(--viz-grid)", opacity: 0.5 } : { stroke: "var(--viz-axis)" }} />
    </>
  );
  return (
    <figure aria-label={label}>
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex flex-wrap gap-3">
          {series.length > 1 && series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <span className="h-0.5 w-3 rounded" style={{ background: C(s.color) }} aria-hidden />{s.label}
            </span>
          ))}
        </div>
        <Button size="icon-xs" variant="ghost" aria-label={table ? "Show chart" : "Show as table"} aria-pressed={table} onClick={() => setTable(!table)}><Table2 /></Button>
      </div>
      {table ? (
        <div className="overflow-auto" style={{ maxHeight: height }}>
          <table className="w-full text-xs tabular-nums">
            <thead><tr className="border-b text-left text-muted-foreground"><th className="py-1 font-medium">Date</th>{series.map((s) => <th key={s.key} className="py-1 text-right font-medium">{s.label}</th>)}</tr></thead>
            <tbody>{rows.map((r, i) => <tr key={i} className="border-b last:border-0"><td className="py-1">{shortDay(String(r[x]))}</td>{series.map((s) => <td key={s.key} className="py-1 text-right">{fmt(r[s.key])}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          {kind === "bar" ? (
            <BarChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap="28%">
              {common}
              {series.map((s) => <Bar key={s.key} dataKey={s.key} fill={C(s.color)} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />)}
            </BarChart>
          ) : kind === "area" ? (
            <AreaChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              {common}
              {series.map((s) => <Area key={s.key} dataKey={s.key} type="linear" stroke={C(s.color)} strokeWidth={2} fill={C(s.color)} fillOpacity={0.1} dot={false} activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }} isAnimationActive={false} />)}
            </AreaChart>
          ) : (
            <LineChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
              {common}
              {series.map((s) => <Line key={s.key} dataKey={s.key} type="linear" stroke={C(s.color)} strokeWidth={2} dot={false} activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }} isAnimationActive={false} />)}
            </LineChart>
          )}
        </ResponsiveContainer>
      )}
    </figure>
  );
}
