"use client";
import * as React from "react";
import Link from "next/link";
import {
  AlertCircle, ArrowLeft, Bot, Check, CheckCircle2, Coins, CreditCard, FlaskConical, Loader2, Lock, ShieldCheck, Sparkles, XCircle, Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { DEMO_MODE, dashboardHomeFor, useAuth } from "@/lib/auth";
import { useDemoStore } from "@/lib/demo-store";
import { cn } from "@/lib/utils";
import { withNext } from "@/lib/safe-next";
import { PACKS, PENDING_PLAN_KEY, PLANS, planPageFor, startCheckout, TRIAL_DAYS, useBillingConfig, type PackId, type PlanId } from "./billing";
import { QRCodeSVG } from "qrcode.react";
import { apiCall, apiGet } from "@/lib/api";

const usd = (n: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(n);
const inDays = (days: number) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toLocaleDateString("en", { month: "short", day: "numeric" }); };

export function CheckoutView({ plan: planParam, pack: packParam, cancelled }: { plan?: string; pack?: string; cancelled?: boolean }) {
  const { user, restored } = useAuth();
  const demo = useDemoStore();
  const { toast } = useToast();
  const pack = PACKS.find((p) => p.id === packParam)?.id as PackId | undefined;
  const planId: PlanId = pack ? "pro" : ((["plus", "pro"] as const).find((p) => p === planParam) ?? "pro");
  const { config, failed, reload } = useBillingConfig(!!user);
  const [method, setMethod] = React.useState<"card" | "crypto">("card");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [banner, setBanner] = React.useState(!!cancelled);
  const [done, setDone] = React.useState(false);

  const plans = config?.plans ?? PLANS;
  const plan = plans.find((p) => p.id === planId) ?? PLANS[2];
  // A pack this account can't buy (profile slots are for agencies) has no entry in the server's list.
  const packInfo = pack ? (config?.packs ?? PACKS).find((p) => p.id === pack) ?? null : null;
  const packUnavailable = Boolean(pack && !packInfo);
  const planPage = config?.planPage ?? planPageFor(user?.role);
  const freelancer = user?.role === "freelancer";
  const trialDays = config?.trialDays ?? TRIAL_DAYS;
  const trial = !pack && (config?.trialAvailable ?? true) && trialDays > 0;
  const currentPlan = config?.plan ?? demo?.state.monetization.plan ?? "free";
  const alreadyOnPlan = !pack && currentPlan === planId;
  const proHasEverything = !!pack && currentPlan === "pro";
  const price = packInfo ? packInfo.price : pack ? 0 : plan.price;
  const dueToday = trial ? 0 : price;
  const cryptoOk = !!pack && !!config?.cryptoLive;

  // Remember the choice so the Plan page can pick it up after signup.
  // Signed-out visitors come back to this exact checkout after signing up or in.
  const back = pack ? `/checkout?pack=${pack}` : `/checkout?plan=${planId}`;
  const rememberChoice = () => { try { if (!pack) sessionStorage.setItem(PENDING_PLAN_KEY, planId); } catch { /* storage blocked */ } };

  const [qr,setQr] = React.useState<{url:string;sessionId:string;expiresAt:number;order:string}|null>(null);
  const order = back + ":" + method;
  const active = qr?.order === order ? qr : null;
  React.useEffect(() => {
    if (!active) return;
    let cancelled = false;
    const poll = async () => {
      const result = await apiGet<{fulfilled:boolean}>("/api/billing/checkout-status?session_id="+encodeURIComponent(active.sessionId));
      if (cancelled) return;
      if (result?.fulfilled) { window.location.assign(planPage); return; }
      if (Date.now() >= active.expiresAt * 1000) {
        setQr(null);
        setError("QR expired. Check billing history before starting another payment.");
      }
    };
    const id = window.setInterval(poll, 5000);
    return () => { cancelled=true; clearInterval(id); };
  }, [active, planPage]);
  const showQr = async () => {
    if (busy || active) return;
    setBusy(true);
    setError("");
    const res = await apiCall<{url:string;sessionId:string;expiresAt:number}>("/api/billing/checkout", pack ? {pack, method:cryptoOk?method:"card"} : {plan:planId});
    setBusy(false);
    if (res?.status === 200 && res.data.sessionId && res.data.expiresAt && res.data.url?.startsWith("https://checkout.stripe.com/")) {
      setQr({...res.data, order});
    } else setError("QR checkout unavailable. Try the secure checkout button.");
  };
  const pay = async () => {
    if (active) { window.location.assign(active.url); return; }
    setBusy(true);
    setError("");
    const err = await startCheckout(pack ? { pack, method: cryptoOk ? method : "card" } : { plan: planId });
    if (err) { setError(err); setBusy(false); if (/already/i.test(err)) reload(); }
  };

  const simulate = async () => {
    if (!demo) return;
    setBusy(true);
    const res = pack ? await demo.buyCredits(pack === "bids" ? "bids" : "profiles") : await demo.upgradePlan();
    setBusy(false);
    if (!res) { toast({ title: "Nothing changed", description: "The simulated purchase was refused." }); return; }
    setDone(true);
  };

  const title = packInfo ? packInfo.label : `${plan.name} plan`;
  const home = user ? dashboardHomeFor(user.role) : "/";

  if (packUnavailable) {
    return (
      <Shell back={user ? planPage : "/#pricing"}>
        <Card className="mx-auto max-w-lg">
          <CardContent className="space-y-3 p-6 text-center">
            <AlertCircle className="mx-auto size-8 text-warning" />
            <p className="font-semibold">This top-up isn&apos;t available for your account</p>
            <p className="text-sm text-muted-foreground">Profile slots are for agency accounts. Nothing was charged.</p>
            <Button variant="outline" asChild><Link href={planPage}>Back to Billing &amp; Plan</Link></Button>
          </CardContent>
        </Card>
      </Shell>
    );
  }

  return (
    <Shell back={user ? planPage : "/#pricing"}>
      {banner && (
        <div role="status" className="mb-5 flex items-start gap-2 rounded-xl border bg-muted/50 px-4 py-3 text-sm text-muted-foreground">
          <XCircle className="mt-0.5 size-4 shrink-0" /><span className="flex-1">Checkout cancelled. Nothing was charged.</span>
          <button type="button" className="text-xs underline-offset-2 hover:underline" onClick={() => setBanner(false)}>Dismiss</button>
        </div>
      )}

      <div className="grid gap-6 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        {/* What you're getting */}
        <div className="min-w-0 space-y-4">
          <ol aria-label="Checkout steps" className="hidden md:flex items-center gap-2 text-xs font-medium text-muted-foreground">
            <li className="flex items-center gap-1.5 text-primary"><span className="grid size-5 place-items-center rounded-full bg-primary text-[11px] text-primary-foreground">1</span>{pack ? "Top-up" : "Plan"}</li>
            <li aria-hidden className="h-px w-6 bg-border" />
            <li className="flex items-center gap-1.5"><span className="grid size-5 place-items-center rounded-full bg-muted text-[11px]">2</span>Payment</li>
            <li aria-hidden className="h-px w-6 bg-border" />
            <li className="flex items-center gap-1.5"><span className="grid size-5 place-items-center rounded-full bg-muted text-[11px]">3</span>Done</li>
          </ol>

          {!pack && !planParam && (
            <div role="tablist" aria-label="Choose a plan" className="inline-flex rounded-full border bg-muted/40 p-1 text-sm">
              {(["plus", "pro"] as const).map((id) => {
                const p = plans.find((x) => x.id === id) ?? PLANS.find((x) => x.id === id)!;
                return (
                  <Link key={id} role="tab" aria-selected={planId === id} href={`/checkout?plan=${id}`} replace
                    className={cn("rounded-full px-4 py-1.5 font-medium transition-colors", planId === id ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
                    {p.name} · {usd(p.price)}
                  </Link>
                );
              })}
            </div>
          )}

          <Card>
            <CardContent className="space-y-5 p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-primary">
                    <Sparkles className="size-3.5" /> {pack ? "One-time top-up" : trial ? `${trialDays}-day free trial` : "Monthly plan"}
                  </p>
                  <h1 className="mt-1.5 text-2xl font-semibold tracking-tight sm:text-3xl">
                    {pack ? packInfo!.label : trial ? `Try ${plan.name} free` : `${plan.name} plan`}
                  </h1>
                </div>
                <p className="text-right">
                  <span className="text-3xl font-bold tabular-nums tracking-tight sm:text-4xl">{usd(price)}</span>
                  <span className="block text-xs text-muted-foreground">{pack ? "one-time" : "per month"}</span>
                </p>
              </div>
              <p className="text-sm text-muted-foreground">
                {pack ? (pack === "bids" ? (freelancer ? "Ten more spec bids for the freelancer pool. They never expire." : "Ten more bids your agents can send on your behalf. They never expire.") : "One more marketplace profile slot. It never expires.")
                  : trial ? `Full ${plan.name} access today. Pay nothing until ${inDays(trialDays)}, and cancel any time before then.` : "Cancel anytime."}
              </p>
              {!pack && (
                <>
                  <ul className="grid gap-x-6 gap-y-2 border-t pt-4 sm:grid-cols-2">
                    {plan.features.map((f) => <li key={f} className="flex items-start gap-2 text-sm"><Check className="mt-0.5 size-4 shrink-0 text-success" />{f}</li>)}
                  </ul>
                  {trial && (
                    <ol className="grid gap-3 border-t pt-4 sm:grid-cols-3" aria-label="Trial timeline">
                      <Step when="Today" title={`${plan.name} unlocks`} body="$0 due" active />
                      <Step when={`Before ${inDays(trialDays)}`} title="Cancel free" body="Two taps in Billing" />
                      <Step when={inDays(trialDays)} title={`First ${usd(plan.price)}`} body="Then monthly" />
                    </ol>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Pay */}
        <Card className="h-fit md:sticky md:top-6 md:mt-0">
          <CardContent className="p-4 sm:p-5">
            {!restored || (user && !config && !failed) ? (
              <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Getting checkout ready…</div>
            ) : done ? (
              <div className="flex flex-col items-center gap-2 py-8 text-center">
                <span className="flex size-12 items-center justify-center rounded-full bg-success/15 text-success"><CheckCircle2 className="size-6" /></span>
                <p className="mt-1 font-semibold">{pack ? `${packInfo!.label} added` : `You're on ${plan.name}`}</p>
                <p className="text-sm text-muted-foreground">Simulated purchase: nothing was charged.</p>
                <Button variant="gradient" className="mt-3" onClick={() => window.location.assign(planPage)}>See plan &amp; credits</Button>
              </div>
            ) : (
              <>
                <p className="text-sm font-semibold">Order summary</p>
                <dl className="mt-3 space-y-2 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-muted-foreground">{title}{pack ? "" : " · monthly"}</dt><dd>{usd(price)}{pack ? "" : "/mo"}</dd></div>
                  {trial && <div className="flex justify-between gap-3 text-success"><dt>{trialDays}-day free trial</dt><dd>−{usd(price)}</dd></div>}
                  <div className="flex justify-between gap-3 border-t pt-2 text-base font-bold"><dt>Due today</dt><dd>{usd(dueToday)}</dd></div>
                  {!pack && <p className="text-xs text-muted-foreground">{trial ? `Then ${usd(price)}/mo from ${inDays(trialDays)}.` : "Renews monthly."}</p>}
                </dl>

                <p className="mb-2 mt-5 text-sm font-semibold">Pay with</p>
                <div role="radiogroup" aria-label="Payment method" className="space-y-2">
                  <MethodOption active={method === "card" || !cryptoOk} onClick={() => setMethod("card")} icon={CreditCard}
                    title="Card or wallet" hint="Credit or debit card · Apple Pay and Google Pay on supported devices" />
                  {pack && (
                    <MethodOption active={method === "crypto" && cryptoOk} disabled={!cryptoOk} onClick={() => setMethod("crypto")} icon={Coins}
                      title="Crypto (USDC)" hint={cryptoOk ? "Pay a USD stablecoin from your wallet" : "Not switched on yet"} crypto />
                  )}
                </div>

                {!user ? (
                  <div className="mt-5 space-y-2">
                    <Button variant="gradient" size="xl" className="w-full" asChild>
                      <Link href={withNext("/signup", back)} onClick={rememberChoice}>{trial ? "Create account & start trial" : "Create account to continue"}</Link>
                    </Button>
                    <p className="text-center text-xs text-muted-foreground">Already have an account? <Link href={withNext("/login", back)} onClick={rememberChoice} className="font-medium text-primary hover:underline">Sign in</Link></p>
                  </div>
                ) : alreadyOnPlan || proHasEverything ? (
                  <div className="mt-5 rounded-xl border border-success/40 bg-success/10 p-3 text-sm">
                    <p className="font-medium">{proHasEverything ? "Pro already includes unlimited bids and profiles." : `You're already on ${plan.name}.`}</p>
                    <Link href={planPage} className="mt-1 inline-block text-xs font-medium text-primary hover:underline">Go to Plan &amp; credits</Link>
                  </div>
                ) : config?.live ? (
                  <>
                    {error && <p role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"><AlertCircle className="mt-0.5 size-3.5 shrink-0" />{error}</p>}
                    <Button variant="gradient" size="xl" className="mt-5 w-full" disabled={busy} onClick={pay}>
                      {busy ? <><Loader2 className="size-4 animate-spin" /> Opening secure checkout…</> : <><Lock className="size-4" /> {active ? "Open checkout" : trial ? "Start free trial" : `Pay ${usd(price)}`}</>}
                    </Button>
                    {active ? <div className="mt-4 rounded-xl border p-3 text-center">
                      <QRCodeSVG value={active.url} marginSize={4} size={256} className="mx-auto h-auto max-w-full" title="Scan to open Stripe checkout" />
                      <p className="text-sm">Scan with your phone to pay for {title} on this account. Keep this code private.</p>
                      <p role="status" className="mt-2 text-xs text-muted-foreground">Awaiting confirmation · expires {new Date(active.expiresAt*1000).toLocaleTimeString()}</p>
                      <Link href={planPage} className="block py-3 text-sm text-primary">Return to billing</Link>
                    </div> : <Button className="mt-2 w-full" variant="outline" disabled={busy} onClick={showQr}>Pay by QR code</Button>}
                  </>
                ) : (
                  <div className="mt-5 space-y-3">
                    <p className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs">
                      <AlertCircle className="mt-0.5 size-3.5 shrink-0 text-warning" />
                      {failed ? "Couldn't reach the server. Check your connection and try again. Nothing was charged." : "Online checkout isn't switched on yet, so nothing can be charged here and no card details are collected."}
                    </p>
                    {config?.simulated && (!pack ? planId === "pro" : true) ? (
                      <div className="rounded-lg border border-dashed p-3" data-testid="dev-simulation">
                        <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Development only</p>
                        <Button variant="outline" className="w-full" disabled={busy} onClick={simulate}>
                          {busy ? <Loader2 className="size-4 animate-spin" /> : <FlaskConical className="size-4" />} Simulate {pack ? "purchase" : "upgrade"} · {DEMO_MODE ? "demo" : "no charge"}
                        </Button>
                      </div>
                    ) : config?.simulated ? (
                      <p className="text-xs text-muted-foreground">Simulation covers Pro and credit packs.</p>
                    ) : null}
                    <Button variant="ghost" className="w-full" asChild><Link href={home}>Back to dashboard</Link></Button>
                  </div>
                )}

                <p className="mt-4 flex items-start gap-1.5 text-[11px] text-muted-foreground">
                  <ShieldCheck className="mt-px size-3.5 shrink-0" />
                  You&apos;ll finish on Stripe&apos;s secure checkout. AutoGig never sees your card number.{!pack && " Cancel anytime from Plan & credits."}
                </p>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </Shell>
  );
}

function Step({ when, title, body, active }: { when: string; title: string; body: string; active?: boolean }) {
  return (
    <li className={cn("rounded-lg border p-3", active && "border-primary/50 bg-primary/5")}>
      <p className="text-[11px] font-semibold uppercase tracking-wide text-primary">{when}</p>
      <p className="text-sm font-semibold">{title}</p>
      <p className="text-xs text-muted-foreground">{body}</p>
    </li>
  );
}

function MethodOption({ active, disabled, onClick, icon: Icon, title, hint, crypto }: {
  active: boolean; disabled?: boolean; onClick: () => void; icon: any; title: string; hint: string; crypto?: boolean;
}) {
  return (
    <button type="button" role="radio" aria-checked={active} disabled={disabled} onClick={onClick}
      className={cn("flex w-full items-center gap-3 rounded-xl border px-3.5 py-3 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60",
        active ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:border-primary/50")}>
      <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg text-white", "bg-primary")}>
        <Icon className="size-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">{title}</span>
        <span className="block text-[11px] text-muted-foreground">{hint}</span>
      </span>
    </button>
  );
}

export function Shell({ children, back }: { children: React.ReactNode; back?: string }) {
  return (
    <div className="relative min-h-screen bg-background">
      <header className="relative mx-auto flex h-14 w-full min-w-0 max-w-5xl border-b border-border/60 pt-[env(safe-area-inset-top)] items-center justify-between gap-3 px-4">
        <Link href="/" className="flex items-center gap-2 font-bold">
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-white"><Bot className="size-4" /></span>
          AutoGig
        </Link>
        <div className="flex items-center gap-3">
          {back && <Link href={back} className="hidden items-center gap-1 text-xs text-muted-foreground hover:text-foreground sm:inline-flex"><ArrowLeft className="size-3.5" /> Back</Link>}
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground"><Lock className="size-3.5" /> <span className="hidden min-[400px]:inline">Secure checkout</span></span>
        </div>
      </header>
      <main className="relative mx-auto w-full max-w-5xl px-4 pb-28 pt-4">{children}</main>
    </div>
  );
}
