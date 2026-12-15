"use client";
import Link from "next/link";
import { Wallet, FileText, CheckCircle2, Gavel, MessagesSquare, Briefcase, User, TrendingUp } from "lucide-react";
import { MissionControl, type QueueItem } from "@/components/dashboard/mission-control";
import { Progress } from "@/components/ui/progress";
import { NextSteps } from "@/components/dashboard/next-steps";
import { useJourneyQueue } from "@/components/dashboard/journey-queue";
import { useAuth } from "@/lib/auth";
import { StatusBadge } from "@/components/shared/status-badge";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SimpleLineChart } from "@/components/charts/charts";
import { freelancerEarnings as freelancerEarningsSeed, freelancerOpenSpecs as freelancerOpenSpecsSeed, freelancerContracts as freelancerContractsSeed, freelancerMyBids as freelancerMyBidsSeed } from "@/lib/mock-data";
import { LoadState } from "@/components/shared/load-state";
import { API_URL } from "@/lib/api";
import { usePool, type PoolBid, type PoolContract, type PoolEarning, type PoolSpec } from "@/lib/pool";
import { formatCurrency } from "@/lib/utils";

export default function FreelancerDashboard() {
  // With a backend these are the signed-in freelancer's real records; the frontend-only demo keeps its samples.
  const specsPool = usePool<PoolSpec[]>("/api/pool/specs", freelancerOpenSpecsSeed as unknown as PoolSpec[]);
  const contractsPool = usePool<PoolContract[]>("/api/pool/my-contracts", freelancerContractsSeed as unknown as PoolContract[]);
  const bidsPool = usePool<PoolBid[]>("/api/pool/my-bids", freelancerMyBidsSeed as unknown as PoolBid[]);
  const earningsPool = usePool<{ summary: { thisMonth: number }; entries: PoolEarning[] } | null>("/api/pool/earnings", null);
  const freelancerOpenSpecs: any[] = specsPool.data ?? [];
  const freelancerContracts: any[] = (contractsPool.data ?? []).filter((c: any) => !API_URL || c.status === "active");
  const freelancerMyBids: any[] = bidsPool.data ?? [];
  const byMonth = Object.entries((earningsPool.data?.entries ?? []).reduce<Record<string, number>>((acc, e) => {
    const key = (e.approvedAt ?? "").slice(0, 7);
    if (key) acc[key] = (acc[key] ?? 0) + e.amount;
    return acc;
  }, {})).sort(([x], [y]) => x.localeCompare(y)).map(([month, amount]) => ({ month, amount }));
  const freelancerEarnings: any[] = API_URL ? byMonth : freelancerEarningsSeed;
  const monthEarnings = API_URL ? earningsPool.data?.summary.thisMonth ?? 0 : freelancerEarnings[freelancerEarnings.length - 1]?.amount ?? 0;
  const failed = specsPool.error || contractsPool.error || bidsPool.error || earningsPool.error;
  const loading = specsPool.loading || contractsPool.loading || bidsPool.loading || earningsPool.loading;
  const { user } = useAuth();
  const journeyQueue = useJourneyQueue("/freelancer");
  const firstName = (user?.name ?? "there").split(" ")[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const live = freelancerMyBids.filter((b: any) => b.status === "submitted");
  const rework = freelancerContracts.flatMap((c: any) => (c.milestones ?? []).filter((m: any) => m.status === "rejected").map((m: any) => ({ c, m })));
  const queue: QueueItem[] = [
    ...rework.slice(0, 3).map(({ c, m }: any) => ({ id: `r${c.id}${m.id}`, icon: FileText, title: m.title, sub: `${c.title} · sent back${m.rejectionNote ? `: ${m.rejectionNote}` : ""}`, href: "/freelancer/contracts", cta: "Open", tone: "bg-warning/15 text-warning" })),
    ...freelancerContracts.filter((c: any) => c.milestonesDone < c.milestonesTotal).slice(0, 3).map((c: any) => ({ id: `c${c.id}`, icon: Briefcase, title: c.title, sub: `${c.milestonesDone}/${c.milestonesTotal} milestones delivered`, href: "/freelancer/contracts", cta: "Deliver" })),

    ...journeyQueue,
  ];
  if (failed) return <LoadState loading={false} error={failed} onRetry={() => { specsPool.reload(); contractsPool.reload(); bidsPool.reload(); earningsPool.reload(); }} />;
  return (
    <MissionControl
      greeting={`${greeting}, ${firstName}`}
      subtitle={`${freelancerContracts.length} active contract${freelancerContracts.length === 1 ? "" : "s"} · ${live.length} bid${live.length === 1 ? "" : "s"} waiting for a decision`}
      actions={<Button asChild size="sm" variant="gradient"><Link href="/freelancer/specs">Browse open specs</Link></Button>}
      pulse={[
        { label: "Earned this month", value: formatCurrency(monthEarnings), icon: Wallet, href: "/freelancer/earnings" },
        { label: "Active contracts", value: String(freelancerContracts.length), icon: FileText, href: "/freelancer/contracts" },
        { label: "Open specs", value: String(freelancerOpenSpecs.length), icon: Gavel, href: "/freelancer/specs" },
        { label: "Bids waiting", value: String(live.length), icon: CheckCircle2, href: "/freelancer/bids" },
      ]}
      quick={[
        { label: "Open specs", sub: "Find work to bid on", href: "/freelancer/specs", icon: Gavel, tone: "bg-primary/15 text-primary" },
        { label: "My bids", sub: "Track proposals", href: "/freelancer/bids", icon: TrendingUp, tone: "bg-cyan-500/15 text-cyan-500" },
        { label: "Messages", sub: "Talk to agencies", href: "/freelancer/messages", icon: MessagesSquare, tone: "bg-fuchsia-500/15 text-fuchsia-500" },
        { label: "My profile", sub: "Rate, skills, bio", href: "/freelancer/profile", icon: User, tone: "bg-success/15 text-success" },
      ]}
      queue={queue}
      rail={<NextSteps base="/freelancer" />}
      tabs={[
        { id: "work", label: "Work", icon: Briefcase, content: <Card><CardContent className="p-0">
          {freelancerContracts.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No active contracts yet. Win your first spec to start earning.</p>}
          {freelancerContracts.slice(0, 6).map((c: any) => (
            <Link key={c.id} href="/freelancer/contracts" className="block border-b px-3 py-2.5 last:border-0 hover:bg-accent/40">
              <div className="flex items-center justify-between gap-3"><p className="truncate text-sm font-medium">{c.title}</p><span className="text-sm font-semibold tabular-nums">{formatCurrency(c.value)}</span></div>
              <Progress value={(c.milestonesDone / Math.max(c.milestonesTotal, 1)) * 100} className="mt-2 h-1" />
            </Link>))}
        </CardContent></Card> },
        { id: "specs", label: "Specs", icon: Gavel, badge: freelancerOpenSpecs.length || undefined, content: <Card><CardContent className="p-0">
          {freelancerOpenSpecs.length === 0 && !loading && <p className="p-6 text-center text-sm text-muted-foreground">No open specs right now. New ones from agencies appear here.</p>}
          {freelancerOpenSpecs.slice(0, 6).map((s: any) => (
            <Link key={s.id} href="/freelancer/specs" className="flex items-center justify-between gap-3 border-b px-3 py-2.5 text-sm last:border-0 hover:bg-accent/40">
              <span className="min-w-0"><span className="block truncate font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{(s.stack ?? []).join(", ")} · {s.estHours} h · due {s.deadline}</span></span>
              <Badge variant="outline">{s.bidsIn} bids</Badge>
            </Link>))}
        </CardContent></Card> },
        { id: "earnings", label: "Earnings", icon: Wallet, content: <Card><CardContent className="pt-4">
          {freelancerEarnings.length === 0 ? <p className="py-10 text-center text-sm text-muted-foreground">No earnings yet. Approved milestones appear here.</p> : <SimpleLineChart data={freelancerEarnings} dataKey="amount" />}
        </CardContent></Card> },
      ]}
    />
  );
}
