"use client";
import Link from "next/link";
import { BadgeCheck, ChevronRight, HandCoins } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { API_URL } from "@/lib/api";
import { useVerification } from "@/lib/verification";

/**
 * Verification and project credit sit inside the work and money flow, not the menu. This panel reflects where the
 * member actually is: the identity step disappears once it is passed, and credit points at the next real action.
 * Both programs are simulated; nothing here moves money.
 */
export function NextSteps({ base }: { base: "/dashboard" | "/freelancer" }) {
  const v = useVerification();
  if (API_URL && !v.loaded) return null;
  const verified = Boolean(v.data?.identityOk);
  const steps = [
    ...(verified ? [] : [{ href: `${base}/verification`, icon: BadgeCheck, title: "Verify your identity", sub: "Unlocks project credit and larger limits" }]),
    { href: `${base}/credit`, icon: HandCoins, title: verified ? "Borrow against a project" : "Project credit", sub: verified ? "Apply against an active contract" : "Opens after identity is verified" },
  ];
  return (
    <Card data-testid="next-steps">
      <CardHeader><CardTitle className="text-sm">{verified ? "Funding" : "Finish setting up"}</CardTitle></CardHeader>
      <CardContent className="space-y-1.5">
        {steps.map((s) => (
          <Link key={s.href} href={s.href} className="flex items-center gap-2.5 rounded-lg border p-2.5 hover:border-primary/50">
            <span className="rounded-md bg-primary/10 p-1.5 text-primary"><s.icon className="size-3.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{s.sub}</span></span>
            <ChevronRight className="size-3.5 text-muted-foreground" />
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}

/** Inline on an active contract: the next funding step for this project, driven by verification state. */
export function ContractFunding({ id, title }: { id: string; title: string }) {
  const v = useVerification();
  if (!API_URL || !v.loaded) return null;
  const verified = Boolean(v.data?.identityOk);
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-muted/30 px-3 py-2 text-xs" data-testid="contract-funding">
      {verified ? <HandCoins className="size-3.5 text-primary" /> : <BadgeCheck className="size-3.5 text-primary" />}
      <span className="flex-1 text-muted-foreground">
        {verified ? <>Need cash before the milestones are approved? Apply for project credit against <b className="font-medium text-foreground">{title}</b>.</>
          : "Verify your identity to unlock project credit against this contract."}
      </span>
      <Link href={verified ? `/freelancer/credit?contract=${encodeURIComponent(id)}` : "/freelancer/verification"} className="font-medium text-primary hover:underline">{verified ? "Apply for credit" : "Verify identity"}</Link>
    </div>
  );
}

/** A one-line identity step shown inside a workflow (onboarding, money) until identity is verified. */
export function VerifyNudge({ href = "/dashboard/verification", text }: { href?: string; text: string }) {
  const v = useVerification();
  if (!API_URL || !v.loaded || v.data?.identityOk) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border bg-muted/30 px-3 py-2 text-sm" data-testid="verify-nudge">
      <BadgeCheck className="size-4 text-primary" />
      <span className="flex-1 text-muted-foreground">{text}</span>
      <Link href={href} className="font-medium text-primary hover:underline">Verify identity</Link>
    </div>
  );
}
