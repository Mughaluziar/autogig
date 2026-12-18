"use client";
import * as React from "react";
import { useRadarFeed, usePipeline } from "./use-radar";
import { money } from "./radar-data";
import { STAGES, type Kind, type Listing, type Stage } from "./types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";

/** Freelancer radar uses the same account-scoped scans and bid records as the agency boards. */
export function FreelancerRadar({ kind }: { kind: Kind }) {
  const feed = useRadarFeed(kind);
  const pipe = usePipeline();
  const { toast } = useToast();
  const bids = pipe.apps.filter((a) => kind === "gig" ? a.kind === "gig" : a.kind !== "gig");
  const [tab, setTab] = React.useState<"feed" | "bids">("feed");
  const title = kind === "gig" ? "Gig Radar" : "Job Radar";
  const [drafts, setDrafts] = React.useState<Record<string, string>>({});
  const track = (listing: Listing) => {
    pipe.track(listing, "Saved");
    toast({ title: "Saved to your radar" });
  };
  return <div className="space-y-5 pb-12">
    <header className="border-b pb-5"><p className="text-xs font-semibold uppercase tracking-widest text-primary">Find work</p>
      <h1 className="mt-1 text-3xl font-bold">{title}</h1>
      <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Scan available sources, save matching {kind === "gig" ? "projects" : "roles"}, and track bids here. You submit on the source yourself.</p></header>
    <div className="flex gap-2" role="tablist" aria-label={`${title} views`}>
      <Button role="tab" aria-selected={tab === "feed"} variant={tab === "feed" ? "default" : "outline"} onClick={() => setTab("feed")}>Matches</Button>
      <Button role="tab" aria-selected={tab === "bids"} variant={tab === "bids" ? "default" : "outline"} onClick={() => setTab("bids")}>My bids ({bids.length})</Button>
    </div>
    {tab === "feed" ? <>
      <form className="panel flex flex-wrap gap-2 p-4" onSubmit={(event) => { event.preventDefault(); void feed.scan(); }}>
        <Input className="min-w-48 flex-1" aria-label="Skills or search terms" placeholder="Skills or search terms" value={feed.skills} onChange={(event) => feed.setSkills(event.target.value)} />
        <Button disabled={feed.loading}>{feed.loading ? "Scanning…" : "Scan"}</Button>
      </form>
      <div className="space-y-3" aria-live="polite">{feed.jobs.map((listing) => {
        const tracked = pipe.tracked(listing.id);
        return <article key={listing.id} className="panel p-5"><div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0"><p className="text-xs text-muted-foreground">{listing.source} · {listing.matchScore}% match</p>
            <h2 className="mt-1 font-semibold">{listing.title}</h2><p className="text-sm text-muted-foreground">{listing.company} {money(listing.budget, listing.currency) && `· ${money(listing.budget, listing.currency)}`}</p></div>
          <Button size="sm" variant={tracked ? "outline" : "default"} onClick={() => track(listing)} disabled={!!tracked}>{tracked ? tracked.stage : "Save"}</Button></div>
          {listing.description && <p className="mt-3 line-clamp-3 text-sm text-muted-foreground">{listing.description}</p>}
          <a href={listing.url} target="_blank" rel="noopener noreferrer" className="mt-3 inline-block text-sm font-medium text-primary underline">View original posting</a>
        </article>;
      })}
        {!feed.loading && !feed.jobs.length && <p className="panel p-8 text-center text-sm text-muted-foreground">Enter your skills and scan to find matches.</p>}
      </div>
    </> : <div className="space-y-3">{bids.map((bid) => <article key={bid.id} className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold">{bid.title}</h2><p className="text-sm text-muted-foreground">{bid.company} · {bid.source}</p></div>
        <Select aria-label={`Stage for ${bid.title}`} value={bid.stage} onChange={(event) => pipe.patch(bid.id, { stage: event.target.value as Stage })}>
          {STAGES.map((stage) => <option key={stage} value={stage}>{stage === "Applied" && kind === "gig" ? "Bid sent" : stage}</option>)}
        </Select></div>
      <textarea className="min-h-24 w-full rounded-md border bg-background p-3 text-sm" aria-label={`Proposal for ${bid.title}`}
        value={drafts[bid.id] ?? bid.proposal ?? ""} onChange={(event) => setDrafts((current) => ({ ...current, [bid.id]: event.target.value }))}
        placeholder="Write your proposal or edit a Fleet draft" />
      <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" onClick={() => pipe.patch(bid.id, { proposal: drafts[bid.id] ?? bid.proposal ?? "", stage: "Drafted" })}>Save draft</Button>
        <Button size="sm" variant="outline" onClick={() => { void navigator.clipboard?.writeText(drafts[bid.id] ?? bid.proposal ?? ""); window.open(bid.url, "_blank", "noopener,noreferrer"); }}>Copy and open source</Button>
        <Button size="sm" onClick={() => pipe.patch(bid.id, { stage: "Applied", proposal: drafts[bid.id] ?? bid.proposal ?? "" })}>Mark sent</Button></div>
    </article>)}
      {!bids.length && <p className="panel p-8 text-center text-sm text-muted-foreground">No bids yet. Save a match to begin.</p>}
    </div>}
  </div>;
}
