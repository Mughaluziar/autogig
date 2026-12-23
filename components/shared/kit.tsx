"use client";
/**
 * Building blocks for the account and work pages (Connected Accounts, My Profile, Account & data, Account settings,
 * My Contracts, Open Specs, My Bids), in the Mission Control visual language: the `panel` surface, small uppercase
 * labels, violet primary with success / warning / destructive / sky tones, and generous touch targets on phones.
 * Every block is presentational: pages pass real data and their own actions.
 */
import * as React from "react";
import type { LucideIcon } from "lucide-react";
import { AlertTriangle, Check, CheckCircle2, Copy, Info, Search, X, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export type Tone = "primary" | "success" | "warning" | "destructive" | "info" | "muted";

/** Background, text and ring classes for a tone, used by icon tiles, pills and notices. */
export const TONE: Record<Tone, { tile: string; text: string; dot: string; soft: string; ring: string }> = {
  primary: { tile: "bg-primary/10 text-primary ring-primary/20", text: "text-primary", dot: "bg-primary", soft: "bg-primary/[0.06] border-primary/25", ring: "ring-primary/30" },
  success: { tile: "bg-success/10 text-success ring-success/20", text: "text-success", dot: "bg-success", soft: "bg-success/[0.06] border-success/30", ring: "ring-success/30" },
  warning: { tile: "bg-warning/10 text-warning ring-warning/25", text: "text-warning", dot: "bg-warning", soft: "bg-warning/[0.07] border-warning/35", ring: "ring-warning/30" },
  destructive: { tile: "bg-destructive/10 text-destructive ring-destructive/20", text: "text-destructive", dot: "bg-destructive", soft: "bg-destructive/[0.06] border-destructive/35", ring: "ring-destructive/30" },
  info: { tile: "bg-sky-500/10 text-sky-600 ring-sky-500/20 dark:text-sky-400", text: "text-sky-600 dark:text-sky-400", dot: "bg-sky-500", soft: "bg-sky-500/[0.06] border-sky-500/30", ring: "ring-sky-500/30" },
  muted: { tile: "bg-muted text-muted-foreground ring-border", text: "text-muted-foreground", dot: "bg-muted-foreground/60", soft: "bg-muted/50 border-border", ring: "ring-border" },
};

/** A rounded icon square in a tone. */
export function IconTile({ icon: Icon, tone = "primary", size = "md", className }: {
  icon: LucideIcon; tone?: Tone; size?: "sm" | "md" | "lg"; className?: string;
}) {
  return (
    <span className={cn("inline-flex shrink-0 items-center justify-center rounded-xl ring-1 ring-inset", TONE[tone].tile,
      size === "sm" ? "size-8 [&_svg]:size-4" : size === "lg" ? "size-12 rounded-2xl [&_svg]:size-6" : "size-10 [&_svg]:size-5", className)}>
      <Icon aria-hidden />
    </span>
  );
}

/** The small uppercase label used across Mission Control. */
export function Eyebrow({ children, className }: { children: React.ReactNode; className?: string }) {
  return <p className={cn("text-[11px] font-medium uppercase tracking-wider text-muted-foreground", className)}>{children}</p>;
}

/**
 * A section card: optional icon tile, title, description and actions in the header, then the body.
 * `id` makes it a jump target for a section nav.
 */
export function Panel({ id, icon, tone = "primary", title, description, actions, children, footer, className, bodyClassName, testId, danger }: {
  id?: string; icon?: LucideIcon; tone?: Tone; title?: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode;
  children?: React.ReactNode; footer?: React.ReactNode; className?: string; bodyClassName?: string; testId?: string; danger?: boolean;
}) {
  const head = title || description || actions;
  return (
    <section id={id} data-testid={testId}
      className={cn("panel scroll-mt-20 overflow-hidden", danger && "border-destructive/30 dark:border-destructive/30", className)}>
      {head && (
        <header className="flex flex-col gap-3 px-4 pb-1 pt-4 sm:flex-row sm:items-start sm:justify-between sm:px-5 sm:pt-5">
          <div className="flex min-w-0 items-start gap-3">
            {icon && <IconTile icon={icon} tone={danger ? "destructive" : tone} size="sm" className="mt-0.5" />}
            <div className="min-w-0">
              {title && <h2 className={cn("text-base font-semibold tracking-tight", danger && "text-destructive")}>{title}</h2>}
              {description && <div className="mt-0.5 text-sm text-muted-foreground">{description}</div>}
            </div>
          </div>
          {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      {children !== undefined && children !== null && children !== false && (
        <div className={cn("px-4 pb-4 pt-3 sm:px-5 sm:pb-5", !head && "pt-4 sm:pt-5", bodyClassName)}>{children}</div>
      )}
      {footer && <footer className="border-t border-border/60 bg-muted/30 px-4 py-3 sm:px-5">{footer}</footer>}
    </section>
  );
}

const NOTICE_ICON: Record<"info" | "success" | "warning" | "error", LucideIcon> = {
  info: Info, success: CheckCircle2, warning: AlertTriangle, error: XCircle,
};
const NOTICE_TONE: Record<"info" | "success" | "warning" | "error", Tone> = {
  info: "info", success: "success", warning: "warning", error: "destructive",
};

/** An inline message: what happened, or what needs doing. Errors are announced (role=alert), the rest politely. */
export function Notice({ kind = "info", title, children, action, onDismiss, className, testId }: {
  kind?: "info" | "success" | "warning" | "error"; title?: React.ReactNode; children?: React.ReactNode; action?: React.ReactNode;
  onDismiss?: () => void; className?: string; testId?: string;
}) {
  const Icon = NOTICE_ICON[kind];
  const tone = TONE[NOTICE_TONE[kind]];
  return (
    <div role={kind === "error" ? "alert" : "status"} data-testid={testId}
      className={cn("flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm", tone.soft, className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", tone.text)} aria-hidden />
      <div className="min-w-0 flex-1">
        {title && <p className="font-medium text-foreground">{title}</p>}
        {children && <div className={cn("text-muted-foreground", title && "mt-0.5")}>{children}</div>}
        {action && <div className="mt-2 flex flex-wrap gap-2">{action}</div>}
      </div>
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss" className="-m-1 rounded-md p-1 text-muted-foreground hover:bg-background/60 hover:text-foreground">
          <X className="size-4" />
        </button>
      )}
    </div>
  );
}

/** A status with a coloured dot, for states that need more words than a badge. */
export function StatusPill({ tone, children, className, pulse }: { tone: Tone; children: React.ReactNode; className?: string; pulse?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset", TONE[tone].tile, className)}>
      <span className="relative flex size-1.5">
        {pulse && <span className={cn("absolute inline-flex size-full animate-ping rounded-full opacity-60", TONE[tone].dot)} />}
        <span className={cn("relative inline-flex size-1.5 rounded-full", TONE[tone].dot)} />
      </span>
      {children}
    </span>
  );
}

export type Chip<T extends string> = { id: T; label: string; count?: number; tone?: Tone };

/** Status filters as pills with counts. Scrolls sideways on a phone instead of wrapping into rows. */
export function FilterChips<T extends string>({ chips, value, onChange, label, className }: {
  chips: Chip<T>[]; value: T; onChange: (v: T) => void; label: string; className?: string;
}) {
  return (
    <div role="group" aria-label={label} className={cn("-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-0.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden", className)}>
      {chips.map((c) => {
        const on = c.id === value;
        return (
          <button key={c.id} type="button" aria-pressed={on} onClick={() => onChange(c.id)}
            className={cn("inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-sm font-medium transition-colors",
              on ? "border-primary/50 bg-primary/10 text-primary shadow-[0_0_0_1px_hsl(var(--primary)/0.15)]"
                : "border-border bg-card/70 text-muted-foreground hover:border-primary/40 hover:text-foreground")}>
            {c.tone && <span className={cn("size-1.5 rounded-full", TONE[c.tone].dot)} aria-hidden />}
            {c.label}
            {c.count !== undefined && (
              <span className={cn("min-w-5 rounded-full px-1.5 text-center text-[11px] font-semibold tabular-nums",
                on ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>{c.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** A search box with a clear button. */
export function SearchField({ value, onChange, placeholder, label, className }: {
  value: string; onChange: (v: string) => void; placeholder: string; label: string; className?: string;
}) {
  return (
    <div className={cn("relative", className)}>
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={label}
        className="h-10 w-full rounded-xl border border-input bg-background pl-9 pr-9 text-base ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 sm:text-sm [&::-webkit-search-cancel-button]:hidden" />
      {value && (
        <button type="button" onClick={() => onChange("")} aria-label="Clear search"
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground">
          <X className="size-4" />
        </button>
      )}
    </div>
  );
}

/** A ring that fills to `value` percent, with the number in the middle. */
export function CompletionRing({ value, size = 64, stroke = 6, label, className }: {
  value: number; size?: number; stroke?: number; label?: string; className?: string;
}) {
  const v = Math.max(0, Math.min(100, Math.round(value)));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const tone = v >= 100 ? "text-success" : v >= 60 ? "text-primary" : "text-warning";
  return (
    <div className={cn("relative inline-flex shrink-0 items-center justify-center", className)} style={{ width: size, height: size }}
      role="img" aria-label={label ?? `${v}% complete`}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-muted" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} strokeLinecap="round"
          className={cn("transition-[stroke-dashoffset] duration-700", tone)} stroke="currentColor"
          strokeDasharray={c} strokeDashoffset={c - (v / 100) * c} />
      </svg>
      <span className="absolute text-sm font-bold tabular-nums">{v}%</span>
    </div>
  );
}

export type Step = { label: string; hint?: string; state: "done" | "current" | "todo" };

/** Numbered steps, horizontal from `sm` up and stacked on a phone. */
export function Stepper({ steps, className, compact }: { steps: Step[]; className?: string; compact?: boolean }) {
  return (
    <ol className={cn("flex gap-2", compact ? "flex-row items-center" : "flex-col sm:flex-row sm:items-start", className)}>
      {steps.map((s, i) => (
        <li key={s.label} className={cn("flex min-w-0 items-start gap-2", !compact && "sm:flex-1")} aria-current={s.state === "current" ? "step" : undefined}>
          <span className={cn("flex shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ring-1 ring-inset",
            compact ? "size-5" : "size-6",
            s.state === "done" ? "bg-success text-success-foreground ring-success" : s.state === "current" ? "bg-primary/10 text-primary ring-primary/40" : "bg-muted text-muted-foreground ring-border")}>
            {s.state === "done" ? <Check className="size-3" aria-hidden /> : i + 1}
          </span>
          {!compact && (
            <span className="min-w-0">
              <span className={cn("block text-sm font-medium", s.state === "todo" && "text-muted-foreground")}>{s.label}</span>
              {s.hint && <span className="block text-xs text-muted-foreground">{s.hint}</span>}
            </span>
          )}
          {compact && <span className="sr-only">{s.label}: {s.state === "done" ? "done" : s.state === "current" ? "next" : "to do"}</span>}
          {compact && i < steps.length - 1 && <span className={cn("h-px w-4 self-center", s.state === "done" ? "bg-success/60" : "bg-border")} aria-hidden />}
        </li>
      ))}
    </ol>
  );
}

/** Copies `text`, then says so for two seconds. */
export function CopyButton({ text, label = "Copy", className }: { text: string; label?: string; className?: string }) {
  const [done, setDone] = React.useState(false);
  React.useEffect(() => { if (!done) return; const t = setTimeout(() => setDone(false), 2000); return () => clearTimeout(t); }, [done]);
  return (
    <button type="button" className={cn("inline-flex h-8 items-center gap-1.5 rounded-lg border bg-background px-2.5 text-xs font-medium hover:bg-accent", className)}
      onClick={() => { void navigator.clipboard?.writeText(text).then(() => setDone(true), () => setDone(false)); }}>
      {done ? <Check className="size-3.5 text-success" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
      <span aria-live="polite">{done ? "Copied" : label}</span>
    </button>
  );
}

/** One fact with a small icon: "Deadline · Mar 4", "12 bids in". */
export function Meta({ icon: Icon, children, className, tone }: { icon: LucideIcon; children: React.ReactNode; className?: string; tone?: Tone }) {
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-1.5 text-xs", tone ? TONE[tone].text : "text-muted-foreground", className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden /><span className="truncate">{children}</span>
    </span>
  );
}

/** Placeholder cards while a list loads, so the page doesn't jump. */
export function SkeletonCards({ count = 3, className, itemClassName }: { count?: number; className?: string; itemClassName?: string }) {
  return (
    <div role="status" aria-label="Loading" className={cn("grid gap-3", className)}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className={cn("panel h-36 animate-pulse bg-muted/40", itemClassName)} />
      ))}
    </div>
  );
}

/** An empty state with an icon tile, for lists in these pages. */
export function EmptyPanel({ icon, title, children, action, className, testId }: {
  icon: LucideIcon; title: string; children?: React.ReactNode; action?: React.ReactNode; className?: string; testId?: string;
}) {
  return (
    <div data-testid={testId} className={cn("panel aurora flex flex-col items-center px-6 py-10 text-center sm:py-12", className)}>
      <IconTile icon={icon} size="lg" />
      <h3 className="mt-4 text-base font-semibold">{title}</h3>
      {children && <div className="mt-1 max-w-md text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

/** Calendar days from today to an ISO date (0 = today, negative when past), or null. */
export function daysUntil(date: string | null | undefined): number | null {
  if (!date) return null;
  const target = new Date(date.length === 10 ? `${date}T00:00:00` : date);
  if (Number.isNaN(target.getTime())) return null;
  target.setHours(0, 0, 0, 0);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((target.getTime() - today.getTime()) / 86_400_000);
}

/** "Due today", "3 days left", "2 days overdue", with a tone that says how urgent it is. */
export function dueLabel(date: string | null | undefined): { text: string; tone: Tone } | null {
  const d = daysUntil(date);
  if (d === null) return null;
  if (d < 0) return { text: `${-d} day${d === -1 ? "" : "s"} overdue`, tone: "destructive" };
  if (d === 0) return { text: "Due today", tone: "warning" };
  if (d <= 3) return { text: `${d} day${d === 1 ? "" : "s"} left`, tone: "warning" };
  return { text: `${d} days left`, tone: "muted" };
}
