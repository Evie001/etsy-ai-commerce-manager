"use client";

/** One consistent picture area for products, listings and ideas.
 *  Artwork sits like a sheet on a desk: the whole image is always visible (contain, never crop), with room around its
 *  edges, so portrait planners, landscape printables, square art and photos all fit the same frame. The desk tone keeps
 *  white paper visible in both themes. A missing picture is a blank proof: an empty sheet with crop marks where the picture
 *  will go, its category and what is missing. A picture that failed to load says so. */
import { useState } from "react";
import { Calculator, Coffee, FileText, Frame, Gift, ImageOff, Mail, NotebookPen, Package, Scissors, Shirt, ShoppingBag } from "lucide-react";
import { asset } from "@/lib/api";
import { cn } from "@/lib/utils";

const ICON: Record<string, React.ElementType> = {
  planner: NotebookPen, budget: Calculator, template: FileText, invitation: Mail, wall_art: Frame, poster: Frame, tshirt: Shirt, hoodie: Shirt,
  sweatshirt: Shirt, mug: Coffee, tote: ShoppingBag, gift: Gift, craft_supply: Scissors,
};

export function Artwork({ id, type, label, alt = "", className, size = "md", ratio = "aspect-[4/3]" }: {
  id?: string | null; type?: string; label?: string; alt?: string; className?: string; size?: "sm" | "md" | "lg"; ratio?: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const Icon = (type && ICON[type]) || Package;
  const w = size === "lg" ? 1100 : size === "md" ? 640 : 220;
  const broken = !!id && failed === id;
  return (
    <div className={cn("relative flex items-center justify-center overflow-hidden rounded-xl bg-[var(--desk)]", ratio, size === "sm" ? "p-1.5" : size === "md" ? "p-4" : "p-6 md:p-8", className)}>
      {id && !broken
        // eslint-disable-next-line @next/next/no-img-element -- authenticated, already resized by the API
        ? <img src={asset(id, w)} alt={alt} loading="lazy" onError={() => setFailed(id)}
            className="max-h-full max-w-full rounded-[3px] bg-[var(--paper)] object-contain shadow-[var(--shadow-paper)]" />
        : broken
          ? <div className="flex flex-col items-center gap-1.5 text-center text-muted-foreground"><ImageOff className={size === "sm" ? "size-5" : "size-8"} strokeWidth={1.5} aria-hidden />{size !== "sm" && <span className="text-xs">Picture could not load</span>}</div>
          : <BlankProof Icon={Icon} label={label} size={size} />}
    </div>
  );
}

/** An unprinted proof: the sheet the picture will be printed on, with crop marks at its corners. Honest about what is
 *  missing, and still a sheet on the desk rather than a grey box. */
function BlankProof({ Icon, label, size }: { Icon: React.ElementType; label?: string; size: "sm" | "md" | "lg" }) {
  const sm = size === "sm";
  return (
    <div role={label ? "img" : undefined} aria-label={label} aria-hidden={!label || undefined} className={cn("relative flex aspect-[3/4] h-full max-h-full flex-col items-center justify-center gap-2 rounded-[3px] bg-[var(--paper)] text-[#56616b] shadow-[var(--shadow-paper)] dark:bg-card dark:text-muted-foreground dark:shadow-none dark:ring-1 dark:ring-border", sm ? "p-1" : "p-[9%]")}>
      {!sm && ["left-[7%] top-[7%] border-l border-t", "right-[7%] top-[7%] border-r border-t", "bottom-[7%] left-[7%] border-b border-l", "bottom-[7%] right-[7%] border-b border-r"].map((c) => (
        <span key={c} className={cn("absolute size-[9%] border-[#56616b]/45 dark:border-muted-foreground/50", c)} />
      ))}
      <Icon className={sm ? "size-[45%]" : "size-[22%] max-h-12 max-w-12"} strokeWidth={1.3} />
      {label && !sm && <span aria-hidden className="max-w-[90%] text-center text-[11px] leading-snug font-medium text-pretty">{label}</span>}
    </div>
  );
}
