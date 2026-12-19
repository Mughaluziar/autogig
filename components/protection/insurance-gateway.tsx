"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Loader2, ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { SectionHero } from "@/components/shared/section-hero";

/**
 * The Insurance entry for both account types. Insurance lives in the Protection & Benefits Center, so when the server
 * has the protection module on for this session the page forwards there (insurance section). Otherwise it states
 * plainly that coverage is unavailable and points to the account's money overview.
 */
export function InsuranceGateway({ area }: { area: "dashboard" | "freelancer" }) {
  const { user, restored, demoMode } = useAuth();
  const router = useRouter();
  const protectionOn = !demoMode && user?.modules?.protection === true;
  const protectionHref = `/${area}/protection#insurance`;
  React.useEffect(() => {
    if (protectionOn) router.replace(protectionHref);
  }, [protectionOn, protectionHref, router]);

  if (!restored || protectionOn) {
    return (
      <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground" aria-busy="true">
        <Loader2 className="size-4 animate-spin" /> Opening Protection &amp; Benefits…
      </div>
    );
  }
  const moneyHref = area === "freelancer" ? "/freelancer/earnings" : "/dashboard/money";
  return (
    <div className="mx-auto max-w-5xl space-y-6 pb-12" data-testid="insurance-unavailable">
      <SectionHero
        eyebrow="Financial protection"
        icon={ShieldCheck}
        title="Insurance"
        description="AutoGig does not currently issue policies, collect premiums, or provide active coverage. Provider and regulatory approval are still required."
        actions={<Button variant="outline" className="bg-background/60" asChild><Link href={moneyHref}>{area === "freelancer" ? "View earnings" : "Open Money"} <ArrowRight /></Link></Button>}
      />
      <ul className="divide-y overflow-hidden rounded-xl border bg-card">
        <li className="flex items-start gap-3 p-4">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"><ShieldCheck className="size-4" /></span>
          <div className="min-w-0">
            <p className="text-sm font-semibold">Coverage unavailable</p>
            <p className="text-xs text-muted-foreground">Insurance services are unavailable while providers, legal approvals and payment safeguards are being established. There are no premiums to pay or claims to submit here.</p>
          </div>
        </li>
        <li className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">Your financial workspace</p>
            <p className="text-xs text-muted-foreground">{area === "freelancer" ? "Your approved contract earnings remain available in your financial overview." : "Review recorded income, invoices and transactions in Money."}</p>
          </div>
          <Link className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline" href={moneyHref}>
            {area === "freelancer" ? "View earnings" : "Open Money"} <ArrowRight className="size-4" />
          </Link>
        </li>
      </ul>
    </div>
  );
}
