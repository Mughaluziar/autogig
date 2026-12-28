"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PartnerThread } from "@/components/protection/partner-thread";
import { APP_STATUS, INSURER, dateOf, label, useDo, useGet, type Application } from "@/lib/insurer";
import { StatusTimeline } from "@/components/protection/partner-apps";
import { useMe } from "./onboarding";

const DECISIONS = ["under_review", "info_requested", "approved", "declined"] as const;

export function InsurerApplications() {
  const me = useMe();
  const [version, setVersion] = React.useState(0);
  const allowed = !!me.data?.canPublish;
  const list = useGet<{ applications: Application[] }>(allowed ? `${INSURER}/applications` : null, version);
  const claims = useGet<{ claims: { id: string; productId?: string; status?: string; createdAt?: string }[] }>(allowed ? `${INSURER}/claims` : null);
  const [open, setOpen] = React.useState<string | null>(null);
  if (!me.loaded) return <p role="status" className="text-sm text-muted-foreground">Loading…</p>;
  if (!allowed) {
    return (
      <div className="space-y-2 rounded-2xl border border-warning/40 bg-warning/10 p-5">
        <h1 className="text-xl font-bold">Applications are locked</h1>
        <p className="text-sm">Customer applications, answers and messages are visible only to verified insurance partners. {me.data?.provider ? "Your company is awaiting or has not passed staff review." : "Register your company first."}</p>
      </div>
    );
  }
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-bold tracking-tight">Applications and interest</h1>
      <p role="note" className="text-sm text-muted-foreground">An &quot;approved&quot; decision here is a preliminary decision. It is not coverage: AutoGig does not issue policies or collect premiums. Only share what the applicant consented to.</p>
      {!list.loaded ? <p role="status" className="text-sm text-muted-foreground">Loading…</p>
        : !list.data?.applications.length ? <p className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">No applications yet.</p> : (
          <ul className="space-y-3">
            {list.data.applications.map((a) => (
              <li key={a.id} className="rounded-2xl border bg-card p-4">
                <button className="flex w-full flex-wrap items-center justify-between gap-2 text-left" aria-expanded={open === a.id} onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <span><span className="font-semibold">{a.productName}</span><span className="block text-xs text-muted-foreground">{a.applicant?.name ?? "Applicant"} ({a.applicant?.role === "admin" ? "agency" : a.applicant?.role}) · {label(a.kind)} · {dateOf(a.createdAt)}</span></span>
                  <Badge variant={a.status === "approved" ? "success" : a.status === "declined" ? "destructive" : "secondary"}>{APP_STATUS[a.status] ?? label(a.status)}</Badge>
                </button>
                {open === a.id && <Detail app={a} onChanged={() => setVersion((v) => v + 1)} />}
              </li>
            ))}
          </ul>
        )}
      <section aria-label="Claims" className="rounded-2xl border bg-card p-4">
        <h2 className="font-semibold">Claims on your products</h2>
        <p className="mt-1 text-sm text-muted-foreground">{claims.data?.claims.length ? `${claims.data.claims.length} claim(s) linked to your products.` : "No claims are linked to your products. Claims are not routed through this portal yet."}</p>
      </section>
    </div>
  );
}

function Detail({ app, onChanged }: { app: Application; onChanged: () => void }) {
  const act = useDo();
  const [note, setNote] = React.useState("");
  const closed = app.status === "declined" || app.status === "withdrawn";
  const set = async (status: string) => { const r = await act.run(`${INSURER}/applications/${app.id}/status`, { status, note: note.trim() || undefined }); if (r.ok) { setNote(""); onChanged(); } };
  const answers = Object.entries(app.answers ?? {});
  return (
    <div className="mt-4 space-y-4 border-t pt-4">
      {answers.length > 0 && <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">{answers.map(([k, v]) => <div key={k} className="flex justify-between gap-3"><dt className="text-muted-foreground">{label(k)}</dt><dd className="font-medium">{typeof v === "boolean" ? (v ? "Yes" : "No") : String(v)}</dd></div>)}</dl>}
      <StatusTimeline history={app.history} />
      {!closed && (
        <div className="space-y-2">
          <Input aria-label="Note to applicant (optional)" placeholder="Note to the applicant (optional, posted to the thread)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex flex-wrap gap-2">{DECISIONS.filter((d) => d !== app.status).map((d) => <Button key={d} size="sm" variant={d === "declined" ? "outline" : "default"} disabled={act.busy} onClick={() => void set(d)}>{APP_STATUS[d].replace(" (not coverage)", "")}</Button>)}</div>
          {act.error && <p role="alert" className="text-sm text-destructive">{act.error}</p>}
        </div>
      )}
      <PartnerThread base={`${INSURER}/applications/${app.id}`} me="provider" closed={closed} />
    </div>
  );
}
