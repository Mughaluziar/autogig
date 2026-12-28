"use client";
import Link from "next/link";
import { useState } from "react";
import { AreaChart, Area, ResponsiveContainer, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { EmptyState } from "@/components/shared/empty-state";
import { LoadState } from "@/components/shared/load-state";

import { StatusBadge } from "@/components/shared/status-badge";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NextSteps } from "@/components/dashboard/next-steps";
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
  const [period,setPeriod] = useState(6);
  const [rates,setRates] = useState(false);
  const now=new Date();
  const series=Array.from({length:period},(_,i)=>{
    const date=new Date(Date.UTC(now.getUTCFullYear(),now.getUTCMonth()-period+i+1,1));
    const key=date.toISOString().slice(0,7);
    return {label:date.toLocaleString("en",{month:"short",timeZone:"UTC"}),amount:byMonth.find(row=>row.month===key)?.amount??0};
  });

  return (
    <>
      <header className="mb-5">
        <div className="mb-3 h-1 w-10 rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-500"/>
        <h1 className="text-3xl font-bold tracking-tight">Money</h1>
        <p className="my-3 text-sm text-muted-foreground">Review earnings, payments and your credit balance.</p>
        <nav className="flex flex-wrap gap-1 rounded-xl bg-muted p-1 text-sm font-medium [&>*]:rounded-lg [&>*]:px-3 [&>*]:py-3">
          <button className="bg-card shadow-sm" onClick={()=>setRates(false)}>Overview</button>
          <Link href="/freelancer/billing">Plan &amp; Credits</Link>
          <Link href="#payments">Payments</Link>
          <button aria-expanded={rates} onClick={()=>setRates(!rates)}>Market rates</button>
        </nav>
        {rates && <div className="panel mt-3 p-4 text-sm">Market benchmarks are unavailable. <Link className="text-primary underline" href="/freelancer/gig-radar">Compare current gig budgets</Link></div>}
      </header>
      <LoadState loading={pool.loading} error={pool.error} onRetry={pool.reload} />
      {data && s && (
        <div className="space-y-5">
          <section className="workspace-hero dark:!bg-[#14131f]">
            <div className="flex flex-wrap justify-between gap-2">
              <div><h2 className="text-sm text-muted-foreground">Revenue this month</h2><p className="mt-1 text-4xl font-bold tracking-tight">{formatCurrency(s.thisMonth)}</p></div>
              <select aria-label="Chart period" className="h-11 rounded-lg border bg-card px-3 text-sm" value={period} onChange={e=>setPeriod(Number(e.target.value))}>{[3,6,12].map(p=><option key={p} value={p}>{p} months</option>)}</select>
            </div>
            <div className="metric-row">
              <div>Outstanding<strong>{formatCurrency(s.pendingPayout)}</strong></div>
              <div>Paid<strong>{formatCurrency(s.paid)}</strong></div>
              <div>Total earned<strong>{formatCurrency(s.totalEarned)}</strong></div>
            </div>
            {series.some(d=>d.amount) ? <ResponsiveContainer width="100%" height={245}>
              <AreaChart data={series} margin={{top:8,right:10,left:0,bottom:0}}>
                <defs><linearGradient id="income" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#9568ff" stopOpacity={.5}/><stop offset="100%" stopColor="#9568ff" stopOpacity={0}/></linearGradient></defs>
                <CartesianGrid vertical={false} stroke="hsl(var(--border))" strokeDasharray="4 5"/>
                <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={11}/>
                <YAxis width={48} tickLine={false} axisLine={false} fontSize={11} tickFormatter={v=>Intl.NumberFormat("en",{notation:"compact"}).format(v)}/>
                <Tooltip formatter={(v:number)=>formatCurrency(v)} contentStyle={{background:"hsl(var(--card))",borderRadius:12}}/>
                <Area dataKey="amount" name="Revenue" type="monotone" stroke="#9366ff" strokeWidth={3} fill="url(#income)" isAnimationActive={false}/>
              </AreaChart>
            </ResponsiveContainer> : <p className="rounded-xl bg-muted/50 p-6 text-center text-sm">No earnings in this period.</p>}
            <details className="mt-3 text-sm"><summary>Monthly totals</summary>{series.map(row=><p className="flex justify-between py-1" key={row.label}>{row.label}<b>{formatCurrency(row.amount)}</b></p>)}</details>
          </section>
          <div id="payments" className="grid grid-cols-1 gap-5 lg:grid-cols-3">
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
