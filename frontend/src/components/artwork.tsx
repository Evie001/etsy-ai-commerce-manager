"use client";

/** One consistent picture area for products, listings and ideas.
 *  Artwork sits like a sheet on a desk: the whole image is always visible (contain, never crop), with room around its
 *  edges, so portrait planners, landscape printables, square art and photos all fit the same frame. The desk tone keeps
 *  white paper visible in both themes. A missing picture shows its category; a picture that failed to load says so. */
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
          : <div className="flex flex-col items-center gap-2 text-muted-foreground/80" aria-hidden={!label}>
              <span className={cn("flex items-center justify-center rounded-full bg-background/60", size === "sm" ? "size-9" : "size-16")}><Icon className={size === "sm" ? "size-5" : "size-8"} strokeWidth={1.4} /></span>
              {label && size !== "sm" && <span className="px-2 text-center text-xs">{label}</span>}
            </div>}
    </div>
  );
}
