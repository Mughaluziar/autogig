import * as React from "react";
import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

// Compact metric strip — replaces the old heavy "box card" look across every page.
export function StatCard({
  label,
  value,
  trend,
  icon,
  hint,
  href,
  index,
}: {
  label: string;
  value: string;
  trend?: number;
  icon?: React.ReactNode;
  hint?: string;
  href?: string;
  index?: number;
}) {
  const up = (trend ?? 0) >= 0;
  const body = (
    <div
      data-stat
      className={cn(
        "relative overflow-hidden rounded-xl border bg-card px-3.5 py-3",
        href && "group cursor-pointer hover:border-primary/50 hover:bg-accent/40"
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {icon && (
            <span className="inline-flex shrink-0 items-center justify-center rounded-lg bg-primary/10 p-1.5 text-primary">
              {icon}
            </span>
          )}
          <span className="truncate text-xs font-medium text-muted-foreground">{label}</span>
        </div>
        {href && (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground/40 transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
        )}
      </div>
      <div className="mt-1.5 flex items-baseline gap-2">
        <span className="text-xl font-semibold tabular-nums tracking-tight">{value}</span>
        {typeof trend === "number" && trend !== 0 && (
          <span className={cn("inline-flex items-center gap-0.5 text-xs font-semibold", up ? "text-success" : "text-destructive")}>
            {up ? <ArrowUpRight className="size-3" /> : <ArrowDownRight className="size-3" />}
            {Math.abs(trend)}%
          </span>
        )}
      </div>
      {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
  const content = href ? <Link href={href} className="block">{body}</Link> : body;
  if (typeof index === "number") {
    return (
      <div
        style={{ animationDelay: `${index * 60}ms` }}
        className="animate-slide-up opacity-0 [animation-fill-mode:forwards]"
      >
        {content}
      </div>
    );
  }
  return content;
}

/** Several StatCards as one unified strip (one panel, hairline dividers) instead of a row of separate boxes. */
export function StatGroup({ children, className, ...rest }: { children: React.ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div {...rest} data-testid="stat-group" className={cn(
      "grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-flow-col sm:auto-cols-fr",
      "[&>*:last-child:nth-child(odd)]:col-span-2 sm:[&>*:last-child:nth-child(odd)]:col-span-1",
      "[&_[data-stat]]:h-full [&_[data-stat]]:rounded-none [&_[data-stat]]:border-0", className)}>
      {children}
    </div>
  );
}
