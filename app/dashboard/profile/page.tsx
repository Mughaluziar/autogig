"use client";
import * as React from "react";
import { DollarSign, ExternalLink, Globe, Link2, MapPin, Radar, ShieldCheck, Sparkles, Target, UserCog } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Notice, Panel } from "@/components/shared/kit";
import { PlatformLogo } from "@/components/shared/platform-logo";
import {
  ChipEditor, LinkRow, ProfileIdentity, RateField, SaveBar, type CompletionItem,
} from "@/components/profile/profile-kit";
import { useProfilePhoto } from "@/components/shared/photo-picker";
import { apiCall, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatCurrency } from "@/lib/utils";

const PLATFORMS = ["Upwork", "Fiverr", "LinkedIn", "GitHub", "Portfolio site"] as const;
const PLACEHOLDER: Record<string, string> = {
  Upwork: "https://www.upwork.com/freelancers/~…", Fiverr: "https://www.fiverr.com/you", LinkedIn: "https://www.linkedin.com/company/you",
  GitHub: "https://github.com/you", "Portfolio site": "https://youragency.com",
};

type Form = { title: string; rate: string; location: string; bio: string; skills: string[]; links: Record<string, string>; available: boolean; radar: string[] };
const EMPTY_LINKS = Object.fromEntries(PLATFORMS.map((p) => [p, ""])) as Record<string, string>;
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const badUrl = (u: string) => {
  if (!u.trim()) return false;
  try { const x = new URL(u.trim()); return x.protocol !== "https:" && x.protocol !== "http:"; } catch { return true; }
};

/** The agency's public-facing profile (stored in settings) plus the Job Radar skills that drive matching. */
export default function ProfilePage() {
  const { user, demoMode } = useAuth();
  const photo = useProfilePhoto();
  const [base, setBase] = React.useState<Form | null>(null);
  const [form, setForm] = React.useState<Form | null>(null);
  const [loadError, setLoadError] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null);

  const load = React.useCallback(async () => {
    setLoadError(false);
    const [d, r] = await Promise.all([
      apiGet<{ profile?: Record<string, unknown> }>("/api/settings"),
      apiGet<{ skills?: string[] }>("/api/radar/profile"),
    ]);
    if (!d) { setLoadError(true); if (!demoMode) return; }
    const pr = (d?.profile ?? {}) as Record<string, unknown>;
    const links = pr.links && typeof pr.links === "object" ? (pr.links as Record<string, unknown>) : {};
    const next: Form = {
      title: typeof pr.title === "string" ? pr.title : "",
      rate: pr.rate !== undefined && pr.rate !== null ? String(pr.rate) : "",
      location: typeof pr.location === "string" ? pr.location : "",
      bio: typeof pr.bio === "string" ? pr.bio : "",
      skills: Array.isArray(pr.skills) ? pr.skills.map(String) : [],
      links: { ...EMPTY_LINKS, ...Object.fromEntries(Object.entries(links).map(([k, v]) => [k, typeof v === "string" ? v : ""])) },
      available: typeof pr.available === "boolean" ? pr.available : true,
      radar: r?.skills ?? [],
    };
    setBase(next); setForm(next);
  }, [demoMode]);
  React.useEffect(() => { void load(); }, [load]);

  const set = <K extends keyof Form>(key: K, value: Form[K]) => { setForm((f) => (f ? { ...f, [key]: value } : f)); setMsg(null); };
  const dirty = !!form && !!base && !same(form, base);
  const rateNum = form && form.rate.trim() !== "" ? Number(form.rate) : null;
  const rateBad = rateNum !== null && (!Number.isFinite(rateNum) || rateNum < 0 || rateNum > 10000);
  const badLinks = form ? PLATFORMS.filter((p) => badUrl(form.links[p] ?? "")) : [];

  async function save() {
    if (!form || !base) return;
    if (rateBad) { setMsg({ ok: false, text: "Enter an hourly rate between $0 and $10,000." }); return; }
    if (badLinks.length) { setMsg({ ok: false, text: `Check the ${badLinks.join(", ")} link: it must start with https://.` }); return; }
    setSaving(true); setMsg(null);
    const profileChanged = !same({ ...form, radar: [] }, { ...base, radar: [] });
    if (profileChanged) {
      const links = Object.fromEntries(Object.entries(form.links).map(([k, v]) => [k, v.trim()]));
      const res = await apiCall<{ detail?: unknown }>("/api/settings", {
        profile: { title: form.title.trim(), rate: form.rate.trim(), location: form.location.trim(), bio: form.bio.trim(), skills: form.skills, links, available: form.available },
      }, "PATCH");
      if (!res || res.status >= 400) {
        setSaving(false);
        setMsg({ ok: false, text: res && typeof res.data.detail === "string" ? res.data.detail : res ? "Couldn't save. Check the values and try again." : "Can't reach the server. Nothing was saved." });
        return;
      }
    }
    let radar = base.radar;
    let note = "";
    if (!same(form.radar, base.radar)) {
      const r = await apiCall<{ skills?: string[] }>("/api/radar/profile", { skills: form.radar }, "PUT");
      if (r && r.status < 400) radar = r.data.skills ?? form.radar;
      else note = " Job Radar skills weren't saved: try again.";
    }
    const savedForm = { ...form, radar };
    setBase(savedForm); setForm(note ? form : savedForm);
    setSaving(false);
    setMsg({ ok: !note, text: `Profile saved.${note}` });
  }

  const completion: CompletionItem[] = form ? [
    { id: "photo", label: "Add a photo", done: !!photo, target: "profile-identity" },
    { id: "title", label: "Headline", done: !!form.title.trim(), target: "ap-title" },
    { id: "bio", label: "About", done: form.bio.trim().length >= 40, target: "ap-bio" },
    { id: "rate", label: "Hourly rate", done: rateNum !== null && rateNum > 0, target: "ap-rate" },
    { id: "location", label: "Location", done: !!form.location.trim(), target: "ap-location" },
    { id: "skills", label: "3+ skills", done: form.skills.length >= 3, target: "ap-skills" },
    { id: "links", label: "A profile link", done: PLATFORMS.some((p) => (form.links[p] ?? "").trim()), target: "ap-links" },
    { id: "radar", label: "Job Radar skills", done: form.radar.length > 0, target: "ap-radar" },
  ] : [];

  return (
    <div className="mx-auto max-w-6xl space-y-5 sm:space-y-6">
      <div id="profile-identity">
        <ProfileIdentity name={user?.company || user?.name || ""} headline={form?.title.trim() ?? ""} roleLabel="Agency profile"
          available={form ? { on: form.available, label: form.available ? "Taking new work" : "Not taking work" } : null}
          facts={[
            ...(form?.location.trim() ? [{ icon: MapPin, text: form.location.trim() }] : []),
            ...(rateNum ? [{ icon: DollarSign, text: `${formatCurrency(rateNum)}/h` }] : []),
          ]}
          completion={completion} />
      </div>

      {demoMode && <Notice kind="info">This is the demo: profile changes need a signed-in account and aren&apos;t saved here.</Notice>}
      {loadError && !demoMode && <Notice kind="error" title="Your profile couldn't be loaded">Check your connection and reload the page. Nothing was changed.</Notice>}
      {!form && !loadError && <p className="text-sm text-muted-foreground">Loading your profile…</p>}

      {form && (
        <div className="grid gap-5 lg:grid-cols-3 lg:gap-6">
          <div className="space-y-5 lg:col-span-2">
            <Panel icon={Sparkles} title="About your agency" description="How your agency introduces itself. Saved to your account.">
              <div className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="ap-title">Headline</Label>
                  <Input id="ap-title" value={form.title} maxLength={120} placeholder="e.g. Design and engineering studio for SaaS teams" onChange={(e) => set("title", e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-baseline justify-between"><Label htmlFor="ap-bio">About</Label><span className="text-xs tabular-nums text-muted-foreground">{form.bio.length}/1000</span></div>
                  <Textarea id="ap-bio" rows={5} maxLength={1000} value={form.bio} placeholder="What your team does best, who you've done it for, and how you work." onChange={(e) => set("bio", e.target.value)} />
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor="ap-location">Location</Label>
                    <Input id="ap-location" value={form.location} maxLength={80} placeholder="City, country or Remote" onChange={(e) => set("location", e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="ap-rate">Typical hourly rate (USD)</Label>
                    <RateField id="ap-rate" value={form.rate} onChange={(v) => set("rate", v)} />
                    {rateBad && <p className="text-xs text-destructive">Between $0 and $10,000.</p>}
                  </div>
                </div>
                <div className="flex items-center justify-between gap-3 rounded-xl border bg-muted/20 p-3">
                  <div>
                    <p className="text-sm font-medium">Taking new work</p>
                    <p className="text-xs text-muted-foreground">Shown on your profile.</p>
                  </div>
                  <Switch checked={form.available} onCheckedChange={(v) => set("available", v)} />
                </div>
              </div>
            </Panel>

            <Panel icon={Target} title="Skills" description="What your team offers, shown with your profile.">
              <ChipEditor id="ap-skills" value={form.skills} onChange={(v) => set("skills", v)} max={30}
                suggestions={form.radar} suggestionsLabel={form.radar.length ? "From your Job Radar skills" : undefined} />
            </Panel>

            <Panel id="ap-links" icon={Link2} tone="info" title="Profile links" description="Where clients can find you. Only https:// links.">
              <ul className="space-y-3">
                {PLATFORMS.map((p) => {
                  const v = form.links[p] ?? "";
                  const bad = badUrl(v);
                  const id = `ap-link-${p.toLowerCase().replace(/\s+/g, "-")}`;
                  return (
                    <li key={p} className="grid gap-1.5 sm:grid-cols-[9rem,1fr] sm:items-center">
                      <Label htmlFor={id} className="flex items-center gap-2">
                        {p === "Portfolio site" ? <span className="flex size-7 items-center justify-center rounded-lg bg-muted text-muted-foreground"><Globe className="size-3.5" /></span> : <PlatformLogo platform={p} size={28} />}
                        {p}
                      </Label>
                      <div className="flex items-center gap-2">
                        <Input id={id} type="url" inputMode="url" value={v} placeholder={PLACEHOLDER[p]} aria-invalid={bad || undefined}
                          className={bad ? "border-destructive focus-visible:ring-destructive" : undefined}
                          onChange={(e) => set("links", { ...form.links, [p]: e.target.value })} />
                        {v.trim() && !bad && (
                          <a href={v.trim()} target="_blank" rel="noopener noreferrer nofollow" aria-label={`Open your ${p} link`}
                            className="flex size-10 shrink-0 items-center justify-center rounded-md border text-muted-foreground hover:text-primary"><ExternalLink className="size-4" /></a>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </Panel>
          </div>

          <aside className="space-y-5">
            <Panel id="matching" icon={Radar} title="Matching" description="What AutoGig uses to find work for you.">
              <div className="space-y-3">
                <div>
                  <Label htmlFor="ap-radar">Job Radar search skills</Label>
                  <div className="mt-1.5"><ChipEditor id="ap-radar" value={form.radar} onChange={(v) => set("radar", v)} max={40} placeholder="Add a search skill" /></div>
                  <p className="mt-1 text-xs text-muted-foreground">Job Radar searches these when you don&apos;t type a query, and your Agent Fleet starts from them.</p>
                </div>
                <LinkRow href="/dashboard/job-radar" icon={Radar} title="Job Radar" body="Search and save jobs that fit" />
                <LinkRow href="/dashboard/connected-accounts" icon={ShieldCheck} title="Marketplace profiles" body="Verify the profiles you bid from" />
              </div>
            </Panel>
            <Panel icon={UserCog} tone="muted" title="Name & sign-in email">
              <p className="text-sm text-muted-foreground">{user?.name}{user?.email ? <> · <span className="break-all">{user.email}</span></> : null}</p>
              <div className="mt-3"><LinkRow href="/dashboard/your-data" icon={UserCog} title="Change name or email" body="In Account & data" /></div>
            </Panel>
          </aside>
        </div>
      )}

      {form && base && (
        <SaveBar dirty={dirty} saving={saving} onSave={() => void save()} onDiscard={() => { setForm(base); setMsg(null); }} message={msg}
          disabled={demoMode || rateBad || badLinks.length > 0} />
      )}
    </div>
  );
}
