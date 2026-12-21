"use client";
/**
 * Verification center (identity, background, credit, bank account, income).
 * Shapes mirror backend/app/routers/verification.py. SIMULATED provider until partner APIs are approved.
 */
import * as React from "react";
import { API_URL, apiGet, shareInFlight } from "@/lib/api";

export type CheckType = "identity" | "background" | "credit" | "bank_account" | "income";
export type CheckStatus = "pending" | "in_review" | "passed" | "failed" | "needs_info" | "expired" | "cancelled";

export type VerificationCheck = {
  id: string; type: CheckType; status: CheckStatus; method: string; provider: string;
  input: Record<string, string | number>; result: Record<string, unknown> & { reasons?: string[] };
  expiresAt: string | null; submittedAt: string; completedAt?: string; createdAt: string;
  review?: { by: string; at: string; note: string; decision: string };
};

export type VerificationState = {
  level: 0 | 1 | 2 | 3;
  levels: { level: number; label: string; unlocks: string[] }[];
  identityOk: boolean; legacyIdentity: boolean; bankOk: boolean; incomeOk: boolean; backgroundOk: boolean;
  checks: Record<"identity" | "background" | "credit" | "income", VerificationCheck | null>;
  bankAccounts: { id: string; nickname: string; last4: string; holder: string; status: string; check: VerificationCheck | null }[];
  disclosures: Record<"background" | "credit", { version: string; title: string }>;
  simulated: true;
};

export type Disclosure = { type: "background" | "credit"; version: string; title: string; text: string };

export const CHECK_STATUS: Record<CheckStatus, { label: string; variant: "success" | "warning" | "destructive" | "secondary" | "default" }> = {
  pending: { label: "Checking", variant: "warning" },
  in_review: { label: "With a reviewer", variant: "warning" },
  passed: { label: "Verified", variant: "success" },
  failed: { label: "Not verified", variant: "destructive" },
  needs_info: { label: "More information needed", variant: "warning" },
  expired: { label: "Expired · verify again", variant: "warning" },
  cancelled: { label: "Cancelled", variant: "secondary" },
};

export function useVerification() {
  const [tick, setTick] = React.useState(0);
  const [state, setState] = React.useState<{ data: VerificationState | null; loaded: boolean }>({ data: null, loaded: !API_URL });
  React.useEffect(() => {
    if (!API_URL) return;
    let cancelled = false;
    void shareInFlight("/api/verification", () => apiGet<VerificationState>("/api/verification")).then((data) => {
      if (!cancelled) setState({ data, loaded: true });
    });
    return () => { cancelled = true; };
  }, [tick]);
  const refresh = React.useCallback(() => setTick((t) => t + 1), []);
  return { ...state, refresh };
}

/** What a gated money action still needs (backend/app/verification/gates.py). */
export type VerificationRequirement = "identity" | "bank_account" | "income" | "background" | "credit";
export type IdentityStatus = "none" | "pending" | "in_review" | "failed" | "needs_info" | "expired" | "verified";

/**
 * The machine-readable part of a refusal from credit, early pay, cards, member transfers, bank and investor withdrawals:
 * `{detail, code: "verification_required", requires, levelNeeded, level, identityStatus, message}`.
 * `GET /api/credit/status` and `/overview.eligibility` carry the same object as `verification`.
 */
export type VerificationRefusal = {
  detail?: string; code: "verification_required"; requires: VerificationRequirement[]; levelNeeded: number; level: number;
  identityStatus: IdentityStatus; identityExpiresAt?: string | null; message: string;
};

export function asVerificationRefusal(data: unknown): VerificationRefusal | null {
  const d = data as Partial<VerificationRefusal> | null | undefined;
  if (!d || typeof d !== "object" || d.code !== "verification_required") return null;
  return {
    ...d, code: "verification_required", requires: Array.isArray(d.requires) ? d.requires : ["identity"],
    levelNeeded: Number(d.levelNeeded ?? 1), level: Number(d.level ?? 0), identityStatus: d.identityStatus ?? "none",
    message: d.message || (typeof d.detail === "string" ? d.detail : "") || "Verify your account to continue.",
  };
}

/** The verification refusal inside an apiCall() result, or null for any other outcome (success, other errors, offline). */
export function verificationRequired(res: { status: number; data: unknown } | null): VerificationRefusal | null {
  if (!res || res.status < 400) return null;
  return asVerificationRefusal(res.data);
}

/** An identity check that passed once and lapsed reads as "expired", never as "never verified". */
export function identityExpired(state: Pick<VerificationState, "identityOk" | "checks"> | null | undefined): boolean {
  if (!state || state.identityOk) return false;
  const status = state.checks.identity?.status;
  return status === "expired" || status === "passed";
}

/** Whether the server's verification state now meets every requirement of a refusal (so the action can be retried). */
export function meetsRequirements(state: VerificationState, requires: VerificationRequirement[]): boolean {
  return requires.every((r) => r === "identity" ? state.identityOk
    : r === "bank_account" ? state.bankOk
    : r === "income" ? state.incomeOk
    : r === "background" ? state.backgroundOk
    : state.checks.credit?.status === "passed");
}

export const EXPIRED_TITLE = "Your verification expired — verify again";
