"use client";
import * as React from "react";
import Link from "@/components/shared/workspace-link";
import { Bookmark, BookmarkCheck, BadgeCheck, Users, Gavel } from "lucide-react";
import { cn, formatRelative } from "@/lib/utils";
import { gigBudget } from "@/components/radar/radar-data";
import { useRadarLinks } from "@/components/radar/radar-links";
import type { Listing } from "@/components/radar/types";

/** A stable accent per marketplace, so the list reads at a glance. */
const PLATFORM_TONE: Record<string, string> = {
  Upwork: "bg-emerald-500", "Freelancer.com": "bg-sky-500", Fiverr: "bg-green-500", Topcoder: "bg-orange-500",
  "Reddit r/forhire": "bg-orange-600", "Hacker News": "bg-amber-500",
};
export const platformDot = (source: string) => PLATFORM_TONE[source] ?? "bg-primary";

export function MatchBar({ score, className }: { score: number; className?: string }) {
  const tone = score >= 80 ? "bg-success" : score >= 60 ? "bg-primary" : "bg-muted-foreground/50";
  return (
    <div className={cn("flex items-center gap-2", className)} title={`${score}% match with your skills`}>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", tone)} style={{ width: `${score}%` }} />
      </div>
      <span className="text-[11px] font-semibold tabular-nums text-muted-foreground">{score}% match</span>
    </div>
  );
}

/** One gig as a banking-style list row: source and age, title, tags, budget, match, competition and the bid action. */
export function GigRow({ gig, saved, onSave, isNew, stage }: {
  gig: Listing; saved: boolean; onSave: () => void; isNew: boolean; stage?: string;
}) {
  const { listingHref, applyHref } = useRadarLinks();
  const { amount, unit } = gigBudget(gig);
  return (
    <li className="group relative flex flex-col gap-3 p-4 transition-colors hover:bg-accent/40 sm:flex-row sm:items-center sm:gap-4">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
          <span className={cn("size-2 shrink-0 rounded-full", platformDot(gig.source))} />
          <span className="truncate font-medium text-foreground/80">{gig.source}</span>
          {gig.postedAt && <span className="shrink-0">· {formatRelative(gig.postedAt)}</span>}
          {isNew && <span className="shrink-0 rounded bg-success/15 px-1 font-bold uppercase text-success">New</span>}
          {stage && <span className="shrink-0 rounded bg-success/15 px-1.5 py-0.5 font-medium text-success">{stage}</span>}
        </div>
        <h3 className="mt-1 line-clamp-2 text-[15px] font-semibold leading-snug">
          <Link href={listingHref("gig", gig.id)} className="after:absolute after:inset-0 group-hover:text-primary">{gig.title}</Link>
        </h3>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] text-muted-foreground">
          {gig.tags?.slice(0, 3).map((t) => (
            <span key={t} className="rounded-full border px-2 py-0.5">{t}</span>
          ))}
          {(gig.tags?.length ?? 0) > 3 && <span>+{gig.tags.length - 3}</span>}
          {typeof gig.proposals === "number" && (
            <span className="flex items-center gap-1"><Users className="size-3" /> {gig.proposals} bid{gig.proposals === 1 ? "" : "s"}</span>
          )}
          {gig.clientVerified && <span className="flex items-center gap-1 text-success"><BadgeCheck className="size-3" /> Verified</span>}
        </div>
      </div>
      <div className="flex items-center gap-3 sm:w-64 sm:shrink-0">
        <div className="min-w-0 flex-1 sm:text-right">
          {amount ? (
            <p className="text-lg font-bold tabular-nums tracking-tight">
              {amount}{unit && <span className="ml-1 text-xs font-medium text-muted-foreground">{unit}</span>}
            </p>
          ) : (
            <p className="text-sm font-medium text-muted-foreground">Budget not listed</p>
          )}
          <MatchBar score={gig.matchScore} className="mt-1" />
        </div>
        <button onClick={onSave} aria-label={saved ? "Remove from saved" : "Save gig"}
          className="relative z-10 rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground">
          {saved ? <BookmarkCheck className="size-4 text-primary" /> : <Bookmark className="size-4" />}
        </button>
        <Link href={applyHref("gig", gig.id)}
          className="relative z-10 flex shrink-0 items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition-opacity hover:opacity-90">
          <Gavel className="size-3.5" /> Bid
        </Link>
      </div>
    </li>
  );
}

/** The divided list that holds GigRow items. */
export function GigList({ children, label = "Gigs" }: { children: React.ReactNode; label?: string }) {
  return <ul aria-label={label} className="divide-y overflow-hidden rounded-xl border bg-card">{children}</ul>;
}

export function GigListSkeleton({ n = 6 }: { n?: number }) {
  return (
    <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }).map((_, i) => (
        <li key={i} className="flex items-center gap-4 p-4">
          <div className="min-w-0 flex-1 space-y-2">
            <div className="h-3 w-24 animate-pulse rounded bg-muted" />
            <div className="h-4 w-3/4 animate-pulse rounded bg-muted" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-muted" />
          </div>
          <div className="hidden w-40 space-y-2 sm:block">
            <div className="ml-auto h-5 w-20 animate-pulse rounded bg-muted" />
            <div className="h-1.5 w-full animate-pulse rounded bg-muted" />
          </div>
        </li>
      ))}
    </ul>
  );
}
