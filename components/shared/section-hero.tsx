import * as React from "react";
import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type SectionPulse = { label: string; value: React.ReactNode; hint?: string; icon?: LucideIcon; href?: string; tone?: "default" | "success" | "warning" | "destructive" };

/**
 * Page-level header for inner pages in the Mission Control visual language, one step smaller than the dashboard hero:
 * the `panel aurora` surface, an uppercase eyebrow, the page title (optionally with a gradient word), a one-line
 * description, actions on the right, and an optional pulse strip using the same dl/dt/dd styles as MissionControl.
 *
 * `title` may be a string or a node; pass `accent` to render a trailing word with `gradient-text-mc`.
 */
export function SectionHero({ eyebrow, icon: Icon, title, accent, description, actions, pulse, children, className, testId }: {
  eyebrow?: string; icon?: LucideIcon; title: React.ReactNode; accent?: string; description?: React.ReactNode;
  actions?: React.ReactNode; pulse?: SectionPulse[]; children?: React.ReactNode; className?: string; testId?: string;
}) {
  return (
    <section className={cn("panel aurora relative overflow-hidden rounded-3xl", className)} data-testid={testId ?? "section-hero"}>
      <div className="relative z-10 flex flex-col gap-4 p-5 sm:p-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          {eyebrow && (
            <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              {Icon && <Icon className="size-3.5 text-primary" />}{eyebrow}
            </p>
          )}
          <h1 className="mt-1 text-2xl font-bold tracking-tight sm:text-3xl">
            {title}{accent && <> <span className="gradient-text-mc">{accent}</span></>}
          </h1>
          {description && <p className="mt-1.5 max-w-2xl text-sm text-muted-foreground">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children && <div className="relative z-10 border-t border-border/50 px-5 py-4 sm:px-6">{children}</div>}
      {pulse && pulse.length > 0 && (
        <dl className={cn("relative z-10 grid grid-cols-2 gap-y-4 border-t border-border/50 px-5 py-4 sm:px-6",
          pulse.length >= 4 ? "sm:grid-cols-4" : pulse.length === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2")}>
          {pulse.map((p) => {
            const body = (
              <>
                <dt className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  {p.icon && <p.icon className="size-3.5 text-primary" />} {p.label}
                </dt>
                <dd className={cn("mt-1 text-xl font-bold tracking-tight tabular-nums sm:text-2xl",
                  p.tone === "success" && "text-success", p.tone === "warning" && "text-warning", p.tone === "destructive" && "text-destructive")}>{p.value}</dd>
                {p.hint && <p className="text-[11px] text-muted-foreground">{p.hint}</p>}
              </>
            );
            return p.href
              ? <Link key={p.label} href={p.href} className="block min-w-0 rounded-md pr-2 hover:text-primary">{body}</Link>
              : <div key={p.label} className="min-w-0 pr-2">{body}</div>;
          })}
        </dl>
      )}
    </section>
  );
}
