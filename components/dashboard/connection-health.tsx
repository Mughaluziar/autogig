"use client";
/**
 * Connection health for marketplace accounts, shared by Connected Accounts (agency and freelancer), Integrations,
 * Gigs & setup and Orders: a status dot with text, a health SummaryBar, Reconnect and Nango Disconnect dialogs, and
 * a self-loading panel listing every API connection. Shapes: docs/marketplace-accounts.md "Connection health".
 */
import * as React from "react";
import Nango from "@nangohq/frontend";
import { Loader2, Plug, RefreshCw, Unlink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { SummaryBar } from "@/components/shared/summary-bar";
import { useToast } from "@/components/ui/toast";
import { API_URL, apiCall, apiGet } from "@/lib/api";
import { DEMO_MODE } from "@/lib/auth";
import type { CapabilityReport, ConnectionHealth, HealthStatus, OrderAccount } from "@/lib/orders";
import { cn, formatRelative } from "@/lib/utils";

type Detail = { detail?: string };

export const HEALTH_META: Record<HealthStatus, { label: string; dot: string; text: string }> = {
  healthy: { label: "Healthy", dot: "bg-success", text: "text-success" },
  failing: { label: "Sync failing", dot: "bg-warning", text: "text-warning" },
  needs_reauth: { label: "Needs reconnect", dot: "bg-destructive", text: "text-destructive" },
  email_only: { label: "Email only", dot: "bg-muted-foreground/50", text: "text-muted-foreground" },
  disconnected: { label: "Disconnected", dot: "bg-muted-foreground/50", text: "text-muted-foreground" },
};

/** The server's health, or the same rules applied to an older answer (and the sample data) that has none. */
export function healthOf(a: OrderAccount): ConnectionHealth {
  if (a.health) return a.health;
  const status: HealthStatus = a.status === "disabled" ? "disconnected" : a.status === "needs_reauth" ? "needs_reauth"
    : a.connection === "email" ? "email_only" : a.consecutiveFailures || a.lastSyncStatus === "error" ? "failing" : "healthy";
  return {
    status, lastSyncAt: a.lastSyncAt, consecutiveFailures: a.consecutiveFailures,
    lastError: status === "failing" || status === "needs_reauth" ? a.lastSyncError : null,
  };
}

export const needsAttention = (h: ConnectionHealth | null | undefined) => h?.status === "failing" || h?.status === "needs_reauth";

/** Status dot and text, the last sync, and the last error in a muted line. */
export function HealthIndicator({ health, className }: { health: ConnectionHealth; className?: string }) {
  const meta = HEALTH_META[health.status];
  const synced = health.status === "email_only" ? "Orders arrive by forwarded email"
    : health.lastSyncAt ? `Synced ${formatRelative(health.lastSyncAt)}` : "Not synced yet";
  return (
    <div className={cn("min-w-0 text-xs", className)} data-testid="connection-health" data-status={health.status}>
      <p className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className={cn("inline-flex items-center gap-1.5 font-medium", meta.text)}>
          <span className={cn("size-2 shrink-0 rounded-full", meta.dot)} aria-hidden />{meta.label}
        </span>
        <span className="text-muted-foreground">{synced}</span>
        {health.status === "failing" && health.consecutiveFailures > 1 && (
          <span className="text-muted-foreground">{health.consecutiveFailures} failures in a row</span>
        )}
      </p>
      {health.lastError && <p className="mt-0.5 line-clamp-2 text-muted-foreground" title={health.lastError}>{health.lastError}</p>}
    </div>
  );
}

/** Connected / needs attention / email-only across a user's order accounts. */
export function ConnectionHealthSummary({ healths, className }: { healths: ConnectionHealth[]; className?: string }) {
  const count = (...s: HealthStatus[]) => healths.filter((h) => s.includes(h.status)).length;
  const attention = count("failing", "needs_reauth");
  const reauth = count("needs_reauth");
  return (
    <SummaryBar className={className} items={[
      { label: "Connected", value: String(count("healthy")), hint: "API connections syncing", tone: count("healthy") ? "success" : "default" },
      { label: "Needs attention", value: String(attention), tone: attention ? "warning" : "default",
        hint: attention ? `${reauth} to reconnect · ${attention - reauth} failing` : "Nothing to fix" },
      { label: "Email-only", value: String(count("email_only")), hint: "Forwarded notifications, no API" },
    ]} />
  );
}

/**
 * Open Nango Connect for one integration. Resolves with the new connection id, or null when the window was closed or
 * failed (the error is already shown).
 */
export async function openNangoConnect(integrationId: string, onError: (title: string, description?: string) => void): Promise<string | null> {
  const res = await apiCall<{ sessionToken?: string } & Detail>("/api/integrations/nango/session", { integration_id: integrationId });
  if (!res || res.status >= 400 || !res.data.sessionToken) {
    onError("Connection unavailable", res?.data?.detail ?? "The server did not start a connection session.");
    return null;
  }
  const token = res.data.sessionToken;
  return new Promise((resolve) => {
    let done = false;
    const finish = (value: string | null) => { if (!done) { done = true; resolve(value); } };
    try {
      new Nango({ connectSessionToken: token }).openConnectUI({
        sessionToken: token,
        detectClosedAuthWindow: true,
        onEvent: (event) => {
          if (event.type === "connect") finish(event.payload.connectionId);
          else if (event.type === "error") { onError("Connection failed", event.payload.errorMessage); finish(null); }
          else if (event.type === "close") finish(null);
        },
      }).open();
    } catch {
      onError("Could not open the connection window");
      finish(null);
    }
  });
}

/**
 * Reconnect an order account in place (`POST /orders/accounts/{id}/reconnect`). Nango accounts can authorize again
 * first; every account can simply be checked again. Refusals show the server's `detail` inside the dialog.
 */
export function ReconnectDialog({ account, integrationId, onClose, onDone }: {
  account: OrderAccount | null;
  /** The platform's Nango integration, to authorize again; from `GET /orders/capabilities`. */
  integrationId?: string | null;
  onClose: () => void;
  onDone: (updated: OrderAccount) => void;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState<"check" | "authorize" | null>(null);
  const [error, setError] = React.useState("");
  React.useEffect(() => { setError(""); setBusy(null); }, [account?.id]);
  if (!account) return null;
  const health = healthOf(account);
  const nango = account.connection === "nango" && !!integrationId;

  const reconnect = async (connectionId?: string) => {
    const res = await apiCall<OrderAccount & Detail>(`/api/orders/accounts/${encodeURIComponent(account.id)}/reconnect`,
      connectionId ? { connectionId } : {});
    setBusy(null);
    if (!res || res.status >= 400) {
      setError(res?.data?.detail ?? "Can't reach the server. Try again.");
      return;
    }
    toast({ title: `${account.label} reconnected`, description: "Order sync has resumed; a sync is running now.", variant: "success" });
    onDone(res.data);
  };
  const authorize = async () => {
    if (!integrationId) return;
    setBusy("authorize"); setError("");
    const connectionId = await openNangoConnect(integrationId, (title, description) => setError(description ? `${title}: ${description}` : title));
    if (!connectionId) { setBusy(null); return; }
    await reconnect(connectionId);
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogHeader>
        <DialogTitle>Reconnect {account.label}</DialogTitle>
        <DialogDescription>
          {health.status === "needs_reauth"
            ? `${account.platform} stopped accepting AutoGig's access to this account, so order sync is paused.`
            : `Syncing this ${account.platform} account keeps failing. Polling continues with longer gaps until it works again.`}
        </DialogDescription>
      </DialogHeader>
      <div className="space-y-3 text-sm" data-testid="reconnect-dialog">
        {health.lastError && <p className="rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">{health.lastError}</p>}
        <ol className="list-decimal space-y-1.5 pl-5 text-muted-foreground">
          {nango && <li>If you revoked access or removed the connection, choose <span className="font-medium text-foreground">Authorize again</span>. A {account.platform} sign-in window opens; AutoGig never sees your password.</li>}
          <li>AutoGig asks {account.platform} which account the connection belongs to.</li>
          <li>If it is the same account, the failures are cleared and a sync starts at once. Orders you already have stay as they are.</li>
          <li>If it is a different account, nothing changes. Add that one as a new account instead.</li>
        </ol>
        {error && <p role="alert" className="rounded-lg border border-destructive/40 px-3 py-2 text-destructive">{error}</p>}
      </div>
      <DialogFooter className="flex-wrap">
        <Button variant="ghost" onClick={onClose} disabled={!!busy}>Cancel</Button>
        <Button variant={nango ? "outline" : "default"} disabled={!!busy} onClick={() => { setBusy("check"); setError(""); void reconnect(); }}>
          {busy === "check" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Check again
        </Button>
        {nango && (
          <Button disabled={!!busy} onClick={() => void authorize()}>
            {busy === "authorize" ? <Loader2 className="animate-spin" /> : <Plug />} Authorize again
          </Button>
        )}
      </DialogFooter>
    </Dialog>
  );
}

export type NangoDisconnectResult = { ok: boolean; integrationId: string; remote: "deleted" | "already_gone" | "failed" | "skipped"; accountsNeedingReconnect: number };

/** Confirm, then `DELETE /integrations/nango/{key}`; reports how many order accounts now need reconnecting. */
export function DisconnectNangoDialog({ integrationId, onClose, onDone }: {
  integrationId: string | null;
  onClose: () => void;
  onDone: (result: NangoDisconnectResult) => void;
}) {
  const { toast } = useToast();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  React.useEffect(() => { setError(""); setBusy(false); }, [integrationId]);
  if (!integrationId) return null;

  const disconnect = async () => {
    setBusy(true); setError("");
    const res = await apiCall<NangoDisconnectResult & Detail>(`/api/integrations/nango/${encodeURIComponent(integrationId)}`, {}, "DELETE");
    setBusy(false);
    if (!res || res.status >= 400) {
      setError(res?.data?.detail ?? "Can't reach the server. Try again.");
      return;
    }
    const n = res.data.accountsNeedingReconnect ?? 0;
    toast({
      title: `${integrationId} disconnected`,
      description: [
        n ? `${n} order ${n === 1 ? "account needs" : "accounts need"} reconnecting before ${n === 1 ? "it syncs" : "they sync"} again.` : "No order accounts were using it.",
        res.data.remote === "failed" ? "Nango didn't confirm the deletion; remove it in the Nango dashboard as well." : "",
      ].filter(Boolean).join(" "),
      variant: n ? undefined : "success",
    });
    onDone(res.data);
  };

  return (
    <Dialog open onOpenChange={(v) => !v && !busy && onClose()}>
      <DialogHeader>
        <DialogTitle>Disconnect {integrationId}?</DialogTitle>
        <DialogDescription>AutoGig deletes this connection at Nango and forgets it here.</DialogDescription>
      </DialogHeader>
      <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground" data-testid="disconnect-nango-dialog">
        <li>Order accounts that sync through it stop syncing and are marked <span className="font-medium text-foreground">Needs reconnect</span>.</li>
        <li>Orders already imported, and their verification, stay.</li>
        <li>You can connect again at any time.</li>
      </ul>
      {error && <p role="alert" className="mt-3 rounded-lg border border-destructive/40 px-3 py-2 text-sm text-destructive">{error}</p>}
      <DialogFooter>
        <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
        <Button variant="destructive" disabled={busy} onClick={() => void disconnect()}>
          {busy ? <Loader2 className="animate-spin" /> : <Unlink />} Disconnect
        </Button>
      </DialogFooter>
    </Dialog>
  );
}

type NangoList = { configured?: boolean; integrations?: string[]; connections?: Record<string, { connectionId: string; connectedAt?: string }> };

/** Order accounts, platform capabilities and Nango connections for the signed-in user. Null until loaded. */
export function useAccountConnections() {
  const live = !!API_URL && !DEMO_MODE;
  const [accounts, setAccounts] = React.useState<OrderAccount[] | null>(null);
  const [caps, setCaps] = React.useState<CapabilityReport | null>(null);
  const [nango, setNango] = React.useState<NangoList | null>(null);
  const reload = React.useCallback(async () => {
    if (!live) return;
    const [a, c, n] = await Promise.all([
      apiGet<OrderAccount[]>("/api/orders/accounts"),
      apiGet<CapabilityReport>("/api/orders/capabilities"),
      apiGet<NangoList>("/api/integrations/nango"),
    ]);
    setAccounts(Array.isArray(a) ? a : []);
    if (c) setCaps(c);
    setNango(n ?? {});
  }, [live]);
  React.useEffect(() => { void reload(); }, [reload]);
  const integrationFor = React.useCallback(
    (platform: string) => caps?.platforms.find((p) => p.platform === platform)?.integrationId ?? null, [caps]);
  return { live, accounts, nango, reload, integrationFor };
}

/**
 * Every API connection with its health: a SummaryBar, one row per order account (Reconnect when it needs it) and one
 * row per Nango connection (Disconnect). Renders nothing without a server.
 */
export function ConnectionsPanel(props: { className?: string; title?: string }) {
  return <ConnectionsPanelView {...props} connections={useAccountConnections()} />;
}

/** ConnectionsPanel for a page that already loads the connections (so it can reconnect from its own rows too). */
export function ConnectionsPanelView({ className, title = "Account connections", connections }: {
  className?: string; title?: string; connections: ReturnType<typeof useAccountConnections>;
}) {
  const { live, accounts, nango, reload, integrationFor } = connections;
  const [reconnecting, setReconnecting] = React.useState<OrderAccount | null>(null);
  const [disconnecting, setDisconnecting] = React.useState<string | null>(null);
  if (!live) return null;
  const rows = (accounts ?? []).filter((a) => healthOf(a).status !== "disconnected");
  const nangoKeys = Object.keys(nango?.connections ?? {});

  return (
    <section className={cn("space-y-3", className)} data-testid="connections-panel">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          <p className="text-sm text-muted-foreground">How order sync is doing for each marketplace account you connected.</p>
        </div>
        <Button size="sm" variant="ghost" onClick={() => void reload()}><RefreshCw /> Refresh</Button>
      </div>
      {accounts === null ? (
        <div className="h-20 animate-pulse rounded-xl border bg-muted/40" />
      ) : (
        <>
          <ConnectionHealthSummary healths={rows.map(healthOf)} />
          {rows.length > 0 && (
            <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Order account connections">
              {rows.map((a) => {
                const health = healthOf(a);
                return (
                  <li key={a.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center" data-testid="connection-row">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold">{a.label}</p>
                      <p className="truncate text-xs text-muted-foreground">
                        {a.platform}{a.handle ? ` · ${a.handle}` : ""} · {a.connection === "email" ? "Forwarded email" : a.connection === "nango" ? "OAuth via Nango" : "Platform API"}
                      </p>
                      <HealthIndicator health={health} className="mt-1.5" />
                    </div>
                    {needsAttention(health) && (
                      <Button size="sm" variant={health.status === "needs_reauth" ? "default" : "outline"} className="shrink-0 self-start sm:self-center"
                        onClick={() => setReconnecting(a)}>
                        <Plug /> Reconnect
                      </Button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {nangoKeys.length > 0 && (
            <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="OAuth connections">
              {nangoKeys.map((key) => (
                <li key={key} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center" data-testid="nango-connection-row">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold">{key}</p>
                    <p className="text-xs text-muted-foreground">
                      OAuth connection held by Nango{nango?.connections?.[key]?.connectedAt ? ` · connected ${formatRelative(nango.connections[key].connectedAt)}` : ""}
                    </p>
                  </div>
                  <Button size="sm" variant="ghost" className="shrink-0 self-start text-destructive hover:text-destructive sm:self-center"
                    onClick={() => setDisconnecting(key)}>
                    <Unlink /> Disconnect
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {rows.length === 0 && nangoKeys.length === 0 && (
            <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">
              No order accounts or OAuth connections yet.
            </p>
          )}
        </>
      )}
      <ReconnectDialog account={reconnecting} integrationId={reconnecting ? integrationFor(reconnecting.platform) : null}
        onClose={() => setReconnecting(null)} onDone={() => { setReconnecting(null); void reload(); }} />
      <DisconnectNangoDialog integrationId={disconnecting} onClose={() => setDisconnecting(null)}
        onDone={() => { setDisconnecting(null); void reload(); }} />
    </section>
  );
}
