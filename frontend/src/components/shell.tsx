"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, Bot, Boxes, ChartLine, Compass, DollarSign, Factory, FlaskConical, ImageIcon, KanbanSquare, LayoutDashboard, Lightbulb, Loader2, LogOut, Megaphone, Menu, MessageSquare, Moon, OctagonX, Palette, PanelLeft, Plus, Search, Send, Settings, ShoppingBag, Sun, Tags, Workflow, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Any, api, ApiError, when } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAct } from "./act";
import { Nature, Tag, useApi } from "./kit";
import { Me, MeCtx } from "./me";
import { Palette as SearchPalette } from "./palette";

type Nav = [href: string, label: string, icon: React.ElementType];
const HOME: Nav = ["/", "Overview", LayoutDashboard];
export const GROUPS: { title: string; items: Nav[]; extra?: boolean }[] = [
  { title: "Find ideas", items: [["/research", "Market Intelligence", Compass], ["/opportunities", "Product Opportunities", Lightbulb]] },
  { title: "Make products", items: [["/pipeline", "Product Pipeline", KanbanSquare], ["/studio", "Design Studio", Palette], ["/mockups", "Mockup Studio", ImageIcon], ["/listings", "Listings", Tags]] },
  { title: "Sell", items: [["/orders", "Orders", ShoppingBag], ["/customer-service", "Customer Service", MessageSquare], ["/marketing", "Marketing", Megaphone], ["/suppliers", "Suppliers", Factory]] },
  { title: "Money and advice", items: [["/finance", "Finance", DollarSign], ["/analyst", "AI Business Analyst", ChartLine]] },
  { title: "Control", items: [["/automations", "Automations", Workflow], ["/activity", "Activity Logs", Activity], ["/settings", "Settings", Settings]] },
];
const PAGES = [HOME, ...GROUPS.flatMap((g) => g.items)].map(([href, label]) => ({ href, label }));
const TABBAR: Nav[] = [["/", "Home", LayoutDashboard], ["/pipeline", "Products", KanbanSquare], ["/create", "Create", Plus], ["/orders", "Orders", ShoppingBag], ["/finance", "Money", DollarSign]];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false), [narrow, setNarrow] = useState(false), [ai, setAi] = useState(false), [find, setFind] = useState(false);
  const me = useApi<Me>("/auth/me");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- localStorage is only available after mount
    try { setNarrow(localStorage.getItem("acm-narrow") === "1"); } catch { /* storage blocked */ }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- close the drawer after navigation
  useEffect(() => setOpen(false), [path]);
  const first = !!me.data && !me.data.onboarded && me.data.user.role === "owner" && path !== "/welcome";
  useEffect(() => { if (first) router.replace("/welcome"); }, [first, router]);
  if (!me.data || first)
    return (
      <div className="flex min-h-dvh items-center justify-center p-6 text-center text-sm text-muted-foreground">
        {me.error ? <div className="space-y-3"><p>{me.error.message}</p><Button variant="outline" onClick={() => me.refetch()}>Try again</Button></div> : <Loader2 className="size-5 animate-spin" aria-label="Loading" />}
      </div>
    );
  const m = me.data;
  return (
    <MeCtx.Provider value={m}>
      <a href="#main" className="sr-only z-50 rounded bg-background p-2 focus:not-sr-only focus:absolute">Skip to content</a>
      <div className="flex min-h-dvh">
        {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
        <aside className={cn("fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r bg-sidebar transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0", narrow && "lg:w-14", open ? "translate-x-0" : "-translate-x-full")}>
          <div className="flex h-14 shrink-0 items-center gap-2 border-b px-3.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground"><Boxes className="size-4" /></span>
            <span className={cn("text-sm leading-tight font-semibold", narrow && "lg:hidden")}>Etsy AI<br />Commerce Manager</span>
          </div>
          <div className={cn("p-2 pb-0", narrow && "lg:px-2")}>
            <Link href="/create" title={narrow ? "Create a product" : undefined} className="flex h-9 items-center justify-center gap-2 rounded-xl bg-primary text-sm font-medium text-primary-foreground hover:bg-primary/90"><Plus className="size-4" /><span className={cn(narrow && "lg:sr-only")}>Create a product</span></Link>
          </div>
          <nav aria-label="Main" className="flex-1 overflow-y-auto p-2">
            <NavLink item={HOME} path={path} narrow={narrow} />
            {GROUPS.map((g) => (
              <div key={g.title} className="mt-3">
                <p className={cn("px-2.5 pb-1 text-[11px] font-medium text-muted-foreground", narrow && "lg:sr-only")}>{g.title}</p>
                {g.items.map((i) => <NavLink key={i[0]} item={i} path={path} narrow={narrow} />)}
              </div>
            ))}
          </nav>
          <div className="hidden border-t p-2 lg:block">
            <Button variant="ghost" size="sm" className="w-full justify-start" aria-label={narrow ? "Expand sidebar" : "Collapse sidebar"} onClick={() => { setNarrow(!narrow); try { localStorage.setItem("acm-narrow", narrow ? "0" : "1"); } catch { /* storage blocked */ } }}>
              <PanelLeft /> <span className={cn(narrow && "sr-only")}>Collapse</span>
            </Button>
          </div>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <Top me={m} menu={() => setOpen(true)} ai={() => setAi(!ai)} find={() => setFind(true)} />
          <Banner me={m} />
          <main id="main" className="min-w-0 flex-1">{children}</main>
          <footer className="border-t px-6 py-3 pb-20 text-xs text-muted-foreground lg:pb-3">The term “Etsy” is a trademark of Etsy, Inc. This application uses the Etsy API but is not endorsed or certified by Etsy, Inc.</footer>
        </div>
        {ai && <Assistant close={() => setAi(false)} />}
        <nav aria-label="Quick" className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
          {TABBAR.map(([href, label, Icon]) => {
            const on = href === "/" ? path === "/" : path.startsWith(href);
            return <Link key={href} href={href} aria-current={on ? "page" : undefined} className={cn("flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px]", on ? "font-medium text-primary" : "text-muted-foreground")}><Icon className={cn("size-5", href === "/create" && "rounded-full bg-primary p-0.5 text-primary-foreground")} />{label}</Link>;
          })}
        </nav>
        <SearchPalette open={find} setOpen={setFind} pages={PAGES} />
      </div>
    </MeCtx.Provider>
  );
}

function NavLink({ item: [href, label, Icon], path, narrow }: { item: Nav; path: string; narrow: boolean }) {
  const on = href === "/" ? path === "/" : path.startsWith(href) || (href === "/pipeline" && path.startsWith("/products"));
  return (
    <Link href={href} title={narrow ? label : undefined} aria-current={on ? "page" : undefined}
      className={cn("flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-sm text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground", on && "bg-sidebar-accent font-medium text-foreground")}>
      <Icon className={cn("size-4 shrink-0", on && "text-primary")} /><span className={cn("truncate", narrow && "lg:sr-only")}>{label}</span>
    </Link>
  );
}

function Banner({ me }: { me: Me }) {
  if (me.emergency_stop)
    return <div role="alert" className="flex flex-wrap items-center gap-2 border-b border-red-700/40 bg-red-600/10 px-4 py-2 text-sm text-red-900 dark:text-red-200"><OctagonX className="size-4" /> Emergency stop is active. Nothing can run or be sent until you resume. <Link className="font-medium underline" href="/automations">Resume</Link></div>;
  if (me.workspace === "simulation")
    return <div className="flex flex-wrap items-center gap-2 border-b border-violet-700/30 bg-violet-600/8 px-4 py-1.5 text-xs text-violet-900 dark:text-violet-200"><FlaskConical className="size-3.5" /> Practice mode: nothing here is real, so feel free to try anything. <Link className="font-medium underline" href="/settings?tab=general">Switch to real</Link></div>;
  return null;
}

function Top({ me, menu, ai, find }: { me: Me; menu: () => void; ai: () => void; find: () => void }) {
  const { act } = useAct();
  const { resolvedTheme, setTheme } = useTheme();
  const qc = useQueryClient();
  const [bell, setBell] = useState(false);
  const n = useApi("/notifications", 30000), jobs = useApi("/jobs?active=true", 5000);
  return (
    <div className="sticky top-0 z-20 flex h-14 items-center gap-1.5 border-b bg-background/90 px-3 backdrop-blur md:px-5">
      <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={menu}><Menu /></Button>
      <Tag tone={me.workspace === "live" ? "good" : "sim"}>{me.workspace === "live" ? "Real shop" : "Practice"}</Tag>
      <button onClick={find} className="ml-1 hidden h-8 items-center gap-2 rounded-lg border bg-card px-3 text-sm text-muted-foreground hover:text-foreground md:flex md:w-56 xl:w-72"><Search className="size-4" aria-hidden /><span className="flex-1 text-left">Search or jump to</span><kbd className="rounded border px-1.5 text-[11px]">Ctrl K</kbd></button>
      {jobs.data?.length > 0 && <Link href="/activity?tab=jobs" className="hidden md:inline"><Tag tone="info"><Loader2 className="animate-spin" /> {jobs.data.length} running</Tag></Link>}
      <div className="ml-auto flex items-center gap-1">
        {!me.emergency_stop && (
          <Button variant="destructive" size="sm" onClick={() => act("/automation/stop", { method: "POST" }, { ok: "Emergency stop activated", confirm: { title: "Stop everything?", message: "This pauses scheduled jobs and blocks every external action until an owner resumes.", confirm: "Stop now", danger: true } })}>
            <OctagonX /> <span className="hidden sm:inline">Emergency stop</span>
          </Button>
        )}
        <Button variant="ghost" size="icon" className="md:hidden" aria-label="Search" onClick={find}><Search /></Button>
        <Button variant="outline" size="sm" className="hidden xl:inline-flex" aria-pressed={me.simple} title="Simple view hides rarely used controls" onClick={() => act("/guide/experience", { method: "PUT", body: { simple: !me.simple } }, { ok: me.simple ? "Full view: everything is shown" : "Simple view: rarely used controls are folded away" })}>{me.simple ? "Simple view" : "Full view"}</Button>
        <Button variant="outline" size="sm" onClick={ai}><Bot /> <span className="hidden sm:inline">Assistant</span></Button>
        <div className="relative">
          <Button variant="ghost" size="icon" aria-label={`Notifications, ${n.data?.unread ?? 0} unread`} aria-expanded={bell} onClick={async () => { setBell(!bell); if (!bell && n.data?.unread) { await api("/notifications/read", { method: "POST" }); qc.invalidateQueries({ queryKey: ["/notifications"] }); } }}>
            <Bell />{n.data?.unread > 0 && <span className="absolute top-1 right-1 size-2 rounded-full bg-red-600" />}
          </Button>
          {bell && (
            <div className="fixed inset-x-3 top-14 z-30 max-h-96 overflow-auto rounded-xl border bg-popover p-1 shadow-lg sm:absolute sm:inset-x-auto sm:top-10 sm:right-0 sm:w-80" onKeyDown={(e) => e.key === "Escape" && setBell(false)}>
              {(n.data?.rows ?? []).length === 0 && <p className="p-4 text-center text-sm text-muted-foreground">No notifications</p>}
              {(n.data?.rows ?? []).map((x: Any) => (
                <Link key={x.id} href={x.link || "#"} onClick={() => setBell(false)} className="block rounded-lg px-3 py-2 text-sm hover:bg-muted">
                  <div className="font-medium">{x.title}</div>
                  {x.body && <div className="text-xs text-muted-foreground">{x.body}</div>}
                  <div className="mt-0.5 text-[11px] text-muted-foreground">{when(x.created_at)}</div>
                </Link>
              ))}
            </div>
          )}
        </div>
        <Button variant="ghost" size="icon" aria-label="Toggle colour theme" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}><Sun className="dark:hidden" /><Moon className="hidden dark:block" /></Button>
        <Button variant="ghost" size="icon" aria-label={`Sign out ${me.user.email}`} onClick={async () => {
          await api("/auth/logout", { method: "POST" });
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload drops cached data on auth change
          location.href = "/login";
        }}><LogOut /></Button>
      </div>
    </div>
  );
}

type Msg = { role: "user" | "assistant"; text: string; meta?: string };

function Assistant({ close }: { close: () => void }) {
  const { ask: confirm } = useAct();
  const [msgs, setMsgs] = useState<Msg[]>([]), [q, setQ] = useState(""), [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [msgs, busy]);
  const send = async (text: string) => {
    const question = text.trim();
    if (!question || busy) return;
    const history = msgs.map(({ role, text }) => ({ role, text }));
    setMsgs((x) => [...x, { role: "user", text: question }]);
    setQ("");
    setBusy(true);
    let confirmed = false;
    for (;;) {
      try {
        const r = await api("/assistant", { body: { question, history, confirmed } });
        setMsgs((x) => [...x, { role: "assistant", text: r.answer, meta: `${r.model}${r.cached ? " · cached" : ""} · $${Number(r.cost_usd).toFixed(4)}${r.simulated ? " · simulated" : ""}` }]);
      } catch (e) {
        const err = e as ApiError;
        if (err.code === "cost_confirmation" && !confirmed && (await confirm({ title: "Confirm AI cost", message: err.message, confirm: "Run" }))) { confirmed = true; continue; }
        setMsgs((x) => [...x, { role: "assistant", text: err.message, meta: "error" }]);
      }
      break;
    }
    setBusy(false);
  };
  return (
    <aside aria-label="Business assistant" className="fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l bg-background sm:w-96 xl:sticky xl:top-0 xl:h-dvh">
      <div className="flex h-14 shrink-0 items-center gap-2 border-b px-4"><Bot className="size-4 text-primary" /><span className="text-sm font-semibold">Assistant</span><Button className="ml-auto" variant="ghost" size="icon-sm" aria-label="Close assistant" onClick={close}><X /></Button></div>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {msgs.length === 0 && (
          <div className="space-y-2 text-sm text-muted-foreground">
            <p>Ask about your own data. The assistant reads figures but cannot take actions.</p>
            {["How did the last 30 days compare with the month before?", "Which products earn the most?", "Which keyword has the best demand for its competition?"].map((s) => (
              <button key={s} className="block w-full rounded-lg border px-3 py-2 text-left text-foreground hover:bg-muted" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={cn("rounded-xl px-3 py-2 text-sm whitespace-pre-wrap", m.role === "user" ? "ml-8 bg-primary text-primary-foreground" : "mr-4 bg-muted")}>
            {m.text}{m.meta && <div className="mt-1 text-[11px] opacity-70">{m.meta === "error" ? <Nature v="none" /> : m.meta}</div>}
          </div>
        ))}
        {busy && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Reading your data…</div>}
        <div ref={end} />
      </div>
      <form className="flex gap-2 border-t p-3" onSubmit={(e) => { e.preventDefault(); send(q); }}>
        <Textarea aria-label="Question" rows={2} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(q); } }} placeholder="Ask about your business" className="min-h-0 resize-none" />
        <Button type="submit" size="icon" aria-label="Send" disabled={busy || !q.trim()}><Send /></Button>
      </form>
    </aside>
  );
}
