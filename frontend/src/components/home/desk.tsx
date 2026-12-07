"use client";

/** Wraps the 3D proof desk with everything that keeps it safe to show: the HTML picture underneath (always present, with
 *  its alt text), a check for devices that should not run 3D, reduced motion, and a quiet hand-over if anything fails. */
import { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useTheme } from "next-themes";
import { Artwork } from "@/components/artwork";
import { cn } from "@/lib/utils";
import type { Pointer, Proof } from "./proof-desk";

const ProofDesk = dynamic(() => import("./proof-desk"), { ssr: false });

/** 3D only where it will run smoothly: WebGL present, not a data-saver connection, not a very low-end device. */
export function canRun3D(): boolean {
  if (typeof window === "undefined") return false;
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return false;
  if ((nav.hardwareConcurrency ?? 8) <= 2 || (nav.deviceMemory ?? 8) <= 2) return false;
  try {
    const c = document.createElement("canvas");
    const ok = !!c.getContext("webgl2");
    return ok;
  } catch { return false; }
}

export function useReducedMotionPref() {
  const [still, setStill] = useState(false);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    // eslint-disable-next-line react-hooks/set-state-in-effect -- only known in the browser
    setStill(m.matches);
    const on = () => setStill(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return still;
}

export function Desk({ proofs, focus, alt, type, className }: { proofs: (Proof & { id?: string })[]; focus: number | null; alt: string; type?: string; className?: string }) {
  const [mode, setMode] = useState<"html" | "loading" | "3d">("html");
  const still = useReducedMotionPref();
  const { resolvedTheme } = useTheme();
  const pointer = useRef<Pointer>({ x: 0, y: 0, inside: false });
  const box = useRef<HTMLDivElement>(null);
  // The 3D chunk loads once the page is idle, so the words and the HTML picture are never held up by it.
  useEffect(() => {
    if (!canRun3D()) return;
    const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number; cancelIdleCallback?: (n: number) => void };
    if (w.requestIdleCallback) { const n = w.requestIdleCallback(() => setMode("loading"), { timeout: 1200 }); return () => w.cancelIdleCallback?.(n); }
    const t = setTimeout(() => setMode("loading"), 300);
    return () => clearTimeout(t);
  }, []);
  const ready = useCallback(() => setMode("3d"), []);
  const fail = useCallback(() => setMode("html"), []);
  const move = (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" || !box.current) return;
    const r = box.current.getBoundingClientRect();
    pointer.current = { x: ((e.clientX - r.left) / r.width) * 2 - 1, y: ((e.clientY - r.top) / r.height) * 2 - 1, inside: true };
    box.current.dispatchEvent(new Event("desk-move"));
  };
  return (
    <div ref={box} onPointerMove={move} onPointerLeave={() => { pointer.current = { ...pointer.current, inside: false }; box.current?.dispatchEvent(new Event("desk-move")); }}
      className={cn("relative", className)} data-desk={mode}>
      {/* The light table: a soft pool of light under the prints in the dark theme, so they rest on something and cast a shadow. */}
      <div aria-hidden className="pointer-events-none absolute inset-[4%] hidden rounded-[50%] bg-[radial-gradient(closest-side,rgb(246_238_218/0.24),rgb(246_238_218/0.08)_58%,transparent)] dark:block" />
      {/* The accessible picture: always in the page; hidden visually once the 3D prints are on the desk. */}
      <div className={cn("absolute inset-[6%] transition-opacity duration-500", mode === "3d" && "opacity-0")}>
        <Artwork id={proofs[0]?.id} type={type} alt={alt} label={proofs[0]?.id ? undefined : proofs[0]?.cover?.title} size="lg" ratio="size-full" className="bg-transparent" />
      </div>
      {mode !== "html" && (
        <div className={cn("absolute inset-0 transition-opacity duration-700", mode === "3d" ? "opacity-100" : "opacity-0")}>
          <ProofDesk proofs={proofs} focus={focus} pointer={pointer} surface={box} still={still} shadow={resolvedTheme === "dark" ? "#000000" : "#0e1520"} shadowOpacity={resolvedTheme === "dark" ? 0.72 : 0.8} onReady={ready} onFail={fail} />
        </div>
      )}
    </div>
  );
}
