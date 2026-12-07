"use client";

import { useState } from "react";
import { FileCheck2 } from "lucide-react";
import { Busy, Field, useApi } from "@/components/kit";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

export default function Login() {
  const st = useApi<{ needs_setup: boolean }>("/auth/status");
  const [f, setF] = useState({ email: "", password: "", name: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const setup = st.data?.needs_setup;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await api(setup ? "/auth/setup" : "/auth/login", { body: setup ? f : { email: f.email, password: f.password } });
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload drops cached data on auth change
      location.href = "/";
    } catch (x) {
      setErr((x as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh items-center bg-background p-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:gap-12 lg:px-16">
      <Proofs />
      <form className="sheet mx-auto w-full max-w-sm space-y-5 p-7 lg:mx-0" onSubmit={submit}>
        <div className="space-y-4">
          <div className="flex items-center gap-2.5">
            <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-[5px] bg-foreground text-background"><FileCheck2 className="size-[17px]" strokeWidth={1.9} /></span>
            <span className="text-[1.2rem] leading-none font-extrabold tracking-[-0.02em]">Shop Manager</span>
          </div>
          <h1 className="text-3xl leading-tight">{setup ? "Create the owner account" : "Sign in"}</h1>
        </div>
        {setup && (
          <Field label="Your name">
            <Input autoComplete="name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          </Field>
        )}
        <Field label="Email">
          <Input type="email" required autoComplete="username" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        </Field>
        <Field label="Password" hint={setup ? "At least 12 characters. This is for this application, never your Etsy password." : undefined}>
          <Input type="password" required minLength={setup ? 12 : 1} autoComplete={setup ? "new-password" : "current-password"} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        </Field>
        {(err || st.error) && <p role="alert" className="text-sm text-destructive">{err || st.error?.message}</p>}
        <Busy type="submit" busy={busy || st.isPending} className="w-full">{setup ? "Create account" : "Sign in"}</Busy>
      </form>
    </main>
  );
}

/** The Proof Room on the way in: three paper proofs on the board, the work the app keeps checking. Decoration only. */
function Proofs() {
  const sheets = [
    { r: "-rotate-6", pos: "left-[6%] top-[14%]", title: "Idea", note: "Evidence checked" },
    { r: "rotate-3", pos: "left-[34%] top-[6%]", title: "Listing", note: "Every check passed" },
    { r: "-rotate-2", pos: "left-[20%] top-[38%]", title: "Results", note: "From recorded figures" },
  ];
  return (
    <div aria-hidden className="relative hidden h-[30rem] lg:block">
      <div className="absolute inset-x-[8%] bottom-0 h-24 rounded-[50%] bg-foreground/10 blur-3xl dark:bg-[#f4efe2]/8" />
      {sheets.map((x, i) => (
        <div key={x.title} className={`absolute ${x.pos} ${x.r} aspect-[3/4] w-[44%] rounded-[3px] bg-[#f3efe6] p-[8%] text-[#1c2430] shadow-[0_1px_1px_rgb(0_0_0/0.18),0_18px_40px_-12px_rgb(0_0_0/0.45)] motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-bottom-3 motion-safe:fill-mode-both`}
          style={{ animationDelay: `${120 * i}ms`, animationDuration: "600ms" }}>
          {["left-2 top-2 border-l border-t", "right-2 top-2 border-r border-t", "bottom-2 left-2 border-b border-l", "bottom-2 right-2 border-b border-r"].map((c) => <span key={c} className={`absolute size-3 border-[#1c2430]/35 ${c}`} />)}
          <div className="flex h-full flex-col justify-start">
            <span className="text-[0.7rem] font-medium tracking-wide text-[#4f5b66]">{x.note}</span>
            <span className="font-display text-3xl leading-none font-extrabold tracking-[-0.02em]">{x.title}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
