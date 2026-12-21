"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { API_URL, apiGet } from "@/lib/api";
import { formatCurrency } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LoadState } from "@/components/shared/load-state";
import { SectionHero } from "@/components/shared/section-hero";
import { ProtectionCenter } from "@/components/protection/center";

type Plan = { id: string; name: string; partnerName: string; categoryLabel: string; fromMonthlyCents: number };
type Catalogue = { notice: string; plans: Plan[] };

/**
 * The Insurance Marketplace for both account types. With the protection module on for this session it is the working
 * (simulated) marketplace; with it off, the same plans are listed read-only so nothing can be quoted or enrolled.
 */
export function InsuranceGateway({ area }: { area: "dashboard" | "freelancer" }) {
  const { user, restored, demoMode } = useAuth();
  const protectionOn = !demoMode && user?.modules?.protection === true;
  return (
    <div className="mx-auto max-w-5xl space-y-6 pb-12" data-testid="insurance-marketplace">
      <SectionHero
        eyebrow="Financial protection"
        icon={ShieldCheck}
        title="Insurance Marketplace"
        description="A simulated marketplace. AutoGig is not an insurer, no premium is collected and no cover exists."
        actions={protectionOn
          ? <Button variant="outline" className="bg-background/60" asChild><Link href={`/${area}/protection`}>All protection &amp; benefits <ArrowRight /></Link></Button>
          : <Button variant="outline" className="bg-background/60" asChild><Link href={area === "freelancer" ? "/freelancer/earnings" : "/dashboard/money"}>{area === "freelancer" ? "View earnings" : "Open Money"} <ArrowRight /></Link></Button>}
      />
      {!restored ? <LoadState loading error="" onRetry={() => {}} />
        : protectionOn ? <ProtectionCenter basePath={`/${area}`} only="insurance" /> : <PlanCatalogue />}
    </div>
  );
}

function PlanCatalogue() {
  const [state, setState] = React.useState<{ data: Catalogue | null; loading: boolean }>({ data: null, loading: !!API_URL });
  const [tick, setTick] = React.useState(0);
  React.useEffect(() => {
    if (!API_URL) return;
    let cancelled = false;
    setState((s) => ({ ...s, loading: true }));
    void apiGet<Catalogue>("/api/insurance/catalogue").then((data) => { if (!cancelled) setState({ data, loading: false }); });
    return () => { cancelled = true; };
  }, [tick]);
  const { data, loading } = state;
  if (loading || !data) {
    return <LoadState loading={loading} error={loading ? "" : "The plan list isn't available right now."} onRetry={() => setTick((t) => t + 1)} />;
  }
  const categories = [...new Set(data.plans.map((p) => p.categoryLabel))];
  return (
    <div className="space-y-6">
      <p role="note" className="rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm">{data.notice}</p>
      <p role="note" className="rounded-lg border bg-muted/40 px-4 py-3 text-sm">Partner insurers, applications and plan-based eligibility open when the Protection &amp; Benefits Center is switched on for your account. Until then nothing here can be bought, quoted or applied for.</p>
      {categories.map((category) => (
        <section key={category} aria-label={category}>
          <h2 className="mb-2 text-sm font-semibold">{category}</h2>
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">
            {data.plans.filter((p) => p.categoryLabel === category).map((plan) => (
              <li key={plan.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3">
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{plan.name}</span>
                  <span className="block text-xs text-muted-foreground">{plan.partnerName}</span>
                </span>
                <span className="flex items-center gap-3">
                  <Badge variant="secondary">Simulated</Badge>
                  <span className="text-sm tabular-nums">from {formatCurrency(plan.fromMonthlyCents / 100)}/month</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
