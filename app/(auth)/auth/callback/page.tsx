"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiCall } from "@/lib/api";
import { afterSignIn, isRole, sessionFields, useAuth } from "@/lib/auth";
import { rememberNext, safeNext, withNext } from "@/lib/safe-next";
import { TwoStepStep, type TwoStepAnswer } from "@/components/auth/two-step-step";
import { useToast } from "@/components/ui/toast";

type Exchange = {
  token?: string; user?: Record<string, any>; detail?: string; newAccount?: boolean; next?: string;
  /** Social sign-in passed but two-step sign-in is on: the code step comes next. */
  twoStepRequired?: boolean; challenge?: string;
  /** A sign-in method was linked from Settings: no session change. */
  linked?: string;
};

const PROVIDER_NAMES: Record<string, string> = { google: "Google", apple: "Apple", github: "GitHub", microsoft: "Microsoft" };

/**
 * Social sign-in lands here with a one-time ?code= from the backend, which
 * this page trades for the session (the token itself never travels in a URL).
 */
export default function OAuthCallbackPage() {
  const router = useRouter();
  const { login } = useAuth();
  const { toast } = useToast();
  const [error, setError] = React.useState("");
  const [challenge, setChallenge] = React.useState("");
  const [linked, setLinked] = React.useState("");

  const finish = React.useCallback((user: Record<string, any>, nextRaw?: string, newAccount?: boolean) => {
    if (!isRole(user.role)) { setError("This sign-in link has expired. Sign in again."); return; }
    const fields = sessionFields(user);
    login(user.role, fields);
    const next = safeNext(nextRaw);
    if (fields.verificationRequired) {
      rememberNext(next);
      router.replace(withNext("/verify-email", next));
      return;
    }
    router.replace(next || (newAccount && user.role === "admin" ? "/dashboard/command" : afterSignIn({ role: user.role })));
  }, [login, router]);
  const started = React.useRef(false);

  React.useEffect(() => {
    if (started.current) return;
    started.current = true;
    const code = new URLSearchParams(window.location.search).get("code") ?? "";
    window.history.replaceState(null, "", window.location.pathname);
    if (!code) {
      setError("This sign-in link is incomplete. Start the sign-in again.");
      return;
    }
    void (async () => {
      const res = await apiCall<Exchange>("/api/auth/oauth/exchange", { code });
      if (!res) {
        setError("Can't reach the server. Check your connection and try again.");
        return;
      }
      if (res.status < 400 && res.data.linked) {
        setLinked(PROVIDER_NAMES[res.data.linked] ?? res.data.linked);
        const back = safeNext(res.data.next) || "/dashboard/security";
        setTimeout(() => router.replace(back), 1200);
        return;
      }
      if (res.status < 400 && res.data.twoStepRequired && res.data.challenge) {
        setChallenge(res.data.challenge);
        return;
      }
      const user = res.data.user;
      if (res.status >= 400 || !user || !isRole(user.role)) {
        setError(res.data.detail ?? "This sign-in link has expired. Sign in again.");
        return;
      }
      finish(user, res.data.next, res.data.newAccount);
    })();
  }, [finish, router]);

  const afterTwoStep = (answer: TwoStepAnswer) => {
    if (typeof answer.recoveryCodesLeft === "number") {
      toast({
        title: `You have ${answer.recoveryCodesLeft} recovery code${answer.recoveryCodesLeft === 1 ? "" : "s"} left`,
        description: answer.recoveryCodesLeft < 3 ? "Make new ones in Settings, under Two-step sign-in." : "Each recovery code works once.",
      });
    }
    if (answer.user) finish(answer.user, answer.next, answer.newAccount);
  };

  if (challenge && !error) {
    return <TwoStepStep challenge={challenge} onDone={afterTwoStep} onRestart={() => router.replace("/login")} />;
  }

  if (linked) {
    return (
      <div className="flex flex-col items-center gap-3 py-16 text-center" role="status" aria-live="polite" data-testid="method-linked">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-success/15 text-success"><CheckCircle2 className="size-6" /></span>
        <h1 className="text-xl font-bold tracking-tight">{linked} is now linked</h1>
        <p className="text-sm text-muted-foreground">You can use it to sign in. Taking you back to Settings…</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="text-center">
        <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-destructive/15 text-destructive">
          <AlertTriangle className="size-6" />
        </span>
        <h1 className="text-xl font-bold tracking-tight">Sign-in didn&apos;t finish</h1>
        <p className="mt-2 text-sm text-muted-foreground">{error}</p>
        <Button variant="gradient" className="mt-6 w-full" asChild>
          <Link href="/login">Back to sign in</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-3 py-16 text-center" role="status" aria-live="polite">
      <Loader2 className="size-7 animate-spin text-primary" />
      <p className="text-sm text-muted-foreground">Signing you in…</p>
    </div>
  );
}
