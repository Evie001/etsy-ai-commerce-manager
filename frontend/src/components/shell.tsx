"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useQueryClient } from "@tanstack/react-query";
import { Bell, Bot, Boxes, ChartLine, DollarSign, LayoutDashboard, Lightbulb, Loader2, LogOut, Megaphone, Menu, Moon, OctagonX, Package, PanelLeft, Search, Send, Settings, Sun, Tags, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Any, api, ApiError, when } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAct } from "./act";
import { Nature, useApi } from "./kit";
import { Me, MeCtx } from "./me";
import { Palette as SearchPalette } from "./palette";

type Nav = [href: string, label: string, icon: React.ElementType];
type Section = { href: string; label: string; icon: React.ElementType; sub: [string, string][] };
// The seller's work, in the order it happens. Sub-pages appear under the section you are in (all of them in Advanced Mode).
// Every older route still works, and search also finds pages by their former names.
export const SECTIONS: Section[] = [
  { href: "/", label: "Home", icon: LayoutDashboard, sub: [["/shop", "My shop data"], ["/readiness", "Before launch"]] },
  { href: "/opportunities", label: "Ideas", icon: Lightbulb, sub: [["/research/inbox", "Research Inbox"], ["/research", "Market data"], ["/opportunities/manage", "All ideas (table)"]] },
  { href: "/products", label: "Products", icon: Package, sub: [["/create", "In progress"], ["/studio", "Design studio"], ["/mockups", "Mockups"], ["/pipeline", "Pipeline board"]] },
  { href: "/listings", label: "Listings", icon: Tags, sub: [["/shop?tab=listings", "My Etsy listings"], ["/orders", "Orders"], ["/customer-service", "Customer messages"]] },
  { href: "/performance", label: "Results", icon: ChartLine, sub: [["/performance?tab=review", "Weekly review"], ["/performance?tab=experiments", "Experiments"], ["/analyst", "Business advice"]] },
  { href: "/finance", label: "Money", icon: DollarSign, sub: [["/shop?tab=profit", "Profit per listing"], ["/costs", "Costs & Free Mode"]] },
  { href: "/marketing", label: "Marketing", icon: Megaphone, sub: [] },
  { href: "/settings", label: "Settings", icon: Settings, sub: [["/settings?tab=business", "Business mode"], ["/settings/integrations", "Integrations"], ["/suppliers", "Suppliers"],
    ["/automations", "Automation & safety"], ["/setup", "Complete setup (optional)"], ["/settings/status", "System status"], ["/activity", "Activity log"]] },
];
const owns = (s: Section, path: string) => (s.href === "/" ? path === "/" || s.sub.some(([h]) => path.startsWith(h)) : path.startsWith(s.href) || s.sub.some(([h]) => path.startsWith(h)));
// Former section names stay searchable so old habits and bookmarks still lead somewhere.
const FORMER: [string, string][] = [["/shop", "Shop data, traffic and statement import"], ["/research/inbox", "Compare ideas"], ["/", "Command Center"], ["/opportunities", "Opportunity Intelligence"], ["/products", "Product Studio"], ["/listings", "Listings & Launch"],
  ["/finance", "Finance & Risk"], ["/marketing", "Growth & Marketing"], ["/performance", "Performance & Learning"], ["/settings", "Settings & Integrations"], ["/discover", "Discover Products"]];
const PAGES = [...SECTIONS.flatMap((s) => [{ href: s.href, label: s.label }, ...s.sub.map(([href, label]) => ({ href, label: `${s.label}: ${label}` }))]),
  ...FORMER.map(([href, label]) => ({ href, label }))];
const TABBAR: Nav[] = [["/", "Home", LayoutDashboard], ["/opportunities", "Ideas", Lightbulb], ["/products", "Products", Package], ["/listings", "Listings", Tags], ["/performance", "Results", ChartLine]];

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
  const toggleNarrow = () => { setNarrow(!narrow); try { localStorage.setItem("acm-narrow", narrow ? "0" : "1"); } catch { /* storage blocked */ } };
  return (
    <MeCtx.Provider value={m}>
      <a href="#main" className="sr-only z-50 rounded bg-background p-2 focus:not-sr-only focus:absolute">Skip to content</a>
      <div className="flex min-h-dvh bg-background">
        {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={() => setOpen(false)} />}
        <aside aria-label="Sidebar" className={cn("fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-sidebar transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0", narrow && "lg:w-16", open ? "translate-x-0 shadow-xl" : "-translate-x-full")}>
          <div className={cn("flex h-16 shrink-0 items-center gap-2.5 px-5", narrow && "lg:justify-center lg:px-0")}>
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground"><Boxes className="size-4" /></span>
            <span className={cn("font-display text-lg leading-none font-semibold", narrow && "lg:hidden")}>Shop Manager</span>
            <Button variant="ghost" size="icon-sm" className="ml-auto lg:hidden" aria-label="Close menu" onClick={() => setOpen(false)}><X /></Button>
          </div>
          <nav aria-label="Main" className={cn("flex-1 overflow-y-auto px-3 py-2", narrow && "lg:px-2")}>
            {SECTIONS.map((sec) => {
              const here = owns(sec, path);
              return (
                <div key={sec.href} className="mb-1">
                  <NavLink item={[sec.href, sec.label, sec.icon]} path={path} narrow={narrow} active={here} />
                  {(here || !m.simple) && sec.sub.length > 0 && (
                    <div className={cn("mt-1 mb-2 ml-[1.35rem] space-y-0.5 border-l border-sidebar-border pl-3", narrow && "lg:hidden")}>
                      {sec.sub.map(([href, label]) => {
                        const on = href.includes("?") ? false : path.startsWith(href);
                        return <Link key={href} href={href} aria-current={on ? "page" : undefined}
                          className={cn("flex min-h-7 items-center rounded-md px-2 text-[13px] text-muted-foreground hover:text-foreground", on && "font-medium text-foreground")}>{label}</Link>;
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </nav>
          <div className={cn("space-y-1 p-3", narrow && "lg:px-2")}>
            <SidebarUtilities me={m} narrow={narrow} />
            <Button variant="ghost" size="sm" className={cn("hidden w-full justify-start text-muted-foreground lg:flex", narrow && "lg:justify-center")} aria-label={narrow ? "Expand sidebar" : "Collapse sidebar"} onClick={toggleNarrow}>
              <PanelLeft /> <span className={cn(narrow && "sr-only")}>Collapse</span>
            </Button>
          </div>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <Top me={m} path={path} menu={() => setOpen(true)} ai={() => setAi(!ai)} find={() => setFind(true)} />
          <Banner me={m} />
          <main id="main" className="min-w-0 flex-1">{children}</main>
          <footer className="px-6 py-4 pb-24 text-[11px] text-muted-foreground lg:pb-4">The term “Etsy” is a trademark of Etsy, Inc. This application uses the Etsy API but is not endorsed or certified by Etsy, Inc.</footer>
        </div>
        {ai && <Assistant close={() => setAi(false)} />}
        <nav aria-label="Quick" className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden">
          {TABBAR.map(([href, label, Icon]) => {
            const on = href === "/" ? path === "/" : path.startsWith(href);
            return <Link key={href} href={href} aria-current={on ? "page" : undefined} className={cn("flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px]", on ? "font-semibold text-primary" : "text-muted-foreground")}><Icon className="size-5" />{label}</Link>;
          })}
        </nav>
        <SearchPalette open={find} setOpen={setFind} pages={PAGES} />
      </div>
    </MeCtx.Provider>
  );
}

function NavLink({ item: [href, label, Icon], path, narrow, active }: { item: Nav; path: string; narrow: boolean; active?: boolean }) {
  const exact = href === "/" ? path === "/" : path === href || path.startsWith(href + "/");
  const on = active ?? exact;
  return (
    <Link href={href} title={narrow ? label : undefined} aria-current={exact ? "page" : undefined}
      className={cn("relative flex h-10 items-center gap-3 rounded-lg px-3 text-[15px] text-sidebar-foreground/75 transition-colors hover:bg-sidebar-accent/70 hover:text-sidebar-foreground",
        on && "bg-sidebar-accent font-semibold text-sidebar-accent-foreground shadow-[var(--shadow-paper)]", narrow && "lg:justify-center lg:px-0")}>
      {on && <span aria-hidden className="absolute inset-y-2 left-0 w-1 rounded-full bg-primary" />}
      <Icon className={cn("size-[18px] shrink-0", on ? "text-primary" : "opacity-80")} /><span className={cn("truncate", narrow && "lg:sr-only")}>{label}</span>
    </Link>
  );
}

/** Theme and sign-out live with the navigation, so the top bar stays short on phones. */
function SidebarUtilities({ me, narrow }: { me: Me; narrow: boolean }) {
  const { resolvedTheme, setTheme } = useTheme();
  return (
    <div className={cn("flex gap-1", narrow && "lg:flex-col lg:items-center")}>
      <Button variant="ghost" size="sm" className="flex-1 justify-start text-muted-foreground" aria-label="Toggle colour theme" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
        <Sun className="dark:hidden" /><Moon className="hidden dark:block" /><span className={cn(narrow && "lg:sr-only")}>{resolvedTheme === "dark" ? "Dark" : "Light"} theme</span>
      </Button>
      <Button variant="ghost" size="icon-sm" className="text-muted-foreground" aria-label={`Sign out ${me.user.email}`} title="Sign out" onClick={async () => {
        await api("/auth/logout", { method: "POST" });
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload drops cached data on auth change
        location.href = "/login";
      }}><LogOut /></Button>
    </div>
  );
}

/** Only an active emergency stop interrupts the page. Routine workspace facts live in the workspace control. */
function Banner({ me }: { me: Me }) {
  if (!me.emergency_stop) return null;
  return <div role="alert" className="flex flex-wrap items-center gap-2 bg-red-600 px-4 py-2 text-sm font-medium text-white"><OctagonX className="size-4" /> Emergency stop is on. Nothing can run or be sent until you resume. <Link className="underline underline-offset-2" href="/automations">Review and resume</Link></div>;
}

/** One compact control for the three routine facts that shape every decision: workspace, business mode and Free Mode. */
function WorkspaceMenu({ me }: { me: Me }) {
  const { act } = useAct();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const practice = me.workspace !== "live", dev = me.business_mode !== "commercial";
  const rows: [string, string, string, string, string][] = [
    ["Workspace", practice ? "Practice" : "Real shop", practice ? "Orders, sales and money here are simulated and kept apart from real shop data." : "Your real shop data. Practice data is kept apart.", "/settings?tab=general", practice ? "bg-violet-500" : "bg-emerald-500"],
    ["Business mode", dev ? "Development" : "Commercial", dev ? "Real publishing, supplier orders and paid services are locked. No real money is spent." : "Real actions are possible; each one still needs your confirmation.", "/settings?tab=business", dev ? "bg-amber-500" : "bg-sky-500"],
    ["Free Mode", me.free_mode ? "On" : "Off", me.free_mode ? "Anything that could cost money is blocked unless you allow it." : "Paid services may run within your limits.", "/costs", me.free_mode ? "bg-emerald-500" : "bg-amber-500"],
  ];
  return (
    <div ref={box} className="relative" onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      <button aria-expanded={open} aria-haspopup="dialog" onClick={() => setOpen(!open)}
        className="flex h-9 items-center gap-2 rounded-full bg-muted px-3 text-[13px] font-medium hover:bg-secondary">
        <span aria-hidden className={cn("size-2 rounded-full", practice ? "bg-violet-500" : "bg-emerald-500")} />
        <span>{practice ? "Practice" : "Real shop"}</span>
        <span className="hidden text-muted-foreground sm:inline">· {dev ? "Development" : "Commercial"}{me.free_mode ? " · Free" : ""}</span>
      </button>
      {open && (
        <div role="dialog" aria-label="Workspace" className="fixed inset-x-3 top-16 z-40 rounded-2xl bg-popover p-2 shadow-xl ring-1 ring-border sm:absolute sm:inset-x-auto sm:top-11 sm:left-0 sm:w-96">
          {rows.map(([k, v, why, href, dot]) => (
            <Link key={k} href={href} onClick={() => setOpen(false)} className="flex gap-3 rounded-xl px-3 py-2.5 hover:bg-muted">
              <span aria-hidden className={cn("mt-1.5 size-2 shrink-0 rounded-full", dot)} />
              <span className="min-w-0"><span className="block text-sm"><span className="text-muted-foreground">{k}: </span><span className="font-semibold">{v}</span></span><span className="block text-xs text-muted-foreground">{why}</span></span>
            </Link>
          ))}
          <div className="mt-1 flex items-center justify-between gap-2 border-t px-3 pt-2 text-xs text-muted-foreground">
            <span>{me.simple ? "Showing the essentials" : "Showing every tool and detail"}</span>
            <Button size="xs" variant="ghost" onClick={() => act("/guide/experience", { method: "PUT", body: { simple: !me.simple } }, { ok: me.simple ? "Every tool and detail is shown" : "Details are folded away" })}>{me.simple ? "Show every tool" : "Show essentials"}</Button>
          </div>
        </div>
      )}
    </div>
  );
}

function Top({ me, path, menu, ai, find }: { me: Me; path: string; menu: () => void; ai: () => void; find: () => void }) {
  const { act } = useAct();
  const qc = useQueryClient();
  const [bell, setBell] = useState(false);
  const n = useApi("/notifications", 30000), jobs = useApi("/jobs?active=true", 5000);
  const sec = SECTIONS.find((s) => owns(s, path));
  const sub = sec?.sub.find(([h]) => !h.includes("?") && path.startsWith(h));
  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-2 bg-background/85 px-3 backdrop-blur md:h-16 md:px-6">
      <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={menu}><Menu /></Button>
      <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-sm text-muted-foreground md:flex">
        {sec && <Link href={sec.href} className={cn("hover:text-foreground", !sub && "font-medium text-foreground")}>{sec.label}</Link>}
        {sub && <><span aria-hidden>/</span><span className="truncate font-medium text-foreground">{sub[1]}</span></>}
      </nav>
      <WorkspaceMenu me={me} />
      {jobs.data?.length > 0 && <Link href="/activity?tab=jobs" className="hidden items-center gap-1.5 text-xs text-muted-foreground md:flex"><Loader2 className="size-3.5 animate-spin" /> {jobs.data.length} working</Link>}
      <div className="ml-auto flex items-center gap-1">
        <button onClick={find} className="hidden h-9 items-center gap-2 rounded-full bg-muted px-3.5 text-sm text-muted-foreground hover:text-foreground md:flex lg:w-60"><Search className="size-4" aria-hidden /><span className="flex-1 text-left">Search</span><kbd className="rounded border bg-background px-1.5 text-[11px]">Ctrl K</kbd></button>
        <Button variant="ghost" size="icon" className="md:hidden" aria-label="Search" onClick={find}><Search /></Button>
        <Button variant="ghost" size="sm" className="hidden md:inline-flex" onClick={ai}><Bot /> Assistant</Button>
        <div className="relative">
          <Button variant="ghost" size="icon" aria-label={`Notifications, ${n.data?.unread ?? 0} unread`} aria-expanded={bell} onClick={async () => { setBell(!bell); if (!bell && n.data?.unread) { await api("/notifications/read", { method: "POST" }); qc.invalidateQueries({ queryKey: ["/notifications"] }); } }}>
            <Bell />{n.data?.unread > 0 && <span className="absolute top-1.5 right-1.5 size-2 rounded-full bg-red-600" />}
          </Button>
          {bell && (
            <div className="fixed inset-x-3 top-14 z-30 max-h-96 overflow-auto rounded-2xl bg-popover p-1 shadow-xl ring-1 ring-border sm:absolute sm:inset-x-auto sm:top-11 sm:right-0 sm:w-80" onKeyDown={(e) => e.key === "Escape" && setBell(false)}>
              {(n.data?.rows ?? []).length === 0 && <p className="p-4 text-center text-sm text-muted-foreground">No notifications</p>}
              {(n.data?.rows ?? []).map((x: Any) => (
                <Link key={x.id} href={x.link || "#"} onClick={() => setBell(false)} className="block rounded-xl px-3 py-2 text-sm hover:bg-muted">
                  <div className="font-medium">{x.title}</div>
                  {x.body && <div className="text-xs text-muted-foreground">{x.body}</div>}
                  <div className="mt-0.5 text-[11px] text-muted-foreground">{when(x.created_at)}</div>
                </Link>
              ))}
            </div>
          )}
        </div>
        {!me.emergency_stop && (
          <Button variant="ghost" size="sm" className="text-red-700 hover:bg-red-600/10 hover:text-red-700 dark:text-red-300" title="Stop every scheduled job and external action"
            onClick={() => act("/automation/stop", { method: "POST" }, { ok: "Emergency stop activated", confirm: { title: "Stop everything?", message: "This pauses scheduled jobs and blocks every external action until an owner resumes.", confirm: "Stop now", danger: true } })}>
            <OctagonX /> <span className="hidden xl:inline">Emergency stop</span><span className="sr-only xl:hidden">Emergency stop</span>
          </Button>
        )}
      </div>
    </header>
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
