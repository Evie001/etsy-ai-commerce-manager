"use client";

import { useState } from "react";
import { Download, FileText, Trash2 } from "lucide-react";
import { useAct } from "@/components/act";
import { Check, Empty, Field, FileDrop, Go, Panel, Pick } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Any, download, human } from "@/lib/api";

const KINDS: [string, string][] = [["planner", "Planner (PDF)"], ["budget", "Budget workbook (XLSX)"], ["wall_art", "Print ratio set (ZIP of JPGs)"], ["design_pdf", "Design as PDF"], ["design_png", "Design as PNG"], ["svg", "Design as editable SVG"]];

export function FilesTab({ p }: { p: Any }) {
  const { act } = useAct();
  const [kind, setKind] = useState("planner");
  const [f, setF] = useState<Any>({ title: p.name.slice(0, 60), subtitle: "", year: new Date().getFullYear() + 1, paper: "a4", week_start: "monday", accent: "#b45309", sections: ["monthly", "weekly", "habits", "notes"], currency: "USD", categories: "" });
  const [note, setNote] = useState(p.meta.human_contribution ?? "");
  const set = (k: string) => (v: Any) => setF({ ...f, [k]: v?.target ? v.target.value : v });
  const params = () => ({ ...f, categories: f.categories ? f.categories.split(",").map((x: string) => x.trim()) : undefined, year: Number(f.year) });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Generate a file">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type" className="col-span-2"><Pick value={kind} onChange={setKind} options={KINDS} /></Field>
          {["planner", "budget"].includes(kind) && <Field label="Title" className="col-span-2"><Input value={f.title} maxLength={60} onChange={set("title")} /></Field>}
          {kind === "planner" && <>
            <Field label="Year"><Input type="number" value={f.year} onChange={set("year")} /></Field>
            <Field label="Paper"><Pick value={f.paper} onChange={set("paper")} options={[["a4", "A4"], ["a5", "A5"], ["letter", "US Letter"]]} /></Field>
            <Field label="Week starts"><Pick value={f.week_start} onChange={set("week_start")} options={["monday", "sunday"]} /></Field>
            <Field label="Accent"><input type="color" value={f.accent} onChange={set("accent")} className="h-8 w-16 rounded border" /></Field>
            <div className="col-span-2 flex flex-wrap gap-4">{["monthly", "weekly", "habits", "notes"].map((s) => <Check key={s} checked={f.sections.includes(s)} onChange={(v) => setF({ ...f, sections: v ? [...f.sections, s] : f.sections.filter((x: string) => x !== s) })}>{human(s)}</Check>)}</div>
          </>}
          {kind === "budget" && <><Field label="Currency"><Input value={f.currency} maxLength={3} onChange={set("currency")} /></Field><Field label="Accent"><input type="color" value={f.accent} onChange={set("accent")} className="h-8 w-16 rounded border" /></Field><Field label="Categories" hint="Separated by commas; leave empty for defaults" className="col-span-2"><Input value={f.categories} onChange={set("categories")} /></Field></>}
          {kind === "design_pdf" && <Field label="Paper"><Pick value={f.paper} onChange={set("paper")} options={[["a4", "A4"], ["a5", "A5"], ["letter", "US Letter"]]} /></Field>}
          <Go className="col-span-2" run={() => act(`/products/${p.id}/files/generate`, { body: { kind, params: params() } }, { ok: "File created" })}>Generate</Go>
        </div>
      </Panel>
      <div className="space-y-4">
        <Panel title="Files buyers receive" sub="Etsy allows 5 files of up to 20 MB" flush actions={p.files.length > 1 && <Go size="xs" variant="outline" run={() => act(`/products/${p.id}/files/generate`, { body: { kind: "bundle" } }, { ok: "Bundled", confirm: { title: "Combine into one ZIP?", message: "The separate files are replaced by a single ZIP.", confirm: "Combine" } })}>Combine into ZIP</Go>}>
          {p.files.length === 0 ? <Empty title="No files yet" icon={FileText} /> : <ul className="divide-y">{p.files.map((x: Any) => (
            <li key={x.id} className="flex items-center gap-2 px-4 py-2.5 text-sm"><FileText className="size-4 text-muted-foreground" /><span className="min-w-0 flex-1 truncate">{x.label} <span className="text-xs text-muted-foreground">{x.asset.filename} · {(x.asset.size / 1048576).toFixed(2)} MB</span>{x.params?.ratios && <span className="block text-xs text-muted-foreground">{x.params.ratios.map((r: Any) => `${r.ratio}: ${r.dpi_at_size} DPI`).join(" · ")}</span>}</span>
              <Button size="icon-xs" variant="ghost" aria-label="Download" onClick={() => download(`/assets/${x.asset_id}?download=true`, x.asset.filename)}><Download /></Button>
              <Button size="icon-xs" variant="ghost" aria-label="Delete" onClick={() => act(`/files/${x.id}`, { method: "DELETE" }, { confirm: { title: "Delete this file?", message: x.asset.filename, confirm: "Delete", danger: true } })}><Trash2 /></Button></li>))}</ul>}
          <div className="p-4 pt-2"><FileDrop accept=".pdf,.zip,.xlsx,.png,.jpg,.jpeg,.webp" label="Upload your own PDF, ZIP, XLSX or image" onFile={(file) => { const form = new FormData(); form.set("file", file); act(`/products/${p.id}/files`, { form }, { ok: "Uploaded" }); }} /></div>
        </Panel>
        <Panel title="Your creative contribution">
          <Field label="What did you decide, write or design?" hint={`Required: ${note.trim().length} of ${p.min_contribution} characters. AI-written patterns, recipes and instructions are prohibited on Etsy.`}><Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <Go size="sm" className="mt-2" variant="outline" run={() => act(`/products/${p.id}`, { method: "PATCH", body: { meta: { human_contribution: note } } }, { ok: "Saved" })}>Save</Go>
        </Panel>
      </div>
    </div>
  );
}
