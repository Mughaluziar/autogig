"use client";
import * as React from "react";
import { Loader2, MessageSquare, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { apiCall, apiGet } from "@/lib/api";
import {
  DISPUTE_LABELS, PERIL_LABELS, describeError, pct, timeLeft, toCents, usd,
  type ApiDetail, type Claim, type Coverage, type Dispute, type DisputeKind, type EligibleRow, type PoolSummary,
  type ProtectionQuote, type ProtectionTier, type TierOffer,
} from "@/lib/capital";
import { cn, formatDate } from "@/lib/utils";

const CLAIM_VARIANT: Record<Claim["status"], "success" | "warning" | "destructive" | "secondary" | "default"> = {
  eligible: "warning", waiting: "warning", paying: "warning", paid: "success", ineligible: "secondary", denied: "destructive",
};
const CLAIM_LABEL: Record<Claim["status"], string> = {
  eligible: "With a reviewer", waiting: "Waiting for the platform", paying: "Paying", paid: "Paid",
  ineligible: "Not eligible", denied: "Not approved",
};
const TIER_VARIANT: Record<ProtectionTier, "secondary" | "default" | "warning"> = { basic: "secondary", full: "default", high_risk: "warning" };
const APPEAL_DAYS = 30;

export function ProtectionPanel({
  orders, coverages, claims, disputes = [], verified, policy, onChanged,
}: {
  policy: PoolSummary["policy"];
  orders: EligibleRow[];
  coverages: Coverage[];
  claims: Claim[];
  disputes?: Dispute[];
  verified: boolean;
  onChanged: () => void;
}) {
  const { toast } = useToast();
  const [buying, setBuying] = React.useState<EligibleRow | null>(null);
  const [disputing, setDisputing] = React.useState<{ kind: DisputeKind; claim?: Claim; cover?: Coverage } | null>(null);
  const [thread, setThread] = React.useState<Dispute | null>(null);
  const [busy, setBusy] = React.useState<string | null>(null);
  // Cover is sold only in the first hours after an order arrives.
  const coverable = orders.filter((r) => !r.covered && r.order.pricing === "fixed" && r.order.currency === "USD"
    && ["active", "delivered"].includes(r.order.status) && r.coverClosesAt != null && Date.parse(r.coverClosesAt) > Date.now());
  const liveClaim = new Set(claims.filter((c) => ["eligible", "waiting", "paying"].includes(c.status)).map((c) => c.coverageId));
  const liveDispute = new Set(disputes.filter((d) => !["resolved", "withdrawn"].includes(d.status))
    .flatMap((d) => [d.claimId, d.coverageId]).filter(Boolean) as string[]);
  const tiers = policy.protectionTiers ?? [];

  const fileClaim = async (cover: Coverage) => {
    setBusy(cover.id);
    const res = await apiCall<Claim & ApiDetail>(`/api/capital/coverages/${encodeURIComponent(cover.id)}/claim`, {});
    setBusy(null);
    if (!res || res.status >= 400) return toast({ title: "Claim not opened", description: describeError(res?.data) || "Can't reach the server." });
    toast({ title: res.data.status === "ineligible" ? "Not eligible yet" : "Claim opened", description: res.data.reason });
    onChanged();
  };
  const appealable = (c: Claim) => {
    const decided = Date.parse(c.reviewedAt ?? c.paidAt ?? c.createdAt);
    return Date.now() - decided < APPEAL_DAYS * 86_400_000 && !liveDispute.has(c.id);
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="size-4" /> Order protection</CardTitle>
          <CardDescription>
            Protects against a loss <em>the marketplace itself reports</em> after protection starts. Every early payment is
            protected automatically; other orders can be protected in their first 24 hours. Backed by the platform&apos;s
            protection fund, not a licensed insurer: claims are reviewed and paid up to the fund&apos;s balance.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {tiers.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-3" aria-label="Protection tiers">
              {tiers.map((t) => (
                <div key={t.tier} className="rounded-lg border p-3 text-xs">
                  <p className="flex items-center justify-between font-semibold text-sm">{t.label}
                    <span className="text-xs font-normal text-muted-foreground">{pct(t.minBps)}–{pct(t.maxBps)}</span></p>
                  <p className="mt-1 text-muted-foreground">
                    Up to {pct(t.maxCoverBps)} of the order (max {usd(t.maxCoverCents)}) · {t.perils.map((p) => PERIL_LABELS[p] ?? p).join(", ")}
                    {t.waitingDays > 0 && ` · ${t.waitingDays}-day waiting period`}
                  </p>
                </div>
              ))}
            </div>
          )}
          {coverages.length === 0 && <p className="text-sm text-muted-foreground">No protection yet.</p>}
          <ul className="divide-y">
            {coverages.map((c) => (
              <li key={c.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    <span className="truncate">{c.orderTitle ?? c.orderId}</span>
                    {c.tier && <Badge variant={TIER_VARIANT[c.tier]}>{c.tierLabel ?? c.tier}</Badge>}
                    <Badge variant={c.status === "active" ? "default" : "secondary"}>{c.status}</Badge>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {c.kind === "advance" ? "Protects your early payment" :
                      `${usd(c.coveredCents)} protected · ${usd(c.premiumCents)} premium${c.premiumBps ? ` (${pct(c.premiumBps)})` : ""}`}
                    {" "}· since {formatDate(c.startsAt)}{c.endsAt && ` · until ${formatDate(c.endsAt)}`}
                    {c.perils && ` · covers ${c.perils.map((p) => (PERIL_LABELS[p] ?? p).toLowerCase()).join(" and ")}`}
                  </p>
                </div>
                {c.status === "active" && (
                  <div className="flex flex-wrap gap-2">
                    {!liveDispute.has(c.id) && (
                      <Button size="sm" variant="ghost" onClick={() => setDisputing({ kind: "project", cover: c })}>Report a client dispute</Button>
                    )}
                    {!liveClaim.has(c.id) && (
                      <Button size="sm" variant="outline" disabled={busy === c.id} onClick={() => void fileClaim(c)}>
                        {busy === c.id && <Loader2 className="animate-spin" />} File a claim
                      </Button>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
          {coverable.length > 0 && verified && (
            <div className="border-t pt-3">
              <p className="mb-2 text-sm font-medium">Protect a new order</p>
              <div className="flex flex-wrap gap-2">
                {coverable.map((r) => (
                  <Button key={r.order.id} size="sm" variant="outline" onClick={() => setBuying(r)}>
                    {r.order.title ?? r.order.externalOrderId}
                    <span className="text-xs text-muted-foreground">· {timeLeft(r.coverClosesAt!)} left</span>
                  </Button>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-base">Claims</CardTitle></CardHeader>
        <CardContent>
          {claims.length === 0 ? <p className="text-sm text-muted-foreground">No claims.</p> : (
            <ul className="divide-y">
              {claims.map((c) => (
                <li key={c.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      <span className="truncate">{c.orderTitle ?? c.orderId}</span>
                      <Badge variant={CLAIM_VARIANT[c.status]}>{CLAIM_LABEL[c.status]}</Badge>
                      {c.openedBy === "system" && <Badge variant="secondary">opened automatically</Badge>}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {c.reason}{c.amountCents > 0 && ` · ${usd(c.amountCents)} claimed`}{c.paidCents > 0 && ` · ${usd(c.paidCents)} paid`}
                      {(c.shortfallCents ?? 0) > 0 && ` · ${usd(c.shortfallCents!)} unpaid (fund balance too low)`}
                      {c.reviewNote && ` · ${c.reviewNote}`}
                    </p>
                  </div>
                  {["denied", "ineligible"].includes(c.status) && appealable(c) && (
                    <Button size="sm" variant="outline" onClick={() => setDisputing({ kind: "claim_decision", claim: c })}>Appeal</Button>
                  )}
                  {c.status === "paid" && (c.shortfallCents ?? 0) > 0 && appealable(c) && (
                    <Button size="sm" variant="outline" onClick={() => setDisputing({ kind: "payout_amount", claim: c })}>Dispute the shortfall</Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {disputes.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Disputes</CardTitle>
            <CardDescription>A reviewer answers within 10 days. A different person from whoever made the original decision decides an appeal.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="divide-y">
              {disputes.map((d) => {
                const meta = DISPUTE_LABELS[d.status];
                return (
                  <li key={d.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 font-medium">
                        <span className="truncate">{d.orderTitle ?? d.orderId}</span>
                        <Badge variant={meta.variant}>{meta.label}</Badge>
                        <Badge variant="secondary">{DISPUTE_KIND[d.kind]}</Badge>
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Opened {formatDate(d.createdAt)}{d.resolution && ` · ${d.resolution.note}`}
                        {d.resolution?.paidCents ? ` · ${usd(d.resolution.paidCents)} paid` : ""}
                      </p>
                    </div>
                    <Button size="sm" variant="outline" onClick={() => setThread(d)}><MessageSquare /> Messages ({d.messages.length})</Button>
                  </li>
                );
              })}
            </ul>
          </CardContent>
        </Card>
      )}

      {buying && <BuyCoverDialog row={buying} onClose={() => setBuying(null)} onDone={() => { setBuying(null); onChanged(); }} />}
      {disputing && <OpenDisputeDialog {...disputing} onClose={() => setDisputing(null)} onDone={() => { setDisputing(null); onChanged(); }} />}
      {thread && <DisputeThread dispute={thread} onClose={() => setThread(null)} onChanged={onChanged} />}
    </div>
  );
}

const DISPUTE_KIND: Record<DisputeKind, string> = {
  claim_decision: "Appeal", payout_amount: "Payout shortfall", project: "Client dispute",
};

function BuyCoverDialog({ row, onClose, onDone }: { row: EligibleRow; onClose: () => void; onDone: () => void }) {
  const [quote, setQuote] = React.useState<ProtectionQuote | null | undefined>(undefined);
  const [tier, setTier] = React.useState<ProtectionTier | null>(null);
  React.useEffect(() => {
    void apiGet<ProtectionQuote>(`/api/capital/protection/quote?orderId=${encodeURIComponent(row.order.id)}`).then((q) => {
      setQuote(q);
      const first = q?.tiers.find((t) => t.available && t.tier !== "basic") ?? q?.tiers.find((t) => t.available);
      if (first) setTier(first.tier);
    });
  }, [row.order.id]);
  const offer = quote?.tiers.find((t) => t.tier === tier);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Protect this order</DialogTitle>
        <DialogDescription>
          {row.order.title} · {row.order.platform} · {usd(row.underwriting.orderCents)}
          {row.coverClosesAt && ` · offer closes in ${timeLeft(row.coverClosesAt)}`}
        </DialogDescription>
      </DialogHeader>
      {quote === undefined ? <p className="text-sm text-muted-foreground">Loading the tiers…</p> : !quote ? (
        <p className="text-sm text-muted-foreground">Couldn&apos;t load the protection quote.</p>
      ) : !quote.eligible ? (
        <p className="text-sm text-muted-foreground">{quote.reasons.join(" ")}</p>
      ) : (
        <>
          <TierPicker tiers={quote.tiers} value={tier} onChange={setTier} highRisk={quote.highRisk} score={quote.score} />
          {offer && (
            <CoverForm key={offer.tier} orderId={row.order.id} platform={row.order.platform} tier={offer.tier}
              tierLabel={offer.label} maxCents={offer.max_cover_cents} premiumBps={offer.premium_bps} termDays={offer.term_days}
              perils={offer.perils} waitingDays={offer.waiting_days} onDone={onDone}
              secondary={<Button variant="ghost" onClick={onClose}>Cancel</Button>} />
          )}
        </>
      )}
    </Dialog>
  );
}

function TierPicker({ tiers, value, onChange, highRisk, score }: {
  tiers: TierOffer[]; value: ProtectionTier | null; onChange: (t: ProtectionTier) => void; highRisk: boolean; score: number;
}) {
  return (
    <fieldset className="mb-4 space-y-2">
      <legend className="mb-1 text-sm font-medium">Choose a tier</legend>
      <p className="text-xs text-muted-foreground">
        This order&apos;s risk score is {score}{highRisk ? ", so it's high-risk: only the High-risk tier is offered" : ""}.
        The score sets the price inside each tier&apos;s fee band.
      </p>
      {tiers.map((t) => (
        <label key={t.tier} className={cn("flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm",
          value === t.tier && "border-primary bg-primary/5", !t.available && "cursor-not-allowed opacity-60")}>
          <input type="radio" name="tier" className="mt-1" disabled={!t.available} checked={value === t.tier}
            onChange={() => onChange(t.tier)} />
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center justify-between gap-2 font-medium">
              {t.label}
              {t.available && <span>{pct(t.premium_bps)} · up to {usd(t.max_cover_cents)}</span>}
            </span>
            <span className="block text-xs text-muted-foreground">
              {t.available ? `${t.perils.map((p) => PERIL_LABELS[p] ?? p).join(", ")} · band ${pct(t.band[0])}–${pct(t.band[1])}`
                + (t.waiting_days ? ` · ${t.waiting_days}-day waiting period` : "") : t.reason}
            </span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

/** Protected amount, premium and terms, then buy. Shared by the capital page and the new-order prompt. */
export function CoverForm({ orderId, platform, maxCents, premiumBps, termDays, secondary, onDone, tier = "full", tierLabel,
  perils, waitingDays = 0 }: {
  orderId: string; platform: string; maxCents: number; premiumBps: number; termDays: number;
  secondary: React.ReactNode; onDone: () => void; tier?: ProtectionTier; tierLabel?: string; perils?: string[]; waitingDays?: number;
}) {
  const { toast } = useToast();
  const [amount, setAmount] = React.useState((maxCents / 100).toFixed(2));
  const [agree, setAgree] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const cents = toCents(amount);
  const premium = cents ? Math.max(1, Math.floor((cents * premiumBps) / 10_000)) : 0;
  const inputId = `cover-amount-${orderId}`;
  const losses = (perils ?? ["cancelled", "refunded"]).map((p) => p === "cancelled" ? "a cancellation" : "a refund").join(" or ");
  const buy = async () => {
    setBusy(true);
    const res = await apiCall<Coverage & ApiDetail>("/api/capital/coverages", { orderId, coveredCents: cents, acceptTerms: agree, tier });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Protection not added", description: describeError(res?.data) || "Can't reach the server." });
    toast({ title: `Order protected${tierLabel ? ` (${tierLabel})` : ""} (simulated)`, variant: "success" });
    onDone();
  };
  return (
    <>
      <div className="space-y-3 text-sm">
        <div className="space-y-1.5">
          <Label htmlFor={inputId}>Protected amount (up to {usd(maxCents)})</Label>
          <Input id={inputId} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <p className="text-xs text-muted-foreground">
            {tierLabel ? `${tierLabel} tier: ` : "Premium: "}{pct(premiumBps)} of the protected amount, {usd(premium)}. Protection lasts {termDays} days
            {waitingDays > 0 && `; losses in the first ${waitingDays} days aren't covered`}.
          </p>
        </div>
        <label className="flex items-start gap-2">
          <Checkbox checked={agree} onCheckedChange={setAgree} className="mt-0.5" />
          I understand this protection is backed by the platform&apos;s discretionary protection fund, not a licensed insurer.
          Only {losses} reported by {platform} after protection starts qualifies, and payouts are limited to the
          fund&apos;s balance.
        </label>
      </div>
      <DialogFooter className="flex-wrap">
        {secondary}
        <Button disabled={busy || !agree || cents == null || cents > maxCents} onClick={() => void buy()}>
          {busy && <Loader2 className="animate-spin" />} Pay {usd(premium)} and protect
        </Button>
      </DialogFooter>
    </>
  );
}

function OpenDisputeDialog({ kind, claim, cover, onClose, onDone }: {
  kind: DisputeKind; claim?: Claim; cover?: Coverage; onClose: () => void; onDone: () => void;
}) {
  const { toast } = useToast();
  const [reason, setReason] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const title = { claim_decision: "Appeal the claim decision", payout_amount: "Dispute the payout shortfall",
    project: "Report a client dispute" }[kind];
  const submit = async () => {
    setBusy(true);
    const res = await apiCall<Dispute & ApiDetail>("/api/capital/disputes", {
      kind, reason, claimId: claim?.id, coverageId: cover?.id });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Dispute not opened", description: describeError(res?.data) || "Can't reach the server." });
    toast({ title: "Dispute opened", description: "A reviewer answers within 10 days.", variant: "success" });
    onDone();
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{(claim ?? cover)?.orderTitle} · {(claim ?? cover)?.platform}</DialogDescription>
      </DialogHeader>
      <div className="space-y-1.5">
        <Label htmlFor="dispute-reason">What happened?</Label>
        <Textarea id="dispute-reason" rows={5} value={reason} onChange={(e) => setReason(e.target.value)}
          placeholder="Explain what happened and what you'd like reviewed. Mention any messages or documents from the client or platform." />
        <p className="text-xs text-muted-foreground">At least a couple of sentences ({Math.max(0, 20 - reason.trim().length)} more characters needed).</p>
      </div>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button disabled={busy || reason.trim().length < 20} onClick={() => void submit()}>
          {busy && <Loader2 className="animate-spin" />} Open dispute
        </Button>
      </DialogFooter>
    </Dialog>
  );
}

function DisputeThread({ dispute, onClose, onChanged }: { dispute: Dispute; onClose: () => void; onChanged: () => void }) {
  const { toast } = useToast();
  const [current, setCurrent] = React.useState(dispute);
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const open = !["resolved", "withdrawn"].includes(current.status);
  const post = async (path: string, body: unknown, done: string) => {
    setBusy(true);
    const res = await apiCall<Dispute & ApiDetail>(path, body);
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Not sent", description: describeError(res?.data) || "Can't reach the server." });
    setCurrent(res.data);
    setText("");
    toast({ title: done });
    onChanged();
  };
  const meta = DISPUTE_LABELS[current.status];
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle className="flex flex-wrap items-center gap-2">{DISPUTE_KIND[current.kind]} <Badge variant={meta.variant}>{meta.label}</Badge></DialogTitle>
        <DialogDescription>{current.orderTitle} · {current.platform} · reply due by {formatDate(current.dueAt)}</DialogDescription>
      </DialogHeader>
      <ol className="max-h-72 space-y-2 overflow-y-auto" aria-label="Messages">
        {current.messages.map((m, i) => (
          <li key={i} className={cn("rounded-lg px-3 py-2 text-sm", m.role === "member" ? "ml-6 bg-primary/10" : "mr-6 bg-muted")}>
            <p className="text-xs font-medium text-muted-foreground">{m.author} · {formatDate(m.at)}</p>
            <p className="whitespace-pre-wrap">{m.text}</p>
          </li>
        ))}
      </ol>
      {current.resolution && (
        <p className="mt-3 rounded-md border px-3 py-2 text-sm">
          Decision: <strong className="capitalize">{current.resolution.outcome}</strong>. {current.resolution.note}
          {current.resolution.paidCents ? ` ${usd(current.resolution.paidCents)} paid (simulated).` : ""}
        </p>
      )}
      {open && (
        <div className="mt-3 space-y-1.5">
          <Label htmlFor="dispute-reply">Reply</Label>
          <Textarea id="dispute-reply" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
      )}
      <DialogFooter className="flex-wrap">
        {open && current.status !== "awaiting_approval" && (
          <Button variant="ghost" disabled={busy} onClick={() => void post(`/api/capital/disputes/${encodeURIComponent(current.id)}/withdraw`, {}, "Dispute withdrawn")}>
            Withdraw
          </Button>
        )}
        <Button variant="outline" onClick={onClose}>Close</Button>
        {open && (
          <Button disabled={busy || !text.trim()} onClick={() => void post(`/api/capital/disputes/${encodeURIComponent(current.id)}/messages`, { text }, "Message sent")}>
            {busy && <Loader2 className="animate-spin" />} Send
          </Button>
        )}
      </DialogFooter>
    </Dialog>
  );
}
