"use client";

/** Mockup bench: makes listing pictures from the product's own artwork in 3D. Each picture is saved as a "3D render",
 *  never as a photo, and shows the newest artwork so a changed design is flagged as out of date. */
import { Component, useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Download, ImagePlus } from "lucide-react";
import { useAct } from "@/components/act";
import { Artwork } from "@/components/artwork";
import type { BenchHandle, BenchObject, BenchShot } from "@/components/bench/scene";
import { Async, Empty, Go, Page, Panel, useApi } from "@/components/kit";
import { buttonVariants } from "@/components/ui/button";
import { Any, asset } from "@/lib/api";
import { cn } from "@/lib/utils";

const BenchScene = dynamic(() => import("@/components/bench/scene").then((m) => m.BenchScene), { ssr: false, loading: () => <Loading /> });

const OBJECTS: [BenchObject, string][] = [["sheet", "Printed sheet"], ["stack", "Stack of pages"], ["tablet", "On a tablet"], ["frame", "In a frame"]];
const SHOTS: [BenchShot, string, string][] = [["main", "Main picture", "Straight on, the whole product"], ["lifestyle", "Lifestyle", "At an angle, as on a desk"], ["closeup", "Close-up", "The detail buyers zoom into"]];
const BACKDROPS: [string, string][] = [["#ece8df", "Linen"], ["#cdd5d9", "Blotter blue"], ["#cad3c3", "Sage"], ["#7a5a42", "Walnut"], ["#3a4047", "Slate"]];
// Etsy recommends at least 2000 px on the shortest side; 4:3 suits search results.
const OUT: [number, number] = [2667, 2000];

function defaultObject(type?: string): BenchObject {
  if (type === "wall_art" || type === "poster") return "frame";
  if (type === "planner" || type === "budget") return "tablet";
  if (type === "template" || type === "invitation") return "stack";
  return "sheet";
}

function webgl() {
  try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; }
}

/** Keeps a failed 3D load (for example a picture that cannot be read) inside the bench instead of breaking the page. */
class SceneGuard extends Component<{ fallback: React.ReactNode; children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

function Loading() {
  return <div role="status" className="flex size-full items-center justify-center text-sm text-muted-foreground">Setting up the bench…</div>;
}

export default function MockupBench() {
  const sp = useSearchParams();
  const router = useRouter();
  const list = useApi<Any[]>("/simple/products");
  const id = sp.get("product") ?? list.data?.[0]?.id ?? null;
  return (
    <Page title="Mockup bench" sub="Make listing pictures from your own artwork: on paper, a tablet or in a frame. Each one is saved as a 3D render, never as a photo.">
      <Async q={list}>{(rows: Any[]) => rows.length === 0
        ? <Panel><Empty title="No products yet" action={<Link className="text-sm font-medium text-primary" href="/opportunities">Find an idea</Link>}>Once a product has its artwork, you can make its pictures here.</Empty></Panel>
        : <>
          <nav aria-label="Choose a product" className="-m-1 flex gap-2 overflow-x-auto p-1">
            {rows.map((p) => (
              <button key={p.id} aria-pressed={p.id === id} onClick={() => router.replace(`/mockups?product=${p.id}`, { scroll: false })}
                className={cn("flex w-52 shrink-0 items-center gap-2.5 rounded-lg p-1.5 pr-3 text-left text-sm transition-[background-color,box-shadow]", p.id === id ? "bg-card font-semibold shadow-[var(--shadow-paper)] ring-2 ring-primary" : "bg-card/55 hover:bg-card hover:shadow-sheet")}>
                <Artwork id={p.thumb} type={p.product_type} size="sm" ratio="aspect-square" className="w-11 shrink-0" />
                <span className="min-w-0 truncate">{p.name}</span>
              </button>
            ))}
          </nav>
          {id && <Bench key={id} id={id} />}
        </>}
      </Async>
    </Page>
  );
}

function Bench({ id }: { id: string }) {
  const q = useApi(`/simple/products/${id}`);
  return <Async q={q}>{(w) => <Workbench w={w} />}</Async>;
}

function Workbench({ w }: { w: Any }) {
  const { act } = useAct();
  const qc = useQueryClient();
  const p = w.product;
  const art = w.artwork?.asset_id ?? null;
  const [object, setObject] = useState<BenchObject>(defaultObject(p.product_type));
  const [shot, setShot] = useState<BenchShot>("main");
  const [backdrop, setBackdrop] = useState(BACKDROPS[0][0]);
  const [ready, setReady] = useState(false), [gl, setGl] = useState<boolean | null>(null), [still, setStill] = useState(false);
  const bench = useRef<BenchHandle>(null);
  const onReady = useCallback(() => setReady(true), []);
  useEffect(() => {
    /* eslint-disable react-hooks/set-state-in-effect -- browser capabilities are only known after mount */
    setGl(webgl());
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    setStill(m.matches);
    /* eslint-enable react-hooks/set-state-in-effect */
    const on = () => setStill(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  const shotLabel = SHOTS.find((s) => s[0] === shot)![1];
  const objectLabel = OBJECTS.find((o) => o[0] === object)![1];
  const picture = async () => {
    if (!bench.current) throw new Error("The bench is not ready yet");
    return bench.current.snapshot(...OUT);
  };
  const add = async () => {
    const fd = new FormData();
    fd.append("file", await picture(), `${p.sku ?? "product"}-render-${shot}.jpg`);
    fd.append("kind", "render");
    fd.append("label", `${shotLabel}, ${objectLabel.toLowerCase()}`);
    // The render shows the artwork the owner already confirmed they may use when they uploaded it.
    fd.append("rights_confirmed", "true");
    const r = await act(`/products/${p.id}/images`, { form: fd });
    if (!r) return;
    await act(`/images/${r.id}`, { method: "PATCH", body: { status: "approved" } }, { ok: "Added to the listing pictures as a 3D render" });
    qc.invalidateQueries({ queryKey: [`/simple/products/${p.id}`] });
  };
  const download = async () => {
    const url = URL.createObjectURL(await picture());
    Object.assign(document.createElement("a"), { href: url, download: `${p.name}-${shot}.jpg` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  const renders = (w.images ?? []).filter((i: Any) => i.kind === "render");

  if (!art)
    return (
      <Panel><Empty title={`${p.name} has no artwork yet`} action={<Link href={`/products/${p.id}?tab=upload`} className={buttonVariants()}>Upload the artwork</Link>}>
        The bench needs the design itself (the artwork file buyers print or download), not a listing photo. Upload it once on the product’s Pictures & files step, and every picture made here uses exactly that design.
      </Empty></Panel>
    );
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
      <section aria-label="Bench" className="sheet overflow-hidden">
        <div className="relative aspect-[4/3] w-full bg-[var(--desk)]">
          {gl === false
            ? <div className="flex size-full flex-col items-center justify-center gap-3 p-6 text-center">
                <Artwork id={art} type={p.product_type} size="md" className="w-1/2" />
                <p className="max-w-sm text-sm text-muted-foreground">This browser cannot show 3D. Your artwork is shown flat instead; upload supplier mockups or photos for listing pictures.</p>
              </div>
            : gl && <SceneGuard fallback={<div role="alert" className="flex size-full flex-col items-center justify-center gap-3 p-6 text-center">
                <Artwork id={art} type={p.product_type} size="md" className="w-1/2" />
                <p className="max-w-sm text-sm text-muted-foreground">The artwork could not be loaded into the bench. Reload the page to try again.</p>
              </div>}><BenchScene ref={bench} url={asset(art, 2000)!} object={object} shot={shot} backdrop={backdrop} still={still} onReady={onReady}
                label={`${p.name}: ${objectLabel.toLowerCase()}, ${shotLabel.toLowerCase()} view`} /></SceneGuard>}
          {gl && !ready && <div aria-hidden className="pointer-events-none absolute inset-0"><Loading /></div>}
        </div>
        <p className="border-t px-4 py-2.5 text-xs text-muted-foreground">Drag to turn the view a little. The saved picture is exactly this frame, at 2667 × 2000 px.</p>
      </section>

      <div className="space-y-5">
        <fieldset className="space-y-2">
          <legend className="mb-2 text-sm font-semibold">Picture</legend>
          {SHOTS.map(([k, label, hint]) => (
            <label key={k} className={cn("flex cursor-pointer items-start gap-3 rounded-lg p-3 text-sm transition-[background-color,box-shadow]", shot === k ? "bg-card shadow-sheet ring-2 ring-primary" : "bg-card/55 hover:bg-card")}>
              <input type="radio" name="shot" value={k} checked={shot === k} onChange={() => setShot(k)} className="mt-0.5 accent-primary" />
              <span><span className="block font-medium">{label}</span><span className="block text-xs text-muted-foreground">{hint}</span></span>
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend className="mb-2 text-sm font-semibold">Shown as</legend>
          <div className="grid grid-cols-2 gap-2">
            {OBJECTS.map(([k, label]) => (
              <label key={k} className={cn("flex min-h-11 cursor-pointer items-center gap-2 rounded-lg px-3 text-sm transition-[background-color,box-shadow]", object === k ? "bg-card font-medium shadow-sheet ring-2 ring-primary" : "bg-card/55 hover:bg-card")}>
                <input type="radio" name="object" value={k} checked={object === k} onChange={() => { setReady(false); setObject(k); }} className="accent-primary" />{label}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-2 text-sm font-semibold">Desk</legend>
          <div className="flex flex-wrap gap-2">
            {BACKDROPS.map(([c, label]) => (
              <label key={c} title={label} className={cn("relative size-11 cursor-pointer rounded-md shadow-sheet ring-offset-2 ring-offset-background", backdrop === c && "ring-2 ring-primary")} style={{ background: c }}>
                <input type="radio" name="backdrop" value={c} checked={backdrop === c} onChange={() => setBackdrop(c)} className="sr-only" aria-label={label} />
              </label>
            ))}
          </div>
        </fieldset>
        <div className="space-y-2 border-t pt-5">
          <Go className="h-11 w-full" disabled={!ready} run={add}><ImagePlus /> Add to listing pictures</Go>
          <Go variant="outline" className="h-11 w-full" disabled={!ready} run={download}><Download /> Download the picture</Go>
          <p className="text-xs text-muted-foreground">The listing labels it “3D render”. It shows your real artwork, not a photo of a printed item.</p>
        </div>
        {renders.length > 0 && (
          <div className="border-t pt-5">
            <p className="mb-2 text-sm font-semibold">Already in the listing</p>
            <ul className="grid grid-cols-3 gap-2">{renders.map((i: Any) => <li key={i.id} title={i.label}><Artwork id={i.asset_id} size="sm" ratio="aspect-[4/3]" alt={i.label} /></li>)}</ul>
            <Link href={`/products/${p.id}?tab=upload`} className="mt-2 inline-block text-sm font-medium text-primary underline-offset-4 hover:underline">Order or remove pictures</Link>
          </div>
        )}
      </div>
    </div>
  );
}
