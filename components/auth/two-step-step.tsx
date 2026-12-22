"use client";
import * as React from "react";
import { KeyRound, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiCall } from "@/lib/api";

export type TwoStepAnswer = { ok?: boolean; user?: Record<string, any>; token?: string; next?: string; newAccount?: boolean; recoveryCodesLeft?: number; detail?: string };

/**
 * The second sign-in step, for accounts with two-step sign-in on: a code from the authenticator app, or one recovery
 * code. Used after the password step (/login) and after social sign-in (/auth/callback). See docs/account-settings.md.
 */
export function TwoStepStep({ challenge, onDone, onRestart }: {
  challenge: string; onDone: (answer: TwoStepAnswer) => void; onRestart: () => void;
}) {
  const [recovery, setRecovery] = React.useState(false);
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState("");
  const [expired, setExpired] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const field = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { field.current?.focus(); }, [recovery]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    const res = await apiCall<TwoStepAnswer>("/api/auth/login/two-step",
      recovery ? { challenge, recoveryCode: value.trim() } : { challenge, code: value.replace(/\s/g, "") });
    setBusy(false);
    if (!res) { setError("Can't reach the server. Check your connection and try again."); return; }
    if (res.status < 400 && res.data.user) { onDone(res.data); return; }
    const detail = typeof res.data.detail === "string" ? res.data.detail : "That code didn't work. Try again.";
    setError(detail);
    setValue("");
    if (/expired/i.test(detail)) setExpired(true);
    else if (/can.t be checked/i.test(detail)) setRecovery(true);
  };

  const digits = value.replace(/\D/g, "");
  return (
    <div data-testid="two-step-step">
      <div className="mb-6 text-center">
        <div className="mx-auto mb-4 flex size-11 items-center justify-center rounded-2xl border border-black/[0.06] bg-white text-violet-600 shadow-sm dark:border-white/10 dark:bg-card dark:text-violet-400">
          {recovery ? <KeyRound className="size-5" /> : <ShieldCheck className="size-5" />}
        </div>
        <h1 className="text-2xl font-bold tracking-[-0.025em] text-foreground">Two-step sign-in</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {recovery ? "Enter one of your saved recovery codes. Each code works once." : "Enter the 6-digit code from your authenticator app."}
        </p>
      </div>
      {error && <p role="alert" className="mb-4 rounded-xl border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive" data-testid="two-step-error">{error}</p>}
      {expired ? (
        <Button type="button" className="h-11 w-full rounded-xl" onClick={onRestart}>Sign in again</Button>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <div>
            <Label htmlFor="two-step-code" className="sr-only">{recovery ? "Recovery code" : "Authenticator code"}</Label>
            <Input ref={field} id="two-step-code" value={value} onChange={(e) => setValue(e.target.value)} required
              inputMode={recovery ? "text" : "numeric"} autoComplete="one-time-code" autoCapitalize="off" spellCheck={false}
              maxLength={recovery ? 40 : 7} placeholder={recovery ? "abcde-fghjk" : "123 456"}
              className="h-12 rounded-xl text-center font-mono text-lg tracking-[0.3em]" />
          </div>
          <Button type="submit" size="lg" disabled={busy || (recovery ? value.trim().length < 10 : digits.length !== 6)}
            className="h-11 w-full rounded-xl bg-zinc-950 font-semibold text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200">
            {busy ? <><Loader2 className="animate-spin" /> Checking…</> : "Verify and sign in"}
          </Button>
          <div className="flex items-center justify-between pt-1 text-xs">
            <button type="button" className="font-medium text-violet-600 hover:underline dark:text-violet-400"
              onClick={() => { setRecovery((r) => !r); setValue(""); setError(""); }}>
              {recovery ? "Use the authenticator app" : "Use a recovery code"}
            </button>
            <button type="button" className="text-muted-foreground hover:text-foreground" onClick={onRestart}>Start over</button>
          </div>
        </form>
      )}
    </div>
  );
}
