"use client";
import * as React from "react";
import Link from "next/link";
import { CheckCircle2, ChevronRight, type LucideIcon } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export type Pulse = { label: string; value: string; hint?: string; icon: LucideIcon; href?: string };
export type QuickAction = { label: string; sub: string; href: string; icon: LucideIcon; tone: string };
export type QueueItem = { id: string; icon: LucideIcon; title: string; sub: string; href: string; cta: string; tone?: string };
export type MissionTab = { id: string; label: string; icon: LucideIcon; badge?: number; content: React.ReactNode };

/**
 * The Mission Control layout shared by agencies and freelancers: a compact hero with a KPI strip, quick actions,
 * workspace tabs and an Action Queue rail. Each role supplies its own real data and links; nothing here is invented.
 */
export function MissionControl({ greeting, subtitle, actions, pulse, quick, tabs, queue, rail }: {
  greeting: string; subtitle: string; actions?: React.ReactNode; pulse: Pulse[]; quick: QuickAction[];
  tabs: MissionTab[]; queue: QueueItem[]; rail?: React.ReactNode;
}) {
  return (
    <div className="space-y-4" data-testid="mission-control">
      <section className="panel aurora overflow-hidden">
        <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-end sm:justify-between sm:p-5">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{greeting}</h1>
            <p className="mt-0.5 text-sm text-muted-foreground">{subtitle}</p>
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
        <dl className="grid grid-cols-2 gap-y-3 border-t border-border/60 px-4 py-3 sm:grid-cols-4 sm:px-5">
          {pulse.map((p) => {
            const body = (
              <>
                <dt className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  <p.icon className="size-3.5 text-primary" /> {p.label}
                </dt>
                <dd className="mt-0.5 text-lg font-semibold tabular-nums tracking-tight sm:text-xl">{p.value}</dd>
                {p.hint && <p className="text-[11px] text-muted-foreground">{p.hint}</p>}
              </>
            );
            return p.href
              ? <Link key={p.label} href={p.href} className="block rounded-md pr-2 hover:text-primary">{body}</Link>
              : <div key={p.label}>{body}</div>;
          })}
        </dl>
      </section>

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {quick.map((a) => (
          <Link key={a.label} href={a.href} className="group flex items-center gap-2.5 rounded-xl border bg-card p-2.5 transition-colors hover:border-primary/50 hover:bg-primary/[0.05]">
            <span className={`flex size-8 shrink-0 items-center justify-center rounded-lg ${a.tone}`}><a.icon className="size-4" /></span>
            <span className="min-w-0">
              <span className="block truncate text-sm font-medium leading-tight">{a.label}</span>
              <span className="block truncate text-[11px] text-muted-foreground">{a.sub}</span>
            </span>
          </Link>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <Tabs defaultValue={tabs[0]?.id}>
            <TabsList>
              {tabs.map((t) => (
                <TabsTrigger key={t.id} value={t.id}>
                  <t.icon className="mr-1.5 size-4" />{t.label}
                  {!!t.badge && <span className="ml-1.5 rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-foreground">{t.badge}</span>}
                </TabsTrigger>
              ))}
            </TabsList>
            {tabs.map((t) => <TabsContent key={t.id} value={t.id} className="space-y-3">{t.content}</TabsContent>)}
          </Tabs>
        </div>

        <aside className="space-y-3">
          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <CardTitle className="text-sm">Action Queue</CardTitle>
              <Badge variant={queue.length ? "destructive" : "secondary"} className="h-5">{queue.length}</Badge>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {queue.length === 0 && (
                <div className="flex items-center gap-2 py-3 text-sm text-muted-foreground"><CheckCircle2 className="size-4 text-success" /> You&apos;re all caught up</div>
              )}
              {queue.map((a) => (
                <Link key={a.id} href={a.href} className="flex items-center gap-2.5 rounded-lg border p-2.5 hover:border-primary/50">
                  <span className={`rounded-md p-1.5 ${a.tone ?? "bg-primary/10 text-primary"}`}><a.icon className="size-3.5" /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{a.title}</span>
                    <span className="block truncate text-xs text-muted-foreground">{a.sub}</span>
                  </span>
                  <span className="flex shrink-0 items-center text-xs text-primary">{a.cta}<ChevronRight className="size-3.5" /></span>
                </Link>
              ))}
            </CardContent>
          </Card>
          {rail}
        </aside>
      </div>
    </div>
  );
}
