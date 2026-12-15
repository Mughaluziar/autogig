"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { CheckCircle2, MessageSquare } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { StartConversationDialog } from "@/components/messages/inbox";
import { freelancerContracts as demoContracts } from "@/lib/mock-data";
import { API_URL } from "@/lib/api";
import { poolAction, usePool, type PoolContract } from "@/lib/pool";
import { formatCurrency } from "@/lib/utils";

/** The frontend-only demo has no milestones: its sample rows are shown read-only. */
const demoRows = (demoContracts as any[]).map((c) => ({ id: c.id, title: c.title, value: c.value, status: "active",
  milestonesDone: c.milestonesDone, milestonesTotal: c.milestonesTotal, milestones: [] })) as unknown as PoolContract[];

export default function FreelancerContractsPage() {
  const { toast } = useToast();
  const router = useRouter();
  const pool = usePool<PoolContract[]>("/api/pool/my-contracts", demoRows);
  const [ask, setAsk] = React.useState<{ specId: string; title: string; to: string } | null>(null);
  const contracts = pool.data ?? [];
  const [notes, setNotes] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState("");

  const deliver = async (contract: PoolContract, milestoneId: string) => {
    const key = `${contract.id}:${milestoneId}`;
    setBusy(key);
    const res = await poolAction(`/api/pool/contracts/${encodeURIComponent(contract.id)}/milestones/${encodeURIComponent(milestoneId)}/deliver`, { note: notes[key] ?? "" });
    setBusy("");
    if (res.error) { toast({ title: "Couldn't mark it delivered", description: res.error }); return; }
    toast({ title: "Sent for review", description: "Your agency has been notified.", variant: "success" });
    pool.reload();
  };

  const active = contracts.filter((c) => c.status === "active");
  const totalValue = contracts.reduce((a, c) => a + (c.value || 0), 0);
  const awaitingReview = contracts.reduce((a, c) => a + c.milestones.filter((m) => m.status === "delivered").length, 0);

  return (
    <>
      <PageHeader title="My Contracts" description="Contracts awarded to you through the blind-auction process. Deliver each milestone; your agency reviews it." />

      {/* Compact segmented summary bar — no stacked cards */}
      <div className="grid grid-cols-1 divide-y rounded-2xl border border-border/75 bg-card/70 sm:grid-cols-3 sm:divide-x sm:divide-y-0 dark:border-white/[0.08]">
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">Active Contracts</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight">{active.length}</p>
        </div>
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">Total Contract Value</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight">{formatCurrency(totalValue)}</p>
        </div>
        <div className="flex items-center justify-between px-5 py-4 sm:block">
          <p className="text-xs font-medium text-muted-foreground">Awaiting Review</p>
          <p className="mt-0.5 text-2xl font-bold tracking-tight">{awaitingReview}</p>
        </div>
      </div>

      <div className="mt-6 space-y-5">
        <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
        {!pool.loading && !pool.error && !contracts.length && (
          <EmptyState title="No contracts yet" description="When an agency awards one of your bids, the contract and its milestones appear here." />
        )}
        <div className="divide-y divide-border/70 rounded-2xl border border-border/75 bg-card/60 dark:divide-white/[0.06] dark:border-white/[0.08]">
          {contracts.map((c) => (
            <section key={c.id} className="p-5 sm:p-6">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2 className="text-base font-semibold tracking-tight">{c.title}</h2>
                    <StatusBadge status={c.status} />
                  </div>
                  <div className="mt-2 flex max-w-xs items-center gap-3">
                    <Progress value={c.milestonesTotal ? (c.milestonesDone / c.milestonesTotal) * 100 : 0} className="h-1.5 flex-1" />
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {c.milestonesDone}/{c.milestonesTotal} approved
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-lg font-bold tabular-nums">{formatCurrency(c.value)}</span>
                  {API_URL && c.specId && (
                    <Button size="sm" variant="outline" onClick={() => setAsk({ specId: c.specId, title: c.title, to: "your agency" })}>
                      <MessageSquare className="size-4" /> Message agency
                    </Button>
                  )}
                </div>
              </div>

              {c.milestones.length > 0 && (
                <ul className="mt-4 divide-y divide-border/60 rounded-xl border border-border/60 bg-background/50 dark:divide-white/[0.05] dark:border-white/[0.06]">
                  {c.milestones.map((m) => {
                    const key = `${c.id}:${m.id}`;
                    return (
                      <li key={m.id} className="space-y-2 p-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-sm font-medium">
                            {m.title} <span className="font-normal text-muted-foreground">· {formatCurrency(m.amount)}</span>
                          </span>
                          <StatusBadge status={m.status} />
                        </div>
                        {m.rejectionNote && m.status === "pending" && (
                          <p className="rounded-md bg-warning/10 p-2 text-xs">
                            <b>Changes requested:</b> {m.rejectionNote}
                          </p>
                        )}
                        {m.status === "pending" && c.status === "active" && API_URL && (
                          <div className="flex flex-col gap-2 sm:flex-row">
                            <Textarea
                              rows={2}
                              maxLength={2000}
                              placeholder="Delivery note: what you did, where to find it (optional)"
                              aria-label={`Delivery note for ${m.title}`}
                              value={notes[key] ?? ""}
                              onChange={(e) => setNotes({ ...notes, [key]: e.target.value })}
                            />
                            <Button size="sm" variant="gradient" disabled={busy === key} onClick={() => void deliver(c, m.id)}>
                              <CheckCircle2 className="size-4" /> Mark delivered
                            </Button>
                          </div>
                        )}
                        {m.status === "delivered" && (
                          <p className="text-xs text-muted-foreground">Waiting for your agency to review.</p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          ))}
        </div>
      </div>
      <StartConversationDialog target={ask} onClose={() => setAsk(null)}
        onStarted={(id) => { setAsk(null); router.push(`/freelancer/messages?thread=${encodeURIComponent(id)}`); }} />
    </>
  );
}
