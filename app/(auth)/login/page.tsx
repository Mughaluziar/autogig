"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertTriangle, Briefcase, Gauge, Landmark, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { useAuth, afterSignIn, isRole, sessionFields, type Role } from "@/lib/auth";
import { apiCall } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { OAUTH_ERRORS, SocialSignIn } from "@/components/auth/social-sign-in";
import { TwoStepStep, type TwoStepAnswer } from "@/components/auth/two-step-step";
import { cn } from "@/lib/utils";
import { nextFromLocation, rememberNext, withNext } from "@/lib/safe-next";

const quickRoles: { role: Role; label: string; icon: typeof Gauge }[] = [
  { role: "admin", label: "Agency / Admin", icon: Gauge },
  { role: "freelancer", label: "Freelancer", icon: Briefcase },
  { role: "investor", label: "Existing investor", icon: Landmark },
];

export default function LoginPage() {
  const router = useRouter();
  const { login, demoMode } = useAuth();
  const { toast } = useToast();
  const [remember, setRemember] = React.useState(true);
  const [role, setRole] = React.useState<Role>("admin");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [oauthError, setOauthError] = React.useState("");
  // Two-step sign-in is on: the password step answered with a challenge for the code step.
  const [challenge, setChallenge] = React.useState("");
  // ?next= — where to go after signing in (e.g. back to checkout).
  const [next, setNext] = React.useState("");
  React.useEffect(() => setNext(nextFromLocation()), []);

  // A social sign-in that didn't finish comes back with ?oauth_error=<reason>.
  React.useEffect(() => {
    const url = new URL(window.location.href);
    const reason = url.searchParams.get("oauth_error");
    if (!reason) return;
    setOauthError(OAUTH_ERRORS[reason] ?? OAUTH_ERRORS.server_error);
    url.searchParams.delete("oauth_error");
    window.history.replaceState(null, "", url.pathname + url.search);
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      // Frontend-only demo (no backend) signs in locally; with a backend the
      // session must come from the server.
      const res = await apiCall<{ ok: boolean; token?: string; user?: any; detail?: string; twoStepRequired?: boolean; challenge?: string }>(
        "/api/auth/login",
        { email, password, role }
      );
      if (!res && !demoMode) {
        toast({ title: "Can't reach the server", description: "Check your connection and try again." });
        return;
      }
      if (res && !res.data.ok) {
        toast({
          title: res.status === 401 ? "Invalid credentials" : res.status === 429 ? "Too many attempts" : "Sign-in failed",
          description: res.data.detail ?? "Check your email/password or create an account.",
        });
        return;
      }
      if (res?.data.twoStepRequired && res.data.challenge) {
        setChallenge(res.data.challenge);
        return;
      }
      finish(res?.data?.user);
    } finally {
      setLoading(false);
    }
  };

  const finish = (user: Record<string, any> | undefined) => {
    // Always use the account's real role from the server — never the tab
    // the user happened to click.
    const actualRole: Role = isRole(user?.role) ? user.role : role;
    const name: string | undefined = user?.name ?? email.split("@")[0]?.replace(/[._-]+/g, " ").trim();
    const fields = sessionFields(user);
    login(actualRole, {
      email: email || undefined,
      name: name ? name.replace(/\b\w/g, (c) => c.toUpperCase()) : undefined,
      ...fields,
    });
    if (fields.verificationRequired) rememberNext(next);
    router.push(afterSignIn({ role: actualRole, verificationRequired: fields.verificationRequired }, next));
  };

  const afterTwoStep = (answer: TwoStepAnswer) => {
    if (typeof answer.recoveryCodesLeft === "number") {
      toast({
        title: `You have ${answer.recoveryCodesLeft} recovery code${answer.recoveryCodesLeft === 1 ? "" : "s"} left`,
        description: answer.recoveryCodesLeft < 3 ? "Make new ones in Settings, under Two-step sign-in." : "Each recovery code works once.",
      });
    }
    finish(answer.user);
  };

  if (challenge) {
    return <TwoStepStep challenge={challenge} onDone={afterTwoStep} onRestart={() => { setChallenge(""); setPassword(""); }} />;
  }

  return (
    <div>
      <div className="mb-6 text-center">
        <div className="mx-auto mb-4 flex size-11 items-center justify-center rounded-2xl border border-black/[0.06] bg-white text-zinc-700 shadow-sm dark:border-white/10 dark:bg-card dark:text-zinc-200">
          <User className="size-5" />
        </div>
        <h1 className="text-2xl font-bold tracking-[-0.025em] text-foreground">Welcome back</h1>
        <p className="mt-1 text-sm text-muted-foreground">Sign in to your AutoGig workspace.</p>
      </div>

      {oauthError && (
        <div role="alert" className="mb-5 flex items-start gap-2.5 rounded-xl border border-warning/40 bg-warning/10 p-3.5 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
          <span>{oauthError}</span>
        </div>
      )}

      <div className="mb-5">
        <Label className="sr-only">Sign in as</Label>
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-[#EAECEF] p-1 dark:bg-muted/70">
          {quickRoles.map((r) => {
            const active = role === r.role;
            return (
              <button
                key={r.role}
                type="button"
                onClick={() => setRole(r.role)}
                aria-pressed={active}
                className={cn(
                  "flex items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-medium transition-all",
                  active
                    ? "bg-white text-zinc-950 shadow-sm dark:bg-card dark:text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <r.icon className={cn("size-3.5 shrink-0", active && "text-violet-600 dark:text-violet-400")} />
                <span className="truncate">{r.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <form onSubmit={submit} className="space-y-3">
        <div>
          <Label htmlFor="email" className="sr-only">Email</Label>
          <Input
            id="email"
            type="email"
            autoComplete="email"
            placeholder="Email address"
            className="h-11 rounded-xl border-transparent bg-[#EAECEF] px-4 text-sm focus-visible:border-violet-500/40 focus-visible:bg-white focus-visible:ring-0 dark:bg-muted/70 dark:focus-visible:bg-card"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>
        <div>
          <Label htmlFor="password" className="sr-only">Password</Label>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            placeholder="Password"
            className="h-11 rounded-xl border-transparent bg-[#EAECEF] px-4 text-sm focus-visible:border-violet-500/40 focus-visible:bg-white focus-visible:ring-0 dark:bg-muted/70 dark:focus-visible:bg-card"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        <div className="flex items-center justify-between pt-0.5 text-xs">
          <div className="flex items-center gap-2">
            <Checkbox id="remember" checked={remember} onCheckedChange={setRemember} />
            <Label htmlFor="remember" className="text-xs font-normal text-muted-foreground">
              Remember me
            </Label>
          </div>
          <Link href="/forgot-password" className="font-medium text-muted-foreground transition-colors hover:text-foreground">
            Forgot password?
          </Link>
        </div>
        <Button
          type="submit"
          size="lg"
          className="mt-1 h-11 w-full rounded-xl bg-zinc-950 font-semibold text-white shadow-sm hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
          disabled={loading}
        >
          {loading ? "Signing in…" : "Sign in with Email"}
        </Button>
      </form>

      <SocialSignIn role={role} next={next} intent="login" position="below" />

      <p className="mt-5 text-center text-xs text-muted-foreground">
        Don&apos;t have an account?{" "}
        <Link href={withNext("/signup", next)} className="font-semibold text-foreground hover:underline">
          Sign up
        </Link>
      </p>
    </div>
  );
}
