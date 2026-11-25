"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus, Search } from "lucide-react";
import { useAct } from "./act";
import { Async, Empty, Field, Go, Img, Page, Panel, Pick, Status, useApi } from "./kit";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Any } from "@/lib/api";

export function NewProduct({ close, tab = "design" }: { close: () => void; tab?: string }) {
  const { act } = useAct();
  const router = useRouter();
  const types = useApi("/product-types");
  const [f, setF] = useState({ name: "", product_type: "tshirt" });
  return (
    <Dialog open onOpenChange={(o) => !o && close()}>
      <DialogContent>
        <DialogHeader><DialogTitle>New product</DialogTitle></DialogHeader>
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Product type"><Pick value={f.product_type} onChange={(v) => setF({ ...f, product_type: v })} options={(types.data ?? []).map((t: Any) => [t.key, t.label])} /></Field>
        <p className="text-xs text-muted-foreground">Products usually start from an approved opportunity. Creating one directly skips scoring, not compliance.</p>
        <Go disabled={f.name.length < 3} run={async () => { const r = await act("/products", { body: f }); if (r) router.push(`/products/${r.id}?tab=${tab}`); }}>Create</Go>
      </DialogContent>
    </Dialog>
  );
}

export function Gallery({ title, sub, tab }: { title: string; sub: string; tab: string }) {
  const q = useApi("/products");
  const [s, setS] = useState(""), [add, setAdd] = useState(false);
  return (
    <Page title={title} sub={sub} actions={<><Button variant="outline" onClick={() => setAdd(true)}>Blank product</Button><Link href="/create" className={buttonVariants()}><Plus /> Create a product</Link></>}>
      <div className="relative w-full sm:w-64"><Search className="absolute top-2 left-2.5 size-4 text-muted-foreground" aria-hidden /><Input aria-label="Search products" placeholder="Search products" className="pl-8" value={s} onChange={(e) => setS(e.target.value)} /></div>
      <Async q={q}>{(d) => {
        const rows = d.filter((p: Any) => p.name.toLowerCase().includes(s.toLowerCase()));
        return rows.length === 0 ? <Panel><Empty title="No products yet" action={<Link className="text-sm font-medium text-primary" href="/opportunities">Approve an opportunity</Link>}>Approved opportunities become products here.</Empty></Panel> : (
          <ul className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-5">{rows.map((p: Any) => (
            <li key={p.id}><Link href={`/products/${p.id}?tab=${tab}`} className="group block space-y-2"><Img id={p.thumb} alt="" className="transition-colors group-hover:border-foreground/30" /><div className="text-sm font-medium text-pretty">{p.name}</div><div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">{p.type_label} <Status v={p.stage} /></div></Link></li>))}</ul>);
      }}</Async>
      {add && <NewProduct close={() => setAdd(false)} tab={tab} />}
    </Page>
  );
}
