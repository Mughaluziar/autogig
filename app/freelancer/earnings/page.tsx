"use client";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { SimpleLineChart } from "@/components/charts/charts";
import { DataTable, type Column } from "@/components/dashboard/data-table";
import { API_URL } from "@/lib/api";
import { usePool, type PoolEarning } from "@/lib/pool";
import { formatCurrency, formatDate } from "@/lib/utils";

type Earnings = { summary: { totalEarned: number; pendingPayout: number; paid: number; thisMonth: number }; entries: PoolEarning[]; payoutsNote: string };

export default function FreelancerEarningsPage() {
  const pool = usePool<Earnings>("/api/pool/earnings", null);
  const data = pool.data;
  const entries = data?.entries ?? [];
  const cols: Column<PoolEarning>[] = [
    { key: "contract", header: "Contract", render: (r) => <span className="font-medium">{r.contract}<span className="block text-xs font-normal text-muted-foreground">{r.milestone}</span></span> },
    { key: "amount", header: "Amount", render: (r) => <span className="font-semibold">{formatCurrency(r.amount)}</span> },
    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status === "approved" ? "pending" : r.status} /> },
    { key: "date", header: "Approved", render: (r) => (r.approvedAt ? formatDate(r.approvedAt) : "—") },
  ];
  const byMonth = Object.entries(entries.reduce<Record<string, number>>((acc, e) => {
    const key = (e.approvedAt ?? "").slice(0, 7);
    if (key) acc[key] = (acc[key] ?? 0) + e.amount;
    return acc;
  }, {})).sort(([a], [b]) => a.localeCompare(b)).map(([month, amount]) => ({ month, amount }));
  const money = (v?: number) => (API_URL && data ? formatCurrency(v ?? 0) : "—");

  return (
    <>
      <PageHeader title="Earnings" description="Money you've earned from approved milestones, and what your agency has recorded as paid." />

      {/* Editorial financial summary strip */}
      <div className="grid grid-cols-1 divide-y rounded-2xl border border-border/75 bg-card/70 sm:grid-cols-3 sm:divide-x sm:divide-y-0 dark:border-white/[0.08]">
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">Total Earned</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight tabular-nums">{money(data?.summary.totalEarned)}</p>
        </div>
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">Awaiting Payout</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight tabular-nums">{money(data?.summary.pendingPayout)}</p>
        </div>
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">This Month</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight tabular-nums text-emerald-600 dark:text-emerald-400">{money(data?.summary.thisMonth)}</p>
        </div>
      </div>

      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {data && (
        <div className="mt-6 space-y-6">
          <p className="rounded-xl border border-border/60 bg-muted/35 px-4 py-2.5 text-xs text-muted-foreground">{data.payoutsNote}</p>

          {/* Chart section */}
          <section className="rounded-2xl border border-border/75 bg-card/60 p-5 dark:border-white/[0.08]">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold">Earnings Trend</h2>
              <span className="text-xs text-muted-foreground">Monthly approved milestones</span>
            </div>
            {byMonth.length ? (
              <SimpleLineChart data={byMonth} dataKey="amount" />
            ) : (
              <EmptyState title="No earnings yet" description="Approved milestones show up here." />
            )}
          </section>

          {/* Full-width payout ledger */}
          <section>
            <h2 className="mb-3 text-sm font-semibold">Payout Ledger</h2>
            {entries.length ? (
              <DataTable columns={cols} data={entries} />
            ) : (
              <EmptyState title="Nothing to pay out yet" description="An earning is created when your agency approves a delivered milestone." />
            )}
          </section>
        </div>
      )}
      {!API_URL && <EmptyState title="Earnings need the backend" description="This demo build has no account data." />}
    </>
  );
}
