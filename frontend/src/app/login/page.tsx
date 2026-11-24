"use client";

import { useState } from "react";
import { Boxes } from "lucide-react";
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
    <main className="flex min-h-dvh items-center justify-center bg-muted/40 p-4">
      <form className="w-full max-w-sm space-y-4 rounded-2xl border bg-card p-6" onSubmit={submit}>
        <div className="flex items-center gap-3">
          <span className="flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <Boxes className="size-5" />
          </span>
          <div>
            <h1 className="font-semibold">Etsy AI Commerce Manager</h1>
            <p className="text-xs text-muted-foreground">{setup ? "Create the owner account" : "Sign in to continue"}</p>
          </div>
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
