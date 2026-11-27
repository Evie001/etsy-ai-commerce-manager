"use client";

/** Etsy monthly statement import and reconciliation (works without API access). */
import { useState } from "react";
import { useAct } from "@/components/act";
import { Check, Panel, useApi } from "@/components/kit";
import { Any } from "@/lib/api";
import { cn } from "@/lib/utils";

export function StatementImport() {
  const { act } = useAct();
  const q = useApi("/finance/statements/last");
  const [r, setR] = useState<Any>(null);
  const [sales, setSales] = useState(false);
  const show = r ?? q.data;
  return (
    <div className="space-y-4">
      <Panel title="Import an Etsy monthly statement" sub="Shop Manager > Finances > Monthly statements > Download CSV. Works without API access. Fees, Offsite Ads and deposits are booked with Etsy's own figures and replace the app's estimates for those days; sales are matched to your orders.">
        <div className="flex flex-wrap items-center gap-3">
          <input aria-label="Statement CSV" type="file" accept=".csv,text/csv" className="text-sm" onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const form = new FormData();
            form.append("file", f);
            const out = await act(`/finance/statements${sales ? "?include_sales=true" : ""}`, { form }, { ok: "Statement imported" });
            if (out) setR(out);
            e.target.value = "";
          }} />
          <Check checked={sales} onChange={setSales}>Also book sales and refunds (only if your orders are not synchronised from Etsy)</Check>
        </div>
      </Panel>
      {show && (
        <Panel title={`Statement ${show.period?.join(" to ")}`} sub={show.format_note}>
          <p className="text-sm">{show.rows} rows: {show.posted} booked, {show.duplicates} already known, {show.unknown_rows.length} not recognised, {show.sales_without_order.length} sales without a matching order.</p>
          <table className="mt-2 w-full max-w-xl text-sm">
            <thead><tr className="text-xs text-muted-foreground"><th className="text-left font-normal">Category</th><th className="text-right font-normal">Etsy statement</th><th className="text-right font-normal">App estimate</th><th className="text-right font-normal">Difference</th></tr></thead>
            <tbody>{show.reconciliation.map((l: Any) => (
              <tr key={l.category}><td>{l.category.replace(/_/g, " ")}</td><td className="text-right tabular-nums">{Number(l.statement).toFixed(2)}</td>
                <td className="text-right tabular-nums">{Number(l.app_estimate).toFixed(2)}</td><td className={cn("text-right tabular-nums", Number(l.difference) !== 0 && "font-semibold")}>{Number(l.difference).toFixed(2)}</td></tr>))}</tbody>
          </table>
          {show.unknown_rows.length > 0 && <p className="mt-2 text-xs">Not recognised (not booked): {show.unknown_rows.map((u: Any) => `line ${u.line} ${u.type} “${u.title}”`).join("; ")}</p>}
          {show.sales_without_order.length > 0 && <p className="mt-1 text-xs">Sales without an order in the app: {show.sales_without_order.map((u: Any) => `#${u.order}`).join(", ")}. Synchronise orders, or import again with sales included.</p>}
        </Panel>
      )}
    </div>
  );
}
