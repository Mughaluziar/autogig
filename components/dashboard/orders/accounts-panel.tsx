"use client";
import * as React from "react";
import Nango from "@nangohq/frontend";
import { Copy, Loader2, Mail, Plug, Plus, RefreshCw, Unlink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConnectionHealthSummary, HealthIndicator, ReconnectDialog, healthOf, needsAttention } from "@/components/dashboard/connection-health";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { EmptyState } from "@/components/shared/empty-state";
import { useToast } from "@/components/ui/toast";
import { API_URL, apiCall } from "@/lib/api";
import type { OrderAccount, PlatformCapability } from "@/lib/orders";

type Detail = { detail?: string };

export function AccountsPanel({
  accounts, capabilities, onChanged,
}: {
  accounts: OrderAccount[];
  capabilities: PlatformCapability[];
  onChanged: () => void;
}) {
  const { toast } = useToast();
  const [open, setOpen] = React.useState(false);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [reconnecting, setReconnecting] = React.useState<OrderAccount | null>(null);
  const [removing, setRemoving] = React.useState<OrderAccount | null>(null);

  const fail = (title: string, res: { data: unknown } | null) =>
    toast({ title, description: (res?.data as Detail | undefined)?.detail ?? "Can't reach the server." });

  const sync = async (a: OrderAccount) => {
    setBusy(a.id);
    const res = await apiCall<{ status: string; created?: number; changed?: number; reason?: string; error?: string }>(
      `/api/orders/accounts/${encodeURIComponent(a.id)}/sync`, {});
    setBusy(null);
    if (!res || res.status >= 400) return fail("Sync failed", res);
    const r = res.data;
    toast({
      title: r.status === "ok" ? "Sync complete" : r.status === "skipped" ? "Nothing to sync" : "Sync failed",
      description: r.status === "ok" ? `${r.created ?? 0} new, ${r.changed ?? 0} updated.` : r.reason ?? r.error,
      variant: r.status === "ok" ? "success" : undefined,
    });
    onChanged();
  };

  const disconnect = async (a: OrderAccount) => {
    setRemoving(null);
    setBusy(a.id);
    const res = await apiCall(`/api/orders/accounts/${encodeURIComponent(a.id)}`, {}, "DELETE");
    setBusy(null);
    if (!res || res.status >= 400) return fail("Couldn't disconnect", res);
    toast({ title: "Account disconnected" });
    onChanged();
  };

  const copy = (text: string) =>
    navigator.clipboard.writeText(text)
      .then(() => toast({ title: "Address copied", description: "Set it as a forwarding address for this account's notification emails." }))
      .catch(() => toast({ title: "Copy blocked by browser" }));

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button onClick={() => setOpen(true)}><Plus /> Add account</Button>
      </div>
      {accounts.length > 0 && <ConnectionHealthSummary healths={accounts.map(healthOf)} />}
      {accounts.length === 0 ? (
        <EmptyState icon={<Plug className="size-6" />} title="No accounts connected"
          description="Connect each marketplace account you take orders on. You can add several accounts on the same platform." />
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card" aria-label="Order accounts">
          {accounts.map((a) => {
            const health = healthOf(a);
            return (
              <li key={a.id} className="flex flex-col gap-3 p-4 lg:flex-row lg:items-center" data-testid="order-account-row">
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate font-medium">{a.label}</p>
                    <Badge variant="secondary">{a.connection === "email" ? "Email only" : "API"}</Badge>
                    <span className="text-xs text-muted-foreground">{a.platform}{a.handle ? ` · ${a.handle}` : ""}</span>
                  </div>
                  <HealthIndicator health={health} />
                  {a.inboundAddress && (
                    <div className="flex max-w-md items-center gap-2 rounded-md bg-muted px-2 py-1">
                      <Mail className="size-3.5 shrink-0 text-muted-foreground" />
                      <span className="min-w-0 flex-1 truncate font-mono text-xs" title={a.inboundAddress}>{a.inboundAddress}</span>
                      <Button size="sm" variant="ghost" className="h-7 px-2" aria-label="Copy forwarding address" onClick={() => copy(a.inboundAddress!)}>
                        <Copy />
                      </Button>
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {needsAttention(health) && (
                    <Button size="sm" variant={health.status === "needs_reauth" ? "default" : "outline"} disabled={busy === a.id} onClick={() => setReconnecting(a)}>
                      <Plug /> Reconnect
                    </Button>
                  )}
                  {a.connection !== "email" && health.status !== "needs_reauth" && (
                    <Button size="sm" variant="outline" disabled={busy === a.id} onClick={() => void sync(a)}>
                      {busy === a.id ? <Loader2 className="animate-spin" /> : <RefreshCw />} Sync now
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" disabled={busy === a.id} onClick={() => setRemoving(a)}>
                    <Unlink /> Disconnect
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <ReconnectDialog account={reconnecting}
        integrationId={reconnecting ? capabilities.find((c) => c.platform === reconnecting.platform)?.integrationId : null}
        onClose={() => setReconnecting(null)} onDone={() => { setReconnecting(null); onChanged(); }} />
      {removing && (
        <Dialog open onOpenChange={(v) => !v && setRemoving(null)}>
          <DialogHeader>
            <DialogTitle>Disconnect {removing.label}?</DialogTitle>
            <DialogDescription>Its orders stay in the dashboard, but they stop syncing and its forwarding address stops working.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="destructive" onClick={() => void disconnect(removing)}><Unlink /> Disconnect</Button>
          </DialogFooter>
        </Dialog>
      )}
      {open && <AddAccountDialog capabilities={capabilities} onClose={() => setOpen(false)} onAdded={() => { setOpen(false); onChanged(); }} />}
    </div>
  );
}

function AddAccountDialog({
  capabilities, onClose, onAdded,
}: {
  capabilities: PlatformCapability[];
  onClose: () => void;
  onAdded: () => void;
}) {
  const { toast } = useToast();
  const [platform, setPlatform] = React.useState(capabilities[0]?.platform ?? "");
  const [label, setLabel] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const cap = capabilities.find((c) => c.platform === platform);
  const canEmail = Boolean(cap?.detection.includes("email"));

  const save = async (mode: "api" | "email", connectionId?: string) => {
    const res = await apiCall<OrderAccount & Detail>("/api/orders/accounts", { platform, label, mode, connectionId });
    setBusy(false);
    if (!res || res.status >= 400) {
      toast({ title: "Account not added", description: res?.data?.detail ?? "Can't reach the server." });
      return;
    }
    toast({
      title: `${res.data.label} added`,
      description: mode === "api" ? "Existing orders are importing now." : res.data.inboundAddress
        ? "Forward this account's notification emails to the address on its card."
        : "Inbound email isn't configured on the server yet, so no forwarding address was created.",
      variant: "success",
    });
    onAdded();
  };

  const connectApi = async () => {
    if (!cap) return;
    if (!API_URL) {
      toast({ title: "Sample data", description: "Connect the backend to add real accounts." });
      return;
    }
    setBusy(true);
    // The platform's own token is configured on the server: nothing to authorize here.
    if (cap.connection === "platform_token") return save("api");
    if (!cap.integrationId) return setBusy(false);
    const res = await apiCall<{ sessionToken: string } & Detail>("/api/integrations/nango/session", { integration_id: cap.integrationId });
    if (!res || res.status >= 400 || !res.data.sessionToken) {
      setBusy(false);
      toast({ title: "Connection unavailable", description: res?.data?.detail ?? "The server did not start a connection session." });
      return;
    }
    try {
      new Nango({ connectSessionToken: res.data.sessionToken }).openConnectUI({
        sessionToken: res.data.sessionToken,
        detectClosedAuthWindow: true,
        onEvent: async (event) => {
          if (event.type === "close") setBusy(false);
          if (event.type === "error") {
            setBusy(false);
            toast({ title: "Connection failed", description: event.payload.errorMessage });
          }
          // Each Connect run creates a new connection, so a second account on
          // the same platform gets its own credentials.
          if (event.type === "connect") await save("api", event.payload.connectionId);
        },
      }).open();
    } catch {
      setBusy(false);
      toast({ title: "Could not open the connection window" });
    }
  };

  const addEmailOnly = async () => {
    if (!API_URL) {
      toast({ title: "Sample data", description: "Connect the backend to add real accounts." });
      return;
    }
    setBusy(true);
    await save("email");
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogHeader>
        <DialogTitle>Add a marketplace account</DialogTitle>
        <DialogDescription>Add every account you take orders on, including several on the same platform.</DialogDescription>
      </DialogHeader>
      <div className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="acct-platform">Platform</Label>
          <Select id="acct-platform" value={platform} onChange={(e) => setPlatform(e.target.value)}>
            {capabilities.map((c) => <option key={c.platform} value={c.platform}>{c.platform}</option>)}
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="acct-label">Name (optional)</Label>
          <Input id="acct-label" value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} placeholder={`e.g. ${platform} agency account`} />
        </div>
        {cap && (
          <div className="space-y-2 rounded-lg border p-3 text-sm">
            {cap.connection !== "email" && (
              <p>{cap.canConnectApi
                ? "Connecting through the API lets orders be detected automatically and verified against the platform."
                : "API connection isn't approved in this environment yet, so orders from this account can't be verified."}</p>
            )}
            {canEmail && !cap.canConnectApi && (
              <p className="text-muted-foreground">
                Email-only: forward this account&apos;s notifications to its own address to detect orders.
                {cap.verification === "none" ? " These orders can't be verified, because the platform has no verification API." : " They stay pending until the account is connected through the API."}
              </p>
            )}
          </div>
        )}
      </div>
      <DialogFooter className="flex-wrap">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        {canEmail && (
          <Button variant={cap?.canConnectApi ? "outline" : "default"} disabled={busy} onClick={() => void addEmailOnly()}>
            {busy && !cap?.canConnectApi ? <Loader2 className="animate-spin" /> : <Mail />} Add email-only
          </Button>
        )}
        {cap?.canConnectApi && (
          <Button disabled={busy} onClick={() => void connectApi()}>
            {busy ? <Loader2 className="animate-spin" /> : <Plug />} Connect via API
          </Button>
        )}
      </DialogFooter>
    </Dialog>
  );
}
