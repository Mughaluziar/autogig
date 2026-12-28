"use client";
import { StatGroup } from "@/components/shared/stat-card";
import * as React from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiCall } from "@/lib/api";
import { pct, toCents, usd } from "@/lib/capital";
import { AGREEMENT_LABELS, APP_LABELS, DRAFT_WORDING, WITHDRAWAL_LABELS, documentUrl, useCredit, type CreditApplication, type CreditLimit, type ReasonCode, type Withdrawal } from "@/lib/credit";
import { apiGet, apiUrl } from "@/lib/api";
import { SummaryBar } from "@/components/shared/summary-bar";
import { LimitBreakdown } from "@/components/credit/limit";
import { Gate, SimNotice, Stat, dateOnly } from "@/components/credit/common";

type Detail = { detail?: string };

export function CreditAdmin() {
  const { treasury: t, adminApps, adminAgreements, adminWithdrawals, audit, loaded, denied, failed, refresh } = useCredit({ admin: true });
  const { toast } = useToast();
  const [reviewing, setReviewing] = React.useState<CreditApplication | null>(null);
  const [busy, setBusy] = React.useState(false);
  const runJobs = async () => {
    setBusy(true);
    const res = await apiCall<Detail & Record<string, number>>("/api/credit/admin/run-jobs");
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Jobs did not run", description: res?.data?.detail ?? "Can't reach the server." });
    toast({ title: "Jobs finished", description: `${res.data.late} late, ${res.data.defaulted} defaulted, ${res.data.expiredOffers} offers expired, ${res.data.reminders ?? 0} reminders sent.`, variant: "success" });
    refresh();
  };
  return (
    <Gate loaded={loaded} denied={denied} failed={failed} retry={refresh}>
      {t && (
        <div className="space-y-6">
          <SimNotice>Treasury figures are demo-ledger balances. They are kept apart from any real company account and must never be reported as real funds.</SimNotice>
          <StatGroup aria-label="Treasury" className="mb-0">
            <Stat label="Contributions" value={usd(t.contributionsCents)} />
            <Stat label="Available" value={usd(t.availableCents)} hint={`${usd(t.committedCents)} committed to open offers`} />
            <Stat label="Outstanding credit" value={usd(t.outstandingCents)} hint={`${t.agreements?.active ?? 0} active · ${t.agreements?.late ?? 0} late`} />
            <Stat label="Repayments received" value={usd(t.repaymentsCents)} />
            <Stat label="Fees" value={usd(t.feesCents)} />
            <Stat label="Defaults and losses" value={usd(t.lossesCents)} tone={t.lossesCents > 0 ? "bad" : undefined} hint={`${t.agreements?.defaulted ?? 0} defaulted`} />
            <Stat label="Disbursed in total" value={usd(t.disbursedCents)} />
            <Stat label="Ledger check" value={t.ledgerCheck ? "Balanced" : "MISMATCH"} tone={t.ledgerCheck ? "good" : "bad"} hint="Cash and credit agree with the journal" />
          </StatGroup>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <Link href="/dashboard/treasury" className="text-sm font-medium text-primary underline-offset-4 hover:underline">All-program treasury and reports</Link>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => void runJobs()}>{busy && <Loader2 className="animate-spin" />} Run late / default checks</Button>
          </div>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Applications</CardTitle><CardDescription>Review, assign a risk grade, and make an offer or decline. You cannot review your own.</CardDescription></CardHeader>
            <CardContent>
              {adminApps.length === 0 ? <p className="text-sm text-muted-foreground">No applications yet.</p> : (
                <ul className="divide-y">
                  {adminApps.map((a) => (
                    <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                      <div className="min-w-0">
                        <p className="truncate font-medium">{a.title}</p>
                        <p className="text-muted-foreground">{a.applicantName || a.applicantEmail} · {usd(a.requestedCents)} · {dateOnly(a.createdAt)}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge variant={APP_LABELS[a.status].variant}>{APP_LABELS[a.status].label}</Badge>
                        {a.status === "submitted" && <Button size="sm" onClick={() => setReviewing(a)}>Review</Button>}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
          <WithdrawalQueue rows={adminWithdrawals} available={t.availableCents} onDone={refresh} />
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Agreements</CardTitle></CardHeader>
            <CardContent className="overflow-x-auto">
              {adminAgreements.length === 0 ? <p className="text-sm text-muted-foreground">No agreements yet.</p> : (
                <table className="w-full min-w-[520px] text-left text-sm">
                  <caption className="sr-only">Credit agreements</caption>
                  <thead className="text-xs text-muted-foreground"><tr><th scope="col" className="py-1">Project</th><th scope="col">Grade</th><th scope="col" className="text-right">Principal</th><th scope="col" className="text-right">Owed</th><th scope="col">Status</th></tr></thead>
                  <tbody>{adminAgreements.map((a) => (
                    <tr key={a.id} className="border-t"><td className="py-1.5">{a.title}</td><td>{a.grade}</td><td className="text-right tabular-nums">{usd(a.principalCents)}</td><td className="text-right tabular-nums">{usd(a.openCents)}</td>
                      <td><Badge variant={AGREEMENT_LABELS[a.status].variant}>{AGREEMENT_LABELS[a.status].label}</Badge></td></tr>
                  ))}</tbody>
                </table>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-base">Audit history</CardTitle><CardDescription>Append-only. Newest first.</CardDescription></CardHeader>
            <CardContent className="overflow-x-auto">
              {audit.length === 0 ? <p className="text-sm text-muted-foreground">No activity yet.</p> : (
                <table className="w-full min-w-[520px] text-left text-xs">
                  <caption className="sr-only">Audit history</caption>
                  <thead className="text-muted-foreground"><tr><th scope="col" className="py-1">When</th><th scope="col">Action</th><th scope="col">Role</th><th scope="col">Subject</th></tr></thead>
                  <tbody>{audit.slice(0, 60).map((r) => (
                    <tr key={r.id} className="border-t"><td className="py-1">{new Date(r.createdAt).toLocaleString()}</td><td>{r.action.replace(/_/g, " ")}</td><td>{r.actorRole}</td><td className="font-mono">{r.subjectId.slice(0, 8)}</td></tr>
                  ))}</tbody>
                </table>
              )}
            </CardContent>
          </Card>
          {reviewing && <ReviewDialog app={reviewing} available={t.availableCents} onClose={() => setReviewing(null)} onDone={() => { setReviewing(null); refresh(); }} />}
        </div>
      )}
    </Gate>
  );
}

/** Contributors' requests for simulated contributions back. Paying one moves free pool cash only (never reserved funds). */
function WithdrawalQueue({ rows, available, onDone }: { rows: Withdrawal[]; available: number; onDone: () => void }) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState<string | null>(null);
  const [notes, setNotes] = React.useState<Record<string, string>>({});
  const decide = async (w: Withdrawal, approve: boolean) => {
    setBusy(`${w.id}:${approve}`);
    const res = await apiCall<Detail>(`/api/credit/admin/withdrawals/${encodeURIComponent(w.id)}`, { approve, note: notes[w.id] ?? "" });
    setBusy(null);
    if (!res || res.status >= 400) return toast({ title: approve ? "Not paid" : "Not declined", description: res?.data?.detail ?? "Can't reach the server." });
    toast({ title: approve ? "Withdrawal paid (simulated)" : "Withdrawal declined", variant: approve ? "success" : undefined });
    onDone();
  };
  const open = rows.filter((w) => w.status === "requested" || w.status === "paying");
  const recent = rows.filter((w) => !open.includes(w)).slice(0, 10);
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">Contribution withdrawals ({open.length} waiting)</CardTitle>
        <CardDescription>{usd(available)} is free to pay out now. Requests wait while cash is out in credit or set aside for offers.</CardDescription>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? <p className="text-sm text-muted-foreground">No withdrawal requests.</p> : (
          <ul className="divide-y">
            {[...open, ...recent].map((w) => (
              <li key={w.id} className="flex flex-col gap-2 py-3 text-sm lg:flex-row lg:items-center">
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {usd(w.amountCents)} <Badge variant={WITHDRAWAL_LABELS[w.status].variant}>{WITHDRAWAL_LABELS[w.status].label}</Badge>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {dateOnly(w.createdAt)} · contributor {w.contributorId?.slice(0, 8)}
                    {w.position && ` · may withdraw ${usd(w.position.withdrawableCents)} (net ${usd(w.position.netCents)}, loss share ${usd(w.position.lossShareCents)})`}
                    {w.note && ` · “${w.note}”`}
                  </p>
                </div>
                {(w.status === "requested" || w.status === "paying") && (
                  <>
                    {w.status === "requested" && (
                      <Input className="lg:max-w-56" placeholder="Note (optional)" value={notes[w.id] ?? ""} aria-label="Review note"
                        onChange={(e) => setNotes((n) => ({ ...n, [w.id]: e.target.value }))} />
                    )}
                    <div className="flex gap-2">
                      <Button size="sm" disabled={busy !== null || (w.status === "requested" && w.amountCents > available)} onClick={() => void decide(w, true)}
                        title={w.amountCents > available ? "Not enough free cash in the pool yet" : undefined}>
                        {busy === `${w.id}:true` && <Loader2 className="animate-spin" />} {w.status === "paying" ? "Finish payment" : "Approve & pay"}
                      </Button>
                      {w.status === "requested" && (
                        <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void decide(w, false)}>
                          {busy === `${w.id}:false` && <Loader2 className="animate-spin" />} Decline
                        </Button>
                      )}
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

const MAX_CODES = 4;

/**
 * Owner review: the applicant's limit and how it was worked out (GET /admin/limits/{userId}), then an offer within the
 * request, the free pool cash and the applicant's available limit, or a decline with up to four reason codes (the
 * applicant's decline notice is built from them) and a note, required when no code is chosen or "other" is.
 */
function ReviewDialog({ app, available, onClose, onDone }: { app: CreditApplication; available: number; onClose: () => void; onDone: () => void }) {
  const { toast } = useToast();
  const [limit, setLimit] = React.useState<CreditLimit | null>(null);
  const [catalog, setCatalog] = React.useState<{ reasonCodes: ReasonCode[]; wordingStatus?: string } | null>(null);
  React.useEffect(() => {
    let cancelled = false;
    void apiGet<{ reasonCodes: ReasonCode[]; wordingStatus?: string }>("/api/credit/admin/reason-codes").then((c) => { if (!cancelled) setCatalog(c); });
    if (app.applicantId) void apiGet<CreditLimit>(`/api/credit/admin/limits/${encodeURIComponent(app.applicantId)}`).then((l) => { if (!cancelled) setLimit(l); });
    return () => { cancelled = true; };
  }, [app.applicantId]);
  const cap = Math.min(app.requestedCents, available, limit?.availableCents ?? Number.POSITIVE_INFINITY);
  const [mode, setMode] = React.useState<"offer" | "decline">("offer");
  const [grade, setGrade] = React.useState("B");
  const [fee, setFee] = React.useState("10");
  const [installments, setInstallments] = React.useState(String(app.preferredInstallments));
  const [amount, setAmount] = React.useState((Math.min(app.requestedCents, available) / 100).toFixed(2));
  const [codes, setCodes] = React.useState<string[]>([]);
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  // Once the limit is known, start the offer at the most that can actually be offered.
  const seeded = React.useRef(false);
  React.useEffect(() => {
    if (!limit || seeded.current) return;
    seeded.current = true;
    setAmount((Math.max(0, cap) / 100).toFixed(2));
  }, [limit, cap]);
  const cents = toCents(amount);
  const feePct = Number(fee);
  const feeBps = Math.round(feePct * 100);
  const valid = cents != null && cents <= cap && Number.isFinite(feePct) && feeBps >= 100 && feeBps <= 2000;
  const needsNote = codes.length === 0 || codes.includes("other");
  const declineOk = !needsNote || note.trim().length > 0;
  const toggle = (code: string, on: boolean) => setCodes((c) => (on ? (c.length < MAX_CODES && !c.includes(code) ? [...c, code] : c) : c.filter((x) => x !== code)));
  const decide = async (approve: boolean) => {
    setBusy(true);
    const res = await apiCall<Detail>(`/api/credit/admin/applications/${encodeURIComponent(app.id)}/decision`,
      approve ? { approve, grade, feeBps, installments: Number(installments), principalCents: cents, note }
        : { approve, reasonCodes: codes, note: note.trim() });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Decision not saved", description: res?.data?.detail ?? "Can't reach the server." });
    toast({ title: approve ? "Offer sent (simulated)" : "Application declined", description: approve ? undefined : "The applicant can read the decline notice and ask for reconsideration.", variant: "success" });
    onDone();
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Review application</DialogTitle>
        <DialogDescription>{app.title} · requested {usd(app.requestedCents)} · {usd(available)} available in the demo pool</DialogDescription>
      </DialogHeader>
      <div className="space-y-4 text-sm">
        <p className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-lg border bg-muted/40 p-3">{app.description}</p>
        {app.documents.length > 0 && (
          <div>
            <p className="mb-1 font-medium">Private documents</p>
            <ul className="list-disc pl-5">{app.documents.map((d) => <li key={d.id}>{d.label} ({d.ext.toUpperCase()}, {Math.max(1, Math.round(d.size / 1024))} KB){" "}
              <a className="text-primary underline" href={apiUrl(documentUrl(d.id))} download>Download</a></li>)}</ul>
            <p className="mt-1 text-xs text-muted-foreground">Files are not scanned for malware in this prototype: open them only in a sandboxed viewer. Each download is logged.</p>
          </div>
        )}
        <p className="text-muted-foreground">
          Verification: {app.signals?.kycStatus} · repaid before: {app.signals?.agreementsRepaid} · defaulted before: {app.signals?.agreementsDefaulted} · open now: {app.signals?.agreementsOpen}
        </p>

        <section aria-labelledby="rv-limit" className="space-y-2">
          <h3 id="rv-limit" className="font-semibold">Applicant&apos;s credit limit</h3>
          {!limit ? <p className="text-muted-foreground">{app.applicantId ? "Loading…" : "Not available for this application."}</p> : (
            <>
              <SummaryBar items={[
                { label: "Available", value: usd(limit.availableCents), tone: limit.availableCents >= app.requestedCents ? "success" : "warning",
                  hint: limit.availableCents < app.requestedCents ? "Below the request" : "Covers the request" },
                { label: "Limit", value: usd(limit.limitCents), hint: `Level ${limit.level}${limit.band ? ` · ${limit.band}` : ""}` },
                { label: "In use", value: usd(limit.inUseCents) },
              ]} />
              <LimitBreakdown limit={limit} />
            </>
          )}
        </section>

        <div role="tablist" aria-label="Decision" className="inline-flex rounded-lg border p-0.5">
          {(["offer", "decline"] as const).map((m) => (
            <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${mode === m ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}>
              {m === "offer" ? "Make an offer" : "Decline"}
            </button>
          ))}
        </div>

        {mode === "offer" ? (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5"><Label htmlFor="rv-amount">Offer amount (USD)</Label><Input id="rv-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-invalid={cents != null && cents > cap} />
                <p className="text-xs text-muted-foreground">Up to {usd(Math.max(0, cap))}: the request, free pool cash{limit ? " and the applicant's available limit" : ""}.</p></div>
              <div className="space-y-1.5"><Label htmlFor="rv-fee">Flat fee (%)</Label><Input id="rv-fee" inputMode="decimal" value={fee} onChange={(e) => setFee(e.target.value)} />
                {cents != null && valid && <p className="text-xs text-muted-foreground">Fee {usd(Math.floor(cents * feeBps / 10000))} ({pct(feeBps)})</p>}</div>
              <div className="space-y-1.5"><Label htmlFor="rv-grade">Risk grade</Label><Select id="rv-grade" value={grade} onChange={(e) => setGrade(e.target.value)}>{"ABCDE".split("").map((g) => <option key={g}>{g}</option>)}</Select></div>
              <div className="space-y-1.5"><Label htmlFor="rv-inst">Installments</Label><Select id="rv-inst" value={installments} onChange={(e) => setInstallments(e.target.value)}>{[1, 2, 3, 4, 5, 6].map((n) => <option key={n}>{n}</option>)}</Select></div>
            </div>
            <div className="space-y-1.5"><Label htmlFor="rv-note">Note (kept in the record)</Label><Textarea id="rv-note" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></div>
          </div>
        ) : (
          <div className="space-y-3">
            <fieldset>
              <legend className="mb-1.5 font-medium">Principal reasons <span className="font-normal text-muted-foreground">(up to {MAX_CODES}; the applicant sees them)</span></legend>
              {!catalog ? <p className="text-muted-foreground">Loading reasons…</p> : (
                <ul className="divide-y rounded-xl border">
                  {catalog.reasonCodes.map((r) => {
                    const checked = codes.includes(r.code);
                    return (
                      <li key={r.code}>
                        <label className="flex cursor-pointer items-start gap-2.5 px-3 py-2 hover:bg-accent/40">
                          <input type="checkbox" checked={checked} onChange={(e) => toggle(r.code, e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-primary"
                            disabled={!checked && codes.length >= MAX_CODES} />
                          <span className="min-w-0"><span className="block font-medium capitalize">{r.code.replace(/_/g, " ")}</span><span className="block text-xs text-muted-foreground">{r.text}</span></span>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              )}
              {catalog?.wordingStatus === DRAFT_WORDING && <p className="mt-1.5 text-xs text-muted-foreground">Notice wording is a draft pending legal review.</p>}
            </fieldset>
            <div className="space-y-1.5">
              <Label htmlFor="rv-decline-note">Note to the applicant{needsNote ? " (required)" : " (optional)"}</Label>
              <Textarea id="rv-decline-note" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} aria-invalid={needsNote && !note.trim()} aria-describedby="rv-decline-hint" />
              <p id="rv-decline-hint" className="text-xs text-muted-foreground">{needsNote ? "Choose a reason above, or explain the decline here." : "Shown on the applicant's decline notice."}</p>
            </div>
          </div>
        )}
      </div>
      <DialogFooter className="flex-wrap">
        <Button variant="ghost" onClick={onClose}>Close</Button>
        {mode === "offer"
          ? <Button disabled={busy || !valid} onClick={() => void decide(true)}>{busy && <Loader2 className="animate-spin" />} Send offer</Button>
          : <Button variant="destructive" disabled={busy || !declineOk} onClick={() => void decide(false)}>{busy && <Loader2 className="animate-spin" />} Decline with notice</Button>}
      </DialogFooter>
    </Dialog>
  );
}
