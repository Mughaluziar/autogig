"use client";
import * as React from "react";
import { apiCall, apiGet } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { BadgeCheck, Globe, Link2, Plug } from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { AccountsNav } from "@/components/dashboard/accounts-nav";

type Platform = { id: string; name: string; methods: { profileCode: boolean; platformEmail: boolean }; codeWhere?: string };
type Account = { id: string; platform: string; platformName: string; handle: string; level: string; code?: { value: string; where: string } | null; connection?: { kind: string; label: string } | null };

export default function ConnectedAccountsPage() {
  const [accounts, setAccounts] = React.useState<Account[]>([]);
  const [platforms, setPlatforms] = React.useState<Platform[]>([]);
  const [platform, setPlatform] = React.useState("");
  const [handle, setHandle] = React.useState("");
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
    try {
      const data = await apiGet<{ accounts: Account[]; platforms: Platform[] }>("/api/marketplace-accounts");
      if (!data) throw new Error("Marketplace accounts are unavailable.");
      setAccounts(data.accounts); setPlatforms(data.platforms); setPlatform((old) => old || data.platforms[0]?.id || ""); setError("");
    } catch { setError("Marketplace accounts could not be loaded. Try again."); }
  }, []);
  React.useEffect(() => { void reload(); }, [reload]);
  const action = async (path: string, method: "POST" | "PATCH" | "PUT" | "DELETE" = "POST", body: object = {}) => {
    setBusy(true); setError("");
    try {
      const res = await apiCall<{ detail?: string }>(path, body, method);
      if (!res || res.status >= 400) throw new Error(res?.data?.detail || "The request could not be completed.");
      await reload();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The request failed."); }
    finally { setBusy(false); }
  };
  const verified = accounts.filter((a) => a.level === "verified").length;
  const api = accounts.filter((a) => a.connection).length;
  return <main className="mx-auto max-w-5xl space-y-6 pb-12">
    <SectionHero
      eyebrow="Account"
      icon={Plug}
      title="Connected"
      accent="Accounts"
      description="Save and verify your marketplace profiles. A verified profile is not an API connection and does not authorize AutoGig to read private data or submit work."
      pulse={[
        { label: "Profiles", value: String(accounts.length), icon: Link2 },
        { label: "Ownership verified", value: String(verified), icon: BadgeCheck, tone: verified ? "success" : "default" },
        { label: "API connected", value: String(api), icon: Plug },
      ]}
    />
    <AccountsNav />
    {error && <p role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
    <section className="space-y-2">
      <h2 className="text-base font-semibold">Add a profile</h2>
      <form className="flex flex-col gap-3 rounded-xl border bg-card p-4 sm:flex-row sm:items-end" onSubmit={(event) => { event.preventDefault(); void action("/api/marketplace-accounts", "POST", { platform, handle }).then(() => setHandle("")); }}>
        <label className="grid gap-1 text-sm font-medium">Platform<select className="h-10 rounded-md border border-input bg-background px-3 font-normal" value={platform} onChange={(event) => setPlatform(event.target.value)}>{platforms.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <label className="grid min-w-0 flex-1 gap-1 text-sm font-medium">Profile handle<Input value={handle} onChange={(event) => setHandle(event.target.value)} required maxLength={80} placeholder="Your public username" /></label>
        <Button disabled={busy || !platform || !handle.trim()}>Add profile</Button>
      </form>
    </section>
    <section className="space-y-2">
      <h2 className="text-base font-semibold">Your profiles</h2>
      <ul className="divide-y overflow-hidden rounded-xl border bg-card">{accounts.length === 0 && <li className="p-6 text-sm text-muted-foreground">No profiles saved yet.</li>}
        {accounts.map((account) => <li key={account.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <span className={`mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-lg ${account.connection || account.level === "verified" ? "bg-success/15 text-success" : "bg-primary/10 text-primary"}`}>
              {account.connection || account.level === "verified" ? <BadgeCheck className="size-4" /> : <Globe className="size-4" />}
            </span>
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold">{account.platformName} · @{account.handle}</h3>
              <p className="text-xs text-muted-foreground">{account.connection ? `API connected: ${account.connection.label}` : account.level === "verified" ? "Profile ownership verified · API access unavailable" : "Self declared · ownership unverified"}</p>
              {account.code && <p className="mt-2 break-words text-xs">Place <strong className="font-mono">{account.code.value}</strong> in {account.code.where}, then verify.</p>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2 sm:shrink-0 sm:justify-end">{account.level === "self_declared" && platforms.find((p) => p.name === account.platformName)?.methods.profileCode && <>
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/code`)}>Get code</Button>
            {account.code && <Button type="button" size="sm" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}/verify/profile`)}>Verify profile</Button>}
          </>}
          {account.level === "self_declared" && platforms.find((p) => p.id === account.platform)?.methods.platformEmail && <label className="inline-flex h-8 cursor-pointer items-center rounded-md border px-3 text-xs font-medium hover:bg-muted">
            Verify with original email<input type="file" className="sr-only" accept=".eml,message/rfc822" disabled={busy} onChange={(e) => { void upload(account, e.target.files?.[0]); e.target.value = ""; }} />
          </label>}
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/marketplace-accounts/${account.id}`, "DELETE")}>Remove</Button></div>
        </li>)}</ul>
    </section>
    <p className="text-xs text-muted-foreground">Official API authorization is available only where a provider connection has been configured and approved. Profile verification alone grants no permissions.</p>
  </main>;
}
