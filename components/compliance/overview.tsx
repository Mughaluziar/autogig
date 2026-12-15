"use client";
import * as React from "react";
import { AlertTriangle, BadgeCheck, Clock, FileWarning, Gavel, Landmark, ScrollText, ShieldAlert, Users } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { StatCard, StatGroup } from "@/components/shared/stat-card";
import { ADVANCE_LABELS, usd, type AdvanceStatus } from "@/lib/capital";
import { SEVERITY_VARIANT, ago, useFetch, type Approval, type AuditEntry, type Flag, type Overview, type Severity } from "@/lib/compliance";
import { formatDate } from "@/lib/utils";
import { KeyValues, Loading, Nothing } from "./common";

const TIER_LABEL: Record<string, string> = { basic: "Basic", full: "Full", high_risk: "High-risk" };
const CHECKS = ["identity", "bank_account", "income", "background", "credit"] as const;
const CHECK_COLUMNS = ["passed", "in_review", "pending", "failed", "needs_info", "expired"] as const;

export function OverviewPanel({ data, go }: { data: Overview | null; go: (tab: string) => void }) {
  if (!data) return <Loading />;
  const sev = data.flags.bySeverity;
  return (
    <div className="space-y-5">
      <StatGroup className="sm:grid-flow-row sm:grid-cols-4">
        <button type="button" className="text-left" onClick={() => go("approvals")}>
          <StatCard label="Waiting for approval" value={String(data.approvals.open)} icon={<Gavel className="size-4" />}
            hint={data.approvals.awaitingSecond ? `${data.approvals.awaitingSecond} need a second approver` :
              data.approvals.oldestHours != null ? `oldest ${data.approvals.oldestHours}h` : "queue clear"} />
        </button>
        <button type="button" className="text-left" onClick={() => go("flags")}>
          <StatCard label="Open risk flags" value={String(data.flags.open)} icon={<ShieldAlert className="size-4" />}
            hint={`${sev.critical ?? 0} critical · ${sev.high ?? 0} high`} />
        </button>
        <button type="button" className="text-left" onClick={() => go("verifications")}>
          <StatCard label="Checks to review" value={String(data.verification.inReview + data.verification.legacyPending)}
            icon={<BadgeCheck className="size-4" />} hint={`${data.verification.verifiedUsers} people identity-verified`} />
        </button>
        <button type="button" className="text-left" onClick={() => go("disputes")}>
          <StatCard label="Open disputes" value={String(data.disputes.open)} icon={<FileWarning className="size-4" />}
            hint={data.disputes.overdue ? `${data.disputes.overdue} past the 10-day SLA` : "all within SLA"} />
        </button>
        <StatCard label="Early payments outstanding" value={usd(data.advances.outstandingCents)} icon={<Landmark className="size-4" />}
          hint={`${data.advances.byStatus.pending_approval ?? 0} waiting · ${data.advances.byStatus.overdue ?? 0} overdue · ${data.advances.byStatus.defaulted ?? 0} in default`} />
        <StatCard label="Protection fund" value={usd(data.protection.fundCents)} icon={<ShieldAlert className="size-4" />}
          hint={`${data.protection.activeCovers} active covers · ${usd(data.protection.exposureCents)} exposure`} />
        <button type="button" className="text-left" onClick={() => go("audit")}>
          <StatCard label="Audit entries (24h)" value={String(data.audit.last24h)} icon={<ScrollText className="size-4" />} hint="hash-chained" />
        </button>
        <button type="button" className="text-left" onClick={() => go("providers")}>
          <StatCard label="Provider operations needing attention" value={String(data.providers.operations.attention)}
            icon={<AlertTriangle className="size-4" />} hint={data.providers.allSimulated ? "all providers simulated" : "live provider selected"} />
        </button>
      </StatGroup>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Verification statuses</CardTitle>
            <CardDescription>Latest checks by type.</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted-foreground"><tr><th className="py-1 pr-3">Check</th>
                {CHECK_COLUMNS.map((c) => <th key={c} className="px-2 text-right capitalize">{c.replace("_", " ")}</th>)}</tr></thead>
              <tbody className="divide-y">{CHECKS.map((t) => (
                <tr key={t}><td className="py-1.5 pr-3 capitalize">{t.replace("_", " ")}</td>
                  {CHECK_COLUMNS.map((c) => <td key={c} className="px-2 text-right tabular-nums">{data.verification.byType[t]?.[c] ?? 0}</td>)}</tr>
              ))}</tbody>
            </table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">What&apos;s firing</CardTitle>
            <CardDescription>Open flags by rule, and protection by tier.</CardDescription></CardHeader>
          <CardContent className="space-y-3 text-sm">
            {Object.keys(data.flags.byRule).length === 0 ? <p className="text-muted-foreground">No open flags.</p> : (
              <ul className="space-y-1">{Object.entries(data.flags.byRule).map(([rule, n]) => (
                <li key={rule} className="flex justify-between"><code className="text-xs">{rule}</code><span className="tabular-nums">{n}</span></li>))}</ul>
            )}
            <p className="flex flex-wrap gap-1.5">{Object.entries(data.protection.byTier).map(([tier, n]) => (
              <Badge key={tier} variant="secondary">{TIER_LABEL[tier] ?? "On early payments"} · {n}</Badge>))}</p>
            <p className="text-xs text-muted-foreground">Configuration version {data.config.version}
              {data.config.activatedAt ? `, active since ${formatDate(data.config.activatedAt)}` : " (built-in default)"}.</p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

type Case = {
  account: { userId: string; email: string | null; role: string | null; exists: boolean };
  verification: { level: number; identityOk: boolean; bankOk: boolean; incomeOk: boolean; backgroundOk: boolean; legacyIdentity: boolean;
    checks: Record<string, { status: string; input: Record<string, unknown> } | null>;
    bankAccounts: { id: string; nickname: string; last4: string; status: string }[] };
  flags: Flag[]; approvals: Approval[];
  advances: { id: string; status: AdvanceStatus; principalCents: number; totalDueCents: number; orderTitle: string | null; createdAt: string }[];
  coverages: { id: string; status: string; tier?: string; coveredCents: number; orderTitle: string | null }[];
  claims: { id: string; status: string; amountCents: number; paidCents: number; orderTitle: string | null }[];
  disputes: { id: string; kind: string; status: string; orderTitle: string | null }[];
  operations: { id: string; kind: string; status: string; amountCents: number }[];
  audit: AuditEntry[];
};

/** Everything compliance holds on one person. */
export function UserCaseDialog({ userId, onClose }: { userId: string; onClose: () => void }) {
  const { data, loading } = useFetch<Case>(`/api/compliance/users/${encodeURIComponent(userId)}`);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2"><Users className="size-4" /> {data?.account.email ?? userId}</DialogTitle>
        <DialogDescription>{data ? `${data.account.role ?? "unknown role"} · verification level ${data.verification.level}` : "Loading…"}</DialogDescription>
      </DialogHeader>
      {loading && !data ? <Loading /> : !data ? <Nothing>Couldn&apos;t load this person.</Nothing> : (
        <div className="max-h-[65dvh] space-y-4 overflow-y-auto pr-1 text-sm">
          <Section title="Verification">
            <p className="flex flex-wrap gap-1.5">
              {([["Identity", data.verification.identityOk], ["Payout bank", data.verification.bankOk], ["Income", data.verification.incomeOk],
                ["Background", data.verification.backgroundOk]] as const).map(([label, ok]) => (
                <Badge key={label} variant={ok ? "success" : "secondary"}>{label} {ok ? "✓" : "—"}</Badge>))}
              {data.verification.legacyIdentity && <Badge variant="outline">identity by operator review</Badge>}
            </p>
            {data.verification.checks.identity && <KeyValues data={data.verification.checks.identity.input} />}
          </Section>
          <Section title={`Risk flags (${data.flags.length})`}>
            {data.flags.map((f) => (
              <p key={f.id} className="flex flex-wrap items-center gap-1.5"><Badge variant={SEVERITY_VARIANT[f.severity as Severity]}>{f.severity}</Badge>
                {f.title} <span className="text-xs text-muted-foreground">· {f.status} · {ago(f.lastSeen)}</span></p>))}
          </Section>
          <Section title={`Early payments (${data.advances.length})`}>
            {data.advances.map((a) => (
              <p key={a.id}>{a.orderTitle ?? a.id} · {usd(a.principalCents)} · <Badge variant={ADVANCE_LABELS[a.status]?.variant ?? "secondary"}>
                {ADVANCE_LABELS[a.status]?.label ?? a.status}</Badge>{a.totalDueCents > 0 && ` · ${usd(a.totalDueCents)} due`}</p>))}
          </Section>
          <Section title={`Protection (${data.coverages.length} covers, ${data.claims.length} claims, ${data.disputes.length} disputes)`}>
            {data.coverages.map((c) => <p key={c.id}>{c.orderTitle ?? c.id} · {c.tier ?? "early payment"} · {usd(c.coveredCents)} · {c.status}</p>)}
            {data.claims.map((c) => <p key={c.id}>Claim · {c.orderTitle ?? c.id} · {c.status} · {usd(c.amountCents)} claimed, {usd(c.paidCents)} paid</p>)}
            {data.disputes.map((d) => <p key={d.id}>Dispute · {d.kind.replace("_", " ")} · {d.status.replace(/_/g, " ")}</p>)}
          </Section>
          <Section title={`Provider operations (${data.operations.length})`}>
            {data.operations.map((o) => <p key={o.id}>{o.kind} {usd(o.amountCents)} · {o.status}</p>)}
          </Section>
          <Section title="Audit trail">
            <ol className="space-y-0.5 text-xs">{data.audit.map((e) => (
              <li key={e.seq}><span className="text-muted-foreground">#{e.seq} {e.at.slice(0, 16).replace("T", " ")}</span> · <code>{e.action}</code>
                {e.actor.kind !== "user" && ` · ${e.actor.email || e.actor.kind}`}</li>))}</ol>
          </Section>
        </div>
      )}
      <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
    </Dialog>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  const items = React.Children.toArray(children).filter(Boolean);
  return (
    <section>
      <h3 className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground"><Clock className="size-3" /> {title}</h3>
      <div className="space-y-1">{items.length ? items : <p className="text-xs text-muted-foreground">None.</p>}</div>
    </section>
  );
}
