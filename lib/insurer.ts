"use client";
import * as React from "react";
import { apiCall } from "@/lib/api";
import { useProtectionGet } from "@/lib/protection";

/** Types and helpers for the insurance partner API (docs/insurance-partner-api.md). Values come from the API only. */
export const PARTNER = "/api/protection/partners";
export const INSURER = "/api/insurer";
export const ADMIN = "/api/insurer/admin";
export const PARTNER_NOTICE = "Simulated protection, not active insurance. AutoGig is not an insurer: nothing here is a policy, a premium or a promise of payout.";

export type CoverageItem = { label: string; detail?: string; limit?: string | null };
export type RequiredField = { key: string; label: string; type: "text" | "number" | "date" | "yes_no" | "choice"; required: boolean; choices?: string[] };
export type PartnerProduct = {
  id: string; name: string; category: string; description: string; currency?: string; revision?: number;
  coverage: { summary?: string; items?: CoverageItem[] };
  eligibility: { minAge?: number | null; maxAge?: number | null; countries?: string[]; roles?: string[]; text?: string };
  exclusions: string[];
  pricing: { model?: string; amountCents?: number | null; period?: string; note?: string };
  requiredFields: RequiredField[];
  provider?: { id: string; name: string; country?: string; website?: string; description?: string; licenseAuthority?: string; licenseNumber?: string; verified?: boolean };
  eligibilityCheck?: { plan: string; eligibleToApply: boolean; canExpressInterest: boolean; reasons: string[]; requirements: string[] };
  status?: string; published?: boolean; reviewNote?: string;
};
export type Application = {
  id: string; productId: string; productName: string; kind: "application" | "interest"; status: string; answers?: Record<string, unknown>;
  history: { status: string; at: string; by?: string }[]; createdAt: string; applicant?: { name: string; role: string };
};
export type Message = { id: string; sender: "customer" | "provider"; body: string; createdAt: string };
export type Entitlement = {
  plan?: string; enabled: boolean; eligibleCategories?: string[]; categories?: string[]; eligibleProductIds?: string[];
  addonProductIds?: string[]; coverageLimits?: Record<string, number | null>; applicationRequirements?: string[]; notes?: string; configured?: boolean;
};

export const APP_STATUS: Record<string, string> = {
  submitted: "Submitted", under_review: "Under review", info_requested: "More information requested",
  approved: "Preliminary decision: approved (not coverage)", declined: "Declined", withdrawn: "Withdrawn",
};
export const PRODUCT_STATUS: Record<string, string> = { draft: "Draft", in_review: "In review", approved: "Approved", rejected: "Rejected", suspended: "Suspended" };
export const PROVIDER_STATUS: Record<string, string> = { draft: "Not submitted", pending: "Pending review", approved: "Approved", rejected: "Rejected", suspended: "Suspended" };
export const CATEGORIES: Record<string, string> = {
  accident: "Accident insurance", health: "Health insurance", dental: "Dental insurance", vision: "Vision insurance", disability_short: "Short-term disability",
  disability_long: "Long-term disability", income_protection: "Income protection", life: "Life insurance", occupational_accident: "Occupational accident",
  professional_liability: "Professional liability (E&O)", general_liability: "General liability", cyber_liability: "Cyber liability", equipment: "Business equipment",
  commercial_auto: "Commercial auto", business_interruption: "Business interruption", paid_family_leave: "Paid family leave", dependent: "Dependent coverage",
};
export const categoryName = (id: string) => CATEGORIES[id] ?? label(id);
export const PRICING_MODELS: Record<string, string> = { quote_based: "Quote based", flat: "Flat amount", per_period: "Per period", percentage: "Percentage", };

export function priceLabel(p: PartnerProduct["pricing"], currency = "USD"): string {
  if (p?.amountCents == null) return "Set by the provider";
  const amt = new Intl.NumberFormat("en-US", { style: "currency", currency }).format(p.amountCents / 100);
  return `${amt}${p.period ? ` / ${p.period}` : ""}`;
}
export const dateOf = (iso: string) => { const d = new Date(iso); return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }); };
export const label = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
export const toCents = (v: string): number | null => { const n = Number(v); return v.trim() && Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null; };

export type DoResult<T> = { ok: boolean; status: number; data: T | null; error: string };
/** One write at a time with a visible error. */
export function useDo() {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const run = React.useCallback(async <T,>(path: string, body?: unknown, method: "POST" | "PUT" | "PATCH" | "DELETE" = "POST"): Promise<DoResult<T>> => {
    setBusy(true); setError("");
    try {
      const res = await apiCall<T & { detail?: unknown }>(path, body, method);
      if (!res) { setError("Can't reach the server. Nothing was changed."); return { ok: false, status: 0, data: null, error: "offline" }; }
      if (res.status >= 400) {
        const d = res.data?.detail;
        const msg = typeof d === "string" ? d : Array.isArray(d) ? "Some details are missing or not valid." : `The request failed (${res.status}).`;
        setError(msg);
        return { ok: false, status: res.status, data: null, error: msg };
      }
      return { ok: true, status: res.status, data: res.data, error: "" };
    } finally { setBusy(false); }
  }, []);
  return { run, busy, error, clear: () => setError("") };
}

/** GET with status; `path` null skips. Re-exported so callers import from one place. */
export const useGet = useProtectionGet;
