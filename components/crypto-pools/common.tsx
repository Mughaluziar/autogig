"use client";
import * as React from "react";
import { AlertTriangle, Check, Copy, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { NeedsBackend } from "@/components/marketplace/common";
import { useToast } from "@/components/ui/toast";
import { API_URL } from "@/lib/api";
import { cn } from "@/lib/utils";
import { shortHash } from "@/lib/crypto-pools";

/** Every crypto-pool screen says plainly that nothing is real. */
export function PoolsNote() {
  return (
    <div role="note" className="mb-5 flex gap-2.5 rounded-xl border border-warning/30 bg-warning/[0.07] px-4 py-3 text-xs leading-relaxed sm:text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
      <p>
        <span className="font-semibold">Simulated demonstration.</span> Deposits, withdrawals and payouts are recorded in
        Autopilot&apos;s ledger, but no USDC is held, received or sent and no blockchain is contacted; transaction hashes and
        confirmations are simulated. Pool shares are <span className="font-semibold">not bank deposits, not FDIC insured</span> and
        can lose value. Payouts come only from income a pool has already realised; nothing is promised or forecast.
      </p>
    </div>
  );
}

export function PoolsFrame({ title, description, actions, children }: {
  title: string; description: string; actions?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <div className="mb-1.5 h-1 w-10 rounded-full bg-gradient-to-r from-sky-500 to-primary" />
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-bold tracking-tight sm:text-3xl">
            {title}
            <Badge variant="warning" className="text-[11px]">Simulated</Badge>
          </h1>
          <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      <PoolsNote />
      {API_URL ? children : <NeedsBackend what="Crypto pools" />}
    </div>
  );
}

export type Step = { label: string; state: "done" | "active" | "todo" | "failed"; hint?: string };

/** A horizontal progress track for one deposit or withdrawal. */
export function StepTrack({ steps }: { steps: Step[] }) {
  return (
    <ol className="flex flex-wrap items-start gap-x-1 gap-y-2" aria-label="Progress">
      {steps.map((s, i) => (
        <li key={s.label} className="flex items-start gap-1">
          <div className="flex min-w-[5.5rem] flex-col items-center text-center">
            <span className={cn("flex size-6 items-center justify-center rounded-full border text-[11px] font-semibold",
              s.state === "done" && "border-success bg-success text-white",
              s.state === "active" && "border-warning bg-warning/15 text-warning",
              s.state === "failed" && "border-destructive bg-destructive/15 text-destructive",
              s.state === "todo" && "border-border text-muted-foreground")}>
              {s.state === "done" ? <Check className="size-3.5" /> : s.state === "active"
                ? <Loader2 className="size-3.5 animate-spin" /> : i + 1}
            </span>
            <span className={cn("mt-1 text-[11px] font-medium leading-tight", s.state === "todo" && "text-muted-foreground")}>{s.label}</span>
            {s.hint && <span className="text-[10px] leading-tight text-muted-foreground">{s.hint}</span>}
          </div>
          {i < steps.length - 1 && <span className={cn("mt-3 h-px w-5 shrink-0", s.state === "done" ? "bg-success" : "bg-border")} />}
        </li>
      ))}
    </ol>
  );
}

/** A simulated transaction id: always labelled, never linked to a block explorer. */
export function SimTx({ hash }: { hash: string | null | undefined }) {
  const { toast } = useToast();
  if (!hash) return null;
  return (
    <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
      <span className="font-mono">{shortHash(hash)}</span>
      <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">simulated tx</Badge>
      <button type="button" aria-label="Copy simulated transaction id" className="rounded p-0.5 hover:bg-accent"
        onClick={() => { void navigator.clipboard?.writeText(hash); toast({ title: "Copied (simulated transaction id)" }); }}>
        <Copy className="size-3" />
      </button>
    </span>
  );
}

export function Figure({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "good" | "bad" }) {
  return (
    <div className="min-w-0 rounded-xl border bg-card px-4 py-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      {/* Amounts wrap rather than truncate: a figure cut to "16,146…" is worse than one on two lines. */}
      <p className={cn("mt-0.5 break-words text-base font-semibold tabular-nums sm:text-lg", tone === "good" && "text-success", tone === "bad" && "text-destructive")}>{value}</p>
      {hint && <p className="mt-0.5 line-clamp-2 text-[11px] text-muted-foreground" title={hint}>{hint}</p>}
    </div>
  );
}
