"use client";

/** Runs API actions: toasts, background-job tracking, and the confirmation round-trip the backend asks for. */
import { createContext, useCallback, useContext, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Any, api, ApiError, Req } from "@/lib/api";

type Ask = { title: string; message: string; list?: string[]; confirm: string; danger?: boolean };
type Opts = { ok?: string; confirm?: Ask; quiet?: boolean };
type Act = (path: string, req?: Req, opts?: Opts) => Promise<Any | null>;

// Error codes the backend uses to request an explicit human confirmation → the flag that grants it.
const CONFIRM: Record<string, { flag: string; title: string; button: string; danger?: boolean }> = {
  cost_confirmation: { flag: "confirmed", title: "Confirm AI cost", button: "Run" },
  confirm_publish: { flag: "confirm", title: "Publish this listing?", button: "Publish", danger: true },
  confirm_spend: { flag: "confirm", title: "Order production?", button: "Order production", danger: true },
  acknowledge_required: { flag: "acknowledge", title: "Review the warnings", button: "I have reviewed these. Approve" },
};

const Ctx = createContext<{ act: Act; ask: (a: Ask) => Promise<boolean> } | null>(null);
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const isJob = (x: Any) => x && typeof x === "object" && "kind" in x && "progress" in x && "trigger" in x && "status" in x;

export function ActProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const [dlg, setDlg] = useState<Ask | null>(null);
  const done = useRef<((v: boolean) => void) | null>(null);

  const ask = useCallback(
    (a: Ask) =>
      new Promise<boolean>((res) => {
        done.current = res;
        setDlg(a);
      }),
    [],
  );
  const close = (v: boolean) => {
    setDlg(null);
    done.current?.(v);
    done.current = null;
  };

  const act = useCallback<Act>(
    async (path, req = {}, opts = {}) => {
      if (opts.confirm && !(await ask(opts.confirm))) return null;
      let body = req.body;
      for (let i = 0; i < 4; i++) {
        let code = "", message = "", details: Any = null;
        try {
          let r = await api(path, { ...req, body });
          const job = isJob(r) ? r : isJob(r?.job) ? r.job : null;
          if (job) {
            const id = toast.loading(job.message || "Working…");
            let j = job;
            while (["queued", "running", "cancelling"].includes(j.status)) {
              await wait(1200);
              j = await api(`/jobs/${j.id}`);
              toast.loading(`${j.message || "Queued"}${j.progress ? ` · ${j.progress}%` : ""}`, { id });
            }
            toast.dismiss(id);
            if (j.status !== "succeeded") {
              code = j.result?.code ?? "job";
              message = j.message;
              details = j.result?.details;
              if (!CONFIRM[code]) {
                await qc.invalidateQueries();
                toast.error(message || "The job did not finish");
                return null;
              }
            }
            r = j;
          }
          if (!code) {
            await qc.invalidateQueries();
            if (opts.ok) toast.success(opts.ok);
            return r ?? true;
          }
        } catch (e) {
          const err = e as ApiError;
          code = err.code;
          message = err.message;
          details = err.details;
          if (!CONFIRM[code]) {
            if (!opts.quiet) toast.error(message, { duration: 7000 });
            await qc.invalidateQueries();
            return null;
          }
        }
        const c = CONFIRM[code];
        const list = Array.isArray(details) ? details.map((f: Any) => f.message).filter(Boolean) : undefined;
        if (!(await ask({ title: c.title, message, list, confirm: c.button, danger: c.danger }))) return null;
        body = { ...(body ?? {}), [c.flag]: true };
      }
      return null;
    },
    [ask, qc],
  );

  return (
    <Ctx.Provider value={{ act, ask }}>
      {children}
      <Dialog open={!!dlg} onOpenChange={(o) => !o && close(false)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{dlg?.title}</DialogTitle>
            <DialogDescription>{dlg?.message}</DialogDescription>
          </DialogHeader>
          {dlg?.list && (
            <ul className="max-h-60 list-disc space-y-1.5 overflow-auto pl-5 text-sm">
              {dlg.list.map((x, i) => (
                <li key={i}>{x}</li>
              ))}
            </ul>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => close(false)}>Cancel</Button>
            <Button variant={dlg?.danger ? "destructive" : "default"} onClick={() => close(true)}>{dlg?.confirm}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Ctx.Provider>
  );
}

export function useAct() {
  const c = useContext(Ctx);
  if (!c) throw new Error("ActProvider missing");
  return c;
}
