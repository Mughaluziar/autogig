"use client";
import * as React from "react";
import { apiCall, apiGet } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Platform = { id: string; name: string; methods: { profileCode: boolean; platformEmail: boolean }; codeWhere?: string };
type Account = { id: string; platform: string; platformName: string; handle: string; level: string; code?: { value: string; where: string } | null; connection?: { kind: string; label: string } | null };

export default function ConnectedAccountsPage() {
  const [accounts, setAccounts] = React.useState<Account[]>([]);
  const [platforms, setPlatforms] = React.useState<Platform[]>([]);
  const [platform, setPlatform] = React.useState("");
  const [handle, setHandle] = React.useState("");
  const [refreshing,setRefreshing] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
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
    setRefreshing(true);
    try {
      const data = await apiGet<{ accounts: Account[]; platforms: Platform[] }>("/api/marketplace-accounts");
      if (!data) throw new Error("Marketplace accounts are unavailable.");
      setAccounts(data.accounts); setPlatforms(data.platforms); setPlatform((old) => old || data.platforms[0]?.id || ""); setError("");
    } catch { setError("Marketplace accounts could not be loaded. Try again."); } finally { setRefreshing(false); }
  }, []);
  React.useEffect(() => { void reload(); }, [reload]);
  const action = async (path: string, method: "POST" | "PATCH" | "PUT" | "DELETE" = "POST", body: object = {}) => {
    setBusy(true); setError("");
    try {
      const res = await apiCall<{ detail?: string }>(path, body, method);
      if (!res || res.status >= 400) throw new Error(res?.data?.detail || "The request could not be completed.");
      if (path === "/api/marketplace-accounts") setHandle("");
      await reload();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The request failed."); }
    finally { setBusy(false); }
  };
  return <main className="mx-auto max-w-5xl space-y-6 pb-12">
    <header className="workspace-hero"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="eyebrow">Accounts</p><h1>Connected Accounts</h1></div><Button variant="outline" disabled={busy || refreshing} onClick={()=>void reload()}>{refreshing?"Refreshing…":"Refresh"}</Button></div>
      <p className="mt-2 max-w-2xl text-sm text-muted-foreground">Save and verify your marketplace profiles. A verified profile is not an API connection and does not authorize AutoGig to read private data or submit work.</p><div className="metric-row"><div>Profiles<strong>{accounts.length}</strong></div><div>Verified<strong>{accounts.filter(a=>a.level==="verified").length}</strong></div></div></header>
    {error && <p role="alert" className="rounded-md border border-destructive/40 p-3 text-sm text-destructive">{error}</p>}
    <h2 className="text-xl font-semibold">Marketplace profiles</h2>
    <form className="panel grid items-end gap-3 p-5 sm:grid-cols-[1fr_1.5fr_auto]" onSubmit={(event) => { event.preventDefault(); void action("/api/marketplace-accounts", "POST", { platform, handle: handle.trim() }); }}>
      <label className="grid gap-1 text-sm">Platform<select className="h-10 rounded-md border bg-background px-3" value={platform} onChange={(event) => setPlatform(event.target.value)}>{platforms.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label className="grid min-w-0 flex-1 gap-1 text-sm">Profile handle<Input value={handle} onChange={(event) => setHandle(event.target.value)} required pattern=".*\S.*" maxLength={80} placeholder="Your public username" /></label>
      <Button disabled={busy || refreshing || !platform || !handle.trim()}>Add profile</Button>
    </form>
    <div className="divide-y rounded-2xl bg-card shadow-sm">{!refreshing && !error && accounts.length === 0 && <p className="p-6 text-sm text-muted-foreground">No profiles saved yet.</p>}
      {accounts.map((account) => <section key={account.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
        <div><h2 className="font-medium">{account.platformName} · @{account.handle}</h2><p className="text-xs text-muted-foreground">{account.connection ? `API connected: ${account.connection.label}` : account.level === "verified" ? "Profile ownership verified · API access unavailable" : "Self declared · ownership unverified"}</p>
          {account.code && <p className="mt-2 text-xs">Place <strong className="font-mono">{account.code.value}</strong> in {account.code.where}, then verify.</p>}</div>
        <div className="flex flex-wrap gap-2">{account.level === "self_declared" && platforms.find((p) => p.name === account.platformName)?.methods.profileCode && <>
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/code`)}>Get code</Button>
          {account.code && <Button type="button" size="sm" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/verify/profile`)}>Verify profile</Button>}
        </>}
        {account.level === "self_declared" && platforms.find((p) => p.id === account.platform)?.methods.platformEmail && <label className="inline-flex cursor-pointer items-center rounded-md border px-3 text-xs font-medium hover:bg-muted">
          Verify with original email<input type="file" className="sr-only" accept=".eml,message/rfc822" disabled={busy} onChange={(e) => { void upload(account, e.target.files?.[0]); e.target.value = ""; }} />
        </label>}
        <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}`, "DELETE")}>Remove</Button></div>
      </section>)}</div>
    <p className="text-xs text-muted-foreground">Official API authorization is available only where a provider connection has been configured and approved. Profile verification alone grants no permissions.</p>
  </main>;
}
