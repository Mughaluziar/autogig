"use client";
/**
 * "Why was this declined?": the decline notice for one credit application (backend/app/credit/notices.py), with the
 * principal reasons, whether a credit report was used, how to ask for reconsideration (once, within 60 days) and the
 * dispute and non-discrimination statements. DRAFT WORDING pending legal review, labelled as such on screen.
 */
import * as React from "react";
import { FileWarning, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiCall, apiGet } from "@/lib/api";
import { DRAFT_WORDING, type CreditApplication, type DeclineNotice } from "@/lib/credit";
import { dateOnly } from "@/components/credit/common";

const MIN_NOTE = 10;

export function DeclineNoticeDialog({ app, onClose, onChanged }: { app: CreditApplication; onClose: () => void; onChanged: () => void }) {
  const { toast } = useToast();
  const [notice, setNotice] = React.useState<DeclineNotice | null>(app.adverseActionNotice ?? null);
  const [loaded, setLoaded] = React.useState(false);
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  React.useEffect(() => {
    let cancelled = false;
    void apiGet<DeclineNotice>(`/api/credit/applications/${encodeURIComponent(app.id)}/notice`).then((n) => {
      if (cancelled) return;
      if (n) setNotice(n);
      setLoaded(true);
    });
    return () => { cancelled = true; };
  }, [app.id]);

  const requested = notice?.reconsiderationRequest ?? app.reconsideration ?? null;
  const deadline = notice ? new Date(notice.reconsideration.deadline) : null;
  const windowOpen = Boolean(notice?.reconsideration.available && deadline && deadline.getTime() > Date.now());
  const trimmed = note.trim();

  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    const res = await apiCall<{ detail?: string; reconsideration?: DeclineNotice["reconsiderationRequest"] }>(
      `/api/credit/applications/${encodeURIComponent(app.id)}/reconsideration`, { note: trimmed });
    setBusy(false);
    if (!res || res.status >= 400) { setError(res?.data?.detail ?? "Can't reach the server."); return; }
    setNotice((n) => n && { ...n, reconsiderationRequest: res.data.reconsideration ?? { requestedAt: new Date().toISOString(), note: trimmed, status: "requested" } });
    toast({ title: "Reconsideration requested", description: "A platform owner who didn't make the first decision will review it.", variant: "success" });
    onChanged();
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle className="flex items-start gap-2 pr-6"><FileWarning className="mt-0.5 size-5 shrink-0 text-destructive" /> {notice?.title ?? "Why was this declined?"}</DialogTitle>
        <DialogDescription>{app.title}{notice && ` · issued ${dateOnly(notice.issuedAt)}`}</DialogDescription>
      </DialogHeader>
      {!notice ? (
        <p className="py-6 text-center text-sm text-muted-foreground">{loaded ? "No decline notice was issued for this application." : "Loading…"}</p>
      ) : (
        <div className="space-y-5 text-sm" data-testid="decline-notice">
          {notice.wordingStatus === DRAFT_WORDING && (
            <p role="note" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
              <Badge variant="warning">Draft wording, pending legal review</Badge>
              <span className="text-muted-foreground">Simulated product: this is not a loan decision or a legal notice.</span>
            </p>
          )}

          <section aria-labelledby="notice-reasons">
            <h3 id="notice-reasons" className="mb-1.5 font-semibold">Principal reasons</h3>
            <ol className="list-decimal space-y-1 pl-5">
              {notice.reasons.map((r) => <li key={r.code}>{r.text}</li>)}
            </ol>
            {notice.reviewerNote && <p className="mt-2 rounded-lg bg-muted/50 px-3 py-2 text-muted-foreground">Reviewer&apos;s note: {notice.reviewerNote}</p>}
          </section>

          <section aria-labelledby="notice-report" className="border-t pt-4">
            <h3 id="notice-report" className="mb-1.5 font-semibold">Credit report</h3>
            {notice.creditReport.used ? (
              <dl className="space-y-1.5">
                <div className="flex flex-wrap justify-between gap-x-3"><dt className="text-muted-foreground">Agency</dt><dd className="text-right">{notice.creditReport.agency}</dd></div>
                <div className="flex flex-wrap justify-between gap-x-3"><dt className="text-muted-foreground">Inquiry</dt><dd className="text-right capitalize">{notice.creditReport.inquiry} (no score impact)</dd></div>
                {notice.creditReport.rights && <dd className="text-muted-foreground">{notice.creditReport.rights}</dd>}
              </dl>
            ) : <p className="text-muted-foreground">No credit report was used in this decision.</p>}
          </section>

          <section aria-labelledby="notice-recon" className="border-t pt-4">
            <h3 id="notice-recon" className="mb-1.5 font-semibold">Ask us to reconsider</h3>
            {requested ? (
              <div className="space-y-1 rounded-lg border px-3 py-2.5">
                <p className="flex flex-wrap items-center gap-2"><Badge variant="warning">{requested.status === "requested" ? "Requested" : requested.status}</Badge>
                  <span className="text-muted-foreground">on {dateOnly(requested.requestedAt)}</span></p>
                <p className="text-muted-foreground">“{requested.note}”</p>
              </div>
            ) : windowOpen ? (
              <form onSubmit={(e) => void ask(e)} className="space-y-2">
                <p className="text-muted-foreground">{notice.reconsideration.how} You can ask once, until <b className="font-medium text-foreground">{dateOnly(notice.reconsideration.deadline)}</b>.</p>
                <Label htmlFor="recon-note">What changed, or what did we get wrong?</Label>
                <Textarea id="recon-note" rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)}
                  aria-describedby="recon-hint" aria-invalid={trimmed.length > 0 && trimmed.length < MIN_NOTE} />
                <p id="recon-hint" className="text-xs text-muted-foreground">At least {MIN_NOTE} characters, e.g. newly verified income or a corrected credit report.</p>
                {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
                <Button type="submit" size="sm" disabled={busy || trimmed.length < MIN_NOTE}>{busy && <Loader2 className="animate-spin" />} Ask for reconsideration</Button>
              </form>
            ) : (
              <p className="text-muted-foreground">The window to ask for reconsideration closed on {dateOnly(notice.reconsideration.deadline)}. You can apply again.</p>
            )}
          </section>

          <section aria-labelledby="notice-dispute" className="space-y-3 border-t pt-4 text-muted-foreground">
            <div><h3 id="notice-dispute" className="mb-1 font-semibold text-foreground">Disputing information</h3><p>{notice.dispute}</p></div>
            <div><h3 className="mb-1 font-semibold text-foreground">Equal treatment</h3><p>{notice.nonDiscrimination}</p></div>
            {notice.notice && <p className="text-xs">{notice.notice}</p>}
            <p className="text-xs">Notice version {notice.version}.</p>
          </section>
        </div>
      )}
      <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
    </Dialog>
  );
}
