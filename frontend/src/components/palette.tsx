"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { CornerDownLeft, Search } from "lucide-react";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Any, api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Item = { group: string; label: string; hint?: string; href: string; words?: string };

// Everyday words people type → where it lives.
const GO: Item[] = [
  { group: "Do", label: "Create a product", href: "/create", words: "new add start make" },
  { group: "Do", label: "Fetch market data", href: "/research", words: "collect research trends keywords automatic" },
  { group: "Do", label: "Manage data sources", href: "/settings?tab=sources", words: "alura pinterest google credentials limits" },
  { group: "Do", label: "Import market data", href: "/research?tab=import", words: "csv erank keywords upload" },
  { group: "Do", label: "Get product ideas", href: "/opportunities", words: "generate find opportunities" },
  { group: "Do", label: "Work out a price", href: "/finance?tab=sim", words: "profit calculator margin simulator cost" },
  { group: "Do", label: "Record an expense", href: "/finance", words: "cost paid money spend" },
  { group: "Do", label: "Update the exchange rate", href: "/finance?tab=fx", words: "mad dirham dollar currency fx" },
  { group: "Do", label: "Answer a customer", href: "/customer-service", words: "message reply refund support" },
  { group: "Do", label: "Connect AI", href: "/settings?tab=ai", words: "openai chatgpt claude gemini key" },
  { group: "Do", label: "Connect Etsy", href: "/settings?tab=etsy", words: "shop account" },
  { group: "Do", label: "Change spending limits", href: "/automations", words: "budget maximum safety" },
  { group: "Do", label: "Switch between practice and real", href: "/settings?tab=general", words: "live simulation mode workspace" },
  { group: "Do", label: "Change password", href: "/settings?tab=account", words: "account security user" },
  { group: "Do", label: "Open the setup guide", href: "/welcome", words: "start help onboarding tutorial" },
];

export function Palette({ open, setOpen, pages }: { open: boolean; setOpen: (v: boolean) => void; pages: { label: string; href: string }[] }) {
  const router = useRouter();
  const [q, setQ] = useState(""), [found, setFound] = useState<Item[]>([]), [at, setAt] = useState(0);
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen(!open); }
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, [open, setOpen]);
  useEffect(() => {
    const t = q.trim();
    if (t.length < 2) return;
    let live = true;
    const id = setTimeout(() => api<Any[]>(`/search?q=${encodeURIComponent(t)}`).then((r) => live && setFound(r as Item[])).catch(() => live && setFound([])), 200);
    return () => { live = false; clearTimeout(id); };
  }, [q]);
  const items = useMemo(() => {
    const t = q.trim().toLowerCase();
    const all: Item[] = [...GO, ...pages.map((p) => ({ group: "Pages", ...p }))];
    if (!t) return all.slice(0, 7);
    const words = t.split(/\s+/);
    return [...all.filter((i) => words.every((w) => `${i.label} ${(i as Item).words ?? ""}`.toLowerCase().includes(w))), ...(t.length >= 2 ? found : [])].slice(0, 14);
  }, [q, found, pages]);
  const go = (i?: Item) => { if (!i) return; setOpen(false); setQ(""); router.push(i.href); };
  return (
    <Dialog open={open} onOpenChange={(v) => { setOpen(v); if (!v) setQ(""); }}>
      <DialogContent showCloseButton={false} className="top-[18%] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-lg">
        <DialogTitle className="sr-only">Search</DialogTitle>
        <div className="flex items-center gap-2 border-b px-4">
          <Search className="size-4 text-muted-foreground" aria-hidden />
          <input autoFocus aria-label="Search" placeholder="Search, or type what you want to do" value={q} onChange={(e) => { setQ(e.target.value); setAt(0); }}
            onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(at + 1, items.length - 1)); } if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(at - 1, 0)); } if (e.key === "Enter") go(items[at]); }}
            className="h-12 w-full bg-transparent text-sm outline-none" />
        </div>
        <ul className="max-h-80 overflow-y-auto p-2">
          {items.length === 0 && <li className="px-3 py-6 text-center text-sm text-muted-foreground">Nothing found. Try another word.</li>}
          {items.map((i, n) => (
            <li key={i.href + i.label}>
              {(n === 0 || items[n - 1].group !== i.group) && <p className="px-3 pt-2 pb-1 text-xs font-medium text-muted-foreground">{i.group}</p>}
              <button onMouseEnter={() => setAt(n)} onClick={() => go(i)} className={cn("flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm", n === at && "bg-accent")}>
                <span className="min-w-0 flex-1 truncate">{i.label}</span>{i.hint && <span className="text-xs text-muted-foreground">{i.hint}</span>}{n === at && <CornerDownLeft className="size-3.5 text-muted-foreground" aria-hidden />}
              </button>
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
