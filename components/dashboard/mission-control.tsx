"use client";
import * as React from "react";
import Link from "next/link";
import { CheckCircle2, ChevronRight, Circle, Clock, Sparkles, type LucideIcon } from "lucide-react";
import { StatusBadge } from "@/components/shared/status-badge";
import { Progress } from "@/components/ui/progress";
import { formatCurrency } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export type Pulse = { label: string; value: string; hint?: string; icon: LucideIcon; href?: string };
export type QuickAction = { label: string; sub: string; href: string; icon: LucideIcon; tone: string };
export type QueueItem = { id: string; icon: LucideIcon; title: string; sub: string; href: string; cta: string; tone?: string };
export type MissionTab = { id: string; label: string; icon: LucideIcon; badge?: number; content: React.ReactNode };

/**
 * The Mission Control layout shared by agencies and freelancers, restored from the original dashboard (hero with the
 * gradient heading and KPI strip, quick-create strip, workspace tabs, Action Queue rail). Each role supplies its own real data and links; nothing here is invented.
 */
export function MissionControl({ greeting, name, subtitle, actions, pulse, quick, tabs, queue, rail }: {
  greeting: string; name: string; subtitle: string; actions?: React.ReactNode; pulse: Pulse[]; quick: QuickAction[];
  tabs: MissionTab[]; queue: QueueItem[]; rail?: React.ReactNode;
}) {
  return (
    <div className="space-y-6" data-testid="mission-control">
      {/* Hero */}
      <div className="panel aurora relative overflow-hidden">
        <div className="relative z-10 flex flex-col gap-5 p-6 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="text-sm text-muted-foreground">{greeting}, {name}</p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight">Dash<span className="gradient-text">board</span></h1>
            <p className="mt-1.5 text-sm text-muted-foreground">{subtitle}</p>
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
        <dl className="relative z-10 grid grid-cols-2 gap-y-4 border-t border-border/50 px-6 py-4 sm:grid-cols-4">
          {pulse.map((p) => {
            const body = (
              <>
                <dt className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <p.icon className="size-3.5 text-primary" /> {p.label}
                </dt>
                <dd className="mt-1 text-xl font-bold tracking-tight tabular-nums">{p.value}</dd>
                {p.hint && <p className="text-[11px] text-muted-foreground">{p.hint}</p>}
              </>
            );
            return p.href
              ? <Link key={p.label} href={p.href} className="block rounded-md pr-2 hover:text-primary">{body}</Link>
              : <div key={p.label}>{body}</div>;
          })}
        </dl>
      </div>

      {/* Quick create strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {quick.map((a) => (
          <Link key={a.label} href={a.href}
            className="group flex items-center gap-3 rounded-2xl border border-border/60 bg-card/60 p-3.5 transition-all hover:border-primary/50 hover:bg-primary/[0.06]">
            <span className={`flex size-9 shrink-0 items-center justify-center rounded-xl ${a.tone}`}><a.icon className="size-[18px]" /></span>
            <span className="min-w-0">
              <span className="block truncate text-sm font-semibold leading-tight">{a.label}</span>
              <span className="block truncate text-[11px] text-muted-foreground">{a.sub}</span>
            </span>
          </Link>
        ))}
      </div>

      {/* Main: workspace tabs + right Action Queue rail */}
      <div className="grid gap-5 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <Tabs defaultValue={tabs[0]?.id}>
            <TabsList>
              {tabs.map((t) => (
                <TabsTrigger key={t.id} value={t.id}>
                  <t.icon className="mr-1.5 size-4" />{t.label}
                  {!!t.badge && <span className="ml-1.5 flex size-4 items-center justify-center rounded-full bg-destructive text-[9px] font-bold text-destructive-foreground">{t.badge}</span>}
                </TabsTrigger>
              ))}
            </TabsList>
            {tabs.map((t) => <TabsContent key={t.id} value={t.id} className="space-y-4">{t.content}</TabsContent>)}
          </Tabs>
        </div>

        <div className="space-y-4 lg:col-span-1">
          <Card className="lg:sticky lg:top-2">
            <CardHeader className="flex-row items-center justify-between px-6 pb-3 pt-6">
              <CardTitle className="flex items-center gap-2 text-base"><Sparkles className="size-4 text-primary" /> Action Queue</CardTitle>
              <Badge variant={queue.length ? "destructive" : "secondary"} className="h-5">{queue.length}</Badge>
            </CardHeader>
            <CardContent className="space-y-2 px-6 pb-6">
              {queue.length === 0 && (
                <div className="flex flex-col items-center gap-2 py-8 text-center">
                  <CheckCircle2 className="size-8 text-success" />
                  <p className="text-sm font-medium">You&apos;re all caught up</p>
                </div>
              )}
              {queue.map((a) => (
                <Link key={a.id} href={a.href} className="block rounded-lg border p-3 hover:border-primary/50">
                  <span className="flex items-start gap-2.5">
                    <span className={`rounded-md p-1.5 ${a.tone ?? "bg-primary/10 text-primary"}`}><a.icon className="size-3.5" /></span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{a.title}</span>
                      <span className="block truncate text-xs text-muted-foreground">{a.sub}</span>
                    </span>
                  </span>
                  <span className="mt-2 flex items-center justify-end text-xs font-medium text-primary">{a.cta}<ChevronRight className="size-3.5" /></span>
                </Link>
              ))}
              {rail}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

type WorkContract = { id: string; title: string; value: number; status: string; milestonesDone: number; milestonesTotal: number; sub: string };
type WorkMilestone = { id: string; title: string; contract: string; amount: number; status: string };

/** Work tab from the original dashboard: Active Contracts with the total, then Pending / Delivered / Approved milestone columns. */
export function WorkPanel({ contracts, milestones, empty }: { contracts: WorkContract[]; milestones: WorkMilestone[]; empty: string }) {
  const groups = [{ key: "pending", label: "Pending" }, { key: "delivered", label: "Delivered" }, { key: "approved", label: "Approved" }] as const;
  return (
    <>
      <Card>
        <CardHeader className="flex-row items-center justify-between px-6 pb-3 pt-6">
          <CardTitle className="text-base">Active Contracts</CardTitle>
          <span className="text-xs text-muted-foreground">{formatCurrency(contracts.reduce((a, c) => a + c.value, 0))} total</span>
        </CardHeader>
        <CardContent className="space-y-2 px-6 pb-6">
          {contracts.slice(0, 5).map((c) => (
            <div key={c.id} className="rounded-lg border p-3">
              <div className="flex items-center justify-between"><p className="text-sm font-medium">{c.title}</p><span className="text-sm font-semibold">{formatCurrency(c.value)}</span></div>
              <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground"><span>{c.sub} · {c.milestonesDone}/{c.milestonesTotal} milestones</span><StatusBadge status={c.status} /></div>
              <Progress value={(c.milestonesDone / Math.max(c.milestonesTotal, 1)) * 100} className="mt-2 h-1.5" />
            </div>
          ))}
          {contracts.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>}
        </CardContent>
      </Card>
      <div className="grid gap-4 md:grid-cols-3">
        {groups.map((g) => {
          const items = milestones.filter((m) => m.status === g.key);
          return (
            <div key={g.key}>
              <div className="mb-3 flex items-center justify-between">
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  {g.key === "approved" ? <CheckCircle2 className="size-4 text-success" /> : g.key === "delivered" ? <Clock className="size-4 text-warning" /> : <Circle className="size-4 text-muted-foreground" />}
                  {g.label}
                </h3>
                <Badge variant="secondary">{items.length}</Badge>
              </div>
              <div className="space-y-2">
                {items.slice(0, 4).map((m) => (
                  <Card key={m.id}><CardContent className="p-3">
                    <p className="text-sm font-medium">{m.title}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">{m.contract}</p>
                    <p className="mt-2 text-sm font-semibold">{formatCurrency(m.amount)}</p>
                  </CardContent></Card>
                ))}
                {items.length === 0 && <div className="rounded-lg border border-dashed p-4 text-center text-xs text-muted-foreground">None</div>}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}
