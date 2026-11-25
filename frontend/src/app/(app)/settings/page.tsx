"use client";

import { useState } from "react";
import { ExternalLink, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Async, Check, Field, Go, Page, Panel, Pick, Status, Tag, useApi, useTab } from "@/components/kit";
import { useMe } from "@/components/me";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Any, day, human, when } from "@/lib/api";

const CUR: [string, string][] = [["USD", "USD"], ["EUR", "EUR"], ["GBP", "GBP"], ["MAD", "MAD"]];
const TABS: [string, string][] = [["general", "Business"], ["preferences", "Preferences"], ["scoring", "Scoring"], ["ai", "AI providers"], ["prompts", "Prompts"], ["etsy", "Etsy"], ["suppliers", "Suppliers"], ["compliance", "Compliance"], ["account", "Account"]];

export default function Settings() {
  const me = useMe();
  const [tab, setTab] = useTab("general");
  const q = useApi("/settings");
  return (
    <Page title="Settings" sub="Keys are stored encrypted and never shown again.">
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <div className="overflow-x-auto"><TabsList>{TABS.map(([k, l]) => <TabsTrigger key={k} value={k}>{l}</TabsTrigger>)}</TabsList></div>
        <TabsContent value="general" className="mt-4"><Async q={q}>{(d) => <General key={JSON.stringify(d.general)} v={d.general} />}</Async></TabsContent>
        <TabsContent value="preferences" className="mt-4"><Async q={q}>{(d) => <Prefs key={JSON.stringify(d.preferences)} v={d.preferences} />}</Async></TabsContent>
        <TabsContent value="scoring" className="mt-4"><Async q={q}>{(d) => <Scoring key={JSON.stringify(d.scoring)} v={d.scoring} />}</Async></TabsContent>
        <TabsContent value="ai" className="mt-4"><Async q={q}>{(d) => <Ai key={JSON.stringify(d.ai)} v={d.ai} />}</Async></TabsContent>
        <TabsContent value="prompts" className="mt-4"><Prompts /></TabsContent>
        <TabsContent value="etsy" className="mt-4"><Etsy /></TabsContent>
        <TabsContent value="suppliers" className="mt-4"><div className="grid gap-4 lg:grid-cols-3">{["printify", "printful", "gelato"].map((p) => <Cred key={p} provider={p} />)}</div></TabsContent>
        <TabsContent value="compliance" className="mt-4"><Terms /></TabsContent>
        <TabsContent value="account" className="mt-4"><Account owner={me.user.role === "owner"} /></TabsContent>
      </Tabs>
    </Page>
  );
}

function useSection(section: string, v: Any) {
  const { act } = useAct();
  const [f, setF] = useState<Any>(v);
  const set = (k: string) => (e: Any) => setF({ ...f, [k]: e?.target ? e.target.value : e });
  return { f, setF, set, save: (body = f) => act(`/settings/${section}`, { method: "PUT", body }, { ok: "Saved" }) };
}

function General({ v }: { v: Any }) {
  const { act } = useAct();
  const { f, setF, set, save } = useSection("general", v);
  return (
    <Panel title="Business" className="max-w-3xl" actions={<Go size="sm" run={() => save()}>Save</Go>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Workspace" hint="Practice and real figures are kept apart and never mixed." className="sm:col-span-2"><Pick value={f.workspace} onChange={set("workspace")} options={[["simulation", "Practice (nothing is real)"], ["live", "My real shop"]]} /></Field>
        <Field label="Seller country"><Input value={f.seller_country} maxLength={2} onChange={set("seller_country")} /></Field><Field label="Reporting currency"><Pick value={f.reporting_currency} onChange={set("reporting_currency")} options={CUR} /></Field>
        <Field label="Listing currency"><Pick value={f.listing_currency} onChange={set("listing_currency")} options={CUR} /></Field><Field label="Payout currency" hint="Etsy adds a conversion fee when it differs from the listing currency"><Pick value={f.payout_currency} onChange={set("payout_currency")} options={CUR} /></Field>
        <Field label={`Working capital (${f.reporting_currency})`} hint="Cash you can spend on production today"><Input inputMode="decimal" value={f.working_capital} onChange={set("working_capital")} /></Field><Field label="Payout delay (days)" hint="Check your Etsy payment schedule"><Input inputMode="numeric" value={f.payout_delay_days} onChange={set("payout_delay_days")} /></Field>
        <Field label="Payment reserve %" hint="If Etsy holds back part of your sales"><Input inputMode="decimal" value={f.payout_reserve_percent} onChange={set("payout_reserve_percent")} /></Field><Field label="Keep buyer data for (days)" hint="Names, addresses and messages of finished orders are then erased"><Input inputMode="numeric" value={f.buyer_data_retention_days} onChange={set("buyer_data_retention_days")} /></Field><Field label="Brand voice"><Input value={f.brand_voice} onChange={set("brand_voice")} /></Field>
        <Field label="Shop policies" hint="Used as facts in customer replies" className="sm:col-span-2"><Textarea rows={5} value={f.shop_policies} onChange={(e) => setF({ ...f, shop_policies: e.target.value })} /></Field>
      </div>
      {v.workspace === "simulation" && <div className="mt-5 flex flex-wrap items-center gap-3 border-t pt-4"><div className="min-w-0 flex-1"><p className="text-sm font-medium">Start practice over</p><p className="text-sm text-muted-foreground">Deletes every practice product, order, idea, supplier price and market file. Real shop data is not touched.</p></div><Go variant="outline" run={() => act("/guide/clear-practice", { method: "POST" }, { ok: "Practice mode is empty", confirm: { title: "Delete all practice data?", message: "This includes designs you made and market files you imported in practice mode. It cannot be undone.", confirm: "Delete practice data", danger: true } })}>Clear practice data</Go></div>}
    </Panel>
  );
}

function Prefs({ v }: { v: Any }) {
  const { f, setF, set, save } = useSection("preferences", { ...v, target_countries: v.target_countries.join(", "), niches: v.niches.join(", ") });
  const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  return (
    <Panel title="Product preferences" className="max-w-3xl" actions={<Go size="sm" run={() => save({ ...f, target_countries: list(f.target_countries).map((x) => x.toUpperCase()), niches: list(f.niches) })}>Save</Go>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Minimum margin %" hint="Mandatory gate"><Input inputMode="decimal" value={f.min_margin_percent} onChange={set("min_margin_percent")} /></Field><Field label="Minimum profit per unit" hint="Mandatory gate"><Input inputMode="decimal" value={f.min_profit} onChange={set("min_profit")} /></Field><Field label="Maximum production cost" hint="Mandatory gate"><Input inputMode="decimal" value={f.max_production_cost} onChange={set("max_production_cost")} /></Field><Field label="Expected ad cost %"><Input inputMode="decimal" value={f.expected_ad_cost_percent} onChange={set("expected_ad_cost_percent")} /></Field>
        <Field label="Target countries"><Input value={f.target_countries} onChange={set("target_countries")} /></Field><Field label="Preferred niches"><Input value={f.niches} onChange={set("niches")} /></Field><Field label="Risk tolerance"><Pick value={f.risk_tolerance} onChange={set("risk_tolerance")} options={["low", "medium", "high"]} /></Field>
        <Field label="Business models"><div className="space-y-1.5">{[["pod", "Print on demand"], ["digital", "Digital products"], ["craft_supply", "Craft supplies"]].map(([k, l]) => <Check key={k} checked={f.business_models.includes(k)} onChange={(c) => setF({ ...f, business_models: c ? [...f.business_models, k] : f.business_models.filter((x: string) => x !== k) })}>{l}</Check>)}</div></Field>
      </div>
    </Panel>
  );
}

const W = ["demand", "margin", "competition", "differentiation", "reliability", "seasonality"];

function Scoring({ v }: { v: Any }) {
  const { f, set, save } = useSection("scoring", v);
  const sum = W.reduce((a, k) => a + Number(f[k] || 0), 0);
  return (
    <Panel title="Opportunity score weights" className="max-w-3xl" actions={<Go size="sm" disabled={sum !== 100} run={() => save()}>Save</Go>}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{W.map((k) => <Field key={k} label={`${human(k)} %`}><Input inputMode="numeric" value={f[k]} onChange={set(k)} /></Field>)}</div>
      <p className={`mt-2 text-sm ${sum !== 100 ? "text-destructive" : "text-muted-foreground"}`}>Total {sum}. Weights must add up to 100.</p>
      <div className="mt-4 grid gap-3 border-t pt-4 sm:grid-cols-3"><Field label="Volume that earns 100"><Input inputMode="numeric" value={f.demand_volume_cap} onChange={set("demand_volume_cap")} /></Field><Field label="Competing listings that earn 0"><Input inputMode="numeric" value={f.competition_listing_cap} onChange={set("competition_listing_cap")} /></Field><Field label="Margin that earns 100"><Input inputMode="decimal" value={f.target_margin_percent} onChange={set("target_margin_percent")} /></Field></div>
    </Panel>
  );
}

const LABEL: Record<string, string> = { api_key: "API key", keystring: "Keystring", shared_secret: "Shared secret", redirect_uri: "Redirect URI (https)", api_token: "API token", shop_id: "Shop ID", store_id: "Store ID (optional)" };

function Cred({ provider, note }: { provider: string; note?: React.ReactNode }) {
  const q = useApi("/credentials");
  const { act } = useAct();
  const [f, setF] = useState<Record<string, string>>({});
  const c = (q.data ?? []).find((x: Any) => x.provider === provider);
  if (!c) return <Panel title={human(provider)}><p className="text-sm text-muted-foreground">Loading…</p></Panel>;
  return (
    <Panel title={human(provider)} actions={c.configured ? <Status v={c.status === "untested" ? "unknown" : c.status} label={human(c.status)} /> : <Tag>Not set</Tag>}>
      <div className="space-y-3">
        {note}{c.verification && <p className="text-xs text-muted-foreground">{c.verification}</p>}
        {c.configured && <p className="text-sm">Saved {c.hint}{c.status_message && <span className="block text-xs text-muted-foreground">{c.status_message}{c.last_tested_at && ` · ${when(c.last_tested_at)}`}</span>}</p>}
        {c.fields.map((k: string) => <Field key={k} label={LABEL[k] ?? human(k)}><Input type={k.includes("uri") || k.endsWith("_id") ? "text" : "password"} autoComplete="off" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} placeholder={c.configured ? "Enter a new value to replace" : ""} /></Field>)}
        <div className="flex flex-wrap gap-2"><Go size="sm" disabled={!Object.values(f).some(Boolean)} run={async () => { if (await act(`/credentials/${provider}`, { method: "PUT", body: f }, { ok: "Saved securely" })) setF({}); }}>Save</Go>{c.configured && <><Go size="sm" variant="outline" run={async () => { const r = await act(`/credentials/${provider}/test`, { method: "POST" }); if (r) (r.ok ? toast.success : toast.error)(r.message); }}>Test</Go><Go size="sm" variant="ghost" run={() => act(`/credentials/${provider}`, { method: "DELETE" }, { confirm: { title: `Remove ${human(provider)}?`, message: "The stored key is deleted.", confirm: "Remove", danger: true } })}>Remove</Go></>}</div>
      </div>
    </Panel>
  );
}

function Ai({ v }: { v: Any }) {
  const { f, setF, save } = useSection("ai", v);
  const ai = useApi("/ai");
  const { act } = useAct();
  const [m, setM] = useState<Any>(null);
  const models = (tier: string) => (ai.data?.models ?? []).filter((x: Any) => (tier === "image") === (x.tier === "image")).map((x: Any) => `${x.provider}/${x.model}`);
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">API access is billed separately. ChatGPT Plus and Claude subscriptions do not include it.</p>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4"><Cred provider="anthropic" /><Cred provider="openai" /><Cred provider="gemini" /><Panel title="Ollama (local)"><p className="mb-3 text-sm text-muted-foreground">Runs on this computer at no cost. Expect minutes per task without a GPU.</p><OllamaTest /></Panel></div>
      <Panel title="Model routing" sub="Models are tried in order; unavailable providers are skipped." actions={<Go size="sm" run={() => save()}>Save routing</Go>}>
        <div className="grid gap-4 md:grid-cols-2">{["light", "standard", "complex", "image"].map((t) => (
          <div key={t} className="rounded-lg border p-3"><p className="mb-2 text-sm font-medium">{human(t)} <span className="font-normal text-muted-foreground">{{ light: "classification, short replies", standard: "listings, marketing, prompts", complex: "strategy and research", image: "artwork" }[t]}</span></p>
            <ol className="space-y-1.5">{(f.tiers[t] ?? []).map((x: string, i: number) => <li key={i} className="flex gap-2"><Pick label={`${t} model ${i + 1}`} value={x} onChange={(y) => setF({ ...f, tiers: { ...f.tiers, [t]: f.tiers[t].map((z: string, j: number) => (j === i ? y : z)) } })} options={[...new Set([x, ...models(t)])].map((o) => [o, o] as [string, string])} /><Button size="icon" variant="ghost" aria-label="Remove" onClick={() => setF({ ...f, tiers: { ...f.tiers, [t]: f.tiers[t].filter((_: string, j: number) => j !== i) } })}><Trash2 /></Button></li>)}</ol>
            <Button size="xs" variant="ghost" className="mt-1" onClick={() => setF({ ...f, tiers: { ...f.tiers, [t]: [...(f.tiers[t] ?? []), models(t)[0] ?? ""] } })}><Plus /> Add fallback</Button></div>))}</div>
        <details className="mt-4"><summary className="cursor-pointer text-sm font-medium">Per-agent model</summary><div className="mt-3 grid gap-3 md:grid-cols-3">{(ai.data?.agents ?? []).filter((a: Any) => a.engine !== "deterministic" && a.tier !== "image").map((a: Any) => <Field key={a.key} label={a.name}><Pick value={f.agents[a.key] ?? ""} onChange={(x) => setF({ ...f, agents: { ...f.agents, [a.key]: x } })} options={[["", `Default (${a.tier})`], ...models("x").map((o: string) => [o, o] as [string, string])]} /></Field>)}</div></details>
        <div className="mt-4 flex flex-wrap items-end gap-6 border-t pt-4"><Field label="Cache answers for (hours)"><Input className="w-28" inputMode="numeric" value={f.cache_hours} onChange={(e) => setF({ ...f, cache_hours: e.target.value })} /></Field><Check checked={f.allow_simulated} onChange={(x) => setF({ ...f, allow_simulated: x })}>Use simulated AI in the simulation workspace when no cloud provider is set</Check></div>
      </Panel>
      <Panel title="Models and prices" sub="USD per million tokens. Budgets use these; correct them if a provider changes prices." flush actions={<Button size="sm" variant="outline" onClick={() => setM({ provider: "openai", model: "", tier: "standard", input_per_mtok: 0, output_per_mtok: 0, per_image: null, enabled: true })}><Plus /> Add model</Button>}>
        <div className="overflow-x-auto"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground">{["Model", "Tier", "Input", "Output", "Per image", "Verified", ""].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr></thead><tbody>{(ai.data?.models ?? []).map((x: Any) => <tr key={x.id} className="border-b last:border-0"><td className="px-4 py-2 font-medium">{x.provider}/{x.model} {!x.enabled && <Tag>Off</Tag>}</td><td className="px-4 py-2">{human(x.tier)}</td><td className="px-4 py-2 tabular-nums">{Number(x.input_per_mtok)}</td><td className="px-4 py-2 tabular-nums">{Number(x.output_per_mtok)}</td><td className="px-4 py-2 tabular-nums">{x.per_image ?? "—"}</td><td className="px-4 py-2 text-xs text-muted-foreground">{day(x.price_verified_on)}</td><td className="px-4 py-2"><Button size="xs" variant="ghost" onClick={() => setM(x)}>Edit</Button></td></tr>)}</tbody></table></div>
        {m && <div className="grid gap-3 border-t p-4 sm:grid-cols-4"><Field label="Provider"><Pick value={m.provider} onChange={(x) => setM({ ...m, provider: x })} options={[["openai", "OpenAI"], ["anthropic", "Anthropic"], ["gemini", "Gemini"], ["ollama", "Ollama"]]} /></Field><Field label="Model id"><Input value={m.model} onChange={(e) => setM({ ...m, model: e.target.value })} /></Field><Field label="Tier"><Pick value={m.tier} onChange={(x) => setM({ ...m, tier: x })} options={["light", "standard", "complex", "image", "local"]} /></Field><Field label="Input price"><Input value={m.input_per_mtok} onChange={(e) => setM({ ...m, input_per_mtok: e.target.value })} /></Field><Field label="Output price"><Input value={m.output_per_mtok} onChange={(e) => setM({ ...m, output_per_mtok: e.target.value })} /></Field><Field label="Per image"><Input value={m.per_image ?? ""} onChange={(e) => setM({ ...m, per_image: e.target.value || null })} /></Field><Check checked={m.enabled} onChange={(x) => setM({ ...m, enabled: x })}>Enabled</Check><div className="flex gap-2"><Go size="sm" run={async () => { if (await act("/ai/models", { method: "PUT", body: m }, { ok: "Saved" })) setM(null); }}>Save</Go><Button size="sm" variant="ghost" onClick={() => setM(null)}>Cancel</Button></div></div>}
      </Panel>
    </div>
  );
}

function OllamaTest() {
  const { act } = useAct();
  const [msg, setMsg] = useState("");
  return <><Go size="sm" variant="outline" run={async () => { const r = await act("/credentials/ollama/test", { method: "POST" }); if (r) setMsg(r.message); }}>Test connection</Go>{msg && <p className="mt-2 text-sm">{msg}</p>}</>;
}

function Prompts() {
  const q = useApi("/ai/prompts");
  return <Async q={q}>{(d) => <div className="grid gap-4 lg:grid-cols-2">{d.map((p: Any) => <Prompt key={p.key + p.active_version} p={p} />)}</div>}</Async>;
}

function Prompt({ p }: { p: Any }) {
  const { act } = useAct();
  const [v, setV] = useState(p.body);
  return <Panel title={p.label} actions={<Tag>{p.active_version ? `Version ${p.active_version}` : "Built in"}</Tag>}><Textarea aria-label={p.label} rows={8} className="font-mono text-xs" value={v} onChange={(e) => setV(e.target.value)} /><div className="mt-2 flex flex-wrap gap-2"><Go size="sm" disabled={v === p.body} run={() => act(`/ai/prompts/${p.key}`, { body: { body: v } }, { ok: "New version active" })}>Save as new version</Go>{p.active_version > 0 && <Go size="sm" variant="ghost" run={() => act(`/ai/prompts/${p.key}/activate?version=0`, { method: "POST" })}>Use built in</Go>}{p.versions.filter((x: Any) => !x.active).map((x: Any) => <Go key={x.id} size="sm" variant="ghost" run={() => act(`/ai/prompts/${p.key}/activate?version=${x.version}`, { method: "POST" })}>Use v{x.version}</Go>)}</div><p className="mt-2 text-xs text-muted-foreground">Safety rules are always added in front and cannot be edited.</p></Panel>;
}

function Etsy() {
  const { act } = useAct();
  const shops = useApi("/shops");
  const [url, setUrl] = useState(""), [back, setBack] = useState("");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Cred provider="etsy" note={<ol className="list-decimal space-y-1 pl-4 text-sm text-muted-foreground"><li>Create an app at etsy.com/developers and wait for approval.</li><li>Register an https redirect address there, such as https://localhost/etsy.</li><li>Enter the keystring, shared secret and the identical address below.</li></ol>} />
      <Panel title="Connect a shop" sub="You sign in on etsy.com. This application never asks for your Etsy password.">
        <div className="space-y-3"><Go run={async () => { const r = await act("/shops/connect", { method: "POST" }); if (r) setUrl(r.url); }}>Start</Go>
          {url && <><a className="inline-flex items-center gap-1 text-sm font-medium text-primary underline" href={url} target="_blank" rel="noreferrer">Authorise on Etsy <ExternalLink className="size-3" /></a><Field label="After approving, paste the full address from your browser" hint="The page itself may fail to load. That is expected for a localhost address."><Input value={back} onChange={(e) => setBack(e.target.value)} /></Field><Go disabled={!back.includes("code=")} run={async () => { if (await act("/shops/callback", { body: { url: back } }, { ok: "Shop connected" })) { setUrl(""); setBack(""); } }}>Finish</Go></>}</div>
      </Panel>
      {(shops.data ?? []).filter((s: Any) => s.environment === "live").map((s: Any) => <ShopCard key={s.id + s.updated_at} s={s} />)}
    </div>
  );
}

function ShopCard({ s }: { s: Any }) {
  const { act } = useAct();
  const [o, setO] = useState<Any>(null), [f, setF] = useState<Any>(s.config);
  const F: [string, string, string, string, (x: Any) => string][] = [["shipping_profile_id", "Shipping profile", "shipping_profiles", "shipping_profile_id", (x) => x.title], ["readiness_state_id", "Processing profile", "readiness_states", "readiness_state_id", (x) => `${human(x.readiness_state)} ${x.min_processing_time ?? ""}–${x.max_processing_time ?? ""}`], ["return_policy_id", "Return policy", "return_policies", "return_policy_id", (x) => `${x.accepts_returns ? "Returns" : "No returns"} ${x.return_deadline ?? ""}`], ["production_partner_id", "Production partner", "production_partners", "production_partner_id", (x) => x.partner_name]];
  return (
    <Panel title={s.name || s.etsy_shop_id} sub={`${s.currency} · last sync ${when(s.last_sync_at)}`} actions={<Status v={s.status} />}>
      <p className="mb-3 text-sm text-muted-foreground">Defaults used for new drafts.</p>
      {!o ? <Go size="sm" variant="outline" run={async () => setO(await act(`/shops/${s.id}/options`, { method: "GET" }))}>Load options from Etsy</Go> : <div className="space-y-3">{F.map(([k, l, src, id, fmt]) => <Field key={k} label={l}><Pick value={String(f[k] ?? "")} onChange={(v) => setF({ ...f, [k]: v ? Number(v) : null })} options={[["", "Not set"], ...((o[src] ?? []).map((x: Any) => [String(x[id]), fmt(x)]) as [string, string][])]} /></Field>)}<Go size="sm" run={() => act(`/shops/${s.id}/config`, { method: "PUT", body: Object.fromEntries(F.map(([k]) => [k, f[k] ?? null])) }, { ok: "Saved" })}>Save defaults</Go></div>}
      <Go size="sm" variant="ghost" className="mt-3" run={() => act(`/shops/${s.id}`, { method: "DELETE" }, { confirm: { title: "Disconnect this shop?", message: "The stored access is deleted. Your Etsy shop is not changed.", confirm: "Disconnect", danger: true } })}>Disconnect</Go>
    </Panel>
  );
}

function Terms() {
  const q = useApi("/ip-terms");
  const { act } = useAct();
  const [f, setF] = useState({ term: "", kind: "brand", severity: "block" });
  return (
    <Panel title="Protected terms" sub="A starter screening list. It is not a trademark search and gives no legal clearance." className="max-w-3xl">
      <div className="mb-4 flex flex-wrap items-end gap-2"><Field label="Term"><Input value={f.term} onChange={(e) => setF({ ...f, term: e.target.value })} /></Field><Field label="Kind"><Pick value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={["brand", "character", "phrase", "person"]} /></Field><Field label="Action"><Pick value={f.severity} onChange={(v) => setF({ ...f, severity: v })} options={["block", "review"]} /></Field><Go disabled={f.term.length < 2} run={async () => { if (await act("/ip-terms", { body: f }, { ok: "Added" })) setF({ ...f, term: "" }); }}><Plus /> Add</Go></div>
      <div className="flex flex-wrap gap-1.5">{(q.data ?? []).map((t: Any) => <Tag key={t.id} tone={t.severity === "block" ? "bad" : "warn"}>{t.term}<button aria-label={`Remove ${t.term}`} onClick={() => act(`/ip-terms/${t.id}`, { method: "DELETE" })}><Trash2 className="size-3" /></button></Tag>)}</div>
    </Panel>
  );
}

function Account({ owner }: { owner: boolean }) {
  const { act } = useAct();
  const users = useApi(owner ? "/users" : null);
  const [pw, setPw] = useState({ current: "", new: "" }), [u, setU] = useState({ email: "", name: "", password: "", role: "operator" });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Panel title="Change password"><div className="space-y-3"><Field label="Current password"><Input type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field><Field label="New password" hint="At least 12 characters. Other sessions are signed out."><Input type="password" autoComplete="new-password" value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} /></Field><Go disabled={pw.new.length < 12} run={async () => { if (await act("/auth/password", { body: pw }, { ok: "Password changed" })) setPw({ current: "", new: "" }); }}>Change password</Go></div></Panel>
      {owner && <Panel title="People"><ul className="mb-4 divide-y text-sm">{(users.data ?? []).map((x: Any) => <li key={x.id} className="flex items-center gap-2 py-2"><span className="flex-1">{x.email}</span><Tag>{human(x.role)}</Tag><Go size="xs" variant="ghost" run={() => act(`/users/${x.id}/active?active=${!x.is_active}`, { method: "POST" })}>{x.is_active ? "Deactivate" : "Activate"}</Go></li>)}</ul><div className="grid grid-cols-2 gap-3 border-t pt-4"><Field label="Email"><Input type="email" value={u.email} onChange={(e) => setU({ ...u, email: e.target.value })} /></Field><Field label="Role" hint="Operators work; viewers read"><Pick value={u.role} onChange={(v) => setU({ ...u, role: v })} options={["operator", "viewer", "owner"]} /></Field><Field label="Initial password" className="col-span-2"><Input type="password" autoComplete="new-password" value={u.password} onChange={(e) => setU({ ...u, password: e.target.value })} /></Field><Go className="col-span-2" disabled={u.password.length < 12 || !u.email} run={async () => { if (await act("/users", { body: u }, { ok: "Account created" })) setU({ ...u, email: "", password: "" }); }}>Add person</Go></div></Panel>}
    </div>
  );
}
