"use client";
import Link from "next/link";
import { SectionHero } from "@/components/shared/section-hero";
import { Wallet } from "lucide-react";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { IncomeAreaChart } from "@/components/money/charts";
import { monthlySeries } from "@/lib/ledger";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NextSteps } from "@/components/dashboard/next-steps";
import { PayoutAccount } from "@/components/money/payout-account";
import { API_URL } from "@/lib/api";
import { usePool, type PoolEarning } from "@/lib/pool";
import { formatCurrency, formatDate } from "@/lib/utils";

type Earnings = { summary: { totalEarned: number; pendingPayout: number; paid: number; thisMonth: number }; entries: PoolEarning[]; payoutsNote: string };

export default function FreelancerEarningsPage() {
  const pool = usePool<Earnings>("/api/pool/earnings", null);
  const data = pool.data;
  const entries = [...(data?.entries ?? [])].sort((a, b) => (b.approvedAt ?? "").localeCompare(a.approvedAt ?? ""));
  const series = monthlySeries(entries.filter((e) => e.approvedAt).map((e, i) => ({ id: String(i), type: "income" as const, amount: e.amount, date: (e.approvedAt ?? "").slice(0, 10), party: e.contract, category: "Client work", note: "" })), 12);
  const s = data?.summary;

  return (
    <>
      <SectionHero className="mb-5" eyebrow="Money" icon={Wallet} title="Earnings" description="Approved milestones, and what your agency has recorded as paid."
        actions={<div className="flex gap-2"><Button asChild size="sm" variant="outline"><Link href="/freelancer/contracts">Contracts</Link></Button><Button asChild size="sm" variant="outline"><Link href="/freelancer/banking">Banking</Link></Button></div>} />
      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {data && s && (
        <div className="space-y-5">
          <section className="overflow-hidden rounded-xl border bg-card p-5 sm:p-7">
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)] lg:items-end">
              <div className="min-w-0">
                <p className="text-sm font-medium text-muted-foreground">Earned this month</p>
                <p className="mt-1 text-5xl font-extrabold tracking-tight sm:text-6xl">{formatCurrency(s.thisMonth)}</p>
                <dl className="mt-5 grid grid-cols-3 gap-3">
                  {([["Total earned", s.totalEarned, ""], ["Awaiting payout", s.pendingPayout, s.pendingPayout > 0 ? "text-warning" : ""], ["Paid", s.paid, "text-success"]] as const).map(([label, value, tone]) => (
                    <div key={label} className="min-w-0"><dt className="text-xs text-muted-foreground">{label}</dt><dd className={`mt-0.5 truncate text-lg font-bold tabular-nums ${tone}`}>{formatCurrency(value)}</dd></div>
                  ))}
                </dl>
                <p className="mt-3 text-xs text-muted-foreground">{entries.length} approved milestone{entries.length === 1 ? "" : "s"}</p>
              </div>
              <div className="min-w-0">
                <p className="mb-1 text-xs font-medium text-muted-foreground">Earnings, last 12 months</p>
                {entries.length ? <IncomeAreaChart data={series} /> : (
                  <div className="flex h-[220px] flex-col items-center justify-center rounded-xl border border-dashed border-primary/30 px-6 text-center text-sm text-muted-foreground">
                    Your first approved milestone draws this chart.
                  </div>
                )}
              </div>
            </div>
          </section>
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <div className="min-w-0 space-y-5 lg:col-span-2">
              <Card>
                <CardHeader className="pb-2"><CardTitle className="text-base">Payout history</CardTitle></CardHeader>
                <CardContent className="p-0">
                  {entries.length === 0 ? (
                    <EmptyState title="Nothing to pay out yet" description="An earning is created when your agency approves a delivered milestone. Deliver a milestone to get started."
                      action={<Button asChild size="sm"><Link href="/freelancer/contracts">Open my contracts</Link></Button>} />
                  ) : (
                    <ul className="divide-y">
                      {entries.map((r, i) => (
                        <li key={`${r.contract}${r.milestone}${i}`} className="flex items-center justify-between gap-3 px-4 py-3">
                          <span className="min-w-0">
                            <span className="block truncate text-sm font-medium">{r.contract}</span>
                            <span className="block truncate text-xs text-muted-foreground">{r.milestone} · {r.approvedAt ? formatDate(r.approvedAt) : "—"}</span>
                          </span>
                          <span className="flex shrink-0 items-center gap-3">
                            <StatusBadge status={r.status === "approved" ? "pending" : r.status} />
                            <span className="w-20 text-right text-sm font-semibold tabular-nums">{formatCurrency(r.amount)}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
            <div className="space-y-4">
              <PayoutAccount />
              <NextSteps base="/freelancer" />
              <p className="rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground">{data.payoutsNote}</p>
            </div>
          </div>
        </div>
      )}
      {!API_URL && <EmptyState title="Earnings need the backend" description="This demo build has no account data." />}
    </>
  );
}
