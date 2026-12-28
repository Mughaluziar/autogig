"use client";
import * as React from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PartnerThread } from "./partner-thread";
import { APP_STATUS, PARTNER, dateOf, label, useDo, useGet, type Application } from "@/lib/insurer";

export function StatusTimeline({ history }: { history: Application["history"] }) {
  return (
    <ol className="space-y-2" aria-label="Status history">
      {history.map((h, i) => (
        <li key={`${h.status}-${h.at}-${i}`} className="flex items-start gap-2 text-sm">
          {i === history.length - 1 ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-500" /> : <Circle className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
          <span>{APP_STATUS[h.status] ?? label(h.status)}<span className="ml-2 text-xs text-muted-foreground">{dateOf(h.at)}</span></span>
        </li>
      ))}
    </ol>
  );
}

/** The member's own applications and expressions of interest, with status timeline, provider thread and withdraw. */
export function MyApplications({ version }: { version: number }) {
  const [tick, setTick] = React.useState(0);
  const res = useGet<{ applications: Application[] }>(`${PARTNER}/applications`, version + tick);
  const [open, setOpen] = React.useState<string | null>(null);
  const act = useDo();
  const withdraw = async (id: string) => { const r = await act.run(`${PARTNER}/applications/${id}/withdraw`); if (r.ok) setTick((t) => t + 1); };
  if (!res.loaded || !res.data) return null;
  const apps = res.data.applications;
  return (
    <section aria-label="My applications" className="space-y-3 rounded-2xl border bg-card p-4 sm:p-5">
      <div><h2 className="text-lg font-semibold">My applications</h2>
        <p className="text-sm text-muted-foreground">Applications and expressions of interest you sent to insurance partners. A provider decision is not active coverage.</p></div>
      {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
      {apps.length === 0 ? <p className="text-sm text-muted-foreground">You haven&apos;t applied to any partner product yet.</p> : (
        <ul className="space-y-3">
          {apps.map((a) => {
            const closed = a.status === "declined" || a.status === "withdrawn";
            return (
              <li key={a.id} className="rounded-xl border p-3">
                <button className="flex w-full flex-wrap items-center justify-between gap-2 text-left" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <span><span className="font-medium">{a.productName}</span><span className="block text-xs text-muted-foreground">{a.kind === "interest" ? "Expression of interest" : "Application"} · {dateOf(a.createdAt)}</span></span>
                  <Badge variant={a.status === "approved" ? "success" : a.status === "declined" ? "destructive" : "secondary"}>{APP_STATUS[a.status] ?? label(a.status)}</Badge>
                </button>
                {open === a.id && (
                  <div className="mt-3 space-y-4 border-t pt-3">
                    <StatusTimeline history={a.history} />
                    <PartnerThread base={`${PARTNER}/applications/${a.id}`} me="customer" closed={closed} />
                    {!closed && <Button size="sm" variant="outline" disabled={act.busy} onClick={() => void withdraw(a.id)}>Withdraw</Button>}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
