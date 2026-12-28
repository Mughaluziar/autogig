"use client";
import * as React from "react";
import { apiCall, apiGet } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Session = { id: string; current: boolean; device: string; ipHint: string; methodLabel: string; lastSeenAt: string };
type TwoStep = { enabled: boolean; recoveryCodesLeft: number };
type Method = { id: string; name: string; configured: boolean; linked: boolean; email?: string; canRemove: boolean };
type Preferences = { timeZone: string; currency: string; settlementCurrency: string; currencies: { code: string; name: string }[] };

export function AccountSettings({ base }: { base: string }) {
  const [sessions, setSessions] = React.useState<Session[]>([]);
  const [twoStep, setTwoStep] = React.useState<TwoStep | null>(null);
  const [methods, setMethods] = React.useState<Method[]>([]);
  const [preferences, setPreferences] = React.useState<Preferences | null>(null);
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [secret, setSecret] = React.useState("");
  const [recovery, setRecovery] = React.useState<string[]>([]);
  const [error, setError] = React.useState("");
  const [saved, setSaved] = React.useState<Preferences|null>(null);
  const dirty = saved && (saved.currency !== preferences?.currency || saved.timeZone !== preferences.timeZone);
  const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(async () => {
    const [s, t, m, p] = await Promise.all([
      apiGet<{ sessions: Session[] }>("/api/me/sessions"),
      apiGet<TwoStep>("/api/me/two-step"),
      apiGet<{ providers: Method[] }>("/api/me/sign-in-methods"),
      apiGet<Preferences>("/api/me/preferences"),
    ]);
    if (!s || !t || !m || !p) { setError("Account settings could not be loaded. Retry."); return; }
    setSessions(s.sessions); setTwoStep(t); setMethods(m.providers); setSaved(p); setPreferences(p); setError("");
  }, []);
  React.useEffect(() => { void load(); }, [load]);
  const action = async <T,>(path: string, body: object = {}, method: "POST" | "PATCH" | "DELETE" = "POST") => {
    setBusy(true); setError("");
    const res = await apiCall<T & { detail?: string }>(path, body, method);
    setBusy(false);
    if (!res || res.status >= 400) { setError(res?.data?.detail || "Could not save this change. Retry."); return null; }
    await load(); return res.data;
  };
  return <main className="mx-auto max-w-4xl space-y-7 pb-12">
    <header className="workspace-hero"><p className="eyebrow">Security &amp; preferences</p><h1 className="text-3xl font-semibold tracking-tight">Account settings</h1>
      <p className="mt-2 text-sm text-muted-foreground">Manage your sessions, sign-in security and display preferences.</p></header>
    {error && <p role="alert" className="rounded-md border border-destructive/50 p-3 text-sm text-destructive">{error} <Button variant="outline" onClick={()=>void load()}>Retry</Button></p>}
    <section className="space-y-4 rounded-xl border p-5"><div className="flex flex-wrap justify-between gap-3"><div><h2 className="font-semibold">Where you&apos;re signed in</h2><p className="text-sm text-muted-foreground">End a session you no longer recognize.</p></div>
      <Button variant="outline" disabled={busy || sessions.length <= 1} onClick={() => { if(window.confirm("End all other sessions?")) void action("/api/me/sessions/sign-out-others"); }}>Sign out everywhere else</Button></div>
      <div className="divide-y">{sessions.map((session) => <div key={session.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
        <div><p className="font-medium">{session.device || "Unknown device"} {session.current && <span className="text-primary">· This device</span>}</p>
          <p className="text-xs text-muted-foreground">{session.methodLabel || "Sign-in"} · {session.ipHint || "IP unavailable"} · Seen {session.lastSeenAt ? new Date(session.lastSeenAt).toLocaleString() : "recently"}</p></div>
        {!session.current && <Button size="sm" variant="outline" disabled={busy} onClick={() => void action(`/api/me/sessions/${encodeURIComponent(session.id)}`, {}, "DELETE")}>End session</Button>}
      </div>)}</div>
    </section>
    <section className="space-y-4 rounded-xl border p-5"><h2 className="font-semibold">Two-step sign-in</h2>
      <p className="text-sm text-muted-foreground">{twoStep?.enabled ? `On · ${twoStep.recoveryCodesLeft} recovery codes left` : "Add an authenticator code at sign-in."}</p>
      {recovery.length > 0 && <div className="rounded-lg border border-warning/50 p-4"><p className="font-medium">Save these recovery codes now. They are shown only once.</p>
        <pre className="mt-3 whitespace-pre-wrap text-sm">{recovery.join("\n")}</pre><Button size="sm" variant="outline" onClick={() => void navigator.clipboard.writeText(recovery.join("\n"))}>Copy codes</Button>
        <Button size="sm" variant="ghost" onClick={() => setRecovery([])}>I saved my codes</Button></div>}
      {!twoStep?.enabled && !secret && <div className="flex flex-wrap gap-2"><Input className="max-w-xs" type="password" placeholder="Current password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Current password for two-step setup" />
        <Button disabled={busy} onClick={async () => { const data = await action<{ secret: string }>("/api/me/two-step/setup", { password }); if (data) setSecret(data.secret); }}>Set up authenticator</Button></div>}
      {!twoStep?.enabled && secret && <div className="space-y-3"><p className="text-sm">Add this secret to your authenticator app: <strong className="font-mono">{secret}</strong></p>
        <div className="flex gap-2"><Input className="max-w-40" inputMode="numeric" maxLength={6} placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} aria-label="Authenticator code" />
          <Button disabled={busy || code.length !== 6} onClick={async () => { const data = await action<{ recoveryCodes: string[] }>("/api/me/two-step/enable", { code }); if (data) { setSecret(""); setRecovery(data.recoveryCodes); setCode(""); } }}>Enable</Button></div></div>}
      {twoStep?.enabled && <div className="space-y-3"><p className="text-xs text-muted-foreground">To disable, enter your password and a current authenticator or recovery code.</p>
        <div className="flex flex-wrap gap-2"><Input className="max-w-48" type="password" placeholder="Current password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Current password to disable two-step" />
          <Input className="max-w-48" placeholder="Code" value={code} onChange={(e) => setCode(e.target.value)} aria-label="Authenticator or recovery code" />
          <Button variant="outline" disabled={busy || !code} onClick={() => void action("/api/me/two-step/disable", { password, ...(code.includes("-") ? { recoveryCode: code } : { code }) })}>Disable two-step</Button></div></div>}
    </section>
    <section className="space-y-4 rounded-xl border p-5"><h2 className="font-semibold">Sign-in methods</h2>
      <p className="text-sm text-muted-foreground">Connected sign-in methods are separate from marketplace profile verification.</p>
      <div className="divide-y">{methods.map((provider) => <div key={provider.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><div><p className="font-medium">{provider.name}</p><p className="text-xs text-muted-foreground">{provider.linked ? `Linked${provider.email ? ` · ${provider.email}` : ""}` : provider.configured ? "Available to link" : "Unavailable on this server"}</p></div>
        {provider.linked ? <Button size="sm" variant="outline" disabled={busy || !provider.canRemove} onClick={() => void action(`/api/me/sign-in-methods/${provider.id}`, {}, "DELETE")}>Remove</Button>
          : <Button size="sm" variant="outline" disabled={busy || !provider.configured} onClick={async () => { const data = await action<{ url: string }>(`/api/me/sign-in-methods/${provider.id}/link`, { password, next: base }); if (data?.url) window.location.assign(data.url); }}>Link</Button>}</div>)}</div>
      <Input className="max-w-xs" type="password" placeholder="Current password to link a method" value={password} onChange={(e) => setPassword(e.target.value)} aria-label="Current password to link sign-in method" />
    </section>
    {preferences && <section className="space-y-4 rounded-xl border p-5"><h2 className="font-semibold">Display preferences</h2>
      <div className="grid gap-4 sm:grid-cols-2"><label className="grid gap-1 text-sm">Time zone<Input value={preferences.timeZone} onChange={(e) => setPreferences({ ...preferences, timeZone: e.target.value })} placeholder="Asia/Karachi" /></label>
        <label className="grid gap-1 text-sm">Display currency<select className="h-10 rounded-md border bg-background px-3" value={preferences.currency} onChange={(e) => setPreferences({ ...preferences, currency: e.target.value })}>
          {preferences.currencies.map((currency) => <option key={currency.code} value={currency.code}>{currency.code} · {currency.name}</option>)}</select></label></div>
      <p className="text-xs text-muted-foreground">Display currency does not convert or settle money. Settlement currency: {preferences.settlementCurrency}.</p>
      <p role="status" className="text-sm text-primary">{dirty ? "Unsaved changes" : "Preferences up to date"}</p>
      <Button disabled={busy || !dirty} onClick={() => void action("/api/me/preferences", { timeZone: preferences.timeZone, currency: preferences.currency }, "PATCH")}>Save preferences</Button>
    </section>}
  </main>;
}
