"use client";
/**
 * Compliance console (staff). Shapes mirror backend/app/routers/compliance.py. Every route is permission-checked on
 * the server; the browser only hides what the account can't use.
 */
import * as React from "react";
import { API_URL, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { RiskFactor } from "@/lib/capital";

export type Permission = "compliance.view" | "compliance.review" | "compliance.approve" | "finance.configure"
  | "audit.export" | "staff.manage";

/** What the signed-in account may do here (owners hold everything). */
export function usePermissions() {
  const { user } = useAuth();
  const held = new Set<string>(user?.owner ? ["compliance.view", "compliance.review", "compliance.approve",
    "finance.configure", "audit.export", "staff.manage"] : user?.permissions ?? []);
  return { can: (p: Permission) => held.has(p), userId: user?.id ?? "" };
}

/** GET with loading state and a refresh function. `path` null skips the request. */
export function useFetch<T>(path: string | null) {
  const [tick, setTick] = React.useState(0);
  const [state, setState] = React.useState<{ data: T | null; loading: boolean }>({ data: null, loading: !!path && !!API_URL });
  React.useEffect(() => {
    if (!path || !API_URL) return;
    let cancelled = false;
    setState((s) => ({ ...s, loading: true }));
    void apiGet<T>(path).then((data) => { if (!cancelled) setState({ data, loading: false }); });
    return () => { cancelled = true; };
  }, [path, tick]);
  const refresh = React.useCallback(() => setTick((t) => t + 1), []);
  return { ...state, refresh };
}

export type Severity = "low" | "medium" | "high" | "critical";
export type FlagSummary = { id: string; rule: string; severity: Severity; title: string };

export type Overview = {
  asOf: string; settlement: "simulated";
  verification: { byType: Record<string, Record<string, number>>; verifiedUsers: number; inReview: number; legacyPending: number };
  flags: { open: number; bySeverity: Partial<Record<Severity, number>>; byRule: Record<string, number> };
  approvals: { open: number; byKind: Record<string, number>; awaitingSecond: number; oldestHours: number | null; dualControl: boolean };
  disputes: { open: number; byKind: Record<string, number>; overdue: number };
  claims: { byStatus: Record<string, number> };
  advances: { byStatus: Record<string, number>; outstandingCents: number };
  protection: { fundCents: number; activeCovers: number; byTier: Record<string, number>; exposureCents: number };
  audit: { last24h: number };
  providers: Readiness & { operations: { byStatus: Record<string, number>; attention: number } };
  config: { version: number; activatedAt: string | null };
};

export type ApprovalKind = "advance" | "claim_payout" | "dispute_payout" | "fee_config" | "pool_withdrawal" | "pool_payout"
  | "income_bridge" | "assistance_grant" | "liquidity_allocation" | "sponsored_program";
export type Approval = {
  id: string; kind: ApprovalKind; status: "pending" | "approved" | "executed" | "failed" | "rejected" | "expired" | "cancelled";
  subject: { type: string; id: string; user_id: string | null }; summary: string; amountCents: number | null;
  required: 1 | 2; policyRequired: 1 | 2; dualControl: "on" | "off";
  decisions: { by: { id: string; email: string }; decision: "approve" | "reject"; note: string; at: string }[];
  requestedBy: { id: string; email: string; kind: string };
  risk: { score?: number; grade?: string; factors?: RiskFactor[]; flags?: FlagSummary[]; level?: number;
    overrides_platform_evidence?: boolean; tier?: string; kind?: string };
  context: Record<string, any>; expiresAt: string; createdAt: string; executionError?: string;
  approvalsGiven: number; awaitingSecond: boolean;
};

export type Flag = {
  id: string; rule: string; severity: Severity; title: string; status: "open" | "acknowledged" | "escalated" | "resolved" | "dismissed";
  userId: string | null; subject: { type: string; id: string }; detail: Record<string, unknown>; occurrences: number;
  firstSeen: string; lastSeen: string; createdAt: string;
  history?: { by: string; action: string; note: string; at: string }[];
  resolution?: { by: string; at: string; note: string; outcome: string };
};

export type StaffCheck = {
  id: string; userId: string; type: string; status: string; method: string; provider: string;
  input: Record<string, unknown>; result?: Record<string, unknown> & { reasons?: string[] };
  createdAt: string; legacy?: boolean; review?: { by: string; note: string; at: string };
};

export type StaffDispute = {
  id: string; userId: string; kind: "claim_decision" | "payout_amount" | "project"; status: string;
  claimId: string | null; coverageId: string; platform: string; orderTitle: string | null; tier?: string;
  reason: string; dueAt: string; createdAt: string; openedBy: string; assignedTo?: string; approvalId?: string;
  messages: { role: string; author: string; text: string; at: string }[];
  resolution?: { outcome: string; note: string; by: string; at: string; amount_cents?: number; paid_cents?: number } | null;
};

export type AuditEntry = {
  seq: number; at: string; actor: { id: string; email: string; kind: "user" | "staff" | "system" }; action: string;
  subject: { type: string; id: string; user_id: string | null }; detail: Record<string, unknown>; hash: string; prev_hash: string;
};

export type ChainResult = { ok: boolean; checked: number; lastSeq: number; firstBadSeq: number | null; problem: string | null; headHash?: string };

export type TierConfig = {
  label: string; min_bps: number; max_bps: number; max_cover_bps: number; max_cover_cents: number;
  term_days: number; waiting_days: number; perils: string[];
};
export type FinanceConfig = {
  protection: { high_risk_score: number; tiers: Record<"basic" | "full" | "high_risk", TierConfig> };
  advance: { grades: Record<"A" | "B" | "C" | "D", { advance_rate_bps: number; fee_bps: number }> };
  approvals: { advance_auto_max_cents: number; advance_dual_over_cents: number; claim_dual_over_cents: number; ttl_hours: number };
};
export type ConfigView = {
  active: { number: number; config: FinanceConfig; activated_at: string | null; reason: string };
  proposal: { id: string; status: string; reason: string; changes: { path: string; before: unknown; after: unknown }[];
    proposedBy: { id: string; email: string }; createdAt: string } | null;
  bounds: Record<string, [number, number] | Record<string, [number, number]>>;
  dualControl: boolean; provisional: boolean;
};

export type Readiness = {
  capabilities: { capability: string; provider: string; mode: "simulated" | "live" | "blocked";
    checks: { id: string; label: string; ok: boolean; detail: string }[] }[];
  approved: boolean; allSimulated: boolean;
};
export type Operation = {
  id: string; kind: "payout" | "collection"; amountCents: number; currency: string; userId: string | null;
  subject: { type: string; id: string }; destination: Record<string, unknown>; status: string; attempts: number;
  provider: string; providerRef: string | null; lastError: string; createdAt: string; memo: string;
};
export type Integrity = { ok: boolean; checks: { key: string; label: string; ok: boolean; detail: string }[]; seq: number; asOf: string };

export const SEVERITY_VARIANT: Record<Severity, "secondary" | "default" | "warning" | "destructive"> = {
  low: "secondary", medium: "default", high: "warning", critical: "destructive",
};

export const KIND_LABEL: Record<ApprovalKind, string> = {
  advance: "Early payment", claim_payout: "Claim payout", dispute_payout: "Dispute payout", fee_config: "Fee change",
  pool_withdrawal: "Pool withdrawal", pool_payout: "Investor payout", income_bridge: "Safety Net advance",
  assistance_grant: "Assistance grant", liquidity_allocation: "Liquidity draw", sponsored_program: "Sponsored program",
};

export const ago = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const mins = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60_000));
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  return hours < 48 ? `${hours}h ago` : `${Math.round(hours / 24)}d ago`;
};
