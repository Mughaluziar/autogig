"use client";
import * as React from "react";
import { Check, Minus, ShieldCheck } from "lucide-react";
import { PARTNER, categoryName, useGet, type Entitlement } from "@/lib/insurer";

type Resp = { plan: string; entitlement: Entitlement; plans: (Entitlement & { plan: string })[] };
const PLANS = [["free", "Basic"], ["plus", "Plus"], ["pro", "Pro"]] as const;
const cents = (n: number | null | undefined) => (n == null ? "Not set" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(n / 100));

/**
 * Insurance entitlements per plan, next to the subscription features. Rows exist only for what staff configured;
 * the figures are staff-configured limits, never promises of cover. Needs a signed-in session: otherwise a short note.
 */
export function InsuranceEntitlements({ current }: { current?: string }) {
  const res = useGet<Resp>(`${PARTNER}/entitlements`);
  const wrap = (body: React.ReactNode) => (
    <section aria-label="Insurance by plan" className="rounded-2xl border bg-gradient-to-br from-violet-600/5 to-emerald-500/5 p-4 sm:p-5">
      <h3 className="flex items-center gap-2 text-lg font-semibold"><ShieldCheck className="size-5 text-emerald-500" />Insurance access by plan</h3>
      <p className="mt-1 text-sm text-muted-foreground">Simulated protection, not active insurance. Eligibility and limits are configured by AutoGig and approved by licensed partners; prices and cover come from the provider.</p>
      <div className="mt-4">{body}</div>
    </section>
  );
  if (!res.loaded) return wrap(<p role="status" className="text-sm text-muted-foreground">Loading…</p>);
  if (!res.data) return wrap(<p className="text-sm text-muted-foreground">{res.status === 401 || res.status === 0 ? "Sign in to see which insurance products each plan can access." : "Insurance by plan isn't available yet."}</p>);
  const byPlan = new Map(res.data.plans.map((p) => [p.plan, p]));
  const cell = (id: string, v: React.ReactNode) => <td key={id} className="p-3 text-sm">{v}</td>;
  const limitNames = [...new Set(res.data.plans.flatMap((p) => Object.keys(p.coverageLimits ?? {})))];
  const cats = [...new Set(res.data.plans.flatMap((p) => p.categories ?? p.eligibleCategories ?? []))];
  const none = <span className="text-muted-foreground">Not configured yet</span>;
  return wrap(
    <div className="overflow-x-auto rounded-xl border bg-card">
      <table className="w-full min-w-[28rem] text-left">
        <thead><tr className="text-xs text-muted-foreground"><th className="p-3" />{PLANS.map(([id, name]) => <th key={id} className="p-3 font-semibold text-foreground">{name}{current === id && <span className="ml-1.5 rounded-full bg-primary/10 px-1.5 py-0.5 text-[10px] text-primary">Current</span>}</th>)}</tr></thead>
        <tbody>
          <tr className="border-t"><th scope="row" className="p-3 text-sm font-medium">Partner insurance applications</th>
            {PLANS.map(([id]) => cell(id, byPlan.get(id)?.enabled ? <Check className="size-4 text-emerald-500" aria-label="Included" /> : byPlan.get(id) ? <Minus className="size-4 text-muted-foreground" aria-label="Not included" /> : none))}</tr>
          {cats.map((c) => <tr key={c} className="border-t"><th scope="row" className="p-3 text-sm font-medium">{categoryName(c)}</th>
            {PLANS.map(([id]) => cell(id, (byPlan.get(id)?.categories ?? byPlan.get(id)?.eligibleCategories ?? []).includes(c) && byPlan.get(id)?.enabled ? <Check className="size-4 text-emerald-500" aria-label="Eligible" /> : <Minus className="size-4 text-muted-foreground" aria-label="Not eligible" />))}</tr>)}
          <tr className="border-t"><th scope="row" className="p-3 text-sm font-medium">Optional add-on products</th>
            {PLANS.map(([id]) => cell(id, byPlan.get(id)?.addonProductIds?.length ? `${byPlan.get(id)!.addonProductIds!.length} available` : none))}</tr>
          {limitNames.map((n) => <tr key={n} className="border-t"><th scope="row" className="p-3 text-sm font-medium">Limit: {n}</th>
            {PLANS.map(([id]) => cell(id, byPlan.get(id)?.coverageLimits && n in byPlan.get(id)!.coverageLimits! ? cents(byPlan.get(id)!.coverageLimits![n]) : none))}</tr>)}
        </tbody>
      </table>
    </div>
  );
}
