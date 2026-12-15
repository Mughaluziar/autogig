"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, ShieldAlert } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

/**
 * Banking-style inline verification strip that embeds naturally into
 * account, billing, and onboarding workflows instead of feeling like a
 * disconnected standalone page.
 */
export function InlineVerificationBanner({
  className,
  compact = false,
}: {
  className?: string;
  compact?: boolean;
}) {
  const { user, demoMode } = useAuth();
  if (!user) return null;

  const emailVerified = Boolean(user.emailVerified || demoMode);
  const role = user.role;
  const securityHref = role === "freelancer" ? "/freelancer/profile" : "/dashboard/security";

  if (emailVerified && compact) {
    return (
      <div
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-300",
          className
        )}
      >
        <CheckCircle2 className="size-3.5" />
        Verified account
      </div>
    );
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-2xl border px-4 py-3 sm:flex-row sm:items-center sm:justify-between",
        emailVerified
          ? "border-emerald-500/25 bg-emerald-500/[0.06]"
          : "border-amber-500/35 bg-amber-500/[0.07]",
        className
      )}
    >
      <div className="flex items-start gap-3 sm:items-center">
        {emailVerified ? (
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600 sm:mt-0 dark:text-emerald-400" />
        ) : (
          <ShieldAlert className="mt-0.5 size-4 shrink-0 text-amber-600 sm:mt-0 dark:text-amber-400" />
        )}
        <div>
          <p className="text-xs font-semibold text-foreground">
            {emailVerified ? "Account & payout verification active" : "Verify your email to unlock payouts & project credit"}
          </p>
          <p className="text-[11px] text-muted-foreground">
            {emailVerified
              ? "Your email is confirmed. Manage 2FA and security controls anytime."
              : "Confirming your email takes 30 seconds and protects your withdrawals and contracts."}
          </p>
        </div>
      </div>

      <Link
        href={emailVerified ? securityHref : "/verify-email"}
        className={cn(
          "inline-flex shrink-0 items-center gap-1 text-xs font-semibold transition-colors hover:underline",
          emailVerified ? "text-emerald-700 dark:text-emerald-300" : "text-amber-700 dark:text-amber-300"
        )}
      >
        {emailVerified ? "Security settings" : "Verify now"}
        <ArrowRight className="size-3.5" />
      </Link>
    </div>
  );
}
