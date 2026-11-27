"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Bot, Check, Cpu, FlaskConical, HandCoins, PackageOpen, Sparkles, Store } from "lucide-react";
import { useAct } from "@/components/act";
import { Choice, Help, Steps, Tip } from "@/components/friendly";
import { Field, Go, Pick, Tag, useApi } from "@/components/kit";
import { useMe } from "@/components/me";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

const LABELS = ["Start", "Money", "AI", "Try it"];
const AI = [["anthropic", "Anthropic (Claude)"], ["openai", "OpenAI (also makes images)"], ["gemini", "Google Gemini (also makes images)"]] as const;

export default function Welcome() {
  const me = useMe();
  const router = useRouter();
  const qc = useQueryClient();
  const { act } = useAct();
  const [at, setAt] = useState(0);
  const guide = useApi("/guide"), ai = useApi(at >= 2 ? "/guide/ai" : null), settings = useApi("/settings"), fx = useApi("/finance?days=7");
  const [capital, setCapital] = useState<string | null>(null), [cur, setCur] = useState<string | null>(null), [rate, setRate] = useState(""), [pick, setPick] = useState(""), [key, setKey] = useState("");
  const g = settings.data?.general;
  const mad = fx.data?.fx?.find((r: { base: string; quote: string }) => r.base === "USD" && r.quote === "MAD");
  const finish = async (to: string) => {
    await api("/guide/experience", { method: "PUT", body: { onboarded: true } });
    await qc.invalidateQueries();
    router.push(to);
  };
  const next = () => setAt(at + 1);
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 p-4 py-8 md:p-8">
      <Steps labels={LABELS} at={at} onPick={setAt} />
      {at === 0 && <>
        <header><h1 className="text-2xl font-semibold tracking-tight text-balance">Welcome{me.user.name ? `, ${me.user.name.split(" ")[0]}` : ""}. Let’s set up your shop helper.</h1><p className="mt-2 text-muted-foreground">Four short steps to start practising. Connecting Etsy, suppliers and data sources, and fine-tuning limits, can wait: they are in the optional complete setup.</p></header>
        <div className="space-y-3">
          <Choice icon={FlaskConical} on={me.workspace === "simulation"} onClick={() => act("/settings/general", { method: "PUT", body: { workspace: "simulation" } })} title="Practise first (recommended)" text="Try every step with simulated orders and money. Real publishing and payments stay locked." />
          <Choice icon={Store} on={me.workspace === "live"} onClick={() => act("/settings/general", { method: "PUT", body: { workspace: "live" } })} title="Set up my real shop" text="You can still look around safely. Real actions stay locked until you unlock them." />
        </div>
      </>}
      {at === 1 && <>
        <header><h1 className="text-2xl font-semibold tracking-tight">Your money</h1><p className="mt-2 text-muted-foreground">So the app can tell you what you really earn.</p></header>
        <div className="space-y-4 rounded-2xl border bg-card p-5">
          <div className="flex flex-wrap items-center gap-3">
            <div className="min-w-0 flex-1"><p className="flex items-center gap-1.5 text-sm font-medium">Dollar to dirham rate <Help k="taxfx" /></p><p className="text-sm text-muted-foreground">{mad ? `1 USD = ${Number(mad.rate).toFixed(2)} MAD, ${mad.as_of}` : "Not set yet"}</p></div>
            <Go variant={guide.data?.fx_ready ? "outline" : "default"} run={() => act("/finance/fx/auto", { method: "POST" }, { ok: "Today’s rate saved" })}>{guide.data?.fx_ready ? <><Check /> Rate saved</> : "Get today’s rate"}</Go>
          </div>
          {!guide.data?.fx_ready && <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Type it myself</summary><div className="mt-2 flex gap-2"><Input aria-label="Dirhams for one dollar" inputMode="decimal" placeholder="Dirhams for 1 USD" value={rate} onChange={(e) => setRate(e.target.value)} /><Go variant="outline" disabled={!Number(rate)} run={() => act("/finance/fx", { body: { base: "USD", quote: "MAD", rate: Number(rate), as_of: new Date().toISOString().slice(0, 10), source: "Entered by you" } }, { ok: "Rate saved" })}>Save</Go></div></details>}
          <p className="text-xs text-muted-foreground">Rates by <a className="underline" href="https://www.exchangerate-api.com" target="_blank" rel="noreferrer">Exchange Rate API</a>.</p>
        </div>
        <div className="grid gap-4 rounded-2xl border bg-card p-5 sm:grid-cols-2">
          <Field label="Show my results in"><Pick value={cur ?? g?.reporting_currency ?? "USD"} onChange={setCur} options={[["USD", "US dollars"], ["MAD", "Moroccan dirhams"], ["EUR", "Euros"], ["GBP", "British pounds"]]} /></Field>
          <Field label="Planned starting capital" hint="What you intend to invest when you start for real. A plan: nothing is spent, and the money is only counted once you record the deposit."><Input inputMode="decimal" value={capital ?? "100"} onChange={(e) => setCapital(e.target.value)} /></Field>
        </div>
      </>}
      {at === 2 && <>
        <header><h1 className="text-2xl font-semibold tracking-tight">Your AI helper <span className="text-base font-normal text-muted-foreground">(optional)</span></h1><p className="mt-2 text-muted-foreground">AI suggests ideas and writes listings. It is optional: every step also works without it.</p></header>
        {ai.data?.cloud.length > 0 && <Tip>Connected: {ai.data.cloud.join(", ")}. {ai.data.images ? "Image creation is available." : "Add OpenAI or Gemini if you also want AI images."}</Tip>}
        <div className="space-y-3">
          <Choice icon={Cpu} on={pick === "ollama"} onClick={() => setPick("ollama")} title="Free AI on this computer" text={ai.isPending ? "Checking…" : ai.data?.ollama ? "Ollama is ready. It is free and private, but takes a few minutes per task." : `Not available: ${ai.data?.ollama_note ?? "Ollama is not running"}`} />
          {AI.map(([k, l]) => <Choice key={k} icon={Bot} on={pick === k} onClick={() => { setPick(k); setKey(""); }} title={l} text={ai.data?.cloud.includes(k) ? "Already connected" : "Faster and better. Needs an API key and costs a little per use."} />)}
          <Choice icon={HandCoins} on={pick === "none"} onClick={() => setPick("none")} title="No AI for now" text="You write, the app checks and calculates." />
        </div>
        {AI.some(([k]) => k === pick) && <div className="space-y-3 rounded-2xl border bg-card p-5">
          <Field label="API key" hint="Stored encrypted and never shown again. A ChatGPT Plus or Claude subscription does not include one."><Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} /></Field>
          <Go disabled={key.trim().length < 10} run={async () => { if (await act(`/credentials/${pick}`, { method: "PUT", body: { api_key: key } })) { const r = await act(`/credentials/${pick}/test`, { method: "POST" }, {}); setKey(""); if (r?.ok) await act("/guide/experience", { method: "PUT", body: {} }, { ok: "Connected" }); } }}>Connect and test</Go>
          <p className="text-xs text-muted-foreground">Spending stops automatically at $2 a day and $30 a month. You can change this in Automations.</p>
        </div>}
      </>}
      {at === 3 && <>
        <header><h1 className="text-2xl font-semibold tracking-tight">You’re ready. How would you like to begin?</h1><p className="mt-2 text-muted-foreground">You can do all of these later.</p></header>
        <div className="space-y-3">
          {me.workspace === "simulation" && !guide.data?.has_sample && <Choice icon={PackageOpen} on={false} onClick={async () => { if (await act("/guide/sample", { method: "POST" }, { ok: "Sample data added" })) finish("/opportunities"); }} title="Show me with sample data" text="Adds made-up keywords, prices and four ideas, so you can walk through everything." />}
          <Choice icon={Sparkles} on={false} onClick={() => finish("/create")} title="Create my first product" text="Five short steps with a live preview." />
          <Choice icon={ArrowRight} on={false} onClick={() => finish("/")} title="Take me to the home page" text="It always shows what to do next." />
        </div>
      </>}
      <div className="flex items-center justify-between">
        {at > 0 ? <Button variant="ghost" onClick={() => setAt(at - 1)}><ArrowLeft /> Back</Button> : <Button variant="ghost" onClick={() => finish("/")}>Skip setup</Button>}
        {at < 3 && <Go size="lg" run={async () => {
          if (at === 1 && cur !== null && !(await act("/settings/general", { method: "PUT", body: { reporting_currency: cur } }))) return;
          if (at === 1 && capital !== null && !(await act("/simple/setup", { method: "PUT", body: { planned_capital: Number(capital) || 0 } }))) return;
          next();
        }}>Continue <ArrowRight /></Go>}
      </div>
      {at === 2 && ai.data && <p className="text-xs text-muted-foreground"><Tag>{ai.data.cloud.length ? "AI connected" : ai.data.ollama ? "Local AI ready" : "No AI yet"}</Tag></p>}
    </div>
  );
}
