"use client";
import * as React from "react";
import Link from "next/link";
import { CheckCircle2, Loader2, Pause, Play, RefreshCw, Send, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { Loading } from "@/components/marketplace/common";
import { apiCall } from "@/lib/api";
import { toCents } from "@/lib/capital";
import { usePermissions } from "@/lib/compliance";
import {
  PAYOUT_LABEL, WITHDRAWAL_LABEL, usdc, usePolling, usePoolsAdmin,
  type AdminPool, type Allocation, type PayoutPreview,
} from "@/lib/crypto-pools";
import { errorText } from "@/lib/marketplace";
import { cn, formatDate } from "@/lib/utils";
import { SummaryBar } from "@/components/shared/summary-bar";
import { PoolsFrame } from "./common";

/** Operators: each pool's books, capital deployed and returned, payouts declared, the withdrawal queue and holders.
 *  Large withdrawals and every payout are decided in Compliance → Approvals, by someone other than who asked. */
export function PoolsAdmin() {
  const { data, loaded, refresh } = usePoolsAdmin();
  const { can } = usePermissions();
  const { toast } = useToast();
  const [busy, setBusy] = React.useState(false);
  const paying = !!data?.pools.some((p) => p.payoutRecords.some((r) => r.status === "paying")
    || p.queue.some((w) => w.status === "paying"));
  usePolling(paying, refresh);
  const runNow = async () => {
    setBusy(true);
    const res = await apiCall("/api/crypto-pools/admin/run");
    setBusy(false);
    if (!res || res.status >= 400) return toast({ title: "Couldn't run", description: errorText(res?.data) });
    toast({ title: "Confirmations, queues and interrupted steps are up to date", variant: "success" });
    refresh();
  };
  return (
    <PoolsFrame title="Crypto pools: operations"
      description="Deploy pool capital into its programs and record what comes back, declare payouts from realised income, and watch the withdrawal queue. Every movement is a simulated ledger entry."
      actions={can("finance.configure") ? <Button size="sm" variant="outline" disabled={busy} onClick={() => void runNow()}>
        {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />} Run jobs now</Button> : undefined}>
      {!loaded ? <Loading /> : !data ? (
        <p className="py-10 text-center text-sm text-muted-foreground">You need the compliance.view permission to see pool operations.</p>
      ) : (
        <div className="space-y-5">
          <section className="grid gap-2 sm:grid-cols-3">
            {data.checks.map((c) => (
              <div key={c.key} className={cn("rounded-xl border p-3 text-sm", c.ok ? "border-success/30" : "border-destructive/40 bg-destructive/5")}>
                <p className="flex items-center gap-1.5 font-medium">
                  {c.ok ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-destructive" />} {c.label}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">{c.detail}</p>
              </div>
            ))}
          </section>
          <p className="text-xs text-muted-foreground">
            {data.dualControl ? "Two-person rule is on: whoever declares a payout can't approve it, and nobody approves their own withdrawal."
              : "Two-person rule is OFF (FINANCE_DUAL_CONTROL=false, demo only): one person may request and approve."}{" "}
            Decide approvals in <Link href="/dashboard/compliance?tab=approvals" className="font-medium text-primary hover:underline">Compliance → Approvals</Link>.
          </p>
          <Tabs defaultValue={data.pools[0]?.slug}>
            <TabsList className="mb-4">
              {data.pools.map((p) => <TabsTrigger key={p.slug} value={p.slug}>{p.name}</TabsTrigger>)}
            </TabsList>
            {data.pools.map((p) => (
              <TabsContent key={p.slug} value={p.slug}><PoolOps pool={p} canAct={can("finance.configure")} onChanged={refresh} /></TabsContent>
            ))}
          </Tabs>
        </div>
      )}
    </PoolsFrame>
  );
}

function useAct(onDone: () => void) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState<string | null>(null);
  const act = async <T,>(key: string, path: string, body: unknown, success: string): Promise<T | null> => {
    setBusy(key);
    const res = await apiCall<T>(path, body);
    setBusy(null);
    if (!res || res.status >= 400) {
      toast({ title: "Not done", description: errorText(res?.data) });
      return null;
    }
    toast({ title: success, variant: "success" });
    onDone();
    return res.data;
  };
  return { busy, act };
}

function PoolOps({ pool, canAct, onChanged }: { pool: AdminPool; canAct: boolean; onChanged: () => void }) {
  const { busy, act } = useAct(onChanged);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-1.5">
          <Badge variant={pool.status === "open" ? "success" : "secondary"}>{pool.status === "open" ? "Taking deposits" : "Deposits paused"}</Badge>
          <Badge variant="secondary">{pool.terms.noticeHours ? `${pool.terms.noticeHours}h notice` : "No notice"}</Badge>
          <Badge variant="secondary">Approval from {usdc(pool.terms.approvalOverCents)} · two from {usdc(pool.terms.dualOverCents)}</Badge>
        </div>
        {canAct && (
          <Button size="sm" variant="outline" disabled={busy === "status"}
            onClick={() => void act("status", `/api/crypto-pools/admin/${pool.slug}/status`, { status: pool.status === "open" ? "paused" : "open" },
              pool.status === "open" ? "Deposits paused" : "Deposits reopened")}>
            {pool.status === "open" ? <><Pause /> Pause deposits</> : <><Play /> Reopen deposits</>}
          </Button>
        )}
      </div>
      <SummaryBar items={[
        { label: "Pool value (NAV)", value: usdc(pool.navCents), hint: `${usdc(pool.sharePriceCents).replace(" USDC", "")}/share · ${pool.investors} holders` },
        { label: "Cash", value: usdc(pool.cashCents), hint: `${usdc(pool.liquidCents)} liquid` },
        { label: "Deployed", value: usdc(pool.deployedCents), hint: `${pool.allocations.filter((a) => a.status === "deployed").length} open allocations` },
        { label: "Realised income", value: usdc(pool.incomeCents), hint: `${usdc(pool.lossesCents)} losses` },
        { label: "Undistributed", value: usdc(pool.undistributedCents), tone: pool.undistributedCents < 0 ? "destructive" : "default",
          hint: pool.withdrawnIncomeCents > 0 ? `${usdc(pool.withdrawnIncomeCents)} of income left with withdrawals`
            : pool.withdrawnIncomeCents < 0 ? `${usdc(-pool.withdrawnIncomeCents)} of losses left with withdrawals`
            : `${usdc(pool.distributedCents)} declared · ${usdc(pool.payableCents)} owed` },
      ]} />
      <div className="grid gap-5 xl:grid-cols-2">
        <Allocations pool={pool} canAct={canAct} onChanged={onChanged} />
        <Payouts pool={pool} canAct={canAct} onChanged={onChanged} />
      </div>
      <Queue pool={pool} />
      <section className="panel p-0">
        <div className="border-b px-5 py-3"><h3 className="font-semibold">Holders</h3></div>
        {pool.holders.length === 0 ? <p className="px-5 py-6 text-sm text-muted-foreground">No holders yet.</p> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs text-muted-foreground"><tr><th className="px-5 py-2">Investor</th><th className="px-5 py-2 text-right">Shares</th><th className="px-5 py-2 text-right">Value</th></tr></thead>
            <tbody className="divide-y">{pool.holders.map((h) => (
              <tr key={h.userId}><td className="px-5 py-2">{h.email}</td>
                <td className="px-5 py-2 text-right tabular-nums">{h.shares.toLocaleString("en-US", { maximumFractionDigits: 2 })}</td>
                <td className="px-5 py-2 text-right tabular-nums">{usdc(h.valueCents)}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}

function Allocations({ pool, canAct, onChanged }: { pool: AdminPool; canAct: boolean; onChanged: () => void }) {
  const { busy, act } = useAct(onChanged);
  const [program, setProgram] = React.useState(pool.programs[0]?.key ?? "");
  const [amount, setAmount] = React.useState("");
  const [note, setNote] = React.useState("");
  const [returned, setReturned] = React.useState<Record<string, string>>({});
  const deploy = async (e: React.FormEvent) => {
    e.preventDefault();
    const cents = toCents(amount);
    if (cents == null) return;
    if (await act("deploy", `/api/crypto-pools/admin/${pool.slug}/allocations`, { amountCents: cents, program, note }, "Capital deployed (simulated)")) {
      setAmount("");
      setNote("");
    }
  };
  const settle = async (a: Allocation) => {
    const cents = toCents(returned[a.id] ?? "");
    if (cents == null) return;
    await act(`settle:${a.id}`, `/api/crypto-pools/admin/allocations/${a.id}/settle`, { returnedCents: cents },
      cents >= a.principalCents ? `Returned with ${usdc(cents - a.principalCents)} income` : `Returned with a ${usdc(a.principalCents - cents)} loss`);
  };
  return (
    <section className="panel p-5">
      <h3 className="font-semibold">Capital in programs</h3>
      <p className="mt-0.5 text-xs text-muted-foreground">Deploy liquid USDC, then record what came back. Above the principal is realised income; below it, a loss every holder shares.</p>
      {canAct && (
        <form className="mt-4 grid gap-2 sm:grid-cols-[1fr_8rem_auto]" onSubmit={deploy}>
          <Select aria-label="Program" value={program} onChange={(e) => setProgram(e.target.value)}>
            {pool.programs.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </Select>
          <Input aria-label="Amount to deploy (USDC)" inputMode="decimal" placeholder="Amount" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Button type="submit" disabled={busy === "deploy" || !amount}>{busy === "deploy" && <Loader2 className="animate-spin" />} Deploy</Button>
          <Input aria-label="Note" className="sm:col-span-3" placeholder="Note (optional), e.g. November early-payment batch" value={note} onChange={(e) => setNote(e.target.value)} />
        </form>
      )}
      {pool.allocations.length === 0 ? <p className="mt-4 text-sm text-muted-foreground">Nothing deployed yet.</p> : (
        <ul className="mt-4 divide-y text-sm">
          {pool.allocations.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div className="min-w-0">
                <p className="font-medium">{usdc(a.principalCents)} · {a.programLabel}</p>
                <p className="text-xs text-muted-foreground">{formatDate(a.createdAt)}{a.note ? ` · ${a.note}` : ""}
                  {a.status === "settled" && ` · returned ${usdc(a.returnedCents)}${a.incomeCents ? `, +${usdc(a.incomeCents)} income` : ""}${a.lossCents ? `, ${usdc(a.lossCents)} loss` : ""}`}</p>
              </div>
              {a.status === "deployed" && canAct ? (
                <div className="flex gap-1.5">
                  <Input aria-label="Amount returned (USDC)" className="h-8 w-28" inputMode="decimal" placeholder="Returned"
                    value={returned[a.id] ?? ""} onChange={(e) => setReturned((r) => ({ ...r, [a.id]: e.target.value }))} />
                  <Button size="sm" variant="outline" disabled={busy === `settle:${a.id}` || !returned[a.id]} onClick={() => void settle(a)}>Record return</Button>
                </div>
              ) : <Badge variant={a.status === "settled" ? "success" : a.status === "failed" ? "destructive" : "warning"}>{a.status}</Badge>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Payouts({ pool, canAct, onChanged }: { pool: AdminPool; canAct: boolean; onChanged: () => void }) {
  const { busy, act } = useAct(onChanged);
  const { toast } = useToast();
  const [amount, setAmount] = React.useState("");
  const [period, setPeriod] = React.useState(() => new Date().toLocaleString("en-US", { month: "long", year: "numeric" }));
  const [preview, setPreview] = React.useState<PayoutPreview | null>(null);
  const live = pool.payoutRecords.find((r) => ["declaring", "pending_approval", "paying"].includes(r.status));
  const check = async () => {
    const cents = toCents(amount);
    if (cents == null) return;
    const res = await apiCall<PayoutPreview>(`/api/crypto-pools/admin/${pool.slug}/payouts/preview`, { amountCents: cents });
    if (!res || res.status >= 400) return toast({ title: "Couldn't preview", description: errorText(res?.data) });
    setPreview(res.data);
  };
  const declare = async () => {
    const cents = toCents(amount);
    if (cents == null) return;
    if (await act("declare", `/api/crypto-pools/admin/${pool.slug}/payouts`, { amountCents: cents, period }, "Payout declared: waiting for approval")) {
      setAmount("");
      setPreview(null);
    }
  };
  return (
    <section className="panel p-5">
      <h3 className="font-semibold">Investor payouts</h3>
      <p className="mt-0.5 text-xs text-muted-foreground">
        From realised income only ({usdc(Math.max(0, pool.undistributedCents))} available). Holders at the moment of declaring are paid pro rata to
        their shares; the amount is set aside at once and paid after approval.
      </p>
      {canAct && !live && (
        <div className="mt-4 space-y-2">
          <div className="grid gap-2 sm:grid-cols-[8rem_1fr_auto_auto]">
            <Input aria-label="Payout amount (USDC)" inputMode="decimal" placeholder="Amount" value={amount}
              onChange={(e) => { setAmount(e.target.value); setPreview(null); }} />
            <Input aria-label="Period" placeholder="Period, e.g. November 2026" value={period} onChange={(e) => setPeriod(e.target.value)} />
            <Button variant="outline" disabled={!amount} onClick={() => void check()}>Preview</Button>
            <Button disabled={busy === "declare" || !preview || preview.problems.length > 0} onClick={() => void declare()}>
              {busy === "declare" ? <Loader2 className="animate-spin" /> : <Send />} Declare</Button>
          </div>
          {preview && (
            <div className={cn("rounded-md p-3 text-xs", preview.problems.length ? "bg-destructive/10" : "bg-muted")}>
              {preview.problems.length ? (
                <ul className="list-disc space-y-0.5 pl-4 text-destructive">{preview.problems.map((p) => <li key={p}>{p}</li>)}</ul>
              ) : (
                <p>{usdc(preview.amountCents)} to {preview.holders} holder{preview.holders === 1 ? "" : "s"}: from {usdc(preview.smallestCents)} to {usdc(preview.largestCents)} each
                  ({(preview.perShareCents / 100).toFixed(6)} USDC per share). Pool value drops from {usdc(preview.navCents)} to {usdc(preview.navCents - preview.amountCents)} when declared.</p>
              )}
            </div>
          )}
        </div>
      )}
      {live && (
        <p className="mt-4 rounded-md bg-warning/10 p-3 text-xs">
          The {live.period} payout of {usdc(live.totalCents)} is {PAYOUT_LABEL[live.status].label.toLowerCase()}.{" "}
          {live.status === "pending_approval" && <Link href="/dashboard/compliance?tab=approvals" className="font-medium text-primary hover:underline">Decide it in Compliance → Approvals</Link>}
        </p>
      )}
      {pool.payoutRecords.length > 0 && (
        <ul className="mt-4 divide-y text-sm">
          {pool.payoutRecords.map((r) => (
            <li key={r.id} className="py-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">{r.period} · {usdc(r.totalCents)}</p>
                <Badge variant={PAYOUT_LABEL[r.status].variant}>{PAYOUT_LABEL[r.status].label}</Badge>
              </div>
              <p className="text-xs text-muted-foreground">
                {r.allocations.length} holder{r.allocations.length === 1 ? "" : "s"}
                {r.allocations.some((a) => a.preference === "reinvest") && ` (${r.allocations.filter((a) => a.preference === "reinvest").length} reinvesting)`}
                {" · declared by "}{r.requestedBy.email || "staff"}{r.approvedBy?.length ? ` · approved by ${r.approvedBy.join(", ")}` : ""}
                {r.reason ? ` · ${r.reason}` : ""}
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Queue({ pool }: { pool: AdminPool }) {
  const rows = [...pool.queue, ...pool.recentWithdrawals];
  return (
    <section className="panel p-0">
      <div className="flex items-center justify-between border-b px-5 py-3">
        <h3 className="font-semibold">Withdrawals</h3>
        <span className="text-xs text-muted-foreground">{pool.pendingWithdrawals.count} open · {usdc(pool.pendingWithdrawals.cents)}</span>
      </div>
      {rows.length === 0 ? <p className="px-5 py-6 text-sm text-muted-foreground">No withdrawals yet.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted-foreground">
              <tr><th className="px-5 py-2">Investor</th><th className="px-5 py-2">Amount</th><th className="px-5 py-2">Status</th><th className="px-5 py-2">Requested</th><th className="px-5 py-2">Detail</th></tr>
            </thead>
            <tbody className="divide-y">{rows.map((w) => (
              <tr key={w.id}>
                <td className="px-5 py-2">{w.email}</td>
                <td className="px-5 py-2 tabular-nums">{usdc(w.paidCents ?? w.estimateCents)}{w.all ? " (all)" : ""}</td>
                <td className="px-5 py-2"><Badge variant={WITHDRAWAL_LABEL[w.status].variant}>{WITHDRAWAL_LABEL[w.status].label}</Badge></td>
                <td className="px-5 py-2 text-xs">{formatDate(w.requestedAt)}</td>
                <td className="px-5 py-2 text-xs text-muted-foreground">
                  {w.status === "queued" && (w.waitingReason === "liquidity" ? "Waiting for liquidity" : new Date(w.processAfter) > new Date() ? `Notice ends ${formatDate(w.processAfter)}` : "Next in line")}
                  {w.status === "pending_approval" && <Link href="/dashboard/compliance?tab=approvals" className="text-primary hover:underline">Open approval</Link>}
                  {w.destination === "linked_wallet" && w.wallet ? ` · to ${w.wallet.label}` : ""}
                  {w.declineNote ? ` · ${w.declineNote}` : ""}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}
