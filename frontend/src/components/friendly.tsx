"use client";

/** Small helpers that make the interface explain itself. */
import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, CircleHelp, Lightbulb } from "lucide-react";
import { GLOSSARY } from "@/lib/words";
import { cn } from "@/lib/utils";
import { useMe } from "./me";

/** A question mark that explains a word. Works by click, so it also works on phones. */
export function Help({ k, text }: { k?: string; text?: string }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  const id = useId();
  const [title, body] = k ? (GLOSSARY[k] ?? ["", ""]) : ["", text ?? ""];
  useEffect(() => {
    if (!open) return;
    const off = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", off);
    document.addEventListener("keydown", off);
    return () => {
      document.removeEventListener("pointerdown", off);
      document.removeEventListener("keydown", off);
    };
  }, [open]);
  if (!body) return null;
  return (
    <span ref={box} className="relative inline-flex align-middle">
      <button type="button" aria-label={`What is ${title || "this"}?`} aria-expanded={open} aria-controls={id} onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen(!open); }} className="rounded-full text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        <CircleHelp className="size-3.5" />
      </button>
      {open && (
        <span id={id} role="note" className="absolute top-full left-1/2 z-50 mt-1.5 w-64 max-w-[80vw] -translate-x-1/2 rounded-xl border bg-popover p-3 text-left text-xs leading-relaxed font-normal text-popover-foreground shadow-lg whitespace-normal">
          {title && <span className="mb-0.5 block text-sm font-semibold">{title}</span>}{body}
        </span>
      )}
    </span>
  );
}

/** Rarely needed controls: folded in simple view, open in full view. */
export function More({ label = "More options", children, className, open }: { label?: string; children: React.ReactNode; className?: string; open?: boolean }) {
  const me = useMe();
  return (
    <details open={open ?? !me.simple} className={cn("group rounded-xl border bg-muted/30", className)}>
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-sm font-medium [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />{label}
      </summary>
      <div className="px-4 pb-4">{children}</div>
    </details>
  );
}

export function Tip({ children }: { children: React.ReactNode }) {
  return <p className="flex items-start gap-2 rounded-xl bg-primary/8 px-3.5 py-2.5 text-sm"><Lightbulb className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden /><span>{children}</span></p>;
}

/** Large option card for choices that used to be dropdowns. */
export function Choice({ on, onClick, icon: Icon, title, text }: { on: boolean; onClick: () => void; icon?: React.ElementType; title: string; text?: string }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} className={cn("flex min-h-14 w-full items-start gap-3 rounded-2xl border bg-card p-4 text-left transition-colors hover:border-foreground/30 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none", on && "border-primary ring-2 ring-primary/25")}>
      {Icon && <Icon className={cn("mt-0.5 size-5 shrink-0", on ? "text-primary" : "text-muted-foreground")} aria-hidden />}
      <span><span className="block text-sm font-semibold">{title}</span>{text && <span className="mt-0.5 block text-sm text-muted-foreground">{text}</span>}</span>
    </button>
  );
}

export function Steps({ labels, at, onPick }: { labels: string[]; at: number; onPick?: (i: number) => void }) {
  return (
    <ol className="flex gap-1.5" aria-label="Steps">
      {labels.map((l, i) => (
        <li key={l} className="min-w-0 flex-1" aria-current={i === at ? "step" : undefined}>
          <button type="button" disabled={!onPick || i > at} onClick={() => onPick?.(i)} className="w-full text-left disabled:cursor-default">
            <span className={cn("block h-1.5 rounded-full", i < at ? "bg-primary" : i === at ? "bg-primary/60" : "bg-muted")} />
            <span className={cn("mt-1 hidden truncate text-xs sm:block", i === at ? "font-semibold" : "text-muted-foreground")}>{i + 1}. {l}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}
