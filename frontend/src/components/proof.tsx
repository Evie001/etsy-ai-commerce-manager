"use client";

/** The listing preview as a proof sheet: every check is pinned to the part of the listing it is about.
 *  A problem gets a numbered mark on the listing and a note with its fix in the margin, like a proofreader's mark. */
import { CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Any } from "@/lib/api";
import { cn } from "@/lib/utils";

export type Area = "pictures" | "price" | "text" | "files" | "shop";
export const AREAS: [Area, string][] = [["pictures", "Pictures"], ["price", "Price and profit"], ["text", "Title, description and tags"], ["files", "Files buyers download"], ["shop", "Before publishing"]];

const PICTURES = /^(images|image_|artwork|simulated_image|simulated_design|stale_mockup|illustrative_only|real_photo|print_quality|digital_preview)/;
const FILES = /^(files|file_)/;
const PRICE = /^(profit|costs|price_)/;
const SHOP = /^(stop|live|shop|supplier|contribution|published)$/;

/** Which part of the listing a readiness check is about. Unknown Etsy rule codes belong to the listing text. */
export function areaOf(key: string): Area {
  if (PICTURES.test(key)) return "pictures";
  if (FILES.test(key)) return "files";
  if (PRICE.test(key)) return "price";
  if (SHOP.test(key)) return "shop";
  return "text";
}

export type Pinned = { item: Any; area: Area; n: number | null };

/** Groups the checks by area and numbers the ones that need something, in reading order. */
export function pin(items: Any[]): Pinned[] {
  let n = 0;
  const all = items.map((item) => ({ item, area: areaOf(item.key) }));
  return AREAS.flatMap(([a]) => all.filter((x) => x.area === a)).map((x) => ({ ...x, n: x.item.status === "ok" ? null : ++n }));
}

const ICON: Record<string, React.ReactNode> = {
  ok: <CheckCircle2 className="size-4 text-primary" aria-label="Done" />,
};

const WORD: Record<string, string> = { warn: "Worth a look", action: "Needs fixing", blocked: "Blocked", confirm: "Your confirmation" };

/** The numbered marks on one part of the listing. */
export function Marks({ pins, area }: { pins: Pinned[]; area: Area }) {
  const ns = pins.filter((p) => p.area === area && p.n != null);
  if (!ns.length) return null;
  return (
    <span aria-hidden className="pointer-events-none absolute -top-2 -left-2 z-10 flex gap-1">
      {ns.map((p) => (
        <span key={p.n} className={cn("flex size-6 items-center justify-center rounded-full text-[11px] font-bold tabular-nums shadow-sheet ring-2 ring-card",
          p.item.status === "warn" ? "bg-amber-500 text-amber-950" : p.item.status === "confirm" ? "bg-foreground text-background" : "bg-proof text-white dark:text-[#2b0906]")}>{p.n}</span>
      ))}
    </span>
  );
}

/** Highlights a part of the listing while its note is pointed at or focused. */
export function areaClass(hot: Area | null, area: Area) {
  return cn("relative rounded-md transition-shadow duration-150", hot === area && "ring-2 ring-proof/70 ring-offset-4 ring-offset-card");
}

/** The margin: one note per check, grouped under the part of the listing it is about. */
export function Margin({ pins, onFix, hot, setHot }: { pins: Pinned[]; onFix: (fix: Any) => void; hot: Area | null; setHot: (a: Area | null) => void }) {
  return (
    <aside aria-label="Checks" className="space-y-4">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full bg-proof" /> Needs fixing</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full bg-amber-500" /> Worth a look</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-full bg-foreground" /> Your confirmation</span>
      </p>
      {AREAS.map(([a, label]) => {
        const here = pins.filter((p) => p.area === a);
        if (!here.length) return null;
        const open = here.filter((p) => p.n != null), done = here.filter((p) => p.n == null);
        return (
          <section key={a} aria-label={`Checks: ${label}`} onMouseEnter={() => setHot(a)} onMouseLeave={() => setHot(null)} onFocus={() => setHot(a)} onBlur={() => setHot(null)}
            className={cn("rounded-md p-2.5 ring-1 transition-shadow", open.length ? "ring-proof/35" : "ring-border", hot === a && "ring-2 ring-proof")}>
            <h3 className="text-xs font-semibold text-muted-foreground">{label}</h3>
            <ul className="mt-1.5 space-y-2.5">
              {open.map(({ item, n }) => (
                <li key={item.key + n} className="text-sm">
                  <p className="flex items-start gap-2 font-medium">
                    <span aria-hidden className={cn("mt-px flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold tabular-nums",
                      item.status === "warn" ? "bg-amber-500 text-amber-950" : item.status === "confirm" ? "bg-foreground text-background" : "bg-proof text-white dark:text-[#2b0906]")}>{n}</span>
                    <span className="sr-only">{WORD[item.status]}: </span>
                    <span className="min-w-0">{item.label}</span>
                  </p>
                  <p className="mt-0.5 pl-7 text-muted-foreground">{item.message}</p>
                  {item.fix && <Button size="sm" variant={item.status === "warn" ? "outline" : "default"} className="mt-1.5 ml-7" onClick={() => onFix(item.fix)}>{item.fix.label}</Button>}
                </li>
              ))}
              {done.map(({ item }) => (
                <li key={item.key} className="flex items-start gap-2 text-[13px] text-muted-foreground">
                  <span className="mt-0.5 shrink-0">{ICON.ok}</span><span className="min-w-0"><span className="font-medium text-foreground">{item.label}:</span> {item.message}</span>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </aside>
  );
}
