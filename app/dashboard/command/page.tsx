"use client";
import * as React from "react";
import Link from "next/link";
import { Briefcase, CircleDollarSign, FileText, Gavel, Mail, MessagesSquare, Plus, Radar, ScrollText, Users, Workflow, Zap } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";
import { StatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { MissionControl, type QueueItem } from "@/components/dashboard/mission-control";
import { NextSteps } from "@/components/dashboard/next-steps";
import { useJourneyQueue } from "@/components/dashboard/journey-queue";
import { useAuth } from "@/lib/auth";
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
  const journeyQueue = useJourneyQueue("/dashboard");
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

  const queue: QueueItem[] = [
    ...toReview.slice(0, 4).map(({ c, m }) => ({ id: `m${c.id}${m.id}`, icon: FileText, title: m.title, sub: `${c.title} · review ${formatCurrency(m.amount)}`, href: "/dashboard/pool", cta: "Review", tone: "bg-warning/15 text-warning" })),
    ...openSpecs.filter((s) => s.bidsIn > 0).slice(0, 3).map((s) => ({ id: `s${s.id}`, icon: Gavel, title: s.title, sub: `${s.bidsIn} bid${s.bidsIn === 1 ? "" : "s"} awaiting your decision`, href: "/dashboard/pool", cta: "Compare" })),
    ...waiting.slice(0, 3).map((j) => ({ id: `j${j.id}`, icon: Zap, title: j.title || "Automation job", sub: `${j.platform} · needs approval`, href: "/dashboard/automation", cta: "Approve" })),

    ...journeyQueue,
  ];

  return (
    <MissionControl
      greeting={`${greeting}, ${firstName}`}
      subtitle={`${active.length} active contract${active.length === 1 ? "" : "s"} · ${queue.length} need${queue.length === 1 ? "s" : ""} attention`}
      actions={<Button asChild size="sm" variant="gradient"><Link href="/dashboard/pool"><Plus className="size-4" /> Post a spec</Link></Button>}
      pulse={[
        { label: "Open specs", value: String(openSpecs.length), hint: `${bidsIn} bids in`, icon: Gavel, href: "/dashboard/pool" },
        { label: "Active contracts", value: String(active.length), icon: Briefcase, href: "/dashboard/pool" },
        { label: "To approve", value: String(toReview.length), hint: "delivered milestones", icon: FileText, href: "/dashboard/pool" },
        { label: "Owed to freelancers", value: formatCurrency(earnings.data?.owed ?? 0), icon: CircleDollarSign, href: "/dashboard/pool" },
      ]}
      quick={[
        { label: "Freelancer pool", sub: "Specs, bids, messages", href: "/dashboard/pool", icon: Users, tone: "bg-primary/15 text-primary" },
        { label: "Job Radar", sub: "Find matching work", href: "/dashboard/job-radar", icon: Radar, tone: "bg-cyan-500/15 text-cyan-500" },
        { label: "Gigs", sub: `${newLeads.length} new lead${newLeads.length === 1 ? "" : "s"}`, href: "/dashboard/gigs", icon: Mail, tone: "bg-fuchsia-500/15 text-fuchsia-500" },
        { label: "Automation", sub: "Approval-gated jobs", href: "/dashboard/automation", icon: Workflow, tone: "bg-success/15 text-success" },
      ]}
      queue={queue}
      rail={<NextSteps base="/dashboard" />}
      tabs={[
        { id: "work", label: "Work", icon: Briefcase, content: active.length === 0
          ? <Card><CardContent className="py-8 text-center text-sm text-muted-foreground">No active contracts. Post a spec, compare blind bids, then award one.</CardContent></Card>
          : <Card><CardContent className="p-0">{active.slice(0, 6).map((c) => (
              <div key={c.id} className="border-b px-3 py-2.5 last:border-0">
                <div className="flex items-center justify-between gap-3"><p className="truncate text-sm font-medium">{c.title}</p><span className="text-sm font-semibold tabular-nums">{formatCurrency(c.value)}</span></div>
                <div className="mt-0.5 flex items-center justify-between text-xs text-muted-foreground"><span>{c.freelancerName} · {c.milestonesDone}/{c.milestonesTotal} milestones</span><StatusBadge status={c.status} /></div>
                <Progress value={(c.milestonesDone / Math.max(c.milestonesTotal, 1)) * 100} className="mt-2 h-1" />
              </div>))}</CardContent></Card> },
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
