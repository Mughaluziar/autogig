"use client";
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { BASE, CAREER_STAGE, useProtectionGet, type Career } from "@/lib/protection";
import { Loadable, Panel, StepLink, useCenter } from "./common";

export function CareerSection() {
  const { version } = useCenter();
  const res = useProtectionGet<Career>(`${BASE}/career`, version);
  return (
    <Loadable resource={res} what="your career plan">
      {(c) => {
        const stage = CAREER_STAGE[c.stage];
        return (
          <div className="space-y-5">
            <Panel title="Your plan to keep work coming in" description={stage.about}
              actions={<Badge variant={c.stage === "gap" || c.stage === "long_gap" ? "warning" : "secondary"}>{stage.label}</Badge>}>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4 sm:gap-x-8">
                <dt className="text-muted-foreground">Months with verified income</dt><dd className="font-medium">{c.monthsWithIncome12} of 12</dd>
                <dt className="text-muted-foreground">Months since the last one</dt><dd className="font-medium">{c.monthsSinceLastIncome ?? "None yet"}</dd>
                <dt className="text-muted-foreground">Open specs in the pool</dt><dd className="font-medium">{c.openSpecs} ({c.openSpecsNotBid} you haven't bid on)</dd>
              </dl>
              {c.steps.length === 0 ? <p className="text-sm text-muted-foreground">Nothing to do right now. Keep going.</p> : (
                <ol className="space-y-3">
                  {c.steps.map((s, i) => (
                    <li key={s.id} className="flex gap-3 rounded-lg border p-3 text-sm">
                      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary" aria-hidden>{i + 1}</span>
                      <div className="space-y-0.5">
                        {s.href ? <StepLink href={s.href}>{s.label}</StepLink> : <p className="font-medium">{s.label}</p>}
                        <p className="text-muted-foreground">{s.detail}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>
            {c.support.length > 0 && (
              <Panel title="Support while work is slow" description="In the order that usually makes sense.">
                <ul className="space-y-2 text-sm">
                  {c.support.map((s) => <li key={s.id}><StepLink href={s.href}>{s.label}</StepLink></li>)}
                </ul>
              </Panel>
            )}
          </div>
        );
      }}
    </Loadable>
  );
}
