"use client";
import Link from "next/link";
import { Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type ComparePlan = { id: string; name: string; audience?: string; price: number; features: string[]; highlight?: boolean };

/**
 * One bordered panel with a column per plan (stacked on phones), instead of a card per plan. The current plan is
 * marked in place; the recommended one gets a quiet tint. Shared by the freelancer and agency billing pages.
 */
export function PlanCompare({ plans, plan, paid, canManage, busy, trialAvailable, onSwitch }: {
  plans: ComparePlan[]; plan: string; paid: boolean; canManage: boolean; busy: boolean; trialAvailable: boolean; onSwitch: () => void;
}) {
  return (
    <div className="grid divide-y overflow-hidden rounded-xl border bg-card md:grid-cols-3 md:divide-x md:divide-y-0" data-testid="plan-compare">
      {plans.map((p) => {
        const isCurrent = p.id === plan;
        const otherPaid = paid && !isCurrent && p.id !== "free";
        return (
          <div key={p.id} className={cn("flex flex-col p-4", p.highlight && !isCurrent && "bg-primary/[0.04]")}>
            <div className="flex items-center justify-between gap-2">
              <p className="font-semibold">{p.name}</p>
              {isCurrent ? <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary">Current</span>
                : p.highlight ? <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">Recommended</span> : null}
            </div>
            {p.audience && <p className="text-xs text-muted-foreground">{p.audience}</p>}
            <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{p.price ? `$${p.price.toFixed(2)}` : "$0"}<span className="text-sm font-normal text-muted-foreground">{p.price ? " / month" : ""}</span></p>
            <ul className="mt-3 flex-1 space-y-1.5 text-sm">
              {p.features.map((f) => <li key={f} className="flex items-start gap-2"><Check className="mt-0.5 size-3.5 shrink-0 text-success" /><span>{f}</span></li>)}
            </ul>
            <div className="mt-4 min-h-9">
              {isCurrent ? <Button variant="secondary" size="sm" className="w-full" disabled>Current plan</Button>
                : p.id === "free" ? (paid ? <p className="text-xs text-muted-foreground">Yours again if you cancel</p> : null)
                  : otherPaid ? <Button variant="outline" size="sm" className="w-full" disabled={!canManage || busy} onClick={onSwitch}>Switch in billing</Button>
                    : <Button variant={p.highlight ? "gradient" : "outline"} size="sm" className="w-full" asChild><Link href={`/checkout?plan=${p.id}`}>{trialAvailable ? "Start free trial" : `Choose ${p.name}`}</Link></Button>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
