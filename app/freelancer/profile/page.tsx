"use client";
import * as React from "react";
import Link from "next/link";
import {
  BadgeCheck, Briefcase, Clock3, DollarSign, ExternalLink, FolderOpen, Globe, Link2, Pencil, Plus, Radar, Sparkles, Target,
  Trash2, UserCog, Wand2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Notice, Panel } from "@/components/shared/kit";
import {
  ChipEditor, LinkRow, ProfileIdentity, RateField, SaveBar, Segmented, type CompletionItem,
} from "@/components/profile/profile-kit";
import { useProfilePhoto } from "@/components/shared/photo-picker";
import { apiCall, apiGet } from "@/lib/api";
import { sessionFields, useAuth } from "@/lib/auth";
import { cn, formatCurrency } from "@/lib/utils";

type Work = { title: string; url?: string; description?: string };
/** user.profile for a freelancer (backend SignupProfile: routers/auth.py). */
type Profile = {
  country?: string; hourlyRate?: number | null; skills?: string[]; experience?: string; availability?: string; bio?: string;
  headline?: string; portfolio?: Work[];
};
type Form = { headline: string; country: string; rate: string; experience: string; availability: string; bio: string; skills: string[]; portfolio: Work[]; radar: string[] };

const EXPERIENCE = ["0–2", "3–5", "6–10", "10+"];
const AVAILABILITY = ["Full-time", "Part-time", "Occasional"];
const MAX_WORK = 12;

const fromProfile = (p: Profile, radar: string[]): Form => ({
  headline: p.headline ?? "", country: p.country ?? "", rate: p.hourlyRate || p.hourlyRate === 0 ? String(p.hourlyRate) : "",
  experience: (p.experience ?? "").replace(/(\d)\s*-\s*(\d)/, "$1–$2"), availability: p.availability ?? "", bio: p.bio ?? "", skills: p.skills ?? [],
  portfolio: p.portfolio ?? [], radar,
});
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** The freelancer's profile: photo, headline, about, rate and availability, skills, portfolio and matching preferences. */
export default function FreelancerProfilePage() {
  const { user, login, demoMode } = useAuth();
  const saved = user?.profile;
  const [radarSaved, setRadarSaved] = React.useState<string[] | null>(null);
  const [verified, setVerified] = React.useState<number | null>(null);
  const base = React.useMemo(() => fromProfile((saved ?? {}) as Profile, radarSaved ?? []), [saved, radarSaved]);
  const [form, setForm] = React.useState<Form>(base);
  const [saving, setSaving] = React.useState(false);
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [editingWork, setEditingWork] = React.useState<{ index: number; item: Work } | null>(null);
  const photo = useProfilePhoto();

  // Follow the saved profile when it changes (session restored, a save came back, the radar skills arrived), keeping
  // any field the person has already edited.
  const prevBase = React.useRef(base);
  React.useEffect(() => {
    const prev = prevBase.current;
    prevBase.current = base;
    setForm((f) => Object.fromEntries((Object.keys(base) as (keyof Form)[]).map((k) => [k, same(f[k], prev[k]) ? base[k] : f[k]])) as Form);
  }, [base]);
  React.useEffect(() => {
    if (demoMode) return;
    void apiGet<{ skills?: string[] }>("/api/radar/profile").then((r) => setRadarSaved(r?.skills ?? []));
    void apiGet<{ accounts?: { level: string }[] }>("/api/marketplace-accounts").then((r) => setVerified(r ? (r.accounts ?? []).filter((a) => a.level !== "self_declared").length : null));
  }, [demoMode]);

  const set = <K extends keyof Form>(key: K, value: Form[K]) => { setForm((f) => ({ ...f, [key]: value })); setMsg(null); };
  const dirty = !same(form, base);
  const rateNum = form.rate.trim() === "" ? null : Number(form.rate);
  const rateBad = rateNum !== null && (!Number.isFinite(rateNum) || rateNum < 0 || rateNum > 10000);

  async function save() {
    if (!user) return;
    if (rateBad) { setMsg({ ok: false, text: "Enter an hourly rate between $0 and $10,000." }); return; }
    setSaving(true); setMsg(null);
    const body = {
      headline: form.headline.trim(), country: form.country.trim(), experience: form.experience, availability: form.availability,
      bio: form.bio.trim(), hourlyRate: rateNum, skills: form.skills,
      portfolio: form.portfolio.map((w) => ({ title: w.title, url: w.url ?? "", description: w.description ?? "" })),
    };
    const res = await apiCall<{ user?: Record<string, unknown>; detail?: unknown }>("/api/me/profile", { profile: body }, "PATCH");
    if (!res || res.status >= 400) {
      setSaving(false);
      setMsg({ ok: false, text: res && typeof res.data.detail === "string" ? res.data.detail : res ? "Couldn't save. Check the values and try again." : "Can't reach the server. Nothing was saved." });
      return;
    }
    let radarNote = "";
    if (!same(form.radar, radarSaved ?? [])) {
      const r = await apiCall<{ skills?: string[] }>("/api/radar/profile", { skills: form.radar }, "PUT");
      if (r && r.status < 400) setRadarSaved(r.data.skills ?? form.radar);
      else radarNote = " Job Radar skills weren't saved: try again.";
    }
    setSaving(false);
    login(user.role, { ...user, ...sessionFields(res.data.user) });
    setMsg({ ok: !radarNote, text: `Profile saved.${radarNote}` });
  }

  const completion: CompletionItem[] = [
    { id: "photo", label: "Add a photo", done: !!photo, target: "profile-identity" },
    { id: "headline", label: "Headline", done: !!form.headline.trim(), target: "pf-headline" },
    { id: "bio", label: "Bio", done: form.bio.trim().length >= 40, target: "pf-bio" },
    { id: "rate", label: "Hourly rate", done: rateNum !== null && rateNum > 0, target: "pf-rate" },
    { id: "availability", label: "Availability", done: !!form.availability, target: "pf-avail" },
    { id: "experience", label: "Experience", done: !!form.experience, target: "pf-exp" },
    { id: "skills", label: "3+ skills", done: form.skills.length >= 3, target: "pf-skills" },
    { id: "portfolio", label: "Portfolio item", done: form.portfolio.length > 0, target: "portfolio" },
    ...(verified !== null ? [{ id: "verified", label: "Verify a marketplace profile", done: verified > 0, target: "matching" }] : []),
  ];
  const profileOnlySkills = form.skills.filter((s) => !form.radar.some((r) => r.toLowerCase() === s.toLowerCase()));

  return (
    <div className="mx-auto max-w-6xl space-y-5 sm:space-y-6">
      <div id="profile-identity">
        <ProfileIdentity name={user?.name ?? ""} headline={form.headline.trim()} roleLabel="Freelancer profile"
          available={form.availability ? { on: true, label: `Available · ${form.availability}` } : { on: false, label: "Availability not set" }}
          facts={[
            ...(form.country.trim() ? [{ icon: Globe, text: form.country.trim() }] : []),
            ...(rateNum ? [{ icon: DollarSign, text: `${formatCurrency(rateNum)}/h` }] : []),
            ...(form.experience ? [{ icon: Clock3, text: `${form.experience} yrs experience` }] : []),
          ]}
          completion={completion} />
      </div>

      {demoMode && <Notice kind="info">This is the demo: profile changes need a signed-in account and aren&apos;t saved here.</Notice>}

      <div className="grid gap-5 lg:grid-cols-3 lg:gap-6">
        <div className="space-y-5 lg:col-span-2">
          <Panel icon={Sparkles} title="About you" description="What agencies read first when you bid. Only you and the agencies you bid to see it.">
            <div className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="pf-headline">Headline</Label>
                <Input id="pf-headline" value={form.headline} maxLength={120} placeholder="e.g. Full-stack developer for SaaS dashboards" onChange={(e) => set("headline", e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <div className="flex items-baseline justify-between"><Label htmlFor="pf-bio">Bio</Label><span className="text-xs tabular-nums text-muted-foreground">{form.bio.length}/1000</span></div>
                <Textarea id="pf-bio" rows={5} maxLength={1000} value={form.bio} placeholder="What you do best, who you've done it for, and how you like to work." onChange={(e) => set("bio", e.target.value)} />
              </div>
              <div className="space-y-1.5 sm:max-w-xs">
                <Label htmlFor="pf-country">Country</Label>
                <Input id="pf-country" value={form.country} maxLength={64} autoComplete="country-name" onChange={(e) => set("country", e.target.value)} />
              </div>
            </div>
          </Panel>

          <Panel icon={DollarSign} tone="success" title="Rate & availability" description="Agencies compare your rate with their maximum before they read your bid.">
            <div className="grid gap-5 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="pf-rate">Hourly rate (USD)</Label>
                <RateField id="pf-rate" value={form.rate} onChange={(v) => set("rate", v)} />
                {rateBad && <p className="text-xs text-destructive">Between $0 and $10,000.</p>}
              </div>
              <div className="space-y-1.5">
                <Label id="pf-exp-label">Years of experience</Label>
                <Segmented id="pf-exp" label="Years of experience" value={form.experience} onChange={(v) => set("experience", v)}
                  options={EXPERIENCE.map((e) => ({ value: e, label: e }))} />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label id="pf-avail-label">Availability</Label>
                <Segmented id="pf-avail" label="Availability" value={form.availability} onChange={(v) => set("availability", v)}
                  options={[...AVAILABILITY.map((a) => ({ value: a, label: a })), { value: "", label: "Not set" }]} />
              </div>
            </div>
          </Panel>

          <Panel icon={Target} title="Skills" description="Shown with your profile and used to flag the open specs that need them.">
            <ChipEditor id="pf-skills" value={form.skills} onChange={(v) => set("skills", v)} max={30}
              suggestions={form.radar} suggestionsLabel={form.radar.length ? "From your Job Radar skills" : undefined} />
          </Panel>

          <Panel id="portfolio" icon={FolderOpen} tone="info" title="Portfolio" description={`Up to ${MAX_WORK} pieces of work with a public link. Titles also help your proposal drafts; links are never sent to the AI.`}
            actions={<Button type="button" size="sm" variant="outline" disabled={form.portfolio.length >= MAX_WORK} onClick={() => setEditingWork({ index: -1, item: { title: "", url: "", description: "" } })}><Plus /> Add work</Button>}>
            {form.portfolio.length === 0 ? (
              <button type="button" onClick={() => setEditingWork({ index: -1, item: { title: "", url: "", description: "" } })}
                className="flex w-full flex-col items-center gap-1 rounded-xl border border-dashed p-6 text-center hover:border-primary/40 hover:bg-primary/[0.03]">
                <FolderOpen className="size-6 text-muted-foreground" aria-hidden />
                <span className="text-sm font-medium">Show your best work</span>
                <span className="text-xs text-muted-foreground">A live site, a case study, a repository or a design file.</span>
              </button>
            ) : (
              <ul className="grid gap-3 sm:grid-cols-2">
                {form.portfolio.map((w, i) => (
                  <li key={`${w.title}-${i}`} className="group flex flex-col rounded-xl border bg-background/50 p-3.5">
                    <div className="flex items-start gap-2">
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-sky-500/10 text-sky-600 dark:text-sky-400"><Briefcase className="size-4" aria-hidden /></span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-semibold">{w.title}</p>
                        {w.url ? (
                          <a href={w.url} target="_blank" rel="noopener noreferrer nofollow" className="flex min-w-0 items-center gap-1 text-xs text-primary hover:underline">
                            <span className="truncate">{hostOf(w.url)}</span><ExternalLink className="size-3 shrink-0" aria-hidden />
                          </a>
                        ) : <p className="text-xs text-muted-foreground">No link</p>}
                      </div>
                      <div className="-mr-1 -mt-1 flex">
                        <Button type="button" size="icon" variant="ghost" className="size-8" aria-label={`Edit ${w.title}`} onClick={() => setEditingWork({ index: i, item: w })}><Pencil /></Button>
                        <Button type="button" size="icon" variant="ghost" className="size-8 text-muted-foreground hover:text-destructive" aria-label={`Remove ${w.title}`}
                          onClick={() => set("portfolio", form.portfolio.filter((_, j) => j !== i))}><Trash2 /></Button>
                      </div>
                    </div>
                    {w.description && <p className="mt-2 line-clamp-3 text-xs text-muted-foreground">{w.description}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <aside className="space-y-5 lg:sticky lg:top-0 lg:self-start">
          <Panel id="matching" icon={Radar} title="Matching preferences" description="What AutoGig uses to find and rank work for you.">
            <div className="space-y-4">
              <div>
                <div className="mb-1.5 flex items-center justify-between gap-2">
                  <Label htmlFor="pf-radar">Job Radar search skills</Label>
                  {profileOnlySkills.length > 0 && (
                    <button type="button" className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                      onClick={() => set("radar", [...form.radar, ...profileOnlySkills].slice(0, 40))}>
                      <Wand2 className="size-3.5" aria-hidden /> Use profile skills
                    </button>
                  )}
                </div>
                <ChipEditor id="pf-radar" value={form.radar} onChange={(v) => set("radar", v)} max={40} placeholder="Add a search skill" />
                <p className="mt-1 text-xs text-muted-foreground">Job Radar searches these when you don&apos;t type a query, and your Agent Fleet starts from them.</p>
              </div>
              <ul className="space-y-2 text-xs text-muted-foreground">
                <li className="flex gap-2"><Target className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />Open Specs shows which of your skills each spec needs.</li>
                <li className="flex gap-2"><Wand2 className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />Proposal drafts use your headline, experience, availability, rate, country, bio and portfolio titles. Nothing is sent to a marketplace for you.</li>
              </ul>
              <div className="space-y-2">
                <LinkRow href="/freelancer/job-radar/saved" icon={Radar} title="Saved searches & alerts" body="Searches Job Radar checks for you" />
                <LinkRow href="/freelancer/connected-accounts" icon={BadgeCheck} title="Marketplace profiles"
                  body={verified === null ? "Save and verify your profiles" : `${verified} verified`} />
              </div>
            </div>
          </Panel>

          <Panel icon={UserCog} tone="muted" title="Name & sign-in email">
            <p className="text-sm text-muted-foreground"><span className="font-medium text-foreground">{user?.name}</span><br /><span className="break-all">{user?.email}</span></p>
            <Button asChild variant="outline" size="sm" className="mt-3 w-full"><Link href="/freelancer/your-data"><Link2 /> Change name or email</Link></Button>
          </Panel>
        </aside>
      </div>

      <SaveBar dirty={dirty} saving={saving} disabled={demoMode} message={msg} onSave={() => void save()} onDiscard={() => { setForm(base); setMsg(null); }} />

      <WorkDialog value={editingWork} onClose={() => setEditingWork(null)} onSave={(item) => {
        if (!editingWork) return;
        const list = [...form.portfolio];
        if (editingWork.index < 0) list.push(item); else list[editingWork.index] = item;
        set("portfolio", list.slice(0, MAX_WORK));
        setEditingWork(null);
      }} />
    </div>
  );
}

function hostOf(url: string) {
  try { return new URL(url).host.replace(/^www\./, ""); } catch { return url; }
}

/** Add or edit one portfolio item. The server checks the link again when the profile is saved. */
function WorkDialog({ value, onClose, onSave }: { value: { index: number; item: Work } | null; onClose: () => void; onSave: (w: Work) => void }) {
  const [title, setTitle] = React.useState("");
  const [url, setUrl] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [error, setError] = React.useState("");
  React.useEffect(() => {
    setTitle(value?.item.title ?? ""); setUrl(value?.item.url ?? ""); setDescription(value?.item.description ?? ""); setError("");
  }, [value]);
  if (!value) return null;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>{value.index < 0 ? "Add portfolio work" : "Edit portfolio work"}</DialogTitle>
        <DialogDescription>Link to something an agency can open without signing in. Save your profile afterwards to keep it.</DialogDescription>
      </DialogHeader>
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault();
        const link = url.trim();
        if (link) {
          let ok = false;
          try { const u = new URL(link); ok = (u.protocol === "https:" || u.protocol === "http:") && u.hostname.includes("."); } catch { ok = false; }
          if (!ok) { setError("Use a full public link that starts with https://"); return; }
        }
        onSave({ title: title.trim(), ...(link ? { url: link } : {}), ...(description.trim() ? { description: description.trim() } : {}) });
      }}>
        <div className="space-y-1.5"><Label htmlFor="work-title">Title</Label><Input id="work-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required placeholder="e.g. Analytics dashboard for a logistics startup" /></div>
        <div className="space-y-1.5"><Label htmlFor="work-url">Link</Label><Input id="work-url" type="url" inputMode="url" value={url} onChange={(e) => { setUrl(e.target.value); setError(""); }} maxLength={500} placeholder="https://" /></div>
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between"><Label htmlFor="work-desc">What you did</Label><span className="text-xs tabular-nums text-muted-foreground">{description.length}/300</span></div>
          <Textarea id="work-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={300} />
        </div>
        {error && <p role="alert" className={cn("text-sm text-destructive")}>{error}</p>}
        <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
          <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" disabled={!title.trim()}>{value.index < 0 ? "Add to portfolio" : "Update"}</Button>
        </DialogFooter>
      </form>
    </Dialog>
  );
}
