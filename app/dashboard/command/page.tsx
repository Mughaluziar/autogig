"use client";
import * as React from "react";
import Link from "next/link";
import { Briefcase, CircleDollarSign, FileText, Gauge, Gavel, Mail, MessagesSquare, Radar, ScrollText, Users, Workflow, Zap } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { HERO_SECONDARY, MissionControl, RevenueCard, WorkPanel, type QueueItem } from "@/components/dashboard/mission-control";
import { NextSteps } from "@/components/dashboard/next-steps";
import { RunAutomation } from "@/components/dashboard/run-automation";
import { useAuth } from "@/lib/auth";
import { monthKey, monthlySeries, useLedger } from "@/lib/ledger";
import { API_URL } from "@/lib/api";
import { usePool, type PoolContract, type PoolEarning, type PoolSpec } from "@/lib/pool";
import { formatCurrency, formatRelative } from "@/lib/utils";

type Lead = { id: string; title: string; status: string; budget?: string; receivedAt?: string };
type AutoJob = { id: string; title: string; platform: string; status: string; updatedAt: string };
type AuditRow = { id?: string; agent: string; action: string; status: string; time?: string; created_at?: string };

const Row = ({ href, title, sub, right }: { href: string; title: string; sub?: string; right?: React.ReactNode }) => (
  <Link href={href} className="flex items-center justify-between gap-3 border-b px-3 py-2.5 text-sm last:border-0 hover:bg-accent/40">
    <span className="min-w-0"><span className="block truncate font-medium">{title}</span>{sub && <span className="block truncate text-xs text-muted-foreground">{sub}</span>}</span>
    {right}
  </Link>
);

/** Agency Mission Control. Every number comes from this account's own records; nothing is estimated. */
export default function CommandCenter() {
  const { user } = useAuth();
  const specs = usePool<PoolSpec[]>("/api/pool/admin/specs");
  const contracts = usePool<PoolContract[]>("/api/pool/admin/contracts");
  const earnings = usePool<{ entries: PoolEarning[]; owed: number }>("/api/pool/admin/earnings");
  const leads = usePool<{ leads: Lead[] }>("/api/upwork/leads");
  const jobs = usePool<AutoJob[]>("/api/automation/jobs");
  const audit = usePool<AuditRow[]>("/api/audit-log");
  const ledger = useLedger();
  const sources = [specs, contracts, earnings, leads, jobs, audit];
  const loading = sources.some((s) => s.loading) && !sources.every((s) => s.data);
  const error = sources.find((s) => s.error)?.error ?? "";

  const firstName = (user?.name ?? "there").split(" ")[0];
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  const openSpecs = (specs.data ?? []).filter((s) => s.status === "open");
  const bidsIn = openSpecs.reduce((n, s) => n + (s.bidsIn ?? 0), 0);
  const active = (contracts.data ?? []).filter((c) => c.status === "active");
  const toReview = (contracts.data ?? []).flatMap((c) => c.milestones.filter((m) => m.status === "delivered").map((m) => ({ c, m })));
  const newLeads = (leads.data?.leads ?? []).filter((l) => l.status === "new");
  const waiting = (jobs.data ?? []).filter((j) => j.status === "needs_approval");
  const recent = (audit.data ?? []).slice(0, 8);

  if (!API_URL) {
    return (<><PageHeader title="Dashboard" description="Connect the app to its API to see your workspace." /><EmptyState title="No server connected" description="This build has no backend, so there is no account data to show." /></>);
  }
  if (error || loading) return <LoadState loading={loading} error={error} onRetry={() => sources.forEach((s) => s.reload())} />;

  const now = new Date(); const thisKey = monthKey(now.toISOString().slice(0, 10));
  const prev = new Date(now.getFullYear(), now.getMonth() - 1, 1); const prevKey = monthKey(prev.toISOString().slice(0, 10));
  const sumTx = (type: "income" | "expense", key: string) => ledger.txns.filter((t) => t.type === type && monthKey(t.date) === key).reduce((n, t) => n + t.amount, 0);
  const income = sumTx("income", thisKey), expenses = sumTx("expense", thisKey), prevIncome = sumTx("income", prevKey);
  const delta = prevIncome > 0 ? Math.round(((income - prevIncome) / prevIncome) * 100) : null;
  const series = monthlySeries(ledger.txns, 6).map((r) => ({ month: r.label, revenue: r.income, margin: r.income - r.expense }));
  const queue: QueueItem[] = [
    ...toReview.slice(0, 4).map(({ c, m }) => ({ id: `m${c.id}${m.id}`, icon: FileText, title: m.title, sub: `${c.title} · review ${formatCurrency(m.amount)}`, href: "/dashboard/pool?tab=contracts", cta: "Review", tone: "bg-warning/15 text-warning" })),
    ...openSpecs.filter((s) => s.bidsIn > 0).slice(0, 3).map((s) => ({ id: `s${s.id}`, icon: Gavel, title: s.title, sub: `${s.bidsIn} bid${s.bidsIn === 1 ? "" : "s"} awaiting your decision`, href: "/dashboard/pool", cta: "Compare" })),
    ...waiting.slice(0, 3).map((j) => ({ id: `j${j.id}`, icon: Zap, title: j.title || "Legacy automation job", sub: `${j.platform} · needs approval`, href: "/dashboard/automation/legacy", cta: "Review" })),
  ];

  return (
    <MissionControl
      greeting={greeting}
      name={firstName}
      subtitle={`${active.length} active contract${active.length === 1 ? "" : "s"} · ${queue.length} need${queue.length === 1 ? "s" : ""} attention`}
      actions={<><RunAutomation base="/dashboard" /><Button asChild variant="outline" className={HERO_SECONDARY}><Link href="/dashboard/pool"><Zap className="size-5" /> Post a spec</Link></Button></>}
      pulse={[
        { label: "Revenue (MTD)", value: formatCurrency(income), trend: delta, icon: CircleDollarSign, href: "/dashboard/money" },
        { label: "Live margin", value: formatCurrency(income - expenses), icon: Gauge, href: "/dashboard/money" },
        { label: "Active contracts", value: String(active.length), hint: `${openSpecs.length} open spec${openSpecs.length === 1 ? "" : "s"} · ${bidsIn} bids in`, icon: Briefcase, href: "/dashboard/pool?tab=contracts" },
        { label: "To approve", value: String(toReview.length), hint: `${formatCurrency(earnings.data?.owed ?? 0)} owed to freelancers`, icon: FileText, href: "/dashboard/pool?tab=contracts" },
      ]}
      quick={[
        { label: "Agent Fleet", sub: "", href: "/dashboard/agents", icon: Workflow, tone: "" },
        { label: "Job Radar", sub: "", href: "/dashboard/job-radar", icon: Radar, tone: "" },
        { label: "Gig Radar", sub: "", href: "/dashboard/gigs", icon: Mail, tone: "" },
        { label: "Contracts", sub: "", href: "/dashboard/pool?tab=contracts", icon: FileText, tone: "" },
        { label: "Freelancer pool", sub: "", href: "/dashboard/pool", icon: Gavel, tone: "" },
        { label: "Onboard client", sub: "", href: "/dashboard/onboarding", icon: Users, tone: "" },
      ]}
      chart={<RevenueCard data={series} empty="No income recorded yet. Record a payment or send an invoice and your revenue and margin appear here." href="/dashboard/money" cta="Open Money" />}
      queue={queue}
      rail={<NextSteps base="/dashboard" />}
      tabs={[
        { id: "work", label: "Work", icon: Briefcase, content: <WorkPanel empty="No active contracts. Post a spec, compare blind bids, then award one."
          contracts={active.map((c) => ({ id: c.id, title: c.title, value: c.value, status: c.status, milestonesDone: c.milestonesDone, milestonesTotal: c.milestonesTotal, sub: c.freelancerName }))}
          milestones={active.flatMap((c) => c.milestones.map((m) => ({ id: `${c.id}${m.id}`, title: m.title, contract: c.title, amount: m.amount, status: m.status })))} /> },
        { id: "leads", label: "Leads", icon: MessagesSquare, badge: newLeads.length || undefined, content: <Card><CardContent className="p-0">
          {newLeads.slice(0, 8).map((l) => <Row key={l.id} href="/dashboard/gigs" title={l.title} right={l.budget ? <span className="shrink-0 text-xs text-muted-foreground">{l.budget}</span> : undefined} />)}
          {newLeads.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No new leads. Forward your Upwork job-alert emails to your AutoGig address, or paste one on the Gigs page. You review each lead and submit proposals yourself.</p>}
        </CardContent></Card> },
        { id: "activity", label: "Activity", icon: ScrollText, content: <Card><CardContent className="p-0">
          {recent.map((r, i) => <div key={r.id ?? i} className="flex items-center justify-between gap-3 border-b px-3 py-2 text-sm last:border-0"><span className="min-w-0 truncate"><span className="font-medium">{r.agent}</span> <span className="text-muted-foreground">{r.action}</span></span><span className="flex shrink-0 items-center gap-2"><StatusBadge status={r.status} /><span className="hidden text-xs text-muted-foreground sm:inline">{formatRelative(r.time ?? r.created_at)}</span></span></div>)}
          {recent.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">No activity recorded yet.</p>}
        </CardContent></Card> },
      ]}
    />
  );
}
