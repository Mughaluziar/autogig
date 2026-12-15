"use client";
import Link from "next/link";
import { BadgeCheck, ChevronRight, HandCoins, LifeBuoy, type LucideIcon } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";
import { useJourney } from "@/lib/journey";
import { usd } from "@/lib/capital";
import { formatDate } from "@/lib/utils";

type Step = { id: string; href: string; icon: LucideIcon; title: string; sub: string };

/**
 * Identity verification, Project Credit and the Protection & Benefits Center are steps inside the work and money
 * flow, not menu pages: they are offered where they matter (dashboard, contracts, earnings, billing).
 *
 * Every line comes from the server (/api/journey/*): a step is shown only when this account can open the page it
 * links to, with the real limits and status, never a promise. Status only: no names, documents or numbers.
 * Starting a check or an application still happens on its own page, behind its own access rules and consent.
 */
export function NextSteps({ base, title = "Get paid faster", only }: {
  base: "/dashboard" | "/freelancer"; title?: string; only?: ("verification" | "credit" | "protection")[];
}) {
  const { user } = useAuth();
  const { verification, credit } = useJourney();
  const steps: Step[] = [];

  if (verification?.moduleAvailable && verification.next) {
    steps.push({
      id: "verification", href: verification.href, icon: BadgeCheck, title: verification.next.label,
      sub: verification.unlocks.length ? `Unlocks ${verification.unlocks.join(", ").toLowerCase()}` : `Level ${verification.level} of 3`,
    });
  }

  if (credit?.available) {
    const { agreement, application } = credit;
    if (agreement && agreement.nextDueAt) {
      steps.push({ id: "credit", href: credit.href, icon: HandCoins, title: `Next credit payment ${usd(agreement.nextDueCents)}`,
        sub: `Due ${formatDate(agreement.nextDueAt)} · ${usd(agreement.openCents)} still owed (simulated)` });
    } else if (application) {
      steps.push({ id: "credit", href: credit.href, icon: HandCoins,
        title: application.status === "offered" ? "Your credit offer is ready" : "Credit application in review",
        sub: `${usd(application.requestedCents)} requested (simulated)` });
    } else if (credit.eligible) {
      steps.push({ id: "credit", href: credit.href, icon: HandCoins, title: "Project credit",
        sub: `Ask for ${usd(credit.minCents)} to ${usd(credit.maxCents)} before a project starts (simulated)` });
    } else if (credit.reasons[0]) {
      steps.push({ id: "credit", href: credit.href, icon: HandCoins, title: "Project credit", sub: credit.reasons[0] });
    }
  }

  if (user?.modules?.protection) {
    steps.push({ id: "protection", href: `${base}/protection`, icon: LifeBuoy, title: "Protection & Benefits",
      sub: "Insurance, emergency help, savings and free scam checks" });
  }

  const shown = only ? steps.filter((s) => only.includes(s.id as "verification" | "credit" | "protection")) : steps;
  if (shown.length === 0) return null;
  return (
    <Card data-testid="next-steps">
      <CardHeader><CardTitle className="text-sm">{title}</CardTitle></CardHeader>
      <CardContent className="space-y-1.5">
        {shown.map((s) => (
          <Link key={s.id} href={s.href} data-testid={`next-step-${s.id}`} className="flex items-center gap-2.5 rounded-lg border p-2.5 hover:border-primary/50">
            <span className="rounded-md bg-primary/10 p-1.5 text-primary"><s.icon className="size-3.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{s.sub}</span></span>
            <ChevronRight className="size-3.5 text-muted-foreground" />
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}
