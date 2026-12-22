"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import {
  AlertTriangle, Bell, CheckCircle2, ChevronRight, Clock, Globe2, History, KeyRound, Laptop, Link2, Loader2, LogIn, LogOut,
  Mail, Monitor, Moon, Palette, RefreshCw, Settings2, ShieldCheck, Smartphone, Sun, Trash2, Unlink,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { AppleMark, GitHubMark, GoogleMark, MicrosoftMark } from "@/components/auth/brand-icons";
import { OAUTH_ERRORS } from "@/components/auth/social-sign-in";
import { IconTile, Notice, Panel, StatusPill, type Tone } from "@/components/shared/kit";
import { JumpNav, type JumpItem } from "@/components/shared/jump-nav";
import { SectionHero } from "@/components/shared/section-hero";
import { apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { withNext } from "@/lib/safe-next";
import { cn, formatDate, formatRelative } from "@/lib/utils";
import { run } from "./settings-shared";
import { TwoStepPanel, type TwoStep } from "./two-step-settings";

type Session = { id: string; current: boolean; device: string; ipHint: string; method?: string; methodLabel: string; signedInAt?: string; lastSeenAt: string; expiresAt?: string };
type Provider = { id: string; name: string; configured: boolean; linked: boolean; email?: string | null; linkedAt?: string | null; canRemove: boolean };
type Methods = { password: { set: boolean }; providers: Provider[]; twoStep?: TwoStep };
type Preferences = { timeZone: string; currency: string; settlementCurrency: string; currencies: { code: string; name: string }[] };

const SECTIONS: JumpItem[] = [
  { id: "security", label: "Security checkup", icon: ShieldCheck },
  { id: "sessions", label: "Active sessions", icon: Laptop },
  { id: "two-step", label: "Two-step sign-in", icon: Smartphone },
  { id: "methods", label: "Sign-in methods", icon: LogIn },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "appearance", label: "Appearance", icon: Palette },
  { id: "preferences", label: "Region & currency", icon: Globe2 },
];

const MARKS: Record<string, React.ComponentType<{ className?: string }>> = { google: GoogleMark, apple: AppleMark, github: GitHubMark, microsoft: MicrosoftMark };
const PASSWORD_PAGE = "/dashboard/security/password";
const ACTIVITY_PAGE = "/dashboard/security/activity";

const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

/** Account settings: security checkup, sessions, two-step, sign-in methods, notifications, appearance, region. */
export function AccountSettings({ base }: { base: string }) {
  const { user, logout } = useAuth();
  const router = useRouter();
  const freelancer = base.startsWith("/freelancer");
  const [sessions, setSessions] = React.useState<Session[] | null>(null);
  const [twoStep, setTwoStep] = React.useState<TwoStep | null>(null);
  const [methods, setMethods] = React.useState<Methods | null>(null);
  const [prefs, setPrefs] = React.useState<Preferences | null>(null);
  const [loadError, setLoadError] = React.useState(false);
  const [setupSignal, setSetupSignal] = React.useState(0);

  const loadSessions = React.useCallback(async () => {
    const s = await apiGet<{ sessions: Session[] }>("/api/me/sessions");
    if (s) setSessions(s.sessions); else setLoadError(true);
  }, []);
  const loadSecurity = React.useCallback(async () => {
    const [t, m] = await Promise.all([apiGet<TwoStep>("/api/me/two-step"), apiGet<Methods>("/api/me/sign-in-methods")]);
    if (t) setTwoStep(t);
    if (m) setMethods(m);
    if (!t || !m) setLoadError(true);
  }, []);
  const loadPrefs = React.useCallback(async () => {
    const p = await apiGet<Preferences>("/api/me/preferences");
    if (p) setPrefs(p); else setLoadError(true);
  }, []);
  const loadAll = React.useCallback(() => {
    setLoadError(false);
    void loadSessions(); void loadSecurity(); void loadPrefs();
  }, [loadSessions, loadSecurity, loadPrefs]);
  React.useEffect(() => { loadAll(); }, [loadAll]);

  const hasPassword = methods ? methods.password.set : user?.hasPassword !== false;
  const linked = methods?.providers.filter((p) => p.linked) ?? [];
  const methodCount = (hasPassword ? 1 : 0) + linked.length;
  const reauth = (
    <Button size="sm" variant="outline" onClick={() => { logout(); router.push(withNext("/login", base)); }}>
      <LogIn /> Sign in again
    </Button>
  );

  const checks: { id: string; ok: boolean | null; title: string; text: string; action?: React.ReactNode }[] = [
    {
      id: "password", ok: methods ? hasPassword : null, title: hasPassword ? "Password is set" : "No password",
      text: hasPassword ? "Change it if you've used it anywhere else." : "You sign in only with a linked account. A password gives you another way in.",
      action: <Button asChild size="sm" variant="ghost"><Link href={PASSWORD_PAGE}>{hasPassword ? "Change" : "Set one"} <ChevronRight /></Link></Button>,
    },
    {
      id: "two-step", ok: twoStep ? twoStep.enabled : null, title: twoStep?.enabled ? "Two-step sign-in is on" : "Two-step sign-in is off",
      text: twoStep?.enabled ? "A code from your phone is needed at every sign-in." : "Turn it on so a stolen password isn't enough to get in.",
      action: twoStep?.enabled ? undefined : <Button size="sm" variant="ghost" onClick={() => { jump("two-step"); setSetupSignal((n) => n + 1); }}>Turn on <ChevronRight /></Button>,
    },
    ...(twoStep?.enabled ? [{
      id: "codes", ok: twoStep.recoveryCodesLeft >= 3, title: `${twoStep.recoveryCodesLeft} recovery codes left`,
      text: twoStep.recoveryCodesLeft >= 3 ? "Enough to get back in if you lose your phone." : "Make new codes before you run out.",
      action: twoStep.recoveryCodesLeft >= 3 ? undefined : <Button size="sm" variant="ghost" onClick={() => jump("two-step")}>Review <ChevronRight /></Button>,
    }] : []),
    {
      id: "backup", ok: methods ? methodCount >= 2 : null, title: methodCount >= 2 ? `${methodCount} ways to sign in` : "Only one way to sign in",
      text: methodCount >= 2 ? "If one stops working, you can still get in." : "Link Google or another account as a backup.",
      action: methodCount >= 2 ? undefined : <Button size="sm" variant="ghost" onClick={() => jump("methods")}>Link one <ChevronRight /></Button>,
    },
    {
      id: "email", ok: user ? user.emailVerified !== false : null, title: user?.emailVerified === false ? "Email not verified" : "Email verified",
      text: user?.emailVerified === false ? "Security alerts go only to a verified address." : "Security alerts reach you at your sign-in email.",
      action: user?.emailVerified === false ? <Button asChild size="sm" variant="ghost"><Link href={freelancer ? "/freelancer/your-data#email" : "/dashboard/your-data#email"}>Fix <ChevronRight /></Link></Button> : undefined,
    },
  ];
  const known = checks.filter((c) => c.ok !== null);
  const passed = known.filter((c) => c.ok).length;
  const scoreTone: Tone = known.length && passed === known.length ? "success" : passed * 2 >= known.length ? "warning" : "destructive";

  return (
    <div className="space-y-4 sm:space-y-5">
      <SectionHero eyebrow="Account" icon={Settings2} title="Account" accent="settings"
        description="Sign-in security, where you're signed in, notifications and how AutoGig looks for you."
        actions={<Button asChild variant="outline" size="sm"><Link href={freelancer ? "/freelancer/your-data" : "/dashboard/your-data"}>Account &amp; data <ChevronRight /></Link></Button>}
        pulse={[
          { label: "Security checks", value: known.length ? `${passed}/${known.length}` : "—", tone: known.length ? (scoreTone === "destructive" ? "destructive" : scoreTone === "warning" ? "warning" : "success") : "default" },
          { label: "Active sessions", value: sessions ? sessions.length : "—" },
          { label: "Two-step", value: twoStep ? (twoStep.enabled ? "On" : "Off") : "—", tone: twoStep ? (twoStep.enabled ? "success" : "warning") : "default" },
          { label: "Sign-in methods", value: methods ? methodCount : "—" },
        ]} />

      {loadError && (
        <Notice kind="error" title="Some settings couldn't be loaded" action={<Button size="sm" variant="outline" onClick={loadAll}><RefreshCw /> Try again</Button>}>
          Check your connection. Nothing was changed.
        </Notice>
      )}

      <div className="block lg:grid lg:grid-cols-[220px,minmax(0,1fr)] lg:items-start lg:gap-6">
        <JumpNav items={SECTIONS} label="Settings sections" />
        <div className="mt-3 space-y-4 sm:space-y-5 lg:mt-0">
          <Panel id="security" icon={ShieldCheck} tone="success" title="Security checkup" testId="security-checkup"
            description="A quick look at how well your account is protected."
            actions={known.length > 0 && <StatusPill tone={scoreTone}>{passed} of {known.length} done</StatusPill>}
            footer={<Link href={ACTIVITY_PAGE} className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"><History className="size-4" /> See your sign-in history</Link>}>
            <ul className="divide-y divide-border/60">
              {checks.map((c) => (
                <li key={c.id} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                  {c.ok === null ? <Loader2 className="size-5 shrink-0 animate-spin text-muted-foreground" aria-hidden />
                    : c.ok ? <CheckCircle2 className="size-5 shrink-0 text-success" aria-hidden />
                    : <AlertTriangle className="size-5 shrink-0 text-warning" aria-hidden />}
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{c.title}</p>
                    <p className="text-xs text-muted-foreground">{c.text}</p>
                  </div>
                  {c.action && <div className="shrink-0">{c.action}</div>}
                </li>
              ))}
            </ul>
          </Panel>

          <SessionsPanel sessions={sessions} onSessions={setSessions} reload={loadSessions} />

          <TwoStepPanel twoStep={twoStep} hasPassword={hasPassword} run={run} onChanged={() => void loadSecurity()} reauth={reauth} openSignal={setupSignal} />

          <MethodsPanel methods={methods} hasPassword={hasPassword} base={base} onMethods={setMethods} reauth={reauth} />

          <NotificationsPanel freelancer={freelancer} emailVerified={user?.emailVerified !== false} />

          <AppearancePanel />

          <PreferencesPanel prefs={prefs} onPrefs={setPrefs} />
        </div>
      </div>
    </div>
  );
}

function ConfirmDialog({ open, title, children, confirmLabel, onConfirm, onClose, busy, icon: Icon = AlertTriangle }: {
  open: boolean; title: string; children: React.ReactNode; confirmLabel: string; onConfirm: () => void; onClose: () => void; busy?: boolean;
  icon?: typeof AlertTriangle;
}) {
  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <DialogHeader>
        <DialogTitle className="flex items-center gap-2"><Icon className="size-5 text-destructive" /> {title}</DialogTitle>
        <DialogDescription>{children}</DialogDescription>
      </DialogHeader>
      <DialogFooter>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="destructive" onClick={onConfirm} disabled={busy}>{busy && <Loader2 className="animate-spin" />} {confirmLabel}</Button>
      </DialogFooter>
    </Dialog>
  );
}

const isPhone = (device: string) => /iphone|android|ipad|mobile|phone/i.test(device);

function SessionsPanel({ sessions, onSessions, reload }: {
  sessions: Session[] | null; onSessions: (s: Session[]) => void; reload: () => Promise<void>;
}) {
  const { toast } = useToast();
  const [ending, setEnding] = React.useState<Session | null>(null);
  const [othersOpen, setOthersOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const others = (sessions ?? []).filter((s) => !s.current).length;

  const end = async () => {
    if (!ending) return;
    setBusy(true); setError("");
    const res = await run<{ sessions: Session[] }>(`/api/me/sessions/${encodeURIComponent(ending.id)}`, {}, "DELETE");
    setBusy(false);
    if (!res.ok) { setError(res.detail); setEnding(null); if (res.status === 404) void reload(); return; }
    onSessions(res.data.sessions);
    toast({ title: "Session ended", description: `${ending.device || "That device"} has to sign in again.` });
    setEnding(null);
  };
  const signOutOthers = async () => {
    setBusy(true); setError("");
    const res = await run("/api/me/sessions/sign-out-others");
    setBusy(false); setOthersOpen(false);
    if (!res.ok) { setError(res.detail); return; }
    toast({ title: "Signed out everywhere else", description: "Only this browser is still signed in." });
    void reload();
  };

  return (
    <Panel id="sessions" icon={Laptop} tone="info" title="Where you're signed in" testId="sessions-panel"
      description="End any session you don't recognize. Ended sessions have to sign in again."
      actions={<Button variant="outline" size="sm" disabled={busy || others === 0} onClick={() => setOthersOpen(true)}><LogOut /> Sign out everywhere else</Button>}>
      {!sessions ? <p className="text-sm text-muted-foreground">Loading…</p> : (
        <ul className="space-y-2" data-testid="session-list">
          {sessions.map((s) => {
            const Icon = isPhone(s.device) ? Smartphone : Monitor;
            return (
              <li key={s.id} className={cn("flex flex-wrap items-center gap-3 rounded-xl border p-3", s.current && "border-primary/30 bg-primary/[0.04]")} data-testid="session-row">
                <IconTile icon={Icon} tone={s.current ? "primary" : "muted"} size="sm" />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    {s.device || "Unknown device"}
                    {s.current && <StatusPill tone="success">This device</StatusPill>}
                  </p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {[s.methodLabel || "Signed in", s.ipHint || null, s.lastSeenAt ? `active ${formatRelative(s.lastSeenAt)}` : null].filter(Boolean).join(" · ")}
                  </p>
                </div>
                {!s.current && (
                  <Button size="sm" variant="ghost" className="text-destructive hover:text-destructive" disabled={busy} onClick={() => setEnding(s)}
                    aria-label={`End the session on ${s.device || "unknown device"}`}>
                    <LogOut /> End
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted-foreground">
        Sessions from roughly the last hour are listed. Older sign-ins are in your <Link href={ACTIVITY_PAGE} className="text-primary hover:underline">sign-in history</Link>. API keys aren&apos;t sessions.
      </p>
      {error && <Notice kind="error" className="mt-3">{error}</Notice>}
      <ConfirmDialog open={!!ending} title="End this session?" confirmLabel="End session" busy={busy} onConfirm={() => void end()} onClose={() => setEnding(null)} icon={LogOut}>
        {ending?.device || "That device"} will be signed out and has to sign in again.
      </ConfirmDialog>
      <ConfirmDialog open={othersOpen} title="Sign out everywhere else?" confirmLabel="Sign out others" busy={busy} onConfirm={() => void signOutOthers()} onClose={() => setOthersOpen(false)} icon={LogOut}>
        Every other browser and device ({others}) is signed out. This browser stays signed in.
      </ConfirmDialog>
    </Panel>
  );
}

function MethodsPanel({ methods, hasPassword, base, onMethods, reauth }: {
  methods: Methods | null; hasPassword: boolean; base: string; onMethods: (m: Methods) => void; reauth: React.ReactNode;
}) {
  const { toast } = useToast();
  const [linking, setLinking] = React.useState<Provider | null>(null);
  const [removing, setRemoving] = React.useState<Provider | null>(null);
  const [password, setPassword] = React.useState("");
  const [busy, setBusy] = React.useState("");
  const [error, setError] = React.useState("");

  // A link that failed at the provider comes back here with ?link_error=<reason>.
  React.useEffect(() => {
    const url = new URL(window.location.href);
    const reason = url.searchParams.get("link_error");
    if (!reason) return;
    setError(OAUTH_ERRORS[reason] ?? OAUTH_ERRORS.server_error);
    url.searchParams.delete("link_error");
    window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    setTimeout(() => jump("methods"), 300);
  }, []);

  const link = async (p: Provider, pw?: string) => {
    setBusy(p.id); setError("");
    const body: Record<string, string> = { next: base };
    if (hasPassword) body.password = pw ?? "";
    const res = await run<{ url: string }>(`/api/me/sign-in-methods/${p.id}/link`, body);
    if (!res.ok || !res.data.url) { setBusy(""); setError(res.ok ? "The provider didn't answer. Try again." : res.detail); return; }
    window.location.assign(res.data.url);
  };
  const remove = async () => {
    if (!removing) return;
    setBusy(removing.id); setError("");
    const res = await run<Methods>(`/api/me/sign-in-methods/${removing.id}`, {}, "DELETE");
    setBusy("");
    if (!res.ok) { setError(res.detail); setRemoving(null); return; }
    onMethods(res.data);
    toast({ title: `${removing.name} removed`, description: "It can't be used to sign in any more." });
    setRemoving(null);
  };

  return (
    <Panel id="methods" icon={LogIn} tone="primary" title="Sign-in methods" testId="methods-panel"
      description="The ways you can sign in. These are separate from the marketplace profiles you verify in Connected Accounts.">
      <ul className="space-y-2">
        <li className="flex flex-wrap items-center gap-3 rounded-xl border p-3">
          <IconTile icon={KeyRound} tone={hasPassword ? "primary" : "muted"} size="sm" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">Email and password</p>
            <p className="text-xs text-muted-foreground">{hasPassword ? "Set" : "Not set: you sign in with a linked account"}</p>
          </div>
          <Button asChild size="sm" variant="outline"><Link href={PASSWORD_PAGE}>{hasPassword ? "Change password" : "Set a password"}</Link></Button>
        </li>
        {!methods && <li className="text-sm text-muted-foreground">Loading…</li>}
        {methods?.providers.map((p) => {
          const Mark = MARKS[p.id];
          return (
            <li key={p.id} className={cn("flex flex-wrap items-center gap-3 rounded-xl border p-3", !p.configured && !p.linked && "opacity-70")} data-testid="method-row">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl border bg-background">
                {Mark ? <Mark className="size-4" /> : <Link2 className="size-4" />}
              </span>
              <div className="min-w-0 flex-1">
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  {p.name}
                  {p.linked && <StatusPill tone="success">Linked</StatusPill>}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {p.linked ? [p.email, p.linkedAt ? `since ${formatDate(p.linkedAt)}` : null].filter(Boolean).join(" · ") || "Linked"
                    : p.configured ? "Not linked" : "Not available on this server yet"}
                </p>
              </div>
              {p.linked ? (
                <Button size="sm" variant="ghost" className="text-destructive hover:text-destructive" disabled={!!busy || !p.canRemove}
                  title={p.canRemove ? undefined : "This is your only way to sign in"} onClick={() => setRemoving(p)}>
                  <Unlink /> Remove
                </Button>
              ) : (
                <Button size="sm" variant="outline" disabled={!!busy || !p.configured}
                  onClick={() => { setError(""); if (hasPassword) { setPassword(""); setLinking(p); } else void link(p); }}>
                  {busy === p.id ? <Loader2 className="animate-spin" /> : <Link2 />} Link
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      {methods && methods.providers.some((p) => p.linked && !p.canRemove) && (
        <p className="mt-3 text-xs text-muted-foreground">You can&apos;t remove your only way to sign in. Set a password or link another account first.</p>
      )}
      {error && <Notice kind="error" className="mt-3" testId="methods-message" action={/sign in again/i.test(error) ? reauth : undefined}>{error}</Notice>}

      <Dialog open={!!linking} onOpenChange={(v) => { if (!v) setLinking(null); }}>
        <form onSubmit={(e) => { e.preventDefault(); if (linking) void link(linking, password); }}>
          <DialogHeader>
            <DialogTitle>Link {linking?.name}</DialogTitle>
            <DialogDescription>Confirm it&apos;s you. You&apos;ll go to {linking?.name} to approve, then come back here.</DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="link-pw">Current password</Label>
            <Input id="link-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />
          </div>
          {error && <Notice kind="error" className="mt-3">{error}</Notice>}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => setLinking(null)}>Cancel</Button>
            <Button type="submit" disabled={!password || !!busy}>{busy && <Loader2 className="animate-spin" />} Continue to {linking?.name}</Button>
          </DialogFooter>
        </form>
      </Dialog>
      <ConfirmDialog open={!!removing} title={`Remove ${removing?.name ?? ""}?`} confirmLabel="Remove" busy={!!busy} onConfirm={() => void remove()} onClose={() => setRemoving(null)} icon={Trash2}>
        You won&apos;t be able to sign in with {removing?.name}{removing?.email ? ` (${removing.email})` : ""} until you link it again here.
      </ConfirmDialog>
    </Panel>
  );
}

type Notif = { id: string; read?: boolean };

function NotificationsPanel({ freelancer, emailVerified }: { freelancer: boolean; emailVerified: boolean }) {
  const { toast } = useToast();
  const [unread, setUnread] = React.useState<number | null>(null);
  const [delivery, setDelivery] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(async () => {
    const list = await apiGet<Notif[] | { items: Notif[] }>("/api/notifications");
    const items = Array.isArray(list) ? list : list?.items;
    setUnread(items ? items.filter((n) => !n.read).length : null);
  }, []);
  React.useEffect(() => {
    void load();
    void apiGet<{ emailVerification?: { delivery?: string } }>("/api/auth/providers").then((p) => setDelivery(p?.emailVerification?.delivery ?? null));
  }, [load]);
  const readAll = async () => {
    setBusy(true);
    const res = await run("/api/notifications/read-all");
    setBusy(false);
    if (!res.ok) { toast({ title: "Couldn't mark them read", description: res.detail }); return; }
    setUnread(0);
    toast({ title: "All notifications marked read" });
  };
  const emails = [
    "Someone signs in from a device or network your account hasn't used",
    "Your password changes",
    "Your sign-in email changes (the old address is told too)",
    "Two-step sign-in is turned on or off, new recovery codes are made, or a recovery code is used",
    "A sign-in method is linked or removed",
  ];
  return (
    <Panel id="notifications" icon={Bell} tone="warning" title="Notifications" testId="notifications-panel"
      description="What AutoGig tells you, and where.">
      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border bg-muted/20 p-4">
          <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">In the app</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums" data-testid="unread-count">{unread ?? "—"}</p>
          <p className="text-xs text-muted-foreground">unread in-app notifications, such as job matches, payment reminders and security alerts</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button asChild size="sm" variant="outline"><Link href={freelancer ? "/freelancer/notifications" : "/dashboard/notifications"}>Open notifications</Link></Button>
            <Button size="sm" variant="ghost" disabled={busy || !unread} onClick={() => void readAll()}>{busy && <Loader2 className="animate-spin" />} Mark all read</Button>
          </div>
        </div>
        <div className="space-y-2">
          <p className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground"><Mail className="size-3.5" /> Security emails</p>
          <p className="text-xs text-muted-foreground">Always sent to your verified sign-in email, so you hear about changes you didn&apos;t make. They can&apos;t be turned off.</p>
          <ul className="space-y-1.5 text-sm">
            {emails.map((e) => <li key={e} className="flex gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />{e}</li>)}
          </ul>
          {delivery && delivery !== "email" && <Notice kind="warning">Email isn&apos;t set up on this server yet, so these aren&apos;t sent right now.</Notice>}
          {delivery === "email" && !emailVerified && <Notice kind="warning">Your email isn&apos;t verified, so these aren&apos;t sent yet.</Notice>}
        </div>
      </div>
    </Panel>
  );
}

const THEMES = [
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "system", label: "System", icon: Monitor },
] as const;

function ThemePreview({ mode }: { mode: "light" | "dark" | "system" }) {
  const pane = (dark: boolean) => (
    <div className={cn("flex h-full flex-1 gap-1 p-1.5", dark ? "bg-zinc-900" : "bg-zinc-50")}>
      <div className={cn("w-1/4 rounded", dark ? "bg-zinc-800" : "bg-white ring-1 ring-zinc-200")} />
      <div className="flex flex-1 flex-col gap-1">
        <div className="h-2 w-2/3 rounded bg-violet-500/80" />
        <div className={cn("flex-1 rounded", dark ? "bg-zinc-800" : "bg-white ring-1 ring-zinc-200")} />
      </div>
    </div>
  );
  return (
    <div className="flex h-16 overflow-hidden rounded-lg border" aria-hidden>
      {mode === "system" ? <>{pane(false)}{pane(true)}</> : pane(mode === "dark")}
    </div>
  );
}

function AppearancePanel() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const current = mounted ? theme ?? "system" : undefined;
  return (
    <Panel id="appearance" icon={Palette} tone="info" title="Appearance" testId="appearance-panel"
      description="Choose how AutoGig looks. Saved in this browser.">
      <div role="radiogroup" aria-label="Theme" className="grid grid-cols-3 gap-2 sm:gap-3">
        {THEMES.map((t) => {
          const on = current === t.id;
          return (
            <button key={t.id} type="button" role="radio" aria-checked={on} onClick={() => setTheme(t.id)} data-testid={`theme-${t.id}`}
              className={cn("rounded-xl border p-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                on ? "border-primary bg-primary/[0.06] ring-1 ring-primary" : "hover:bg-accent")}>
              <ThemePreview mode={t.id} />
              <span className="mt-2 flex items-center gap-1.5 text-sm font-medium"><t.icon className={cn("size-4", on ? "text-primary" : "text-muted-foreground")} />{t.label}</span>
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-xs text-muted-foreground">System follows your device&apos;s light or dark setting.</p>
    </Panel>
  );
}

function zones(current: string): Record<string, string[]> {
  let list: string[] = [];
  try { list = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? []; } catch { list = []; }
  const all = Array.from(new Set(["UTC", current, ...list])).filter(Boolean);
  const groups: Record<string, string[]> = {};
  for (const z of all) {
    const region = z.includes("/") ? z.split("/")[0] : "Other";
    (groups[region] ??= []).push(z);
  }
  for (const k of Object.keys(groups)) groups[k].sort();
  return groups;
}

function PreferencesPanel({ prefs, onPrefs }: { prefs: Preferences | null; onPrefs: (p: Preferences) => void }) {
  const [tz, setTz] = React.useState("");
  const [currency, setCurrency] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null);
  const [now, setNow] = React.useState<Date | null>(null);
  const [deviceTz, setDeviceTz] = React.useState("");
  React.useEffect(() => { if (prefs) { setTz(prefs.timeZone); setCurrency(prefs.currency); } }, [prefs]);
  React.useEffect(() => {
    setNow(new Date());
    try { setDeviceTz(Intl.DateTimeFormat().resolvedOptions().timeZone); } catch { /* old browser */ }
    const t = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(t);
  }, []);
  const groups = React.useMemo(() => zones(tz || prefs?.timeZone || "UTC"), [tz, prefs?.timeZone]);
  const dirty = !!prefs && (tz !== prefs.timeZone || currency !== prefs.currency);
  let clock = "";
  try { if (now && tz) clock = now.toLocaleString(undefined, { timeZone: tz, weekday: "short", hour: "2-digit", minute: "2-digit" }); } catch { clock = ""; }

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!prefs) return;
    setBusy(true); setMsg(null);
    const body: Record<string, string> = {};
    if (tz !== prefs.timeZone) body.timeZone = tz;
    if (currency !== prefs.currency) body.currency = currency;
    const res = await run<Preferences>("/api/me/preferences", body, "PATCH");
    setBusy(false);
    if (!res.ok) { setMsg({ ok: false, text: res.detail }); return; }
    onPrefs(res.data);
    setMsg({ ok: true, text: "Preferences saved." });
  };

  return (
    <Panel id="preferences" icon={Globe2} tone="success" title="Region & currency" testId="preferences-panel"
      description="Used to show times and amounts the way you read them.">
      {!prefs ? <p className="text-sm text-muted-foreground">Loading…</p> : (
        <form onSubmit={save} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="pref-tz">Time zone</Label>
              <Select id="pref-tz" value={tz} onChange={(e) => { setTz(e.target.value); setMsg(null); }}>
                {Object.entries(groups).sort(([a], [b]) => a.localeCompare(b)).map(([region, list]) => (
                  <optgroup key={region} label={region}>
                    {list.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
                  </optgroup>
                ))}
              </Select>
              <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                {clock && <span className="inline-flex items-center gap-1"><Clock className="size-3" /> {clock} there now</span>}
                {deviceTz && deviceTz !== tz && (
                  <button type="button" className="font-medium text-primary hover:underline" onClick={() => { setTz(deviceTz); setMsg(null); }}>
                    Use this device&apos;s ({deviceTz.replace(/_/g, " ")})
                  </button>
                )}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="pref-currency">Display currency</Label>
              <Select id="pref-currency" value={currency} onChange={(e) => { setCurrency(e.target.value); setMsg(null); }}>
                {prefs.currencies.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
              </Select>
              <p className="text-xs text-muted-foreground">A display choice only: payments and payouts stay in {prefs.settlementCurrency}, and amounts aren&apos;t converted.</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" variant="gradient" disabled={!dirty || busy} data-testid="preferences-save">{busy && <Loader2 className="animate-spin" />} Save preferences</Button>
            {dirty && <Button type="button" variant="ghost" onClick={() => { setTz(prefs.timeZone); setCurrency(prefs.currency); }}>Discard</Button>}
          </div>
          {msg && <Notice kind={msg.ok ? "success" : "error"} testId="preferences-message">{msg.text}</Notice>}
          <p className="text-xs text-muted-foreground">A new Agent Fleet starts with this time zone for its quiet hours. Existing fleets keep their own.</p>
        </form>
      )}
    </Panel>
  );
}
