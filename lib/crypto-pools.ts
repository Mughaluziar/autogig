"use client";
/**
 * Crypto investment pools (simulated USDC). Shapes mirror backend/app/routers/crypto_pools.py; money is integer cents
 * (1 USDC = 100). SIMULATED SETTLEMENT: no USDC is held or moved and no chain is contacted. Transaction hashes and
 * confirmations are simulated and must always be labelled that way.
 */
import * as React from "react";
import { useApi } from "@/lib/marketplace";

export type PoolStatus = "open" | "paused";
export type Route = "usdc_balance" | "linked_wallet";
export type PayoutPreference = "usdc_balance" | "reinvest";

export type PoolTerms = {
  minDepositCents: number; maxDepositCents: number; noticeHours: number; approvalOverCents: number;
  dualOverCents: number; payoutFrequency: string; confirmations: number;
};

export type PoolSummary = {
  slug: string; name: string; asset: "USDC"; network: string; summary: string;
  programs: { key: string; label: string }[]; risk: "moderate" | "higher"; risks: string[]; status: PoolStatus;
  terms: PoolTerms;
  navCents: number; cashCents: number; deployedCents: number; payableCents: number; liquidCents: number;
  capitalCents: number; incomeCents: number; lossesCents: number; distributedCents: number;
  /** Holders' share of undistributed income (or, negative, of net losses) that left with their withdrawals. */
  withdrawnIncomeCents: number;
  /** Realised income, net of losses, still belonging to today's holders and not yet declared: the payout limit. */
  undistributedCents: number;
  totalShares: number; sharePriceCents: number; investors: number;
  pendingWithdrawals: { count: number; cents: number };
  /** Past simulated payouts: what was paid, never a forecast. */
  payouts: { id: string; period: string; totalCents: number; holders: number; paidAt: string | null }[];
  settlement: "simulated";
};

export type PoolPosition = {
  pool: string; shares: number; valueCents: number; depositedCents: number; withdrawnCents: number;
  payoutsCents: number; reinvestedCents: number; gainCents: number; payoutPreference: PayoutPreference;
  termsAcceptedAt: string | null; openWithdrawalId: string | null; settlement: "simulated";
};

export type LinkedWallet = { id: string; label: string; address: string; network: string };

export type DepositStatus = "confirming" | "crediting" | "credited" | "failed";
export type PoolDeposit = {
  id: string; pool: string; amountCents: number; source: Route; wallet: LinkedWallet | null; status: DepositStatus;
  confirmations: number; confirmationsRequired: number; submittedAt: string; creditedAt?: string;
  txHash: string | null; sharesMinted?: number; reason?: string; createdAt: string;
};

export type WithdrawalStatus = "pending_approval" | "queued" | "paying" | "sending" | "completed" | "rejected" | "expired"
  | "cancelled" | "failed";
export type PoolWithdrawal = {
  id: string; pool: string; amountCents: number | null; all: boolean; estimateCents: number; destination: Route;
  wallet: LinkedWallet | null; status: WithdrawalStatus; requestedAt: string; processAfter: string;
  approvalId?: string; waitingReason?: "liquidity" | null; paidCents?: number; paidAt?: string; sentAt?: string;
  completedAt?: string; confirmations?: number; txHash?: string; declineNote?: string; reason?: string; createdAt: string;
};

export type PayoutReceived = {
  payoutId: string; pool: string; period: string; amountCents: number; reinvested: boolean; at: string; seq: number;
};
export type PoolActivity = { deposits: PoolDeposit[]; withdrawals: PoolWithdrawal[]; payouts: PayoutReceived[] };

type InvestorContext = {
  reasons: string[]; kycStatus: string; balances: { usdcCents: number }; wallets: LinkedWallet[];
  confirmationSeconds: number; asset: "USDC"; network: string; settlement: "simulated";
};
export type PoolsOverview = InvestorContext & { pools: PoolSummary[]; positions: PoolPosition[] };
export type PoolDetail = InvestorContext & { pool: PoolSummary; position: PoolPosition; activity: PoolActivity };

// ------------------------------------------------------------------------------------------------------ operators
export type Allocation = {
  id: string; pool: string; program: string; programLabel: string; principalCents: number;
  status: "deploying" | "deployed" | "settling" | "settled" | "failed"; note: string; returnedCents?: number;
  incomeCents?: number; lossCents?: number; deployedAt?: string; settledAt?: string; createdAt: string;
  deployedBy: { id: string; email: string };
};
export type PayoutRecord = {
  id: string; pool: string; period: string; note: string; totalCents: number;
  status: "declaring" | "pending_approval" | "paying" | "paid" | "cancelled"; approvalId?: string;
  allocations: { userId: string; units: number; amountCents: number; preference: PayoutPreference; paid: boolean;
    reinvested?: boolean }[];
  requestedBy: { id: string; email: string }; approvedBy?: string[]; declaredAt?: string; paidAt?: string;
  reason?: string; createdAt: string;
};
export type AdminPool = PoolSummary & {
  allocations: Allocation[];
  queue: (PoolWithdrawal & { userId: string; email: string })[];
  recentWithdrawals: (PoolWithdrawal & { userId: string; email: string })[];
  payoutRecords: PayoutRecord[];
  holders: { userId: string; email: string; shares: number; valueCents: number }[];
};
export type AdminOverview = {
  pools: AdminPool[]; checks: { key: string; label: string; ok: boolean; detail: string }[]; dualControl: boolean;
  settlement: "simulated";
};
export type PayoutPreview = {
  amountCents: number; holders: number; undistributedCents: number; liquidCents: number; navCents: number;
  perShareCents: number; largestCents: number; smallestCents: number; problems: string[];
};

// ------------------------------------------------------------------------------------------------------- hooks
export const usePoolsOverview = () => useApi<PoolsOverview>("/api/crypto-pools");
export const usePoolDetail = (slug: string) => useApi<PoolDetail>(`/api/crypto-pools/${encodeURIComponent(slug)}`);
export const usePoolsAdmin = () => useApi<AdminOverview>("/api/crypto-pools/admin/overview");

/** Re-fetch every `ms` while `active` (simulated confirmations, a payout being paid). */
export function usePolling(active: boolean, refresh: () => void, ms = 2_000) {
  React.useEffect(() => {
    if (!active) return;
    const t = window.setInterval(refresh, ms);
    return () => window.clearInterval(t);
  }, [active, refresh, ms]);
}

// ------------------------------------------------------------------------------------------------------ format
/** USDC amounts: 1 USDC = 100 cents, shown with two decimals and the asset name. */
export const usdc = (cents: number | null | undefined) =>
  `${((cents ?? 0) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} USDC`;

export const shortHash = (hash: string | null | undefined) => (hash ? `${hash.slice(0, 10)}…${hash.slice(-6)}` : "");

export const RISK_LABEL: Record<PoolSummary["risk"], { label: string; variant: "default" | "warning" }> = {
  moderate: { label: "Moderate risk", variant: "default" },
  higher: { label: "Higher risk", variant: "warning" },
};

type Tone = "success" | "warning" | "destructive" | "secondary" | "default";
export const DEPOSIT_LABEL: Record<DepositStatus, { label: string; variant: Tone }> = {
  confirming: { label: "Confirming", variant: "warning" },
  crediting: { label: "Crediting", variant: "warning" },
  credited: { label: "Credited", variant: "success" },
  failed: { label: "Failed", variant: "destructive" },
};
export const WITHDRAWAL_LABEL: Record<WithdrawalStatus, { label: string; variant: Tone }> = {
  pending_approval: { label: "Waiting for approval", variant: "warning" },
  queued: { label: "In the queue", variant: "default" },
  paying: { label: "Paying", variant: "warning" },
  sending: { label: "Sending", variant: "warning" },
  completed: { label: "Paid", variant: "success" },
  rejected: { label: "Declined", variant: "destructive" },
  expired: { label: "Expired", variant: "secondary" },
  cancelled: { label: "Cancelled", variant: "secondary" },
  failed: { label: "Failed", variant: "destructive" },
};
export const PAYOUT_LABEL: Record<PayoutRecord["status"], { label: string; variant: Tone }> = {
  declaring: { label: "Declaring", variant: "warning" },
  pending_approval: { label: "Waiting for approval", variant: "warning" },
  paying: { label: "Paying", variant: "warning" },
  paid: { label: "Paid", variant: "success" },
  cancelled: { label: "Withdrawn", variant: "secondary" },
};
export const ROUTE_LABEL: Record<Route, string> = { usdc_balance: "Autopilot USDC balance", linked_wallet: "Linked wallet" };
