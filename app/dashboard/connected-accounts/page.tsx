"use client";
import * as React from "react";
import {
  AtSign, BadgeCheck, CheckCircle2, ExternalLink, FileUp, KeyRound, Link2, Loader2, Pencil, Plug, Plus, RefreshCw,
  Search, ShieldCheck, Sparkles, Trash2, X,
} from "lucide-react";
import { apiCall, apiGet } from "@/lib/api";
import { useProfileImport } from "@/lib/profile-import";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { SectionHero } from "@/components/shared/section-hero";
import { PlatformLogo } from "@/components/shared/platform-logo";
import {
  CopyButton, EmptyPanel, Eyebrow, FilterChips, Notice, Panel, SkeletonCards, StatusPill, Stepper, type Step, type Tone,
} from "@/components/shared/kit";
import { AccountsNav } from "@/components/dashboard/accounts-nav";
import {
  ConnectionsPanelView, HealthIndicator, ReconnectDialog, healthOf, needsAttention, useAccountConnections,
} from "@/components/dashboard/connection-health";
import type { ConnectionHealth, OrderAccount } from "@/lib/orders";
import { cn, formatDate, formatRelative } from "@/lib/utils";

/** Shapes: docs/marketplace-accounts.md (backend/app/accounts/service.py account_out, platforms.py out). */
type Platform = {
  id: string; name: string; domains?: string[]; emailDomains?: string[]; profileUrlExample?: string | null;
  methods: { profileCode: boolean; platformEmail: boolean }; codeWhere?: string | null;
};
type Account = {
  id: string; platform: string; platformName: string; handle: string; profileUrl?: string | null;
  level: "self_declared" | "verified" | "connected";
  verification?: { method?: string; verifiedAt?: string } | null;
  code?: { value: string; where: string; expiresAt?: string } | null;
  connection?: { kind: string; label: string; ordersAccountId?: string; health?: ConnectionHealth } | null;
  createdAt?: string; updatedAt?: string;
};
type Filter = "all" | "attention" | "unverified" | "verified";

const LEVEL: Record<Account["level"], { label: string; tone: Tone }> = {
  self_declared: { label: "Not verified", tone: "warning" },
  verified: { label: "Verified", tone: "success" },
  connected: { label: "API connected", tone: "primary" },
};
const METHOD_LABEL: Record<string, string> = { profile_code: "code in your public profile", platform_email: "an original email from the platform" };

export default function ConnectedAccountsPage() {
  const [accounts, setAccounts] = React.useState<Account[]>([]);
  const [platforms, setPlatforms] = React.useState<Platform[]>([]);
  const [loaded, setLoaded] = React.useState(false);
  const [busy, setBusy] = React.useState("");
  const [error, setError] = React.useState("");
  const [notice, setNotice] = React.useState("");
  const [fresh, setFresh] = React.useState("");
  const [filter, setFilter] = React.useState<Filter>("all");
  const [setupOpen, setSetupOpen] = React.useState(false);
  const [removing, setRemoving] = React.useState<Account | null>(null);
  const [editing, setEditing] = React.useState<Account | null>(null);
  const [reconnecting, setReconnecting] = React.useState<OrderAccount | null>(null);
  const connections = useAccountConnections();

  const reload = React.useCallback(async () => {
    try {
      const data = await apiGet<{ accounts: Account[]; platforms: Platform[] }>("/api/marketplace-accounts");
      if (!data) throw new Error("unavailable");
      setAccounts(data.accounts); setPlatforms(data.platforms); setError("");
    } catch { setError("Marketplace profiles could not be loaded. Check your connection and try again."); }
    finally { setLoaded(true); }
  }, []);
  React.useEffect(() => { void reload(); }, [reload]);
  useProfileImport(reload);
  // With nothing saved yet, the guided setup is the page.
  React.useEffect(() => { if (loaded && !error && accounts.length === 0) setSetupOpen(true); }, [loaded, error, accounts.length]);

  /** Run an account action; the server's `detail` is shown when it refuses. Resolves to the response body, or null. */
  const action = async <T extends object = Record<string, unknown>>(key: string, path: string, method: "POST" | "PATCH" | "DELETE" = "POST", body: object = {}) => {
    setBusy(key); setError(""); setNotice("");
    try {
      const res = await apiCall<T & { detail?: unknown }>(path, body, method);
      if (!res) throw new Error("Can't reach the server. Nothing was changed.");
      if (res.status >= 400) throw new Error(typeof res.data?.detail === "string" ? res.data.detail : "The request could not be completed.");
      await reload();
      return res.data as T;
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The request failed."); return null; }
    finally { setBusy(""); }
  };

  const upload = (account: Account, file?: File) => {
    if (!file) return;
    if (file.size > 1_000_000) { setError("Upload a single original email under 1 MB (.eml)."); return; }
    const reader = new FileReader();
    reader.onload = () => {
      const eml = String(reader.result || "").split(",")[1];
      if (!eml) { setError("The email file could not be read."); return; }
      void action<Account>(`email:${account.id}`, `/api/marketplace-accounts/${encodeURIComponent(account.id)}/verify/email`, "POST", { eml })
        .then((acc) => { if (acc && acc.level !== "self_declared") setNotice(`${account.platformName} · @${account.handle} is verified.`); });
    };
    reader.onerror = () => setError("The email file could not be read.");
    reader.readAsDataURL(file);
  };

  const orderAccount = (a: Account) => connections.accounts?.find((o) => o.id === a.connection?.ordersAccountId) ?? null;
  const platformOf = (a: Account) => platforms.find((x) => x.id === a.platform || x.name === a.platformName);
  const attention = (a: Account) => a.level === "self_declared" || needsAttention(a.connection?.health);
  const verified = accounts.filter((a) => a.level !== "self_declared").length;
  const apiHealthy = (connections.accounts ?? []).filter((a) => healthOf(a).status === "healthy").length;
  const toFix = accounts.filter((a) => needsAttention(a.connection?.health)).length;

  const shown = accounts.filter((a) => filter === "all" ? true : filter === "attention" ? attention(a)
    : filter === "unverified" ? a.level === "self_declared" : a.level !== "self_declared");

  return (
    <main className="mx-auto max-w-6xl space-y-5 pb-8 sm:space-y-6" data-testid="connected-accounts">
      <SectionHero
        eyebrow="Accounts"
        icon={Plug}
        title="Connected"
        accent="Accounts"
        description="Save your marketplace profiles, prove they're yours, and watch the API connections that sync your orders. A verified profile is not an API connection and authorizes nothing."
        actions={<Button variant="gradient" className="h-10 rounded-full px-5" onClick={() => { setSetupOpen(true); requestAnimationFrame(() => document.getElementById("add-profile")?.scrollIntoView({ behavior: "smooth", block: "start" })); }}><Plus /> Add a profile</Button>}
        pulse={loaded && !error ? [
          { label: "Profiles", value: String(accounts.length), icon: AtSign, hint: `${platforms.length} marketplaces supported` },
          { label: "Verified", value: `${verified}/${accounts.length}`, icon: BadgeCheck, tone: accounts.length && verified === accounts.length ? "success" : "default", hint: accounts.length - verified ? `${accounts.length - verified} to verify` : accounts.length ? "All verified" : "Add one to start" },
          { label: "Order sync", value: String(apiHealthy), icon: RefreshCw, hint: connections.live ? "API connections healthy" : "Needs the server", tone: apiHealthy ? "success" : "default" },
          { label: "Needs attention", value: String(toFix), icon: ShieldCheck, tone: toFix ? "warning" : "default", hint: toFix ? "Reconnect to resume sync" : "Nothing to fix" },
        ] : undefined}
      />
      <AccountsNav />

      {error && <Notice kind="error" onDismiss={() => setError("")} action={!loaded || !accounts.length ? <Button size="sm" variant="outline" onClick={() => void reload()}><RefreshCw /> Try again</Button> : undefined}>{error}</Notice>}
      {notice && <Notice kind="success" onDismiss={() => setNotice("")}>{notice}</Notice>}

      {setupOpen && platforms.length > 0 && (
        <GuidedSetup platforms={platforms} busy={busy === "add"} canClose={accounts.length > 0} onClose={() => setSetupOpen(false)}
          onAdd={async (body) => {
            const acc = await action<Account>("add", "/api/marketplace-accounts", "POST", body);
            if (!acc) return false;
            setFresh(acc.id); setFilter("all"); setSetupOpen(false);
            setNotice(`${acc.platformName} · @${acc.handle} saved. Verify it below to show agencies and clients it's really yours.`);
            requestAnimationFrame(() => document.getElementById(`acc-${acc.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }));
            return true;
          }} />
      )}

      <section aria-labelledby="profiles-heading" className="space-y-3">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-end xl:justify-between">
          <div className="min-w-0">
            <h2 id="profiles-heading" className="text-lg font-semibold tracking-tight">Marketplace profiles</h2>
            <p className="text-sm text-muted-foreground">Each profile moves from saved, to verified, to API connected where the marketplace allows it.</p>
          </div>
          {accounts.length > 0 && (
            <FilterChips label="Filter profiles" value={filter} onChange={setFilter} className="min-w-0 xl:shrink-0" chips={[
              { id: "all", label: "All", count: accounts.length },
              { id: "attention", label: "Needs action", count: accounts.filter(attention).length, tone: "warning" },
              { id: "unverified", label: "Not verified", count: accounts.length - verified },
              { id: "verified", label: "Verified", count: verified, tone: "success" },
            ]} />
          )}
        </div>

        {!loaded ? <SkeletonCards count={2} className="md:grid-cols-2" /> : accounts.length === 0 ? (
          !error && !setupOpen && (
            <EmptyPanel icon={Plug} title="No marketplace profiles yet" action={<Button variant="gradient" onClick={() => setSetupOpen(true)}><Plus /> Add your first profile</Button>}>
              Add the profiles you already have on Upwork, Fiverr, LinkedIn and other marketplaces, then verify them.
            </EmptyPanel>
          )
        ) : shown.length === 0 ? (
          <p className="rounded-2xl border border-dashed p-6 text-center text-sm text-muted-foreground">No profiles match this filter. <button type="button" className="font-medium text-primary hover:underline" onClick={() => setFilter("all")}>Show all</button></p>
        ) : (
          <ul className="grid gap-3 md:grid-cols-2" aria-label="Marketplace profiles">
            {shown.map((account) => (
              <ProfileCard key={account.id} account={account} platform={platformOf(account)} busy={busy} highlight={fresh === account.id}
                linked={orderAccount(account)}
                onCode={() => void action(`code:${account.id}`, `/api/marketplace-accounts/${encodeURIComponent(account.id)}/code`)}
                onVerify={() => void action<Account>(`verify:${account.id}`, `/api/marketplace-accounts/${encodeURIComponent(account.id)}/verify/profile`)
                  .then((acc) => { if (acc && acc.level !== "self_declared") setNotice(`${account.platformName} · @${account.handle} is verified.`); })}
                onUpload={(file) => upload(account, file)}
                onReconnect={(o) => setReconnecting(o)}
                onEdit={() => setEditing(account)}
                onRemove={() => setRemoving(account)} />
            ))}
          </ul>
        )}
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground"><ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          Official API authorization is available only where a provider connection has been configured and approved. Profile verification alone grants no permissions.</p>
      </section>

      <ConnectionsPanelView connections={connections} title="Order sync connections" className="panel p-4 sm:p-5" />

      <HowItWorks />

      <ReconnectDialog account={reconnecting} integrationId={reconnecting ? connections.integrationFor(reconnecting.platform) : null}
        onClose={() => setReconnecting(null)}
        onDone={() => { setReconnecting(null); void connections.reload(); void reload(); }} />
      <EditDialog account={editing} busy={busy === "edit"} onClose={() => setEditing(null)}
        onSave={async (body) => {
          if (!editing) return;
          const acc = await action<Account>("edit", `/api/marketplace-accounts/${encodeURIComponent(editing.id)}`, "PATCH", body);
          if (acc) { setEditing(null); setNotice(`${acc.platformName} · @${acc.handle} updated.`); }
        }} />
      {removing && (
        <Dialog open onOpenChange={(v) => !v && !busy && setRemoving(null)}>
          <DialogHeader>
            <DialogTitle>Remove {removing.platformName} · @{removing.handle}?</DialogTitle>
            <DialogDescription>The profile and its verification are removed from AutoGig. Order accounts and their API connections are not affected. You can add it again later, but you will need to verify it again.</DialogDescription>
          </DialogHeader>
          <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
            <Button variant="outline" onClick={() => setRemoving(null)} disabled={!!busy}>Keep it</Button>
            <Button variant="destructive" disabled={!!busy} onClick={() => {
              void action(`remove:${removing.id}`, `/api/marketplace-accounts/${encodeURIComponent(removing.id)}`, "DELETE")
                .then((ok) => { if (ok) setNotice(`${removing.platformName} · @${removing.handle} removed.`); setRemoving(null); });
            }}>{busy ? <Loader2 className="animate-spin" /> : <Trash2 />} Remove profile</Button>
          </DialogFooter>
        </Dialog>
      )}
    </main>
  );
}

function ProfileCard({ account, platform, busy, highlight, linked, onCode, onVerify, onUpload, onReconnect, onEdit, onRemove }: {
  account: Account; platform?: Platform; busy: string; highlight: boolean; linked: OrderAccount | null;
  onCode: () => void; onVerify: () => void; onUpload: (f?: File) => void; onReconnect: (o: OrderAccount) => void; onEdit: () => void; onRemove: () => void;
}) {
  const level = LEVEL[account.level] ?? LEVEL.self_declared;
  const health = account.connection?.health;
  const anyBusy = !!busy;
  const steps: Step[] = [
    { label: "Saved", state: "done" },
    { label: "Verified", state: account.level === "self_declared" ? "current" : "done" },
    { label: "API connected", state: account.level === "connected" ? "done" : account.level === "verified" ? "current" : "todo" },
  ];
  const canCode = account.level === "self_declared" && platform?.methods.profileCode;
  const canEmail = account.level === "self_declared" && (platform?.methods.platformEmail ?? true);
  const emailFrom = platform?.emailDomains?.length ? platform.emailDomains.join(" or ") : null;
  return (
    <li id={`acc-${account.id}`} data-testid="profile-row"
      className={cn("panel flex scroll-mt-24 flex-col gap-4 p-4 transition-shadow sm:p-5", highlight && "ring-2 ring-primary/50 glow-primary")}>
      <div className="flex items-start gap-3">
        <PlatformLogo platform={account.platform} name={account.platformName} size={44} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <p className="font-semibold">{account.platformName}</p>
            <StatusPill tone={level.tone}>{level.label}</StatusPill>
          </div>
          <p className="mt-0.5 flex min-w-0 items-center gap-1 text-sm text-muted-foreground">
            <span className="truncate">@{account.handle}</span>
            {account.profileUrl && (
              <a href={account.profileUrl} target="_blank" rel="noopener noreferrer" className="inline-flex shrink-0 items-center rounded p-0.5 text-primary hover:bg-primary/10" aria-label={`Open ${account.platformName} profile`}>
                <ExternalLink className="size-3.5" />
              </a>
            )}
          </p>
        </div>
        <div className="-mr-1 -mt-1 flex shrink-0">
          <Button type="button" size="icon" variant="ghost" className="size-9" disabled={anyBusy} onClick={onEdit} aria-label={`Edit ${account.platformName} profile`}><Pencil /></Button>
          <Button type="button" size="icon" variant="ghost" className="size-9 text-muted-foreground hover:text-destructive" disabled={anyBusy} onClick={onRemove} aria-label={`Remove ${account.platformName} profile`}><Trash2 /></Button>
        </div>
      </div>

      <Stepper steps={steps} compact className="flex-wrap" />

      <div className="rounded-xl border bg-muted/30 px-3 py-2.5 text-xs">
        {health ? (
          <>
            <p className="mb-1 flex items-center gap-1.5 font-medium text-foreground"><RefreshCw className="size-3.5 text-primary" aria-hidden /> {account.connection?.label}</p>
            <HealthIndicator health={health} />
          </>
        ) : account.level === "verified" ? (
          <p className="text-muted-foreground"><span className="font-medium text-success">Ownership verified</span>
            {account.verification?.method ? <> with {METHOD_LABEL[account.verification.method] ?? account.verification.method}</> : null}
            {account.verification?.verifiedAt ? <> · {formatDate(account.verification.verifiedAt)}</> : null}. No API connection: orders don&apos;t sync from this profile.</p>
        ) : (
          <p className="text-muted-foreground">Self-declared · ownership not verified yet{account.createdAt ? ` · added ${formatRelative(account.createdAt)}` : ""}.</p>
        )}
      </div>

      {account.code && (
        <div className="rounded-xl border border-primary/25 bg-primary/[0.05] p-3" data-testid="verification-code">
          <Eyebrow>Your verification code</Eyebrow>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            <code className="rounded-lg bg-background px-2.5 py-1.5 font-mono text-sm font-semibold tracking-wide ring-1 ring-border">{account.code.value}</code>
            <CopyButton text={account.code.value} />
          </div>
          <p className="mt-2 text-xs text-muted-foreground">Place it in {account.code.where || platform?.codeWhere || "your public profile"}, save it there, then choose <span className="font-medium text-foreground">Check my profile</span>. You can remove it afterwards.</p>
        </div>
      )}

      {(canCode || canEmail || (needsAttention(health) && linked)) && (
        <div className="grid gap-2 sm:flex sm:flex-wrap">
          {needsAttention(health) && linked && (
            <Button type="button" size="sm" variant={health?.status === "needs_reauth" ? "default" : "outline"} onClick={() => onReconnect(linked)}>
              <Plug /> Reconnect
            </Button>
          )}
          {canCode && !account.code && (
            <Button type="button" size="sm" variant="gradient" disabled={anyBusy} onClick={onCode}>
              {busy === `code:${account.id}` ? <Loader2 className="animate-spin" /> : <KeyRound />} Get a verification code
            </Button>
          )}
          {canCode && account.code && (
            <Button type="button" size="sm" variant="gradient" disabled={anyBusy} onClick={onVerify}>
              {busy === `verify:${account.id}` ? <Loader2 className="animate-spin" /> : <BadgeCheck />} Check my profile
            </Button>
          )}
          {canEmail && (
            <label className={cn("inline-flex h-9 cursor-pointer items-center justify-center gap-2 rounded-md border border-input bg-background px-3 text-sm font-medium hover:bg-accent focus-within:ring-2 focus-within:ring-ring", anyBusy && "pointer-events-none opacity-50")}
              title={emailFrom ? `An original email sent to you from ${emailFrom}, saved as .eml` : undefined}>
              {busy === `email:${account.id}` ? <Loader2 className="size-4 animate-spin" /> : <FileUp className="size-4" />}
              Verify with an original email
              <input type="file" className="sr-only" accept=".eml,message/rfc822" disabled={anyBusy}
                onChange={(e) => { onUpload(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          )}
        </div>
      )}
      {canEmail && emailFrom && <p className="-mt-2 text-[11px] text-muted-foreground">Email proof: download any message {account.platformName} sent you (from {emailFrom}) as an .eml file and upload it. Only its signature and sender are checked.</p>}
    </li>
  );
}

/** Three guided steps: pick the marketplace, enter the public handle, see how it will be verified. */
function GuidedSetup({ platforms, busy, canClose, onClose, onAdd }: {
  platforms: Platform[]; busy: boolean; canClose: boolean; onClose: () => void;
  onAdd: (body: { platform: string; handle: string; profileUrl?: string }) => Promise<boolean>;
}) {
  const [pick, setPick] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [handle, setHandle] = React.useState("");
  const [url, setUrl] = React.useState("");
  const chosen = platforms.find((p) => p.id === pick);
  const clean = handle.trim().replace(/^@/, "");
  const preview = chosen?.profileUrlExample && clean ? chosen.profileUrlExample.replace("your-name", encodeURIComponent(clean)) : null;
  const list = query.trim() ? platforms.filter((p) => p.name.toLowerCase().includes(query.trim().toLowerCase())) : platforms;
  const steps: Step[] = [
    { label: "Choose a marketplace", hint: chosen?.name ?? "Where your profile lives", state: chosen ? "done" : "current" },
    { label: "Your public profile", hint: clean ? `@${clean}` : "The username clients see", state: !chosen ? "todo" : clean ? "done" : "current" },
    { label: "Verify ownership", hint: "After you save", state: chosen && clean ? "current" : "todo" },
  ];
  return (
    <Panel id="add-profile" icon={Sparkles} title="Add a marketplace profile" testId="guided-setup"
      description="Three steps. Nothing is posted to the marketplace and AutoGig never asks for your password there."
      actions={canClose ? <Button type="button" variant="ghost" size="sm" onClick={onClose}><X /> Close</Button> : undefined}>
      <Stepper steps={steps} className="mb-5" />
      <form className="space-y-5" onSubmit={(e) => {
        e.preventDefault();
        if (!chosen || !clean) return;
        void onAdd({ platform: chosen.id, handle: clean, ...(url.trim() ? { profileUrl: url.trim() } : {}) })
          .then((ok) => { if (ok) { setHandle(""); setUrl(""); setPick(""); } });
      }}>
        <fieldset className="space-y-2.5">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <legend className="text-sm font-medium">1. Choose a marketplace</legend>
            {platforms.length > 8 && (
              <div className="relative sm:w-56">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
                <Input className="h-9 pl-8" placeholder="Find a marketplace" aria-label="Find a marketplace" value={query} onChange={(e) => setQuery(e.target.value)} />
              </div>
            )}
          </div>
          <div role="radiogroup" aria-label="Marketplace" className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
            {list.map((p) => {
              const on = p.id === pick;
              return (
                <button key={p.id} type="button" role="radio" aria-checked={on} onClick={() => setPick(p.id)}
                  className={cn("flex min-w-0 items-center gap-2.5 rounded-xl border p-2.5 text-left transition-all hover:border-primary/40 hover:bg-primary/[0.04]",
                    on ? "border-primary/60 bg-primary/[0.07] ring-2 ring-primary/25" : "bg-background/60")}>
                  <PlatformLogo platform={p.id} name={p.name} size={32} />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{p.name}</span>
                    <span className="block truncate text-[11px] text-muted-foreground">{p.methods.profileCode ? "Code or email" : "Email proof"}</span>
                  </span>
                </button>
              );
            })}
            {list.length === 0 && <p className="col-span-full py-3 text-sm text-muted-foreground">No marketplace matches &ldquo;{query}&rdquo;.</p>}
          </div>
        </fieldset>

        <fieldset className="grid gap-3 sm:grid-cols-2" disabled={!chosen}>
          <legend className="mb-2 text-sm font-medium">2. Your public profile</legend>
          <div className="space-y-1.5">
            <Label htmlFor="acc-handle">Username</Label>
            <div className="relative">
              <AtSign className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <Input id="acc-handle" className="pl-9" value={handle} onChange={(e) => setHandle(e.target.value)} required maxLength={100}
                placeholder={chosen ? `Your ${chosen.name} username` : "Choose a marketplace first"} autoComplete="off" autoCapitalize="none" spellCheck={false} />
            </div>
            {preview && <p className="flex min-w-0 items-center gap-1 text-xs text-muted-foreground"><Link2 className="size-3 shrink-0" aria-hidden /><span className="truncate">{preview}</span></p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="acc-url">Profile link <span className="font-normal text-muted-foreground">(optional)</span></Label>
            <Input id="acc-url" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500}
              placeholder={chosen?.domains?.length ? `https://${chosen.domains[0]}/…` : "https://…"} autoComplete="off" />
            <p className="text-xs text-muted-foreground">Only if your profile lives at a different address{chosen?.domains?.length ? ` on ${chosen.domains.join(" or ")}` : ""}.</p>
          </div>
        </fieldset>

        {chosen && (
          <div className="rounded-xl border bg-muted/30 p-3.5 text-sm">
            <p className="font-medium">3. How you&apos;ll verify {chosen.name}</p>
            <ul className="mt-1.5 space-y-1 text-muted-foreground">
              {chosen.methods.profileCode && <li className="flex gap-2"><KeyRound className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />Get a short code, place it in {chosen.codeWhere || "your public profile"}, and AutoGig checks the public page.</li>}
              <li className="flex gap-2"><FileUp className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />Or upload an original email {chosen.name} sent you{chosen.emailDomains?.length ? ` (from ${chosen.emailDomains.join(" or ")})` : ""}; its signature proves the account is yours.</li>
            </ul>
          </div>
        )}

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          {canClose && <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>}
          <Button type="submit" variant="gradient" disabled={busy || !chosen || !clean}>
            {busy ? <Loader2 className="animate-spin" /> : <CheckCircle2 />} Save profile
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function EditDialog({ account, busy, onClose, onSave }: {
  account: Account | null; busy: boolean; onClose: () => void; onSave: (body: { handle?: string; profileUrl?: string }) => void;
}) {
  const [handle, setHandle] = React.useState("");
  const [url, setUrl] = React.useState("");
  React.useEffect(() => { setHandle(account?.handle ?? ""); setUrl(account?.profileUrl ?? ""); }, [account]);
  if (!account) return null;
  const clean = handle.trim().replace(/^@/, "");
  const changedHandle = clean !== account.handle;
  // The server resets verification only when the username is a different profile (case doesn't count).
  const newProfile = clean.toLowerCase() !== account.handle.toLowerCase();
  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogHeader>
        <DialogTitle>Edit {account.platformName} profile</DialogTitle>
        <DialogDescription>Fix a typo in the username or the profile link.{account.level !== "self_declared" && " A different username is a different profile, so it will need verifying again."}</DialogDescription>
      </DialogHeader>
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault();
        const body: { handle?: string; profileUrl?: string } = {};
        if (changedHandle) body.handle = clean;
        if (url.trim() && url.trim() !== (account.profileUrl ?? "")) body.profileUrl = url.trim();
        if (Object.keys(body).length) onSave(body); else onClose();
      }}>
        <div className="space-y-1.5"><Label htmlFor="edit-handle">Username</Label><Input id="edit-handle" value={handle} onChange={(e) => setHandle(e.target.value)} required maxLength={100} autoCapitalize="none" spellCheck={false} /></div>
        <div className="space-y-1.5"><Label htmlFor="edit-url">Profile link</Label><Input id="edit-url" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500} /></div>
        {newProfile && account.level !== "self_declared" && <Notice kind="warning">Saving a new username resets this profile to not verified.</Notice>}
        <DialogFooter className="flex-col-reverse gap-2 sm:flex-row">
          <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" disabled={busy || !clean}>{busy && <Loader2 className="animate-spin" />} Save changes</Button>
        </DialogFooter>
      </form>
    </Dialog>
  );
}

function HowItWorks() {
  const rows = [
    { icon: AtSign, title: "Saved", body: "You told AutoGig the profile exists. It's shown as self-declared." },
    { icon: BadgeCheck, title: "Verified", body: "You proved ownership with a profile code or an original platform email. Nothing is authorized." },
    { icon: RefreshCw, title: "API connected", body: "An approved provider connection syncs your orders. Health and reconnect live here." },
  ];
  return (
    <Panel icon={ShieldCheck} tone="info" title="What each status means">
      <ol className="grid gap-3 sm:grid-cols-3">
        {rows.map((r, i) => (
          <li key={r.title} className="rounded-xl border bg-background/50 p-3.5">
            <p className="flex items-center gap-2 text-sm font-semibold"><span className="flex size-6 items-center justify-center rounded-full bg-primary/10 text-xs text-primary">{i + 1}</span>{r.title}</p>
            <p className="mt-1 text-xs text-muted-foreground">{r.body}</p>
          </li>
        ))}
      </ol>
    </Panel>
  );
}
