"use client";

/** Etsy statement import on the Money page: the same preview-and-confirm flow as My shop data (one importer, one ledger). */
import { useApi } from "@/components/kit";
import { StatementImport as Preview } from "@/components/shopdata";

export function StatementImport() {
  const q = useApi("/shopdata");
  return <Preview listings={q.data?.listings ?? []} />;
}
