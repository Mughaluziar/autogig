"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { useAuth, dashboardHomeFor, sessionFields, type Role } from "@/lib/auth";
import { apiCall, apiGet } from "@/lib/api";
import { useToast } from "@/components/ui/toast";
import { SIGNUP_EMAIL_KEY } from "@/lib/landing";
import { nextFromLocation, rememberNext, withNext } from "@/lib/safe-next";
import { EmailUnavailableNotice, SocialSignIn } from "./social-sign-in";
import { normalizeLinkedAccount } from "./linked-account-field";
import { VERIFICATION_KEY } from "./verification";

type SignupResponse = {
  ok?: boolean;
  verificationPending?: boolean;
  token?: string;
  user?: Record<string, any>;
  detail?: string;
  verification?: { required: boolean; sent?: boolean; devCode?: string; detail?: string; retryAfterSeconds?: number };
};

/** Reads the optional profile fields a signup form may render, by element id. */
function readProfile(form: HTMLFormElement): { profile: Record<string, unknown>; linkError?: string; linkPlatform?: string } {
  const val = (id: string) => (form.querySelector(`#${id}`) as HTMLInputElement | null)?.value?.trim() || "";
  const profile: Record<string, unknown> = {};
  const country = val("country");
  if (country) profile.country = country;
  const rate = val("rate");
  if (rate && Number.isFinite(Number(rate))) profile.hourlyRate = Number(rate);
  const skills = val("skills");
  if (skills) profile.skills = skills.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 30);
  for (const [id, key] of [["experience", "experience"], ["availability", "availability"], ["size", "teamSize"], ["bio", "bio"]] as const) {
    const v = val(id);
    if (v) profile[key] = v;
  }
  const linkPlatform = val("linkPlatform");
  const linkUrl = val("linkUrl");
  if (linkPlatform && linkUrl) {
    const result = normalizeLinkedAccount(linkPlatform, linkUrl);
    if (result.error) return { profile, linkError: result.error, linkPlatform };
    profile.linkedAccount = { platform: linkPlatform, url: result.url };
  }
  return { profile, linkPlatform: linkUrl ? linkPlatform : undefined };
}

export function SignupShell({
  role,
  title,
  subtitle,
  children,
}: {
  role: Role;
  title: string;
  subtitle: string;
  children: React.ReactNode;
}) {
  const router = useRouter();
  const { login, demoMode } = useAuth();
  const { toast } = useToast();
  const [agree, setAgree] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  const [awaitingProof, setAwaitingProof] = React.useState(false);
  // ?next= — where to go once the account is ready (e.g. checkout).
  const [next, setNext] = React.useState("");
  React.useEffect(() => setNext(nextFromLocation()), []);

  // Prefill the email the visitor typed on the landing page.
  React.useEffect(() => {
    try {
      const saved = sessionStorage.getItem(SIGNUP_EMAIL_KEY);
      const input = document.getElementById("email") as HTMLInputElement | null;
      if (saved && input && !input.value) input.value = saved;
    } catch { /* storage blocked */ }
  }, []);

  return (
    <div>
      <Link
        href={withNext("/signup", next)}
        className="mb-4 inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" /> All account types
      </Link>
      <EmailUnavailableNotice feature="signup">
        New account registration is paused: email delivery is not set up yet, so a verification code cannot be sent.
      </EmailUnavailableNotice>
      <div className="mb-6 text-center">
        <div className="mx-auto mb-3.5 flex size-11 items-center justify-center rounded-2xl border border-black/[0.06] bg-white text-zinc-700 shadow-sm dark:border-white/10 dark:bg-card dark:text-zinc-200">
          <UserPlus className="size-5" />
        </div>
        <h1 className="text-2xl font-bold tracking-[-0.025em] text-foreground">{title}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>
      </div>

      <form
        className="space-y-3.5 [&_input]:h-11 [&_input]:rounded-xl [&_input]:border-transparent [&_input]:bg-[#EAECEF] [&_input:focus-visible]:border-violet-500/40 [&_input:focus-visible]:bg-white [&_input:focus-visible]:ring-0 dark:[&_input]:bg-muted/70 dark:[&_input:focus-visible]:bg-card [&_label]:text-xs [&_label]:font-medium [&_label]:text-muted-foreground [&_select]:h-11 [&_select]:rounded-xl [&_select]:border-transparent [&_select]:bg-[#EAECEF] dark:[&_select]:bg-muted/70 [&_textarea]:rounded-xl [&_textarea]:border-transparent [&_textarea]:bg-[#EAECEF] dark:[&_textarea]:bg-muted/70"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const val = (id: string) =>
            (form.querySelector(`#${id}`) as HTMLInputElement | null)?.value?.trim() || "";
          const first = val("first");
          const last = val("last");
          const name = [first, last].filter(Boolean).join(" ") || undefined;
          const email = val("email") || undefined;
          const company = val("agency") || val("company") || undefined;
          const password = val("password");
          const confirm = val("confirm");
          if (confirm && password !== confirm) {
            toast({ title: "Passwords don't match" });
            return;
          }
          const { profile, linkError, linkPlatform } = readProfile(form);
          if (linkError) {
            toast({ title: "Check your linked account", description: linkError });
            (form.querySelector("#linkUrl") as HTMLInputElement | null)?.focus();
            return;
          }
          setLoading(true);
          try {
            // Frontend-only demo (no backend) continues with a local session;
            // with a backend the account and session come from the server.
            // The Terms/Privacy versions the person is agreeing to are recorded by the server with the account.
            const legal = await apiGet<{ terms: string; privacy: string; required: boolean }>("/api/legal/versions");
            const res = await apiCall<SignupResponse>("/api/auth/signup", {
              name: name ?? "", email: email ?? "", password, role, company: company ?? "", profile,
              ...(awaitingProof ? { signupProof: val("signupProof") } : {}),
              ...(legal?.required ? { acceptedTerms: { terms: legal.terms, privacy: legal.privacy } } : {}),
            });
            if (!res && !demoMode) {
              toast({ title: "Can't reach the server", description: "Check your connection and try again." });
              return;
            }
            if (res && res.status >= 400) {
              toast({
                title: "Couldn't create account",
                description: res.data.detail ?? "Please try again.",
              });
              return;
            }
            if (res?.data.verificationPending) {
              setAwaitingProof(true);
              return;
            }
            const user = res?.data?.user;
            const fields = sessionFields(user);
            login(role, { name, email, company, ...fields });
            try {
              sessionStorage.removeItem(SIGNUP_EMAIL_KEY);
            } catch { /* storage blocked */ }
            if (fields.verificationRequired) {
              try {
                sessionStorage.setItem(VERIFICATION_KEY, JSON.stringify({ ...res?.data?.verification, at: Date.now() }));
              } catch { /* the page asks for a fresh code instead */ }
              rememberNext(next);
              router.push(withNext("/verify-email", next));
              return;
            }
            if (res?.data?.ok) {
              toast({ title: "Account created", description: "Your workspace is ready.", variant: "success" });
            }
            router.push(next || (role === "admin" ? "/dashboard/command" : dashboardHomeFor(role)));
          } finally {
            setLoading(false);
          }
        }}
      >
        {children}
        {awaitingProof && (
          <div className="space-y-2">
            <Label htmlFor="signupProof">Email confirmation code</Label>
            <input id="signupProof" autoComplete="one-time-code" required maxLength={200}
              className="w-full rounded-md border bg-background px-3 py-2"
              aria-describedby="signup-proof-help" />
            <p id="signup-proof-help" className="text-sm text-muted-foreground">
              Check your inbox and paste the code here. Codes expire after 15 minutes.
            </p>
            <Button type="button" variant="ghost" size="sm" onClick={() => setAwaitingProof(false)}>
              Start over
            </Button>
          </div>
        )}
        <div className="flex items-start gap-2">
          <Checkbox id="agree" checked={agree} onCheckedChange={setAgree} />
          <Label htmlFor="agree" className="text-sm font-normal text-muted-foreground">
            I agree to the{" "}
            <Link href="/legal/terms" className="text-primary hover:underline">Terms</Link> and{" "}
            <Link href="/legal/privacy" className="text-primary hover:underline">Privacy Policy</Link>.
          </Label>
        </div>
        <Button
          type="submit"
          size="lg"
          className="h-11 w-full rounded-xl bg-zinc-950 font-semibold text-white shadow-sm hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
          disabled={!agree || loading}
        >
          {loading ? "Please wait…" : awaitingProof ? "Confirm email and create account" : "Sign up with Email"}
        </Button>
        {!demoMode && (
          <p className="text-center text-xs text-muted-foreground">
            We&apos;ll ask you to confirm your email address.
          </p>
        )}
      </form>
      <SocialSignIn role={role} next={next} label="Sign up with" position="below" />
      <p className="mt-5 text-center text-xs text-muted-foreground">
        Already have an account?{" "}
        <Link href={withNext("/login", next)} className="font-semibold text-foreground hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
