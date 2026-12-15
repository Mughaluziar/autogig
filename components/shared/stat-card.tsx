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
      className={cn(
        "relative overflow-hidden rounded-xl border border-border/70 bg-card/85 px-4 py-3.5 transition-colors dark:border-white/[0.08] dark:bg-card/55",
        href && "group cursor-pointer hover:border-border hover:bg-accent/35 dark:hover:border-white/15"
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {icon && (
            <span className="inline-flex shrink-0 items-center justify-center rounded-lg bg-muted p-1.5 text-muted-foreground transition-colors group-hover:text-foreground">
              {icon}
            </span>
          )}
          <span className="truncate text-xs font-medium text-muted-foreground">{label}</span>
        </div>
        {href && (
          <ChevronRight className="size-3.5 shrink-0 text-muted-foreground/50 transition-transform group-hover:translate-x-0.5 group-hover:text-foreground" />
        )}
      </div>
      <div className="mt-1.5 flex items-baseline gap-2">
        <span className="text-2xl font-bold tracking-tight">{value}</span>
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
