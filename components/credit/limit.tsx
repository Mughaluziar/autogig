"use client";
/**
 * A member's project-credit limit: available / limit / in use as one SummaryBar, with an expandable
 * "How this is worked out" list of the factors the server used (backend/app/credit/limits.py). SIMULATED.
 */
import * as React from "react";
import { ChevronDown } from "lucide-react";
import { SummaryBar, type SummaryItem } from "@/components/shared/summary-bar";
import { usd } from "@/lib/capital";
import type { CreditLimit, LimitFactor } from "@/lib/credit";
import { cn } from "@/lib/utils";
import { dateOnly } from "@/components/credit/common";

/** "+$250.00", "−$400.00", or "$0.00" for a factor with no effect. */
export function signedUsd(cents: number): string {
  if (cents === 0) return usd(0);
  return `${cents > 0 ? "+" : "−"}${usd(Math.abs(cents))}`;
}

export function CreditLimitSummary({ limit, owedCents, className }: { limit: CreditLimit; owedCents?: number; className?: string }) {
  const items: SummaryItem[] = [
    { label: "Available to request", value: usd(limit.availableCents),
      hint: limit.blockedBy === "prior_default" ? "Paused after a default" : limit.blockedBy === "verification_incomplete" ? "Verify to unlock" : "Simulated",
      tone: limit.availableCents > 0 ? "success" : "warning" },
    { label: "Credit limit", value: usd(limit.limitCents), hint: `Level ${limit.level}${limit.band ? ` · ${limit.band} band` : ""}` },
    { label: "In use", value: usd(limit.inUseCents), hint: "Principal still owed" },
  ];
  if (owedCents != null) items.push({ label: "Still owed", value: usd(owedCents), hint: "Principal and fees" });
  return (
    <div className={cn("space-y-2", className)} data-testid="credit-limit">
      <SummaryBar items={items} />
      <LimitBreakdown limit={limit} />
    </div>
  );
}

/** The collapsible factor list, also used by the owner's review dialog. */
export function LimitBreakdown({ limit, defaultOpen = false }: { limit: CreditLimit; defaultOpen?: boolean }) {
  const [open, setOpen] = React.useState(defaultOpen);
  const id = React.useId();
  return (
    <div>
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline">
        How this is worked out <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open && (
        <div id={id} className="mt-2 overflow-hidden rounded-xl border bg-card">
          <FactorRows factors={limit.factors} />
          <div className="flex items-center justify-between gap-3 border-t bg-muted/40 px-4 py-2.5 text-sm">
            <span className="font-medium">Your limit</span>
            <span className="font-semibold tabular-nums">{usd(limit.limitCents)}</span>
          </div>
          <p className="border-t px-4 py-2.5 text-xs text-muted-foreground">
            {limit.formula}. Capped at {usd(limit.maxCents)}; requests start at {usd(limit.minRequestCents)}.
            {limit.computedAt && ` Worked out ${dateOnly(limit.computedAt)}.`}
            {limit.previousLimitCents != null && limit.previousLimitCents !== limit.limitCents && ` Previously ${usd(limit.previousLimitCents)}.`}
          </p>
        </div>
      )}
    </div>
  );
}

function FactorRows({ factors }: { factors: LimitFactor[] }) {
  return (
    <ul className="divide-y">
      {factors.map((f) => (
        <li key={f.factor} className="flex items-start justify-between gap-3 px-4 py-2.5 text-sm">
          <div className="min-w-0">
            <p className="font-medium">{f.label}</p>
            <p className="text-xs text-muted-foreground">{f.detail}</p>
          </div>
          <span className={cn("shrink-0 font-medium tabular-nums", f.effectCents > 0 && "text-success", f.effectCents < 0 && "text-destructive")}>
            {signedUsd(f.effectCents)}
          </span>
        </li>
      ))}
    </ul>
  );
}
