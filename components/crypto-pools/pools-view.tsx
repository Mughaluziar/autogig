"use client";
import Link from "next/link";
import { ArrowRight, CircleDollarSign, Clock, Landmark, Plus, ShieldCheck, Users } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Loading } from "@/components/marketplace/common";
import { RISK_LABEL, usdc, usePoolsOverview, type PoolPosition, type PoolSummary } from "@/lib/crypto-pools";
import { Figure, PoolsFrame } from "./common";

/** Investor: every crypto pool, the investor's position in each, and what stands in the way of investing. */
export function PoolsView({ base, bankingBase, verificationHref }: { base: string; bankingBase: string; verificationHref: string }) {
  const { data, loaded } = usePoolsOverview();
  const positions = new Map((data?.positions ?? []).map((p) => [p.pool, p]));
  const invested = (data?.positions ?? []).reduce((s, p) => s + p.valueCents, 0);
  const received = (data?.positions ?? []).reduce((s, p) => s + p.payoutsCents + p.reinvestedCents, 0);
  return (
    <PoolsFrame title="Crypto pools"
      description="USDC pools that fund the platform's early payments and marketplace raises. Deposit USDC, withdraw through the queue, and receive payouts from realised income.">
      {!loaded ? <Loading /> : !data ? (
        <p className="py-10 text-center text-sm text-muted-foreground">Couldn&apos;t load the pools. Refresh to try again.</p>
      ) : (
        <div className="space-y-5">
          <section className="relative overflow-hidden rounded-2xl border border-sky-500/30 bg-gradient-to-br from-sky-500/15 via-primary/10 to-transparent p-5 sm:p-6">
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-sm text-muted-foreground">USDC available to invest</p>
                <p className="mt-1 text-3xl font-extrabold tabular-nums tracking-tight">{usdc(data.balances.usdcCents)}</p>
                <p className="mt-1 text-xs text-muted-foreground">{data.network} · {data.wallets.length} linked wallet{data.wallets.length === 1 ? "" : "s"}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">In crypto pools</p>
                <p className="mt-1 text-3xl font-extrabold tabular-nums tracking-tight">{usdc(invested)}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Payouts received</p>
                <p className="mt-1 text-3xl font-extrabold tabular-nums tracking-tight">{usdc(received)}</p>
                <p className="mt-1 text-xs text-muted-foreground">Paid out or reinvested, all pools</p>
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button size="sm" asChild><Link href={`${bankingBase}/crypto`}><Plus /> Add USDC or link a wallet</Link></Button>
              <Button size="sm" variant="outline" asChild><Link href={`${bankingBase}/transfers?kind=to_usdc`}>Convert USD to USDC</Link></Button>
            </div>
          </section>

          {data.reasons.length > 0 && (
            <div className="rounded-xl border bg-card p-4">
              <p className="flex items-center gap-2 font-medium"><ShieldCheck className="size-4 text-primary" /> Before you can invest</p>
              <ul className="mt-2 list-disc space-y-1 pl-6 text-sm text-muted-foreground">
                {data.reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>
              <Button size="sm" variant="outline" className="mt-3" asChild><Link href={verificationHref}>Complete verification <ArrowRight /></Link></Button>
            </div>
          )}

          <div className="grid gap-4 lg:grid-cols-2">
            {data.pools.map((pool) => <PoolCard key={pool.slug} pool={pool} position={positions.get(pool.slug)} href={`${base}/${pool.slug}`} />)}
          </div>
          <p className="text-[11px] text-muted-foreground">
            Figures are the simulated ledger&apos;s current values. Past payouts show what a pool has paid, never what it will pay.
          </p>
        </div>
      )}
    </PoolsFrame>
  );
}

function PoolCard({ pool, position, href }: { pool: PoolSummary; position?: PoolPosition; href: string }) {
  const risk = RISK_LABEL[pool.risk];
  const t = pool.terms;
  return (
    <article className="panel flex flex-col p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-lg font-semibold"><CircleDollarSign className="size-5 text-sky-500" /> {pool.name}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{pool.summary}</p>
        </div>
        <div className="flex gap-1.5">
          <Badge variant={risk.variant}>{risk.label}</Badge>
          {pool.status === "paused" && <Badge variant="secondary">Deposits paused</Badge>}
        </div>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2">
        <Figure label="Pool value" value={usdc(pool.navCents)} hint={`${usdc(pool.sharePriceCents).replace(" USDC", "")} per share`} />
        <Figure label="Liquid now" value={usdc(pool.liquidCents)} hint={`${usdc(pool.deployedCents)} deployed`} />
        <Figure label="Realised income" value={usdc(pool.incomeCents)} hint={pool.lossesCents ? `${usdc(pool.lossesCents)} losses` : "no losses"} />
        <Figure label="Investors" value={String(pool.investors)} hint={`${pool.payouts.length} payout${pool.payouts.length === 1 ? "" : "s"} so far`} />
      </div>
      <dl className="mt-4 grid grid-cols-1 gap-1.5 text-xs text-muted-foreground sm:grid-cols-3">
        <div className="flex items-center gap-1.5"><Landmark className="size-3.5" /> From {usdc(t.minDepositCents)}</div>
        <div className="flex items-center gap-1.5"><Clock className="size-3.5" /> {t.noticeHours ? `${t.noticeHours}h withdrawal notice` : "No notice period"}</div>
        <div className="flex items-center gap-1.5"><Users className="size-3.5" /> {t.payoutFrequency}</div>
      </dl>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t pt-4">
        {position && position.shares > 0 ? (
          <p className="text-sm">
            Your position <span className="font-semibold tabular-nums">{usdc(position.valueCents)}</span>{" "}
            <span className={position.gainCents < 0 ? "text-destructive" : "text-success"}>
              ({position.gainCents >= 0 ? "+" : ""}{usdc(position.gainCents)})
            </span>
          </p>
        ) : <p className="text-sm text-muted-foreground">You don&apos;t hold shares in this pool.</p>}
        <Button size="sm" asChild><Link href={href}>Open pool <ArrowRight /></Link></Button>
      </div>
    </article>
  );
}
