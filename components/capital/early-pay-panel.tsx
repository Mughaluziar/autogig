"use client";
import * as React from "react";
import Link from "next/link";
import { Banknote, Loader2, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState } from "@/components/shared/empty-state";
import { useToast } from "@/components/ui/toast";
import { apiCall } from "@/lib/api";
import { apiGet } from "@/lib/api";
import { Progress } from "@/components/ui/progress";
import { ADVANCE_LABELS, pct, toCents, usd, type Advance, type AdvanceDetail, type EligibleRow, type RiskFactor } from "@/lib/capital";
import { formatDate } from "@/lib/utils";
import { useVerificationGate } from "@/components/verification/verification-gate";

type Detail = { detail?: string; reasons?: string[] };
const describe = (d?: Detail) => [d?.detail, ...(d?.reasons ?? [])].filter(Boolean).join(" ");

export function EarlyPayPanel({
  orders, advances, verified, onChanged,
}: {
  orders: EligibleRow[];
  advances: Advance[];
  verified: boolean;
  onChanged: () => void;
}) {
  const [quoting, setQuoting] = React.useState<EligibleRow | null>(null);
  const [tracking, setTracking] = React.useState<Advance | null>(null);
  const { toast } = useToast();
  const live = advances.filter((a) => !["quoted", "cancelled", "withdrawn"].includes(a.status));
  const withdraw = async (a: Advance) => {
    const res = await apiCall<Advance & Detail>(`/api/capital/advances/${encodeURIComponent(a.id)}/withdraw`, {});
    if (!res || res.status >= 400) return toast({ title: "Not withdrawn", description: describe(res?.data) || "Can't reach the server." });
    toast({ title: "Request withdrawn" });
    onChanged();
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">Your verified orders</CardTitle>
          <CardDescription>
            Only fixed-price USD orders that the platform&apos;s API verified, and confirmed in the last day, qualify.
            Fiverr and other email-only orders can&apos;t be verified, so they never qualify.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {orders.length === 0 ? (
            <EmptyState icon={<Banknote className="size-6" />} title="No verified orders yet"
              description="Connect an Upwork or Freelancer.com account through the API on the Orders page. Verified orders show up here."
              action={<Button variant="outline" size="sm" asChild><Link href="/dashboard/orders">Go to Orders</Link></Button>} />
          ) : (
            <ul className="divide-y">
              {orders.map((row) => (
                <li key={row.order.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{row.order.title ?? row.order.externalOrderId}</p>
                    <p className="text-xs text-muted-foreground">
                      {row.order.platform} · {row.order.accountLabel} · {usd(row.underwriting.orderCents)}
                      {row.covered && " · protected"}
                    </p>
                    {row.underwriting.risk && row.underwriting.eligible && (
                      <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                        <GradeBadge grade={row.underwriting.risk.grade} />
                        {pct(row.underwriting.advanceRateBps ?? 0)} of the order · {pct(row.underwriting.feeBps)} fee
                      </p>
                    )}
                    {!row.underwriting.eligible && (
                      <p className="mt-1 text-xs text-muted-foreground">{row.underwriting.reasons.join(" ")}</p>
                    )}
                  </div>
                  {row.underwriting.eligible && (
                    <Button size="sm" disabled={!verified} onClick={() => setQuoting(row)}>
                      Get up to {usd(row.underwriting.maxPrincipalCents)}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Early payments</CardTitle></CardHeader>
        <CardContent>
          {live.length === 0 ? <p className="text-sm text-muted-foreground">None yet.</p> : (
            <ul className="divide-y">
              {live.map((a) => {
                const meta = ADVANCE_LABELS[a.status];
                return (
                  <li key={a.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 font-medium">
                        <span className="truncate">{a.orderTitle ?? a.orderExternalId}</span>
                        <Badge variant={meta.variant}>{meta.label}</Badge>
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {a.status === "pending_approval" ? `${usd(a.principalCents)} requested · a reviewer approves it before it's sent`
                          : `${usd(a.principalCents)} received`} · {usd(a.feeCents)} fee
                        {a.dueAt && ` · due ${formatDate(a.dueAt)}`}
                        {a.totalDueCents > 0 && ` · ${usd(a.totalDueCents)} left to repay`}
                        {a.principalCoveredCents > 0 && ` · ${usd(a.principalCoveredCents)} paid by protection`}
                        {a.declineNote && ` · ${a.declineNote}`}
                      </p>
                    </div>
                    <div className="flex gap-2">
                      {a.status === "pending_approval" && (
                        <Button size="sm" variant="ghost" onClick={() => void withdraw(a)}>Withdraw request</Button>
                      )}
                      {!["pending_approval", "declined", "expired"].includes(a.status) && (
                        <Button size="sm" variant={a.totalDueCents > 0 ? "default" : "outline"} onClick={() => setTracking(a)}>
                          {a.totalDueCents > 0 ? "Track & repay" : "Details"}
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </CardContent>
      </Card>

      {quoting && <QuoteDialog row={quoting} onClose={() => setQuoting(null)} onDone={() => { setQuoting(null); onChanged(); }} />}
      {tracking && <AdvanceTracker advance={tracking} onClose={() => setTracking(null)} onChanged={onChanged} />}
    </div>
  );
}

function QuoteDialog({ row, onClose, onDone }: { row: EligibleRow; onClose: () => void; onDone: () => void }) {
  const { toast } = useToast();
  const max = row.underwriting.maxPrincipalCents;
  const [amount, setAmount] = React.useState((max / 100).toFixed(2));
  const [quote, setQuote] = React.useState<Advance | null>(null);
  const [agree, setAgree] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const cents = toCents(amount);
  const gate = useVerificationGate();

  const getQuote = async (): Promise<void> => {
    setBusy(true);
    const res = await apiCall<Advance & Detail>("/api/capital/advances/quote", { orderId: row.order.id, principalCents: cents });
    setBusy(false);
    // A 422 that carries verification requirements next to `reasons`: verify in place, then quote again.
    if (gate.intercept(res, () => void getQuote())) return;
    if (!res || res.status >= 400) return toast({ title: "No quote", description: describe(res?.data) || "Can't reach the server." });
    setQuote(res.data);
  };

  const accept = async (): Promise<void> => {
    if (!quote) return;
    setBusy(true);
    const res = await apiCall<Advance & Detail>(`/api/capital/advances/${encodeURIComponent(quote.id)}/accept`, { acceptTerms: agree });
    setBusy(false);
    if (gate.intercept(res, () => void accept())) return;
    if (!res || res.status >= 400) return toast({ title: "Not sent", description: describe(res?.data) || "Can't reach the server." });
    if (res.data.status === "pending_approval") {
      toast({ title: "Sent for review", description: "A reviewer approves it before any money is sent. You'll be notified." });
    } else {
      toast({ title: "Early payment recorded (simulated)", description: `Repay ${usd(res.data.totalDueCents)} by ${formatDate(res.data.dueAt!)}.`, variant: "success" });
    }
    onDone();
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Early payment</DialogTitle>
        <DialogDescription>{row.order.title} · {row.order.platform} · order value {usd(row.underwriting.orderCents)}</DialogDescription>
      </DialogHeader>
      {!quote ? (
        <div className="space-y-1.5">
          <Label htmlFor="adv-amount">Amount (up to {usd(max)})</Label>
          <Input id="adv-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <p className="text-xs text-muted-foreground">Flat fee: {pct(row.underwriting.feeBps)} of the amount.</p>
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <dl className="grid grid-cols-2 gap-2 rounded-lg border p-3">
            <dt className="text-muted-foreground">You receive</dt><dd className="text-right font-medium">{usd(quote.principalCents)}</dd>
            <dt className="text-muted-foreground">Fee</dt><dd className="text-right">{usd(quote.feeCents)}</dd>
            <dt className="text-muted-foreground">You repay</dt><dd className="text-right font-semibold">{usd(quote.principalCents + quote.feeCents)}</dd>
            <dt className="text-muted-foreground">Due</dt><dd className="text-right">{quote.termDays} days after acceptance (+{quote.graceDays}-day grace)</dd>
            {quote.risk && (<>
              <dt className="text-muted-foreground">Risk grade</dt>
              <dd className="flex justify-end"><GradeBadge grade={quote.risk.grade} score={quote.risk.score} /></dd>
            </>)}
          </dl>
          {quote.risk && <FactorList factors={quote.risk.factors} />}
          {quote.approvalRoute?.route === "manual" && (
            <p className="flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0" />
              <span>
                A reviewer approves this before any money is sent{quote.approvalRoute.required === 2 ? " (two reviewers for this amount)" : ""}.
                {" "}{quote.approvalRoute.reasons.join(" ")}
              </span>
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            You repay this yourself once {row.order.platform} pays you. If the platform reports the client cancelled or
            refunded, its protection can repay it for you (backed by the protection fund, not a licensed insurer; reviewed, and limited to the fund&apos;s balance).
            Missing the grace period puts the advance in default and pauses new early payments. The quote expires in 15 minutes.
          </p>
          <label className="flex items-start gap-2">
            <Checkbox checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
            I agree to repay {usd(quote.principalCents + quote.feeCents)} by the due date.
          </label>
        </div>
      )}
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        {!quote ? (
          <Button disabled={busy || cents == null || cents > max} onClick={() => void getQuote()}>
            {busy && <Loader2 className="animate-spin" />} See terms
          </Button>
        ) : (
          <Button disabled={busy || !agree} onClick={() => void accept()}>
            {busy && <Loader2 className="animate-spin" />}
            {quote.approvalRoute?.route === "manual" ? `Accept and request ${usd(quote.principalCents)}` : `Accept and receive ${usd(quote.principalCents)}`}
          </Button>
        )}
      </DialogFooter>
    </Dialog>
  );
}

const GRADE_VARIANT: Record<string, "success" | "default" | "warning" | "destructive"> = {
  A: "success", B: "success", C: "default", D: "warning", E: "destructive",
};

function GradeBadge({ grade, score }: { grade: string; score?: number }) {
  return <Badge variant={GRADE_VARIANT[grade] ?? "default"}>Grade {grade}{score != null ? ` · score ${score}` : ""}</Badge>;
}

/** Every point of the risk score, so the applicant sees exactly what the reviewer sees. */
function FactorList({ factors }: { factors: RiskFactor[] }) {
  return (
    <details className="rounded-md border px-3 py-2 text-xs">
      <summary className="cursor-pointer font-medium">How this grade was worked out</summary>
      <ul className="mt-2 space-y-1">
        {factors.map((f) => (
          <li key={f.code} className="flex justify-between gap-3">
            <span className="text-muted-foreground">{f.label}</span>
            <span className="tabular-nums">{f.points > 0 ? `+${f.points}` : f.points}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

const STAGE: Record<string, { label: string; variant: "success" | "warning" | "destructive" | "secondary" | "default" }> = {
  upcoming: { label: "On track", variant: "default" }, due_soon: { label: "Due soon", variant: "warning" },
  grace: { label: "In grace period", variant: "warning" }, overdue: { label: "Overdue", variant: "destructive" },
  defaulted: { label: "In default", variant: "destructive" }, settled: { label: "Settled", variant: "success" },
};

const ACTION_LABEL: Record<string, string> = {
  "advance.auto_approved": "Approved automatically", "advance.disbursed": "Sent to you",
  "advance.repayment": "Repayment recorded", "advance.defaulted": "Went into default",
};

/** Repayment tracking for one early payment: progress, due date and grace period, every repayment, and repaying. */
function AdvanceTracker({ advance, onClose, onChanged }: { advance: Advance; onClose: () => void; onChanged: () => void }) {
  const { toast } = useToast();
  const [detail, setDetail] = React.useState<AdvanceDetail | null>(null);
  const [tick, setTick] = React.useState(0);
  const [amount, setAmount] = React.useState("");
  const [source, setSource] = React.useState<"external" | "wallet">("external");
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => {
    void apiGet<AdvanceDetail>(`/api/capital/advances/${encodeURIComponent(advance.id)}`).then((d) => {
      setDetail(d);
      if (d) setAmount(((d.principalDueCents + d.feeDueCents) / 100).toFixed(2));
    });
  }, [advance.id, tick]);
  const cents = toCents(amount);
  const left = detail ? detail.principalDueCents + detail.feeDueCents : 0;
  const repay = async () => {
    setBusy(true);
    const res = await apiCall<Advance & Detail>(`/api/capital/advances/${encodeURIComponent(advance.id)}/repay`, { amountCents: cents, source });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Repayment not recorded", description: describe(res?.data) || "Can't reach the server." });
    toast({ title: res.data.status === "repaid" ? "Fully repaid" : "Repayment recorded (simulated)", variant: "success" });
    setTick((t) => t + 1);
    onChanged();
  };
  const stage = detail ? STAGE[detail.stage] ?? { label: detail.stage, variant: "secondary" as const } : null;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle className="flex flex-wrap items-center gap-2">Early payment {stage && <Badge variant={stage.variant}>{stage.label}</Badge>}</DialogTitle>
        <DialogDescription>{advance.orderTitle ?? advance.orderExternalId} · {advance.platform}</DialogDescription>
      </DialogHeader>
      {!detail ? <p className="text-sm text-muted-foreground">Loading…</p> : (
        <div className="space-y-4 text-sm">
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs text-muted-foreground">
              <span>{usd(detail.repaidCents)} repaid</span><span>{usd(detail.totalCents)} in total</span>
            </div>
            <div role="progressbar" aria-label={`${usd(detail.repaidCents)} of ${usd(detail.totalCents)} repaid`}
              aria-valuemin={0} aria-valuemax={detail.totalCents} aria-valuenow={detail.repaidCents}>
              <Progress value={detail.totalCents ? (detail.repaidCents * 100) / detail.totalCents : 0} />
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-lg border p-3">
            <dt className="text-muted-foreground">Due</dt>
            <dd className="text-right">{detail.dueAt ? formatDate(detail.dueAt) : "—"}
              {detail.daysToDue > 0 && <span className="text-xs text-muted-foreground"> · in {detail.daysToDue} days</span>}
              {detail.daysOverdue > 0 && <span className="text-xs text-destructive"> · {detail.daysOverdue} days late</span>}
            </dd>
            <dt className="text-muted-foreground">Grace period ends</dt><dd className="text-right">{detail.graceEndsAt ? formatDate(detail.graceEndsAt) : "—"}</dd>
            <dt className="text-muted-foreground">Principal left</dt><dd className="text-right">{usd(detail.principalDueCents)}</dd>
            <dt className="text-muted-foreground">Fee left</dt><dd className="text-right">{usd(detail.feeDueCents)}</dd>
          </dl>
          {(detail.advance.repayments ?? []).length > 0 && (
            <div>
              <p className="mb-1 font-medium">Repayments</p>
              <ul className="divide-y rounded-lg border">
                {detail.advance.repayments!.map((r) => (
                  <li key={r.id} className="flex justify-between px-3 py-2 text-xs">
                    <span>{formatDate(r.at)} · {r.source === "wallet" ? "from your AutoGig balance" : "paid in"}</span>
                    <span className="tabular-nums">{usd(r.amountCents)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {detail.approval && detail.approval.decisions.some((d) => d.note) && (
            <p className="text-xs text-muted-foreground">Reviewer: {detail.approval.decisions.map((d) => d.note).filter(Boolean).join(" ")}</p>
          )}
          <ol className="space-y-1 border-l pl-3 text-xs text-muted-foreground" aria-label="History">
            {detail.timeline.slice().reverse().map((t) => (
              <li key={t.seq}>{formatDate(t.at)} · {ACTION_LABEL[t.action] ?? t.action}</li>
            ))}
          </ol>
          {left > 0 && (
            <div className="space-y-2 rounded-lg border p-3">
              <Label htmlFor="repay-amount">Repay</Label>
              <Input id="repay-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
              <fieldset className="flex flex-wrap gap-4 text-xs">
                <legend className="sr-only">Pay from</legend>
                <label className="flex items-center gap-1.5"><input type="radio" name="repay-source" checked={source === "external"} onChange={() => setSource("external")} /> I paid it in from outside</label>
                <label className="flex items-center gap-1.5"><input type="radio" name="repay-source" checked={source === "wallet"} onChange={() => setSource("wallet")} /> From my AutoGig balance</label>
              </fieldset>
              <p className="text-xs text-muted-foreground">Payments go to the principal first, then the fee.</p>
              <Button size="sm" disabled={busy || cents == null || cents > left} onClick={() => void repay()}>
                {busy && <Loader2 className="animate-spin" />} Repay {cents ? usd(cents) : ""}
              </Button>
            </div>
          )}
        </div>
      )}
      <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
    </Dialog>
  );
}
