"use client";
import * as React from "react";
import { Loader2, Plug, Trash2 } from "lucide-react";
import { apiCall, apiGet, API_URL } from "@/lib/api";
import { DEMO_MODE } from "@/lib/auth";
import { useDemoStore } from "@/lib/demo-store";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { SectionHero } from "@/components/shared/section-hero";
import { AccountsNav } from "@/components/dashboard/accounts-nav";
import {
  ConnectionsPanelView, HealthIndicator, ReconnectDialog, needsAttention, useAccountConnections,
} from "@/components/dashboard/connection-health";
import type { ConnectionHealth, OrderAccount } from "@/lib/orders";

type Platform = { id: string; name: string; methods: { profileCode: boolean; platformEmail: boolean }; codeWhere?: string };
type Account = {
  id: string; platform: string; platformName: string; handle: string; level: "self_declared" | "verified" | "connected";
  code?: { value: string; where: string } | null;
  connection?: { kind: string; label: string; ordersAccountId?: string; health?: ConnectionHealth } | null;
};

const LEVEL: Record<Account["level"], { label: string; variant: "secondary" | "success" | "default" }> = {
  self_declared: { label: "Not verified", variant: "secondary" },
  verified: { label: "Verified", variant: "success" },
  connected: { label: "Connected", variant: "default" },
};

const IMPORT_CHUNK = 50;

/**
 * Once per account: move the browser's saved profiles (`state.accounts`) to the server, then clear them from the
 * workspace with the normal save (docs/marketplace-accounts.md "Moving the browser's profiles").
 */
function useProfileImport(onImported: () => void) {
  const demo = useDemoStore();
  const rows = demo?.state.accounts;
  const hydrated = demo?.hydrated ?? false;
  const clear = demo?.clearMigrated;
  const tried = React.useRef(false);
  React.useEffect(() => {
    if (!API_URL || DEMO_MODE || !hydrated || !rows?.length || !clear || tried.current) return;
    tried.current = true;
    void (async () => {
      let imported = 0;
      for (let i = 0; i < rows.length; i += IMPORT_CHUNK) {
        const res = await apiCall<{ imported?: number }>("/api/marketplace-accounts/import", { accounts: rows.slice(i, i + IMPORT_CHUNK) });
        if (!res || res.status >= 400) { tried.current = false; return; } // keep them; the next visit retries
        imported += res.data.imported ?? 0;
      }
      clear("accounts");
      if (imported) onImported();
    })();
  }, [hydrated, rows, clear, onImported]);
}

export default function ConnectedAccountsPage() {
  const [accounts, setAccounts] = React.useState<Account[]>([]);
  const [platforms, setPlatforms] = React.useState<Platform[]>([]);
  const [loaded, setLoaded] = React.useState(false);
  const [platform, setPlatform] = React.useState("");
  const [handle, setHandle] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [removing, setRemoving] = React.useState<Account | null>(null);
  const [reconnecting, setReconnecting] = React.useState<OrderAccount | null>(null);
  const connections = useAccountConnections();

  const upload = async (account: Account, file?: File) => {
    if (!file) return;
    if (file.size > 1_000_000) { setError("Upload a single original email under 1 MB."); return; }
    const reader = new FileReader();
    reader.onload = () => {
      const eml = String(reader.result || "").split(",")[1];
      if (eml) void action(`/api/marketplace-accounts/${encodeURIComponent(account.id)}/verify/email`, "POST", { eml });
    };
    reader.onerror = () => setError("The email file could not be read.");
    reader.readAsDataURL(file);
  };
  const reload = React.useCallback(async () => {
    try {
      const data = await apiGet<{ accounts: Account[]; platforms: Platform[] }>("/api/marketplace-accounts");
      if (!data) throw new Error("Marketplace accounts are unavailable.");
      setAccounts(data.accounts); setPlatforms(data.platforms); setPlatform((old) => old || data.platforms[0]?.id || ""); setError("");
    } catch { setError("Marketplace accounts could not be loaded. Try again."); }
    finally { setLoaded(true); }
  }, []);
  React.useEffect(() => { void reload(); }, [reload]);
  useProfileImport(reload);

  const action = async (path: string, method: "POST" | "PATCH" | "PUT" | "DELETE" = "POST", body: object = {}) => {
    setBusy(true); setError("");
    try {
      const res = await apiCall<{ detail?: string }>(path, body, method);
      if (!res || res.status >= 400) throw new Error(res?.data?.detail || "The request could not be completed.");
      await reload();
      return true;
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The request failed."); return false; }
    finally { setBusy(false); }
  };
  const orderAccount = (a: Account) => connections.accounts?.find((o) => o.id === a.connection?.ordersAccountId) ?? null;
  const verified = accounts.filter((a) => a.level !== "self_declared").length;

  return (
    <main className="mx-auto max-w-5xl space-y-6 pb-12">
      <SectionHero
        eyebrow="Accounts"
        icon={Plug}
        title="Connected Accounts"
        description="Save and verify your marketplace profiles, and keep an eye on the API connections that sync your orders. A verified profile is not an API connection and authorizes nothing."
        pulse={loaded ? [
          { label: "Profiles", value: String(accounts.length) },
          { label: "Verified", value: String(verified), hint: accounts.length ? `${accounts.length - verified} not verified` : undefined, tone: verified ? "success" : "default" },
        ] : undefined}
      />
      <AccountsNav />
      {error && <p role="alert" className="rounded-md border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}

      <section className="space-y-3">
        <h2 className="text-base font-semibold">Marketplace profiles</h2>
        <form className="flex flex-wrap items-end gap-3 rounded-xl border bg-card p-4" onSubmit={(event) => {
          event.preventDefault();
          void action("/api/marketplace-accounts", "POST", { platform, handle }).then((ok) => { if (ok) setHandle(""); });
        }}>
          <label className="grid gap-1 text-sm">Platform<select className="h-10 rounded-md border bg-background px-3" value={platform} onChange={(event) => setPlatform(event.target.value)}>{platforms.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label className="grid min-w-[12rem] flex-1 gap-1 text-sm">Profile handle<Input value={handle} onChange={(event) => setHandle(event.target.value)} required maxLength={80} placeholder="Your public username" /></label>
          <Button disabled={busy || !platform || !handle.trim()}>Add profile</Button>
        </form>
        <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Marketplace profiles">
          {loaded && accounts.length === 0 && <li className="p-6 text-sm text-muted-foreground">No profiles saved yet.</li>}
          {accounts.map((account) => {
            const p = platforms.find((x) => x.id === account.platform || x.name === account.platformName);
            const health = account.connection?.health;
            const linked = orderAccount(account);
            return (
              <li key={account.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center" data-testid="profile-row">
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {account.platformName} · @{account.handle}
                    <Badge variant={LEVEL[account.level]?.variant ?? "secondary"}>{LEVEL[account.level]?.label ?? account.level}</Badge>
                  </p>
                  {health ? (
                    <>
                      <p className="text-xs text-muted-foreground">API connection: {account.connection?.label}</p>
                      <HealthIndicator health={health} />
                    </>
                  ) : (
                    <p className="text-xs text-muted-foreground">{account.level === "verified" ? "Profile ownership verified · no API connection" : "Self declared · ownership not verified"}</p>
                  )}
                  {account.code && <p className="text-xs">Place <strong className="font-mono">{account.code.value}</strong> in {account.code.where}, then verify.</p>}
                </div>
                <div className="flex flex-wrap gap-2">
                  {needsAttention(health) && linked && (
                    <Button type="button" size="sm" variant={health?.status === "needs_reauth" ? "default" : "outline"} onClick={() => setReconnecting(linked)}>
                      <Plug /> Reconnect
                    </Button>
                  )}
                  {account.level === "self_declared" && p?.methods.profileCode && <>
                    <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/code`)}>Get code</Button>
                    {account.code && <Button type="button" size="sm" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/verify/profile`)}>Verify profile</Button>}
                  </>}
                  {account.level === "self_declared" && p?.methods.platformEmail && (
                    <label className="inline-flex h-9 cursor-pointer items-center rounded-md border px-3 text-xs font-medium hover:bg-muted">
                      Verify with original email<input type="file" className="sr-only" accept=".eml,message/rfc822" disabled={busy} onChange={(e) => { void upload(account, e.target.files?.[0]); e.target.value = ""; }} />
                    </label>
                  )}
                  <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => setRemoving(account)}><Trash2 /> Remove</Button>
                </div>
              </li>
            );
          })}
        </ul>
        <p className="text-xs text-muted-foreground">Official API authorization is available only where a provider connection has been configured and approved. Profile verification alone grants no permissions.</p>
      </section>

      <ConnectionsPanelView connections={connections} />

      <ReconnectDialog account={reconnecting} integrationId={reconnecting ? connections.integrationFor(reconnecting.platform) : null}
        onClose={() => setReconnecting(null)}
        onDone={() => { setReconnecting(null); void connections.reload(); void reload(); }} />
      {removing && (
        <Dialog open onOpenChange={(v) => !v && !busy && setRemoving(null)}>
          <DialogHeader>
            <DialogTitle>Remove {removing.platformName} · @{removing.handle}?</DialogTitle>
            <DialogDescription>The profile and its verification are removed from AutoGig. Order accounts and their API connections are not affected.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)} disabled={busy}>Cancel</Button>
            <Button variant="destructive" disabled={busy} onClick={() => {
              void action(`/api/marketplace-accounts/${removing.id}`, "DELETE").then(() => setRemoving(null));
            }}>{busy ? <Loader2 className="animate-spin" /> : <Trash2 />} Remove</Button>
          </DialogFooter>
        </Dialog>
      )}
    </main>
  );
}
