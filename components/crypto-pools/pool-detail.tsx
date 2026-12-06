"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowDownToLine, ArrowLeft, ArrowUpFromLine, Info, Loader2, PiggyBank, Repeat, Wallet } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { Loading } from "@/components/marketplace/common";
import { apiCall } from "@/lib/api";
import { newIdempotencyKey, toCents } from "@/lib/capital";
import { errorText } from "@/lib/marketplace";
import {
  DEPOSIT_LABEL, RISK_LABEL, ROUTE_LABEL, WITHDRAWAL_LABEL, usdc, usePoolDetail, usePolling,
  type PayoutPreference, type PoolDeposit, type PoolDetail as Detail, type PoolWithdrawal, type Route,
} from "@/lib/crypto-pools";
import { cn, formatDate } from "@/lib/utils";
import { Figure, PoolsFrame, SimTx, StepTrack, type Step } from "./common";

const IN_FLIGHT_DEPOSIT = ["confirming", "crediting"];
const OPEN_WITHDRAWAL = ["pending_approval", "queued", "paying", "sending"];

export function PoolDetailView({ slug, base, bankingBase }: { slug: string; base: string; bankingBase: string }) {
  const { data, loaded, refresh } = usePoolDetail(slug);
  const moving = !!data && (data.activity.deposits.some((d) => IN_FLIGHT_DEPOSIT.includes(d.status))
    || data.activity.withdrawals.some((w) => ["paying", "sending"].includes(w.status)));
  usePolling(moving, refresh);
  const pool = data?.pool;
  return (
    <PoolsFrame title={pool?.name ?? "Crypto pool"} description={pool?.summary ?? ""}
      actions={<Button size="sm" variant="ghost" asChild><Link href={base}><ArrowLeft /> All pools</Link></Button>}>
      {!loaded ? <Loading /> : !data || !pool ? (
        <p className="py-10 text-center text-sm text-muted-foreground">This pool couldn&apos;t be loaded.</p>
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-1.5">
            <Badge variant={RISK_LABEL[pool.risk].variant}>{RISK_LABEL[pool.risk].label}</Badge>
            <Badge variant="secondary">{pool.asset} on {pool.network}</Badge>
            {pool.status === "paused" && <Badge variant="warning">Deposits paused</Badge>}
          </div>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Figure label="Pool value" value={usdc(pool.navCents)} hint={`${usdc(pool.sharePriceCents).replace(" USDC", "")} per share · ${pool.investors} investor${pool.investors === 1 ? "" : "s"}`} />
            <Figure label="Liquid now" value={usdc(pool.liquidCents)} hint={`${usdc(pool.deployedCents)} out in programs`} />
            <Figure label="Realised income" value={usdc(pool.incomeCents)} hint={`${usdc(pool.distributedCents)} paid out · ${usdc(pool.lossesCents)} losses`} />
            <Figure label="Not yet paid out" value={usdc(Math.max(0, pool.undistributedCents))}
              hint={pool.payableCents ? `${usdc(pool.payableCents)} set aside for a payout` : pool.terms.payoutFrequency} />
          </div>
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
            <PositionCard data={data} onChanged={refresh} />
            <MoveMoney data={data} onChanged={refresh} bankingBase={bankingBase} />
          </div>
          <InProgress data={data} />
          <History data={data} />
          <div className="grid gap-5 lg:grid-cols-2">
            <section className="panel p-5">
              <h3 className="font-semibold">Past payouts</h3>
              <p className="mt-0.5 text-xs text-muted-foreground">What this pool has paid. Not a forecast of future payouts.</p>
              {pool.payouts.length === 0 ? <p className="mt-4 text-sm text-muted-foreground">No payouts yet.</p> : (
                <ul className="mt-3 divide-y text-sm">
                  {pool.payouts.map((p) => (
                    <li key={p.id} className="flex items-center justify-between py-2">
                      <span>{p.period} <span className="text-xs text-muted-foreground">· {p.holders} holder{p.holders === 1 ? "" : "s"}</span></span>
                      <span className="tabular-nums">{usdc(p.totalCents)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <h3 className="mt-5 font-semibold">Where the capital goes</h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                {pool.programs.map((p) => <li key={p.key}>{p.label}</li>)}
              </ul>
            </section>
            <section className="panel p-5">
              <h3 className="font-semibold">Risks</h3>
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
                {pool.risks.map((r) => <li key={r}>{r}</li>)}
              </ul>
            </section>
          </div>
        </div>
      )}
    </PoolsFrame>
  );
}

// ---------------------------------------------------------------------------------------------------------- position
function PositionCard({ data, onChanged }: { data: Detail; onChanged: () => void }) {
  const { toast } = useToast();
  const p = data.position;
  const [busy, setBusy] = React.useState(false);
  const choose = async (pref: PayoutPreference) => {
    if (pref === p.payoutPreference) return;
    setBusy(true);
    const res = await apiCall(`/api/crypto-pools/${data.pool.slug}/preference`, { payoutPreference: pref }, "PUT");
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Not saved", description: errorText(res?.data) });
    toast({ title: pref === "reinvest" ? "Future payouts will be reinvested" : "Future payouts go to your USDC balance", variant: "success" });
    onChanged();
  };
  return (
    <section className="panel p-5">
      <h3 className="flex items-center gap-2 font-semibold"><PiggyBank className="size-4" /> Your position</h3>
      <p className="mt-0.5 text-xs text-muted-foreground">Shares priced at the pool&apos;s value. Income and losses are shared pro rata.</p>
      <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
        <div><dt className="text-xs text-muted-foreground">Value</dt><dd className="text-2xl font-semibold tabular-nums">{usdc(p.valueCents)}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Gain / loss</dt>
          <dd className={cn("text-2xl font-semibold tabular-nums", p.gainCents < 0 ? "text-destructive" : p.gainCents > 0 && "text-success")}>
            {p.gainCents > 0 ? "+" : ""}{usdc(p.gainCents)}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Deposited</dt><dd className="tabular-nums">{usdc(p.depositedCents)}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Withdrawn</dt><dd className="tabular-nums">{usdc(p.withdrawnCents)}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Payouts received</dt><dd className="tabular-nums">{usdc(p.payoutsCents)}</dd></div>
        <div><dt className="text-xs text-muted-foreground">Payouts reinvested</dt><dd className="tabular-nums">{usdc(p.reinvestedCents)}</dd></div>
        <div className="col-span-2"><dt className="text-xs text-muted-foreground">Shares</dt>
          <dd className="tabular-nums">{p.shares.toLocaleString("en-US", { maximumFractionDigits: 4 })}</dd></div>
      </dl>
      <div className="mt-5 border-t pt-4">
        <p className="text-sm font-medium">Payouts</p>
        <div role="radiogroup" aria-label="Payout preference" className="mt-2 grid grid-cols-2 gap-2">
          {([["usdc_balance", Wallet, "To my USDC balance"], ["reinvest", Repeat, "Reinvest in the pool"]] as const).map(([value, Icon, label]) => (
            <button key={value} type="button" role="radio" aria-checked={p.payoutPreference === value} disabled={busy}
              onClick={() => void choose(value)}
              className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition-colors",
                p.payoutPreference === value ? "border-primary bg-primary/10 text-primary" : "hover:bg-accent")}>
              <Icon className="size-4 shrink-0" /> {label}
            </button>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted-foreground">Applies to payouts declared from now on. Payout schedule: {data.pool.terms.payoutFrequency.toLowerCase()}.</p>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------------- move money
function MoveMoney({ data, onChanged, bankingBase }: { data: Detail; onChanged: () => void; bankingBase: string }) {
  const open = data.activity.withdrawals.find((w) => ["pending_approval", "queued"].includes(w.status));
  return (
    <section className="panel p-5">
      <Tabs defaultValue="deposit">
        <TabsList className="mb-4">
          <TabsTrigger value="deposit"><ArrowDownToLine className="mr-1.5 size-4" /> Deposit</TabsTrigger>
          <TabsTrigger value="withdraw"><ArrowUpFromLine className="mr-1.5 size-4" /> Withdraw</TabsTrigger>
        </TabsList>
        <TabsContent value="deposit"><DepositForm data={data} onChanged={onChanged} bankingBase={bankingBase} /></TabsContent>
        <TabsContent value="withdraw">
          {open ? <OpenWithdrawal w={open} onChanged={onChanged} /> : <WithdrawForm data={data} onChanged={onChanged} bankingBase={bankingBase} />}
        </TabsContent>
      </Tabs>
    </section>
  );
}

function RouteFields({ id, route, setRoute, walletId, setWalletId, data, bankingBase, verb }: {
  id: string; route: Route; setRoute: (r: Route) => void; walletId: string; setWalletId: (w: string) => void;
  data: Detail; bankingBase: string; verb: "from" | "to";
}) {
  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <Label htmlFor={`${id}-route`}>{verb === "from" ? "Pay from" : "Pay to"}</Label>
        <Select id={`${id}-route`} value={route} onChange={(e) => setRoute(e.target.value as Route)}>
          <option value="usdc_balance">{ROUTE_LABEL.usdc_balance} · {usdc(data.balances.usdcCents)}</option>
          <option value="linked_wallet">{ROUTE_LABEL.linked_wallet} on {data.network}</option>
        </Select>
      </div>
      {route === "linked_wallet" && (data.wallets.length === 0 ? (
        <p className="rounded-md bg-muted p-3 text-xs text-muted-foreground">
          No linked wallet yet. <Link className="font-medium text-primary hover:underline" href={`${bankingBase}/crypto`}>Link one in Banking</Link> (public address only).
        </p>
      ) : (
        <div className="space-y-1.5">
          <Label htmlFor={`${id}-wallet`}>Wallet</Label>
          <Select id={`${id}-wallet`} value={walletId} onChange={(e) => setWalletId(e.target.value)}>
            <option value="">Choose a wallet</option>
            {data.wallets.map((w) => <option key={w.id} value={w.id}>{w.label} · {w.address.slice(0, 6)}…{w.address.slice(-4)}</option>)}
          </Select>
        </div>
      ))}
    </div>
  );
}

function DepositForm({ data, onChanged, bankingBase }: { data: Detail; onChanged: () => void; bankingBase: string }) {
  const { toast } = useToast();
  const [route, setRoute] = React.useState<Route>("usdc_balance");
  const [walletId, setWalletId] = React.useState("");
  const [amount, setAmount] = React.useState("");
  const [accepted, setAccepted] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const idem = React.useMemo(() => newIdempotencyKey(), [amount, route, walletId]); // eslint-disable-line react-hooks/exhaustive-deps
  const t = data.pool.terms;
  const needsTerms = !data.position.termsAcceptedAt;
  const blocked = data.reasons.length > 0 || data.pool.status !== "open";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cents = toCents(amount);
    if (cents == null) return toast({ title: "Enter an amount in USDC" });
    setBusy(true);
    const res = await apiCall(`/api/crypto-pools/${data.pool.slug}/deposits`, {
      amountCents: cents, source: route, walletId: route === "linked_wallet" ? walletId : null,
      acceptTerms: accepted, idempotencyKey: idem });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Deposit not recorded", description: errorText(res?.data) });
    toast({ title: route === "linked_wallet" ? "Deposit sent: waiting for confirmations (simulated)" : "Deposit credited (simulated)", variant: "success" });
    setAmount("");
    onChanged();
  };

  return (
    <form className="space-y-4" onSubmit={submit}>
      {data.reasons.length > 0 && (
        <ul className="list-disc space-y-1 rounded-md bg-muted p-3 pl-7 text-sm text-muted-foreground">
          {data.reasons.map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      {data.pool.status !== "open" && <p className="rounded-md bg-muted p-3 text-sm text-muted-foreground">This pool isn&apos;t taking deposits right now.</p>}
      <RouteFields id="dep" route={route} setRoute={setRoute} walletId={walletId} setWalletId={setWalletId} data={data}
        bankingBase={bankingBase} verb="from" />
      <div className="space-y-1.5">
        <Label htmlFor="dep-amount">Amount (USDC)</Label>
        <Input id="dep-amount" inputMode="decimal" placeholder={(t.minDepositCents / 100).toLocaleString("en-US")}
          value={amount} onChange={(e) => setAmount(e.target.value)} disabled={blocked} />
        <p className="text-xs text-muted-foreground">
          {usdc(t.minDepositCents)} to {usdc(t.maxDepositCents)}.{" "}
          {route === "linked_wallet" ? `Credited after ${t.confirmations} simulated confirmations (about ${t.confirmations * data.confirmationSeconds} seconds).` : "Credited at once."}
        </p>
      </div>
      {needsTerms && (
        <div className="rounded-lg border p-3">
          <p className="text-sm font-medium">Before your first deposit in this pool</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-muted-foreground">
            {data.pool.risks.map((r) => <li key={r}>{r}</li>)}
          </ul>
          <label className="mt-3 flex items-start gap-2 text-sm" htmlFor="dep-accept">
            <Checkbox id="dep-accept" checked={accepted} onCheckedChange={setAccepted} className="mt-0.5" />
            <span>I&apos;ve read these risks and understand this is a simulated pool that can lose value.</span>
          </label>
        </div>
      )}
      <Button type="submit" className="w-full" disabled={busy || blocked || !amount || (needsTerms && !accepted)
        || (route === "linked_wallet" && !walletId)}>
        {busy ? <Loader2 className="animate-spin" /> : <ArrowDownToLine />} Deposit
      </Button>
    </form>
  );
}

function WithdrawForm({ data, onChanged, bankingBase }: { data: Detail; onChanged: () => void; bankingBase: string }) {
  const { toast } = useToast();
  const [route, setRoute] = React.useState<Route>("usdc_balance");
  const [walletId, setWalletId] = React.useState("");
  const [amount, setAmount] = React.useState("");
  const [everything, setEverything] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const idem = React.useMemo(() => newIdempotencyKey(), [amount, route, walletId, everything]); // eslint-disable-line react-hooks/exhaustive-deps
  const t = data.pool.terms;
  const worth = data.position.valueCents;
  const asked = everything ? worth : toCents(amount) ?? 0;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cents = toCents(amount);
    if (!everything && cents == null) return toast({ title: "Enter an amount in USDC" });
    setBusy(true);
    const res = await apiCall(`/api/crypto-pools/${data.pool.slug}/withdrawals`, {
      ...(everything ? { all: true } : { amountCents: cents }), destination: route,
      walletId: route === "linked_wallet" ? walletId : null, idempotencyKey: idem });
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Withdrawal not requested", description: errorText(res?.data) });
    const w = res.data as PoolWithdrawal;
    toast({ title: { completed: "Withdrawal paid (simulated)", sending: "Withdrawal sent: waiting for confirmations (simulated)",
      pending_approval: "Sent for approval", queued: "In the withdrawal queue" }[w.status as string] ?? "Withdrawal requested", variant: "success" });
    setAmount("");
    setEverything(false);
    onChanged();
  };

  if (worth <= 0) return <p className="py-6 text-center text-sm text-muted-foreground">You have nothing to withdraw from this pool.</p>;
  return (
    <form className="space-y-4" onSubmit={submit}>
      <RouteFields id="wd" route={route} setRoute={setRoute} walletId={walletId} setWalletId={setWalletId} data={data}
        bankingBase={bankingBase} verb="to" />
      <div className="space-y-1.5">
        <Label htmlFor="wd-amount">Amount (USDC)</Label>
        <div className="flex gap-2">
          <Input id="wd-amount" inputMode="decimal" placeholder="500" value={everything ? (worth / 100).toFixed(2) : amount}
            onChange={(e) => setAmount(e.target.value)} disabled={everything} />
          <Button type="button" variant={everything ? "default" : "outline"} onClick={() => setEverything((v) => !v)}>Everything</Button>
        </div>
        <p className="text-xs text-muted-foreground">Your position is worth {usdc(worth)}. Shares are redeemed at the pool&apos;s value when the withdrawal is paid.</p>
      </div>
      <ul className="space-y-1 rounded-md bg-muted/60 p-3 text-xs text-muted-foreground">
        <li className="flex gap-1.5"><Info className="mt-0.5 size-3.5 shrink-0" />
          {t.noticeHours ? `${t.noticeHours}-hour notice period: paid once it ends.` : "No notice period: paid at once when the pool has liquid USDC."}</li>
        <li className={cn("flex gap-1.5", asked >= t.approvalOverCents && "font-medium text-foreground")}><Info className="mt-0.5 size-3.5 shrink-0" />
          {usdc(t.approvalOverCents)} or more is checked by a reviewer{asked >= t.dualOverCents ? " (two reviewers at this amount)" : ""}.</li>
        <li className="flex gap-1.5"><Info className="mt-0.5 size-3.5 shrink-0" />
          {usdc(data.pool.liquidCents)} is liquid now; larger requests wait in line until capital comes back.</li>
      </ul>
      <Button type="submit" variant="outline" className="w-full" disabled={busy || (!everything && !amount) || (route === "linked_wallet" && !walletId)}>
        {busy ? <Loader2 className="animate-spin" /> : <ArrowUpFromLine />} Request withdrawal
      </Button>
    </form>
  );
}

function OpenWithdrawal({ w, onChanged }: { w: PoolWithdrawal; onChanged: () => void }) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState(false);
  const cancel = async () => {
    setBusy(true);
    const res = await apiCall(`/api/crypto-pools/withdrawals/${w.id}/cancel`);
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Not cancelled", description: errorText(res?.data) });
    toast({ title: "Withdrawal cancelled" });
    onChanged();
  };
  return (
    <div className="space-y-4">
      <p className="text-sm">You have a withdrawal of <span className="font-semibold">{w.all ? `everything (about ${usdc(w.estimateCents)})` : usdc(w.estimateCents)}</span> waiting.
        A pool allows one open withdrawal at a time.</p>
      <StepTrack steps={withdrawalSteps(w)} />
      <Button variant="outline" size="sm" disabled={busy} onClick={() => void cancel()}>
        {busy && <Loader2 className="animate-spin" />} Cancel this withdrawal
      </Button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ progress, history
function depositSteps(d: PoolDeposit): Step[] {
  const credited = d.status === "credited";
  return [
    { label: "Sent", state: "done", hint: d.wallet?.label },
    { label: "Confirming", state: credited ? "done" : d.status === "failed" ? "failed" : "active",
      hint: `${Math.min(d.confirmations, d.confirmationsRequired)}/${d.confirmationsRequired}` },
    { label: "Shares issued", state: credited ? "done" : d.status === "failed" ? "failed" : "todo" },
  ];
}

export function withdrawalSteps(w: PoolWithdrawal): Step[] {
  const after = ["queued", "paying", "sending", "completed"];
  const paid = ["sending", "completed"].includes(w.status);
  const steps: Step[] = [{ label: "Requested", state: "done", hint: formatDate(w.requestedAt) }];
  if (w.approvalId) {
    steps.push({ label: "Approval", state: after.includes(w.status) ? "done" : w.status === "pending_approval" ? "active" : "failed",
      hint: w.status === "rejected" ? "declined" : w.status === "expired" ? "expired" : undefined });
  }
  const due = new Date(w.processAfter).getTime() > Date.now();
  steps.push({ label: "Queue", state: paid ? "done" : w.status === "queued" || w.status === "paying" ? "active" : "todo",
    hint: w.status !== "queued" ? undefined : w.waitingReason === "liquidity" ? "waiting for liquidity" : due ? `notice until ${formatDate(w.processAfter)}` : "next in line" });
  steps.push({ label: "Paid", state: paid ? "done" : "todo", hint: w.paidCents ? usdc(w.paidCents) : undefined });
  if (w.destination === "linked_wallet") {
    steps.push({ label: "Arrived", state: w.status === "completed" ? "done" : w.status === "sending" ? "active" : "todo",
      hint: w.status === "sending" ? `${w.confirmations ?? 0} confirmations` : undefined });
  }
  return steps;
}

function InProgress({ data }: { data: Detail }) {
  const deps = data.activity.deposits.filter((d) => IN_FLIGHT_DEPOSIT.includes(d.status));
  const wds = data.activity.withdrawals.filter((w) => OPEN_WITHDRAWAL.includes(w.status));
  if (!deps.length && !wds.length) return null;
  return (
    <section className="panel p-5">
      <h3 className="font-semibold">In progress</h3>
      <ul className="mt-3 space-y-4">
        {deps.map((d) => (
          <li key={d.id} className="space-y-2">
            <p className="flex flex-wrap items-center gap-2 text-sm">Deposit of <span className="font-semibold">{usdc(d.amountCents)}</span> <SimTx hash={d.txHash} /></p>
            <StepTrack steps={depositSteps(d)} />
          </li>
        ))}
        {wds.map((w) => (
          <li key={w.id} className="space-y-2">
            <p className="flex flex-wrap items-center gap-2 text-sm">Withdrawal of <span className="font-semibold">{w.paidCents ? usdc(w.paidCents) : usdc(w.estimateCents)}</span>
              {w.txHash && <SimTx hash={w.txHash} />}</p>
            <StepTrack steps={withdrawalSteps(w)} />
          </li>
        ))}
      </ul>
    </section>
  );
}

type Row = { key: string; at: string; what: string; detail: React.ReactNode; amount: number; status: { label: string; variant: "success" | "warning" | "destructive" | "secondary" | "default" } };

function History({ data }: { data: Detail }) {
  const rows: Row[] = [
    ...data.activity.deposits.map((d) => ({ key: `d${d.id}`, at: d.submittedAt, what: "Deposit", amount: d.amountCents,
      status: DEPOSIT_LABEL[d.status], detail: <>{ROUTE_LABEL[d.source]}{d.wallet ? ` · ${d.wallet.label}` : ""} {d.txHash && <SimTx hash={d.txHash} />}{d.reason && <span className="block text-destructive">{d.reason}</span>}</> })),
    ...data.activity.withdrawals.map((w) => ({ key: `w${w.id}`, at: w.requestedAt, what: "Withdrawal", amount: -(w.paidCents ?? w.estimateCents),
      status: WITHDRAWAL_LABEL[w.status], detail: <>{ROUTE_LABEL[w.destination]}{w.wallet ? ` · ${w.wallet.label}` : ""}{w.all ? " · everything" : ""} {w.txHash && <SimTx hash={w.txHash} />}{w.declineNote && <span className="block">Reviewer: {w.declineNote}</span>}</> })),
    ...data.activity.payouts.map((p) => ({ key: `p${p.payoutId}`, at: p.at, what: `${p.period} payout`, amount: p.amountCents,
      status: { label: p.reinvested ? "Reinvested" : "Paid", variant: "success" as const }, detail: p.reinvested ? "Bought new shares" : "To your USDC balance" })),
  ].sort((a, b) => b.at.localeCompare(a.at));
  return (
    <section className="panel p-0">
      <div className="border-b px-5 py-4"><h3 className="font-semibold">Your activity in this pool</h3></div>
      {rows.length === 0 ? <p className="px-5 py-10 text-center text-sm text-muted-foreground">Nothing yet. Your deposits, withdrawals and payouts will show here.</p> : (
        <ul className="divide-y">
          {rows.map((r) => (
            <li key={r.key} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
              <div className="min-w-0">
                <p className="font-medium">{r.what} <Badge variant={r.status.variant} className="ml-1">{r.status.label}</Badge></p>
                <p className="mt-0.5 text-xs text-muted-foreground">{formatDate(r.at)} · {r.detail}</p>
              </div>
              <span className={cn("tabular-nums", r.amount < 0 ? "" : "text-success")}>{r.amount > 0 ? "+" : ""}{usdc(r.amount)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
