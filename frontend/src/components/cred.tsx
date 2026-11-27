"use client";

import { useState } from "react";
import { toast } from "sonner";
import { useAct } from "@/components/act";
import { Field, Go, Panel, Status, Tag, useApi } from "@/components/kit";
import { Input } from "@/components/ui/input";
import { Any, human, when } from "@/lib/api";

const LABEL: Record<string, string> = { api_key: "API key", keystring: "Keystring", shared_secret: "Shared secret", redirect_uri: "Redirect URI (https)", api_token: "API token", shop_id: "Shop ID", store_id: "Store ID (optional)", login: "API login", password: "API password (not your website password)", access_token: "Access token", refresh_token: "Refresh token (optional)", app_id: "App ID (optional, to renew)", app_secret: "App secret (optional, to renew)" };
const OPEN = (k: string) => k.includes("uri") || k.endsWith("_id") || k === "login";

/** Saves, tests and removes one provider's credentials. They are encrypted on the server and never sent back. */
export function Cred({ provider, note, bare }: { provider: string; note?: React.ReactNode; bare?: boolean }) {
  const q = useApi("/credentials");
  const { act } = useAct();
  const [f, setF] = useState<Record<string, string>>({});
  const c = (q.data ?? []).find((x: Any) => x.provider === provider);
  if (!c) return <p className="text-sm text-muted-foreground">Loading…</p>;
  const body = (
    <div className="space-y-3">
      {note}{c.verification && <p className="text-xs text-muted-foreground">{c.verification}</p>}
      {c.configured && <p className="text-sm">Saved {c.hint}{c.status_message && <span className="block text-xs text-muted-foreground">{c.status_message}{c.last_tested_at && ` · ${when(c.last_tested_at)}`}</span>}</p>}
      {c.fields.map((k: string) => <Field key={k} label={LABEL[k] ?? human(k)}><Input type={OPEN(k) ? "text" : "password"} autoComplete="off" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} placeholder={c.configured ? "Enter a new value to replace" : ""} /></Field>)}
      <div className="flex flex-wrap gap-2"><Go size="sm" disabled={!Object.values(f).some(Boolean)} run={async () => { if (await act(`/credentials/${provider}`, { method: "PUT", body: f }, { ok: "Saved securely" })) setF({}); }}>Save</Go>{c.configured && <><Go size="sm" variant="outline" run={async () => { const r = await act(`/credentials/${provider}/test`, { method: "POST" }); if (r) (r.ok ? toast.success : toast.error)(r.message); }}>Test</Go><Go size="sm" variant="ghost" run={() => act(`/credentials/${provider}`, { method: "DELETE" }, { confirm: { title: `Remove ${human(provider)}?`, message: "The stored key is deleted.", confirm: "Remove", danger: true } })}>Remove</Go></>}</div>
    </div>
  );
  if (bare) return body;
  return <Panel title={human(provider)} actions={c.configured ? <Status v={c.status === "untested" ? "unknown" : c.status} label={human(c.status)} /> : <Tag>Not set</Tag>}>{body}</Panel>;
}
