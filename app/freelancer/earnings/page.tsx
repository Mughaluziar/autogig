"use client";
import Link from "next/link";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { SummaryBar } from "@/components/shared/summary-bar";
import { StatusBadge } from "@/components/shared/status-badge";
import { SimpleLineChart } from "@/components/charts/charts";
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
  const byMonth = Object.entries(entries.reduce<Record<string, number>>((acc, e) => {
    const key = (e.approvedAt ?? "").slice(0, 7);
    if (key) acc[key] = (acc[key] ?? 0) + e.amount;
    return acc;
  }, {})).sort(([a], [b]) => a.localeCompare(b)).map(([month, amount]) => ({ month, amount }));
  const s = data?.summary;

  return (
    <>
      <PageHeader title="Earnings" description="Approved milestones, and what your agency has recorded as paid."
        actions={<div className="flex gap-2"><Button asChild size="sm" variant="outline"><Link href="/freelancer/contracts">Contracts</Link></Button><Button asChild size="sm" variant="outline"><Link href="/freelancer/banking">Banking</Link></Button></div>} />
      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {data && s && (
        <div className="space-y-5">
          <SummaryBar items={[
            { label: "Total earned", value: formatCurrency(s.totalEarned), hint: `${entries.length} approved milestone${entries.length === 1 ? "" : "s"}` },
            { label: "Awaiting payout", value: formatCurrency(s.pendingPayout), tone: s.pendingPayout > 0 ? "warning" : "default" },
            { label: "Paid", value: formatCurrency(s.paid), tone: "success" },
            { label: "This month", value: formatCurrency(s.thisMonth) },
          ]} />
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
              {byMonth.length > 0 && (
                <Card>
                  <CardHeader className="pb-2"><CardTitle className="text-base">Earnings by month</CardTitle></CardHeader>
                  <CardContent><SimpleLineChart data={byMonth} dataKey="amount" /></CardContent>
                </Card>
              )}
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
