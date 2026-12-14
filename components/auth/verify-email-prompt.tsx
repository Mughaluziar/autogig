"use client";
import * as React from "react";
import Link from "next/link";
import { MailCheck, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/**
 * While email verification is optional, offers unverified accounts a way to verify. Shown only when the server can
 * actually send email.
 */
export function VerifyEmailPrompt() {
  const { user, demoMode } = useAuth();
  const [canSend, setCanSend] = React.useState(false);
  const [hidden, setHidden] = React.useState(false);
  const wanted = !demoMode && user?.emailVerified === false && !user.verificationRequired;

  React.useEffect(() => {
    if (!wanted) return;
    void apiGet<{ emailVerification?: { delivery?: string } }>("/api/auth/providers").then((p) => {
      setCanSend(!!p?.emailVerification?.delivery && p.emailVerification.delivery !== "off");
    });
  }, [wanted]);

  if (!wanted || !canSend || hidden) return null;
  return (
    <aside className="fixed inset-x-3 bottom-3 z-40 mx-auto flex max-w-xl items-center gap-3 rounded-xl border bg-card p-3 shadow-lg" data-testid="verify-email-prompt">
      <MailCheck className="size-5 shrink-0 text-primary" />
      <p className="min-w-0 flex-1 text-sm">Verify your email to secure your account and take part in contracts.</p>
      <Button size="sm" variant="gradient" asChild><Link href="/verify-email">Verify</Link></Button>
      <button type="button" aria-label="Dismiss" className="text-muted-foreground hover:text-foreground" onClick={() => setHidden(true)}><X className="size-4" /></button>
    </aside>
  );
}
