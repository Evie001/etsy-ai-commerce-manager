"use client";

import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check as CheckIcon, Plus, Trash2, X } from "lucide-react";
import { useAct } from "@/components/act";
import { Check, Empty, Field, FileDrop, Go, Img, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, asset, human } from "@/lib/api";

const KIND: Record<string, string> = { illustration: "Drawn illustration", flat: "Design preview", closeup: "Close-up", feature: "Feature graphic", size_guide: "Size guide", preview: "File preview", template_mockup: "Template mockup", supplier_mockup: "Supplier mockup", photo: "Unedited photo", personalization: "Personalization example" };

export function ImagesTab({ p }: { p: Any }) {
  const { act } = useAct();
  const [dlg, setDlg] = useState("");
  const move = (i: number, d: number) => {
    const ids = p.images.map((x: Any) => x.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    return act(`/products/${p.id}/images/order`, { body: { ids } }, { quiet: true });
  };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => setDlg("make")}><Plus /> Draw a picture</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg("upload")}>Upload photo or mockup</Button>
        <Button size="sm" variant="outline" onClick={() => setDlg("template")}>Place on template photo</Button>
        {p.supplier_ref?.product_id && p.environment === "live" && <Go size="sm" variant="outline" run={() => act(`/products/${p.id}/supplier-mockups`, { method: "POST" }, { ok: "Supplier mockups imported" })}>Import supplier mockups</Go>}
      </div>
      <Panel title="Pictures buyers will see" sub="The first one matters most. Use the arrows to change the order." flush actions={p.images.some((i: Any) => i.status === "draft" && !i.simulated) && <Go size="sm" run={() => act(`/products/${p.id}/images/approve-all`, { method: "POST" }, { ok: "All pictures approved" })}><CheckIcon /> Approve all</Go>}>
        {p.images.length === 0 ? <Empty title="No pictures yet" action={<Button onClick={() => setDlg("make")}><Plus /> Draw one for me</Button>}>The app can draw your design on the product. A supplier mockup or your own photo looks more real to buyers.</Empty> : (
          <ul className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-4">
            {p.images.map((i: Any, n: number) => (
              <li key={i.id} className="space-y-2">
                <Img id={i.asset_id} w={500} alt={i.alt_text} />
                <div className="flex flex-wrap items-center gap-1"><Tag tone={["photo", "supplier_mockup"].includes(i.kind) ? "good" : "mute"}>{KIND[i.kind] ?? human(i.kind)}</Tag><Status v={i.status} />{i.ai_used && <Tag tone="info">AI</Tag>}{i.simulated && <Tag tone="sim">Simulated</Tag>}</div>
                <AltText i={i} />
                <div className="flex gap-1">
                  <Button size="icon-xs" variant="outline" aria-label="Move earlier" disabled={n === 0} onClick={() => move(n, -1)}><ArrowLeft /></Button>
                  <Button size="icon-xs" variant="outline" aria-label="Move later" disabled={n === p.images.length - 1} onClick={() => move(n, 1)}><ArrowRight /></Button>
                  <Go size="xs" variant={i.status === "approved" ? "secondary" : "default"} run={() => act(`/images/${i.id}`, { method: "PATCH", body: { status: i.status === "approved" ? "draft" : "approved" } })}><CheckIcon /> {i.status === "approved" ? "Approved" : "Approve"}</Go>
                  <Go size="icon-xs" variant="ghost" aria-label="Reject" run={() => act(`/images/${i.id}`, { method: "PATCH", body: { status: "rejected" } })}><X /></Go>
                  <Go size="icon-xs" variant="ghost" aria-label="Delete" run={() => act(`/images/${i.id}`, { method: "DELETE" }, { confirm: { title: "Delete this image?", message: "This cannot be undone.", confirm: "Delete", danger: true } })}><Trash2 /></Go>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      {dlg === "make" && <Make p={p} close={() => setDlg("")} />}
      {dlg === "upload" && <UploadDlg p={p} close={() => setDlg("")} />}
      {dlg === "template" && <Template p={p} close={() => setDlg("")} />}
    </div>
  );
}

function AltText({ i }: { i: Any }) {
  const { act } = useAct();
  const [v, setV] = useState(i.alt_text);
  return <Input aria-label="Alt text" className="h-7 text-xs" value={v} maxLength={500} onChange={(e) => setV(e.target.value)} onBlur={() => v !== i.alt_text && act(`/images/${i.id}`, { method: "PATCH", body: { alt_text: v } })} />;
}

function Make({ p, close }: { p: Any; close: () => void }) {
  const { act } = useAct();
  const [kind, setKind] = useState("illustration"), [color, setColor] = useState("#f3efe6"), [back, setBack] = useState("#e9ecef"), [title, setTitle] = useState(p.name), [text, setText] = useState(""), [example, setExample] = useState("");
  const params = () => {
    if (kind === "feature") return { title, points: text.split("\n").filter((x) => x.trim()) };
    if (kind === "size_guide") return { title, rows: text.split("\n").filter((x) => x.trim()).map((r) => r.split(",").map((c) => c.trim())) };
    if (kind === "personalization") return { example, color };
    return { color, backdrop: back };
  };
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Create image</DialogTitle></DialogHeader>
        <Field label="Type"><Pick value={kind} onChange={setKind} options={["illustration", "flat", "closeup", "personalization", "feature", "size_guide"].map((k) => [k, KIND[k]])} /></Field>
        {["illustration", "closeup", "personalization"].includes(kind) && <Field label="Product colour"><input type="color" value={color} onChange={(e) => setColor(e.target.value)} className="h-8 w-16 rounded border" /></Field>}
        {["illustration", "flat"].includes(kind) && <Field label="Backdrop"><input type="color" value={back} onChange={(e) => setBack(e.target.value)} className="h-8 w-16 rounded border" /></Field>}
        {kind === "personalization" && <Field label="Example text"><Input value={example} onChange={(e) => setExample(e.target.value)} /></Field>}
        {["feature", "size_guide"].includes(kind) && <><Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field label={kind === "feature" ? "Features" : "Measurements"} hint={kind === "feature" ? "One per line. Only claims you can support." : "First line is the header; separate columns with commas. Use the supplier’s published sizes."}><Textarea rows={5} placeholder={kind === "size_guide" ? "Size, Width, Length\nS, 18 in, 28 in" : ""} value={text} onChange={(e) => setText(e.target.value)} /></Field></>}
        <Go run={async () => { if (await act(`/products/${p.id}/mockups`, { body: { kind, params: params() } }, { ok: "Image created" })) close(); }}>Create</Go>
      </DialogContent>
    </Dialog>
  );
}

function UploadDlg({ p, close }: { p: Any; close: () => void }) {
  const { act } = useAct();
  const [kind, setKind] = useState("supplier_mockup"), [label, setLabel] = useState(""), [rights, setRights] = useState(false), [ai, setAi] = useState(false);
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Upload image</DialogTitle></DialogHeader>
        <Field label="What is it?"><Pick value={kind} onChange={setKind} options={["supplier_mockup", "photo", "template_mockup", "preview"].map((k) => [k, KIND[k]])} /></Field>
        <Field label="Label"><Input value={label} onChange={(e) => setLabel(e.target.value)} /></Field>
        <Check checked={rights} onChange={setRights}>I own this image or am licensed to use it commercially, and it shows the actual product accurately</Check>
        <Check checked={ai} onChange={setAi}>AI was used to make or alter this image</Check>
        {kind === "photo" && <p className="text-xs text-muted-foreground">Etsy’s unedited photo may be cropped or resized but not colour-corrected, relit or given a new background.</p>}
        <FileDrop accept="image/png,image/jpeg,image/webp" disabled={!rights} label={rights ? "Drop an image here" : "Confirm your rights first"} onFile={async (f) => {
          const form = new FormData();
          form.set("file", f); form.set("kind", kind); form.set("label", label); form.set("rights_confirmed", String(rights)); form.set("ai_used", String(ai));
          if (await act(`/products/${p.id}/images`, { form }, { ok: "Uploaded" })) close();
        }} />
      </DialogContent>
    </Dialog>
  );
}

const START = [[0.35, 0.3], [0.65, 0.3], [0.65, 0.7], [0.35, 0.7]];

export function Template({ p, close }: { p: Any; close: () => void }) {
  const { act } = useAct();
  const t = useApi("/mockup-templates");
  const [id, setId] = useState(""), [quad, setQuad] = useState(START), [rights, setRights] = useState(false), [mult, setMult] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  const cur = id || t.data?.[0]?.id;
  const drag = (i: number) => (e: React.PointerEvent) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    const move = (ev: PointerEvent) => {
      const r = box.current!.getBoundingClientRect();
      const c = (v: number) => Math.max(0, Math.min(1, v));
      setQuad((q) => q.map((pt, j) => (j === i ? [c((ev.clientX - r.left) / r.width), c((ev.clientY - r.top) / r.height)] : pt)));
    };
    const el = e.currentTarget as HTMLElement;
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", () => el.removeEventListener("pointermove", move), { once: true });
  };
  const key = (i: number) => (e: React.KeyboardEvent) => {
    const d: Record<string, number[]> = { ArrowLeft: [-0.005, 0], ArrowRight: [0.005, 0], ArrowUp: [0, -0.005], ArrowDown: [0, 0.005] };
    if (!d[e.key]) return;
    e.preventDefault();
    setQuad((q) => q.map((pt, j) => (j === i ? [pt[0] + d[e.key][0], pt[1] + d[e.key][1]] : pt)));
  };
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>Place design on a template photo</DialogTitle></DialogHeader>
        {t.data?.length > 0 && <Field label="Template"><Pick value={cur} onChange={setId} options={t.data.map((x: Any) => [x.id, x.filename])} /></Field>}
        {cur && (
          <div ref={box} className="relative mx-auto w-fit touch-none select-none">
            {/* eslint-disable-next-line @next/next/no-img-element -- authenticated asset */}
            <img src={asset(cur, 1000)} alt="Template" className="max-h-[50vh] rounded-lg" draggable={false} />
            <svg className="pointer-events-none absolute inset-0 size-full" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden><polygon points={quad.map((q) => q.join(",")).join(" ")} fill="rgba(20,130,130,.25)" stroke="rgb(20,130,130)" strokeWidth="0.004" /></svg>
            {quad.map((q, i) => <button key={i} aria-label={["Top left", "Top right", "Bottom right", "Bottom left"][i]} onPointerDown={drag(i)} onKeyDown={key(i)} className="absolute size-5 -translate-x-1/2 -translate-y-1/2 cursor-grab rounded-full border-2 border-white bg-primary shadow" style={{ left: `${q[0] * 100}%`, top: `${q[1] * 100}%` }} />)}
          </div>
        )}
        {cur && <><Check checked={mult} onChange={setMult}>Let fabric texture show through</Check><Go run={async () => { if (await act(`/products/${p.id}/mockups`, { body: { kind: "template_mockup", params: { template_asset_id: cur, quad, multiply: mult } } }, { ok: "Mockup created" })) close(); }}>Create mockup</Go></>}
        <div className="space-y-2 border-t pt-3">
          <Check checked={rights} onChange={setRights}>I own this template photo or am licensed to use it commercially</Check>
          <FileDrop accept="image/png,image/jpeg,image/webp" disabled={!rights} label="Add a template photo" onFile={async (f) => { const form = new FormData(); form.set("file", f); form.set("rights_confirmed", "true"); const r = await act("/mockup-templates", { form }, { ok: "Template added" }); if (r) setId(r.id); }} />
        </div>
      </DialogContent>
    </Dialog>
  );
}
