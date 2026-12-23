"use client";
import * as React from "react";
import { BadgeCheck, CheckCircle2, KeyRound, Loader2, Mail, MailCheck, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Notice, Panel, StatusPill, Stepper } from "@/components/shared/kit";
import { apiCall } from "@/lib/api";
import { sessionFields, useAuth } from "@/lib/auth";

type Msg = { ok: boolean; text: string } | null;
const detail = (d: unknown) => (typeof d === "string" ? d : "Something went wrong. Try again.");

/** Correct your display name (PATCH /api/me/profile). */
export function NameSection({ id = "personal" }: { id?: string }) {
  const { user, login, demoMode } = useAuth();
  const [name, setName] = React.useState(user?.name ?? "");
  const [msg, setMsg] = React.useState<Msg>(null);
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => setName(user?.name ?? ""), [user?.name]);
  if (!user || demoMode) return null;
  const changed = name.trim() !== user.name && !!name.trim();

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!user || !changed) return;
    setBusy(true); setMsg(null);
    const res = await apiCall<{ user?: Record<string, unknown>; detail?: unknown }>("/api/me/profile", { name }, "PATCH");
    setBusy(false);
    if (res && res.status < 400) { login(user.role, { ...user, ...sessionFields(res.data.user) }); setMsg({ ok: true, text: "Name updated." }); }
    else setMsg({ ok: false, text: res ? detail(res.data.detail) : "Can't reach the server. Nothing was changed." });
  }

  return (
    <Panel id={id} icon={User} title="Personal information"
      description="Your name is shown to the people you work with. Records already shared (a signed contract, a sent invoice) keep the name they were created with.">
      <form onSubmit={save} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-[1fr,auto] sm:items-end">
          <div className="space-y-1.5">
            <Label htmlFor="profile-name">Full name</Label>
            <Input id="profile-name" value={name} maxLength={120} autoComplete="name" onChange={(e) => { setName(e.target.value); setMsg(null); }} />
          </div>
          <Button type="submit" disabled={busy || !changed} data-testid="name-save">{busy ? <Loader2 className="animate-spin" /> : <CheckCircle2 />} Save name</Button>
        </div>
        {msg && <Notice kind={msg.ok ? "success" : "error"} testId="name-message">{msg.text}</Notice>}
      </form>
    </Panel>
  );
}

/** Change the sign-in email with proof of the new address: a code sent there, confirmed here. */
export function EmailSection({ id = "email" }: { id?: string }) {
  const { user, login, demoMode } = useAuth();
  const needsPassword = user?.hasPassword !== false;
  const [newEmail, setNewEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [code, setCode] = React.useState("");
  const [stage, setStage] = React.useState<"idle" | "form" | "code">("idle");
  const [devCode, setDevCode] = React.useState("");
  const [msg, setMsg] = React.useState<Msg>(null);
  const [busy, setBusy] = React.useState("");
  if (!user || demoMode) return null;

  async function request(e: React.FormEvent) {
    e.preventDefault();
    setBusy("email"); setMsg(null);
    const res = await apiCall<{ devCode?: string; sent?: boolean; detail?: unknown }>("/api/me/email/change", { newEmail, password: needsPassword ? password : undefined });
    setBusy("");
    if (res && res.status < 400) {
      setStage("code"); setDevCode(res.data.devCode ?? ""); setPassword("");
      setMsg({ ok: true, text: `We sent a 6-digit code to ${newEmail}. Your email stays the same until you enter it.` });
    } else setMsg({ ok: false, text: res ? detail(res.data.detail) : "Can't reach the server. Nothing was changed." });
  }

  async function confirm(e: React.FormEvent) {
    e.preventDefault();
    if (!user) return;
    setBusy("confirm"); setMsg(null);
    const res = await apiCall<{ user?: Record<string, unknown>; detail?: unknown }>("/api/me/email/confirm", { code });
    setBusy("");
    if (res && res.status < 400) {
      login(user.role, { ...user, ...sessionFields(res.data.user) });
      setStage("idle"); setNewEmail(""); setCode(""); setDevCode("");
      setMsg({ ok: true, text: "Email changed. Other devices were signed out." });
    } else { setCode(""); setMsg({ ok: false, text: res ? detail(res.data.detail) : "Can't reach the server. Nothing was changed." }); }
  }

  const reset = () => { setStage("idle"); setCode(""); setDevCode(""); setNewEmail(""); setPassword(""); setMsg(null); };

  return (
    <Panel id={id} icon={Mail} title="Sign-in email"
      description="Where you sign in and receive security alerts. Changing it needs proof that the new address is yours.">
      <div className="space-y-4">
        <div className="flex flex-col gap-3 rounded-xl border bg-muted/30 p-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><MailCheck className="size-4" aria-hidden /></span>
            <div className="min-w-0">
              <p className="break-all text-sm font-medium">{user.email}</p>
              <div className="mt-0.5">{user.emailVerified === false ? <StatusPill tone="warning">Not verified</StatusPill> : <StatusPill tone="success">Verified</StatusPill>}</div>
            </div>
          </div>
          {stage === "idle" && <Button type="button" variant="outline" onClick={() => { setStage("form"); setMsg(null); }}>Change email</Button>}
        </div>

        {stage !== "idle" && (
          <div className="space-y-4 rounded-xl border p-4">
            <Stepper steps={[
              { label: "New address", hint: stage === "code" ? newEmail : "and your password", state: stage === "code" ? "done" : "current" },
              { label: "Enter the code", hint: "sent to the new address", state: stage === "code" ? "current" : "todo" },
            ]} />
            {stage === "form" ? (
              <form onSubmit={request} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5"><Label htmlFor="new-email">New email address</Label><Input id="new-email" type="email" inputMode="email" autoComplete="off" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} /></div>
                  {needsPassword && <div className="space-y-1.5"><Label htmlFor="email-pw">Current password</Label><Input id="email-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>}
                </div>
                {!needsPassword && <p className="text-xs text-muted-foreground">You sign in with a social account: if your last sign-in was more than 10 minutes ago, sign in again first.</p>}
                <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                  <Button type="button" variant="ghost" onClick={reset}>Cancel</Button>
                  <Button type="submit" disabled={busy === "email" || !newEmail.trim() || (needsPassword && !password)} data-testid="email-request">
                    {busy === "email" ? <Loader2 className="animate-spin" /> : <Mail />} Send code to new address
                  </Button>
                </div>
              </form>
            ) : (
              <form onSubmit={confirm} className="space-y-3">
                <div className="space-y-1.5 sm:max-w-xs">
                  <Label htmlFor="email-code">6-digit code</Label>
                  <Input id="email-code" inputMode="numeric" autoComplete="one-time-code" maxLength={8} value={code} onChange={(e) => setCode(e.target.value)}
                    className="font-mono text-lg tracking-[0.3em]" placeholder="••••••" />
                </div>
                {devCode && <p className="text-xs text-muted-foreground" data-testid="email-devcode">Development only (no email provider): your code is <code>{devCode}</code>.</p>}
                <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                  <Button type="button" variant="ghost" onClick={reset}>Cancel</Button>
                  <Button type="submit" disabled={busy === "confirm" || code.replace(/\D/g, "").length < 6} data-testid="email-confirm">
                    {busy === "confirm" ? <Loader2 className="animate-spin" /> : <BadgeCheck />} Confirm new email
                  </Button>
                </div>
              </form>
            )}
          </div>
        )}
        {msg && <Notice kind={msg.ok ? "success" : "error"} testId="email-message">{msg.text}</Notice>}
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground"><KeyRound className="mt-0.5 size-3.5 shrink-0" aria-hidden />After the change every other device is signed out, and your old address gets a notice.</p>
      </div>
    </Panel>
  );
}
