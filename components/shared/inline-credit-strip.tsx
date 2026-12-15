"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Landmark } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Integrates Project Credit visibility directly into Billing, Money, and
 * Freelancer workflows instead of requiring a separate disconnected page.
 */
export function InlineCreditStrip({
  role = "admin",
  className,
}: {
  role?: "admin" | "freelancer";
  className?: string;
}) {
  const creditHref = role === "freelancer" ? "/freelancer/credit" : "/dashboard/credit";

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-2xl border border-border/75 bg-card/70 px-5 py-4 sm:flex-row sm:items-center sm:justify-between dark:border-white/[0.08]",
        className
      )}
    >
      <div className="flex items-start gap-3 sm:items-center">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <Landmark className="size-4" />
        </span>
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-semibold">Project Credit &amp; Early Pay</p>
            <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
              Up to $10,000
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            {role === "freelancer"
              ? "Unlock milestone advances and project credit based on your verified contract history."
              : "Fund contractor hiring or bridge milestone cashflow directly from your workspace."}
          </p>
        </div>
      </div>

      <Link
        href={creditHref}
        className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border bg-background px-3.5 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-accent"
      >
        View credit options
        <ArrowRight className="size-3.5" />
      </Link>
    </div>
  );
}
