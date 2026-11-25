"use client";

import { useState } from "react";
import { Check as CheckIcon, Download, Plus, Scissors, Sparkles, Type, Upload } from "lucide-react";
import { useAct } from "@/components/act";
import { Check, Empty, Field, FileDrop, Findings, Go, Img, Nature, Panel, Pick, Status, Tag, useApi } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, download, human, when } from "@/lib/api";

export function DesignTab({ p }: { p: Any }) {
  const { act } = useAct();
  const [f, setF] = useState({ name: "", brief: "" });
  if (!p.designs.length)
    return (
      <Panel title="Start a design" sub="Give it a name. You then choose words, AI or your own picture." className="max-w-xl">
        <div className="space-y-3">
          <Field label="Design name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Your creative direction" hint="Style, mood, wording, what must and must not appear. You stay the designer."><Textarea rows={4} value={f.brief} onChange={(e) => setF({ ...f, brief: e.target.value })} /></Field>
          <Go disabled={f.name.length < 2} run={() => act(`/products/${p.id}/designs`, { body: f })}><Plus /> Create design</Go>
          {p.business_model === "digital" && <p className="text-xs text-muted-foreground">Planners and workbooks do not need a design. Generate them in Files.</p>}
        </div>
      </Panel>
    );
  return <div className="space-y-6">{p.designs.map((d: Any) => <Design key={d.id} d={d} p={p} />)}<Go variant="outline" size="sm" run={() => act(`/products/${p.id}/designs`, { body: { name: `Design ${p.designs.length + 1}` } })}><Plus /> Add another design</Go></div>;
}

function Design({ d, p }: { d: Any; p: Any }) {
  const { act } = useAct();
  const [tool, setTool] = useState<string>(""), [sel, setSel] = useState<string | null>(null);
  const v = d.versions.find((x: Any) => x.id === sel) ?? d.versions.find((x: Any) => x.id === d.approved_version_id) ?? d.versions.at(-1);
  const [note, setNote] = useState(d.human_contribution ?? "");
  const edit = (op: string, params = {}) => act(`/design-versions/${v.id}/edit`, { body: { op, params } }, { ok: "New version created" });
  const [color, setColor] = useState("#111111");
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
      <Panel title={<span className="inline-flex items-center gap-2">{d.name} <Status v={d.status} /></span>} sub={d.creative_brief}
        actions={<><Button size="sm" variant="outline" onClick={() => setTool("ai")}><Sparkles /> AI image</Button><Button size="sm" variant="outline" onClick={() => setTool("type")}><Type /> Typography</Button><Button size="sm" variant="outline" onClick={() => setTool("upload")}><Upload /> Upload</Button></>}>
        {!v ? <Empty title="No versions yet">Compose typography (no AI needed), generate an image, or upload your own artwork.</Empty> : (
          <div className="space-y-3">
            <Img id={v.asset_id} w={1200} alt={`Version ${v.number}`} className="mx-auto aspect-auto h-[min(60vh,560px)]" />
            <div className="flex gap-2 overflow-x-auto pb-1" role="listbox" aria-label="Version history">
              {d.versions.map((x: Any) => (
                <button key={x.id} role="option" aria-selected={x.id === v.id} aria-label={`Version ${x.number}`} onClick={() => setSel(x.id)} className={`w-20 shrink-0 rounded-lg border p-1 text-center text-[11px] ${x.id === v.id ? "border-primary ring-2 ring-primary/30" : ""}`}>
                  <Img id={x.asset_id} w={160} /><span className="mt-1 block">v{x.number}{x.id === d.approved_version_id && " ✓"}</span>
                </button>))}
            </div>
          </div>
        )}
      </Panel>
      {v && (
        <div className="space-y-4">
          <Panel title={`Version ${v.number}`} sub={`${human(v.origin)} · ${when(v.created_at)}`} actions={<Button size="xs" variant="outline" onClick={() => download(`/assets/${v.asset_id}?download=true`, "design.png")}><Download /> PNG</Button>}>
            <div className="mb-3 flex flex-wrap gap-1.5">{v.ai_used && <Tag tone="info">AI used: disclosure required</Tag>}{v.simulated && <Nature v="simulated" />}<Status v={v.validation.status} label={`Print check: ${human(v.validation.status)}`} /></div>
            <ul className="space-y-1.5 text-xs">{v.validation.checks?.map((c: Any) => <li key={c.name} className="flex items-start gap-2"><Status v={c.status} /><span className="text-muted-foreground">{c.message}</span></li>)}</ul>
            {v.params.prompt && <p className="mt-3 border-t pt-2 text-xs text-muted-foreground"><span className="font-medium text-foreground">Prompt:</span> {v.params.prompt}</p>}
            <div className="mt-3 flex flex-wrap gap-2 border-t pt-3">
              <Go size="xs" variant="outline" run={() => edit("fit_print", { mode: "contain" })}>Fit to print area</Go>
              <Go size="xs" variant="outline" run={() => edit("fit_print", { mode: "cover" })}>Fill print area</Go>
              <Go size="xs" variant="outline" run={() => edit("remove_background", { tolerance: 32 })}><Scissors /> Remove background</Go>
              <span className="inline-flex items-center gap-1"><input aria-label="Ink colour" type="color" value={color} onChange={(e) => setColor(e.target.value)} className="h-6 w-8 rounded border" /><Go size="xs" variant="outline" run={() => edit("recolor", { color })}>One colour</Go></span>
            </div>
          </Panel>
          <Panel title="Happy with it?">
            <Field label="What was your creative part?" hint={`${note.trim().length} of ${p.min_contribution} characters. Etsy does not allow products made entirely by a machine.`}><Textarea rows={4} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="mt-3 flex gap-2">
              <Go disabled={note.trim().length < p.min_contribution || v.validation.status === "fail"} run={() => act(`/designs/${d.id}/decide`, { body: { status: "approved", version_id: v.id, contribution: note } }, { ok: `Version ${v.number} approved` })}><CheckIcon /> Approve v{v.number}</Go>
              <Go variant="outline" run={() => act(`/designs/${d.id}/decide`, { body: { status: "rejected" } }, { ok: "Rejected" })}>Reject</Go>
            </div>
          </Panel>
        </div>
      )}
      {tool === "ai" && <AiTool d={d} p={p} close={() => setTool("")} />}
      {tool === "type" && <TypeTool d={d} last={[...d.versions].reverse().find((x: Any) => x.origin === "typography")?.params} close={() => setTool("")} done={setSel} />}
      {tool === "upload" && <UploadTool d={d} close={() => setTool("")} done={setSel} />}
    </div>
  );
}

function AiTool({ d, p, close }: { d: Any; p: Any; close: () => void }) {
  const { act } = useAct();
  const [dir, setDir] = useState(d.creative_brief ?? ""), [pal, setPal] = useState(""), [prompts, setPrompts] = useState<string[]>([""]), [q, setQ] = useState("medium");
  const used = prompts.filter((x) => x.trim());
  const est = useApi(`/ai/image-estimate?count=${Math.max(1, used.length)}`);
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader><DialogTitle>Generate images</DialogTitle></DialogHeader>
        <Field label="Creative direction"><Textarea rows={3} value={dir} onChange={(e) => setDir(e.target.value)} /></Field>
        <Field label="Palette"><Input placeholder="For example: terracotta, cream, forest green" value={pal} onChange={(e) => setPal(e.target.value)} /></Field>
        <Go variant="outline" size="sm" run={async () => { const r = await act(`/products/${p.id}/design-prompts`, { body: { direction: dir, palette: pal, count: 3 } }); if (r) setPrompts(r.prompts); }}><Sparkles /> Suggest prompts</Go>
        {prompts.map((x, i) => <Field key={i} label={`Prompt ${i + 1}`}><Textarea rows={3} value={x} onChange={(e) => setPrompts(prompts.map((y, j) => (j === i ? e.target.value : y)))} /></Field>)}
        {prompts.length < 6 && <Button size="xs" variant="ghost" onClick={() => setPrompts([...prompts, ""])}><Plus /> Add prompt</Button>}
        <Field label="Quality"><Pick value={q} onChange={setQ} options={["low", "medium", "high"]} /></Field>
        <p className="text-xs text-muted-foreground">{est.data?.available ? `About $${Number(est.data.estimate_usd).toFixed(2)} for ${Math.max(1, used.length)} image(s) with ${est.data.provider}/${est.data.model}.` : est.data?.simulated ? "Simulated placeholder images. They can never be published." : "No image provider configured. Add an OpenAI or Gemini API key in Settings, or use Typography."}</p>
        <Go disabled={!used.length || !(est.data?.available || est.data?.simulated)} run={async () => { close(); await act(`/designs/${d.id}/generate`, { body: { prompts: used, quality: q } }, { ok: "Images generated" }); }}>Generate {used.length || ""}</Go>
      </DialogContent>
    </Dialog>
  );
}

function TypeTool({ d, last, close, done }: { d: Any; last?: Any; close: () => void; done: (id: string) => void }) {
  const { act } = useAct();
  const o = useApi("/design-options");
  const [f, setF] = useState<Any>({ text: "", subtext: "", layout: "stacked", font: "bebas", font2: "poppins", color: "#1f2937", color2: "#b45309", background: "#faf7f2", ...(last ?? {}) });
  const set = (k: string) => (v: Any) => setF({ ...f, [k]: v?.target ? v.target.value : v });
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader><DialogTitle>Typography design</DialogTitle></DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Text" className="col-span-2"><Textarea rows={2} maxLength={160} value={f.text} onChange={set("text")} /></Field>
          <Field label="Second line" className="col-span-2"><Input maxLength={120} value={f.subtext} onChange={set("subtext")} /></Field>
          <Field label="Layout"><Pick value={f.layout} onChange={set("layout")} options={o.data?.layouts ?? ["stacked"]} /></Field>
          <Field label="Main font"><Pick value={f.font} onChange={set("font")} options={o.data?.fonts ?? ["bebas"]} /></Field>
          <Field label="Second font"><Pick value={f.font2} onChange={set("font2")} options={o.data?.fonts ?? ["poppins"]} /></Field>
          <div className="flex gap-3">{[["color", "Main"], ["color2", "Accent"], ["background", "Paper"]].map(([k, l]) => <Field key={k} label={l}><input aria-label={l} type="color" value={f[k]} onChange={set(k)} className="h-8 w-12 rounded border" /></Field>)}</div>
        </div>
        <p className="text-xs text-muted-foreground">Rendered at full print size with open-licence fonts. No AI is involved. Paper colour applies to posters, cards and prints only.</p>
        <Go disabled={!f.text.trim()} run={async () => { const r = await act(`/designs/${d.id}/typography`, { body: f }); if (r) { done(r.id); close(); } }}>Create version</Go>
      </DialogContent>
    </Dialog>
  );
}

function UploadTool({ d, close, done }: { d: Any; close: () => void; done: (id: string) => void }) {
  const { act } = useAct();
  const [ai, setAi] = useState(false), [note, setNote] = useState("");
  return (
    <Dialog open onOpenChange={(x) => !x && close()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Upload artwork</DialogTitle></DialogHeader>
        <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
        <Check checked={ai} onChange={setAi}>AI was used to make this artwork</Check>
        <FileDrop accept="image/png,image/jpeg,image/webp" label="Drop a PNG, JPEG or WebP here" onFile={async (file) => {
          const form = new FormData();
          form.set("file", file); form.set("ai_used", String(ai)); form.set("note", note);
          const r = await act(`/designs/${d.id}/upload`, { form }, { ok: "Uploaded" });
          if (r) { done(r.id); close(); }
        }} />
        <Findings items={[{ severity: "info", message: "Upload only work you created or are licensed to sell." }]} />
      </DialogContent>
    </Dialog>
  );
}
