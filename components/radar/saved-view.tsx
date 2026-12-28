"use client";
import * as React from "react";
import Link from "next/link";
import { BookmarkCheck, Pencil, Play, Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { API_URL } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatRelative } from "@/lib/utils";
import { CompanyAvatar, MatchRing } from "./bits";
import { jobPay, kindOf, readScan } from "./radar-data";
import { useRadarLinks } from "./radar-links";
import { usePipeline, useSaved } from "./use-radar";
import { ListSkeleton } from "./job-radar-feed";
import { GigList, GigRow } from "@/components/gigs/gig-card";
import type { Kind, Listing, SavedSearch } from "./types";

export function SavedView({ kind }: { kind: Kind }) {
  const { BASE, listingHref } = useRadarLinks();
  const { user } = useAuth();
  const saved = useSaved();
  const pipe = usePipeline();

  // With a backend, saved listings are stored whole; the frontend-only demo keeps ids, resolved from the last scan.
  const items: Listing[] = React.useMemo(() => {
    if (API_URL) return saved.jobs.filter((j) => kindOf(j) === kind);
    const pool = readScan(user?.id, kind)?.jobs ?? [];
    return pool.filter((j) => saved.savedIds.includes(j.id));
  }, [saved.jobs, saved.savedIds, kind, user?.id]);
  const noun = kind === "gig" ? "gigs" : "roles";
  const [editing, setEditing] = React.useState<SavedSearch | null>(null);

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-base font-semibold"><BookmarkCheck className="size-4 text-primary" /> Saved {noun}</h2>
        {!saved.loaded ? (
          <ListSkeleton rows={3} />
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
            Nothing saved yet. Tap the bookmark on any {kind === "gig" ? "gig" : "role"} to keep it here — saved items stay even after they drop out of your scans.
          </div>
        ) : kind === "gig" ? (
          <GigList label="Saved gigs">
            {items.map((g) => (
              <GigRow key={g.id} gig={g} saved onSave={() => void saved.toggle(g)} isNew={false} stage={pipe.tracked(g.id)?.stage} />
            ))}
          </GigList>
        ) : (
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">
            {items.map((j) => (
              <li key={j.id} className="flex items-center gap-3 p-3.5">
                <CompanyAvatar name={j.company} size={40} />
                <Link href={listingHref("job", j.id)} className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold hover:text-primary">{j.title}</p>
                  <p className="truncate text-xs text-muted-foreground">
                    {j.company} · {jobPay(j) || j.source}{j.postedAt && ` · ${formatRelative(j.postedAt)}`}
                  </p>
                </Link>
                <MatchRing score={j.matchScore} size={38} className="hidden sm:block" />
                <Button variant="ghost" size="icon" aria-label="Remove from saved" onClick={() => void saved.toggle(j)}>
                  <Trash2 className="text-muted-foreground" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-base font-semibold"><Search className="size-4 text-primary" /> Saved searches</h2>
        {saved.searches.length === 0 ? (
          <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
            No saved searches. Use the star next to the search box to save one — {API_URL ? "you'll get strong new matches in your scheduled alerts, and " : ""}you can re-run it in one tap.
          </div>
        ) : (
          <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Saved searches">
            {saved.searches.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-3 p-3.5 sm:flex-nowrap" data-testid="saved-search-row">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">{s.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{s.query}</p>
                </div>
                <span className="text-xs text-muted-foreground sm:w-40 sm:text-right">
                  {(s.newSinceLast ?? 0) > 0 ? <span className="font-semibold text-success">+{s.newSinceLast} new last scan</span>
                    : s.lastScanAt ? `Scanned ${formatRelative(s.lastScanAt)}` : "Not run here yet"}
                </span>
                {API_URL && (
                  <label className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Switch checked={!!s.alertEnabled} aria-label={`Alerts for ${s.name}`}
                      onCheckedChange={(on) => void saved.updateSearch(s, { alertEnabled: on })} />
                    <span className="w-14">{s.alertEnabled ? "Alerts on" : "Alerts off"}</span>
                  </label>
                )}
                <div className="ml-auto flex items-center gap-1">
                  <Button size="sm" variant="outline" asChild>
                    <Link href={`${BASE[kind]}?q=${encodeURIComponent(s.query)}`}><Play /> Run</Link>
                  </Button>
                  <Button variant="ghost" size="icon" className="size-8" aria-label={`Edit ${s.name}`} onClick={() => setEditing(s)}>
                    <Pencil className="size-4 text-muted-foreground" />
                  </Button>
                  <Button variant="ghost" size="icon" className="size-8" aria-label="Remove search" onClick={() => void saved.removeSearch(s)}>
                    <Trash2 className="size-4 text-muted-foreground" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      <EditSearchDialog search={editing} onClose={() => setEditing(null)}
        onSave={async (patch) => (editing ? saved.updateSearch(editing, patch) : false)} />
    </div>
  );
}

/** Rename a saved search or change what it looks for. Only changed fields are sent. */
function EditSearchDialog({ search, onClose, onSave }: {
  search: SavedSearch | null;
  onClose: () => void;
  onSave: (patch: { name?: string; query?: string }) => Promise<boolean>;
}) {
  const [name, setName] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => {
    if (search) { setName(search.name); setQuery(search.query); }
  }, [search]);
  if (!search) return null;
  const patch: { name?: string; query?: string } = {};
  if (name.trim() !== search.name) patch.name = name.trim();
  if (query.trim() !== search.query) patch.query = query.trim();
  const changed = Object.keys(patch).length > 0;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Edit saved search</DialogTitle>
        <DialogDescription>
          {API_URL ? "Changing the keywords changes which new listings your scheduled alerts include." : "Rename it or change the keywords it runs."}
        </DialogDescription>
      </DialogHeader>
      <form className="space-y-3" data-testid="edit-search-form" onSubmit={async (e) => {
        e.preventDefault();
        if (!changed) { onClose(); return; }
        setBusy(true);
        const ok = await onSave(patch);
        setBusy(false);
        if (ok) onClose();
      }}>
        <div className="space-y-1.5">
          <Label htmlFor="es-name">Name</Label>
          <Input id="es-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="es-q">Skills or keywords</Label>
          <Input id="es-q" value={query} onChange={(e) => setQuery(e.target.value)} maxLength={500} required placeholder="react, typescript" />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" disabled={busy || !name.trim() || !query.trim()}>Save changes</Button>
        </DialogFooter>
      </form>
    </Dialog>
  );
}
