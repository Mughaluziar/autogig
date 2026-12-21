"use client";
import Link from "next/link";
import { Wallet, FileText, CheckCircle2, Gavel, MessagesSquare, Briefcase, Radar, Workflow } from "lucide-react";
import { HERO_SECONDARY, MissionControl, RevenueCard, WorkPanel, type QueueItem } from "@/components/dashboard/mission-control";
import { Progress } from "@/components/ui/progress";
import { NextSteps } from "@/components/dashboard/next-steps";
import { RunAutomation } from "@/components/dashboard/run-automation";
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
  const firstName = (user?.name ?? "there").split(" ")[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const live = freelancerMyBids.filter((b: any) => b.status === "submitted");
  const rework = freelancerContracts.flatMap((c: any) => (c.milestones ?? []).filter((m: any) => m.status === "rejected").map((m: any) => ({ c, m })));
  const queue: QueueItem[] = [
    ...rework.slice(0, 3).map(({ c, m }: any) => ({ id: `r${c.id}${m.id}`, icon: FileText, title: m.title, sub: `${c.title} · sent back${m.rejectionNote ? `: ${m.rejectionNote}` : ""}`, href: "/freelancer/contracts", cta: "Open", tone: "bg-warning/15 text-warning" })),
    ...freelancerContracts.filter((c: any) => c.milestonesDone < c.milestonesTotal).slice(0, 3).map((c: any) => ({ id: `c${c.id}`, icon: Briefcase, title: c.title, sub: `${c.milestonesDone}/${c.milestonesTotal} milestones delivered`, href: "/freelancer/contracts", cta: "Deliver" })),
  ];
  if (failed) return <LoadState loading={false} error={failed} onRetry={() => { specsPool.reload(); contractsPool.reload(); bidsPool.reload(); earningsPool.reload(); }} />;
  return (
    <MissionControl
      greeting={greeting}
      name={firstName}
      subtitle={`${freelancerContracts.length} active contract${freelancerContracts.length === 1 ? "" : "s"} · ${live.length} bid${live.length === 1 ? "" : "s"} waiting for a decision`}
      actions={<><RunAutomation base="/freelancer" /><Button asChild variant="outline" className={HERO_SECONDARY}><Link href="/freelancer/contracts?tab=specs"><Gavel className="size-5" /> Find work in the pool</Link></Button></>}
      pulse={[
        { label: "Earned this month", value: formatCurrency(monthEarnings), icon: Wallet, href: "/freelancer/earnings" },
        { label: "Active contracts", value: String(freelancerContracts.length), icon: FileText, href: "/freelancer/contracts" },
        { label: "Open specs", value: String(freelancerOpenSpecs.length), icon: Gavel, href: "/freelancer/contracts?tab=specs" },
        { label: "Bids waiting", value: String(live.length), icon: CheckCircle2, href: "/freelancer/contracts?tab=bids" },
      ]}
      quick={[
        { label: "Agent Fleet", sub: "", href: "/freelancer/agents", icon: Workflow, tone: "" },
        { label: "Job Radar", sub: "", href: "/freelancer/job-radar", icon: Radar, tone: "" },
        { label: "Gig Radar", sub: "", href: "/freelancer/gig-radar", icon: Briefcase, tone: "" },
        { label: "Contracts", sub: "", href: "/freelancer/contracts", icon: FileText, tone: "" },
        { label: "Messages", sub: "", href: "/freelancer/messages", icon: MessagesSquare, tone: "" },
      ]}
      chart={<RevenueCard title="Earnings" showMargin={false} data={freelancerEarnings.map((e: any) => ({ month: e.month, revenue: e.amount }))} empty="No earnings yet. Approved milestones from your agencies appear here." href="/freelancer/earnings" cta="Open Earnings" />}
      queue={queue}
      rail={<NextSteps base="/freelancer" />}
      tabs={[
        { id: "work", label: "Work", icon: Briefcase, content: <WorkPanel empty="No active contracts yet. Win your first spec to start earning."
          contracts={freelancerContracts.map((c: any) => ({ id: c.id, title: c.title, value: c.value, status: c.status ?? "active", milestonesDone: c.milestonesDone, milestonesTotal: c.milestonesTotal, sub: "Your contract" }))}
          milestones={freelancerContracts.flatMap((c: any) => (c.milestones ?? []).map((m: any) => ({ id: `${c.id}${m.id}`, title: m.title, contract: c.title, amount: m.amount, status: m.status })))} /> },
        { id: "specs", label: "Specs", icon: Gavel, badge: freelancerOpenSpecs.length || undefined, content: <Card><CardContent className="p-0">
          {freelancerOpenSpecs.length === 0 && !loading && <p className="p-6 text-center text-sm text-muted-foreground">No open specs right now. New ones from agencies appear here.</p>}
          {freelancerOpenSpecs.slice(0, 6).map((s: any) => (
            <Link key={s.id} href="/freelancer/contracts?tab=specs" className="flex items-center justify-between gap-3 border-b px-3 py-2.5 text-sm last:border-0 hover:bg-accent/40">
              <span className="min-w-0"><span className="block truncate font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{(s.stack ?? []).join(", ")} · {s.estHours} h · due {s.deadline}</span></span>
              <Badge variant="outline">{s.bidsIn} bids</Badge>
            </Link>))}
        </CardContent></Card> },
              ]}
    />
  );
}
