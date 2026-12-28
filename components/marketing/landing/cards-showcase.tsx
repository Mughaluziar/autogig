"use client";
import * as React from "react";
import { ArrowRight, CheckCircle2, Gift, Wifi } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FOUNDING_PERKS } from "@/lib/landing";
import { CreditFlow, DebitSignup } from "./cards-section";

/** A virtual card illustration. Not a real card: no number, no network, nothing is issued. */
function VirtualCard({ kind, className = "" }: { kind: "debit" | "credit"; className?: string }) {
  const debit = kind === "debit";
  return (
    <div aria-hidden className={`relative aspect-[1.586] w-full overflow-hidden rounded-[1.4rem] p-5 text-white shadow-[0_40px_80px_-30px_rgba(0,0,0,0.9)] ring-1 ring-white/20 sm:p-6 ${debit ? "bg-[linear-gradient(135deg,#22d3ee_0%,#6d4ee0_45%,#4c1d95_100%)]" : "bg-[linear-gradient(135deg,#1b1530_0%,#4c1d95_55%,#c026d3_120%)]"} ${className}`}>
      <div className="card-sheen animate-shine absolute inset-0" />
      <div className="absolute -right-12 -top-16 size-56 rounded-full bg-white/15 blur-3xl" />
      <div className="absolute inset-0 opacity-[0.12] [background:repeating-linear-gradient(115deg,#fff_0_1px,transparent_1px_9px)]" />
      <div className="relative flex h-full flex-col justify-between">
        <div className="flex items-start justify-between">
          <span className="text-base font-extrabold tracking-tight">AutoGig</span>
          <span className="rounded-full border border-white/30 px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.18em] text-white/90">{debit ? "Debit" : "Credit"} · Virtual</span>
        </div>
        <div className="flex items-center gap-3">
          <svg width="38" height="29" viewBox="0 0 38 29" className="shrink-0"><rect width="38" height="29" rx="6" fill="#f5d58a" /><path d="M0 10h38M0 19h38M13 0v29M25 0v29" stroke="#b8893a" strokeWidth="1" opacity=".7" /></svg>
          <Wifi className="size-5 rotate-90 text-white/80" />
        </div>
        <div>
          <p className="font-mono text-[15px] tracking-[0.22em] text-white/95 sm:text-base">•••• •••• •••• 0000</p>
          <div className="mt-2 flex items-end justify-between text-[10px] uppercase tracking-widest text-white/75"><span>Your name</span><span>Valid thru 12/29</span></div>
        </div>
      </div>
    </div>
  );
}

const DEBIT = ["Invoice and milestone payouts shown on your card", "Spend in dollars, top up from USDC", "Every purchase flows into your Money dashboard", "A virtual card from the day you are approved"];
const CREDIT = ["Limits informed by your platform earnings", "Rewards on software, ads and equipment", "Team cards with spending limits for agencies", "Build business credit as you grow"];

export function CardsShowcase() {
  const [quiz, setQuiz] = React.useState(false);
  return (
    <section id="cards" className="relative scroll-mt-20 overflow-hidden border-y border-white/10">
      <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_70%_50%_at_50%_0%,rgba(124,58,237,0.30),transparent_70%),radial-gradient(ellipse_40%_40%_at_90%_80%,rgba(34,211,238,0.12),transparent_70%)]" />
      <div className="container py-16 md:py-24">
        <div className="mx-auto max-w-3xl text-center">
          <span className="inline-block rounded-full border border-amber-300/30 bg-amber-300/10 px-3 py-1 text-xs font-semibold text-amber-200">Coming soon · join the waitlist</span>
          <h2 className="mt-4 text-3xl font-extrabold tracking-tight [text-wrap:balance] md:text-4xl lg:text-[2.6rem]">Get paid. Spend smart. <span className="bg-gradient-to-r from-violet-300 to-cyan-300 bg-clip-text text-transparent">One card for freelance income.</span></h2>
          <p className="mx-auto mt-4 max-w-xl text-base leading-relaxed text-muted-foreground md:text-lg">AutoGig Debit and AutoGig Credit are planned for freelancers and agencies. Reserve yours now and we will email you when they open.</p>
        </div>

        <div className="relative mx-auto mt-12 grid max-w-5xl gap-10 lg:grid-cols-2 lg:gap-8">
          <div className="min-w-0 rounded-3xl border border-white/10 bg-white/[0.03] p-5 backdrop-blur md:p-8">
            <VirtualCard kind="debit" className="mx-auto max-w-sm -rotate-2 transition-transform duration-500 hover:rotate-0" />
            <h3 className="mt-8 text-2xl font-bold">AutoGig Debit</h3>
            <p className="mt-1 text-muted-foreground">Spend what you earn, the moment you earn it.</p>
            <ul className="my-5 space-y-2 text-sm">{DEBIT.map((f) => <li key={f} className="flex gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" />{f}</li>)}</ul>
            <DebitSignup />
          </div>

          <div className="relative min-w-0 rounded-3xl border border-violet-400/40 bg-white/[0.04] p-5 shadow-[0_0_80px_-30px_rgba(124,58,237,0.8)] backdrop-blur md:p-8">
            <span className="absolute right-4 top-4 z-10 rounded-full bg-gradient-to-r from-violet-600 to-fuchsia-600 px-2.5 py-0.5 text-[11px] font-semibold text-white">Personalised</span>
            {quiz ? (
              <><h3 className="mb-4 pr-28 text-2xl font-bold">AutoGig Credit</h3><CreditFlow onExit={() => setQuiz(false)} /></>
            ) : (
              <>
                <VirtualCard kind="credit" className="mx-auto max-w-sm rotate-2 transition-transform duration-500 hover:rotate-0" />
                <h3 className="mt-8 text-2xl font-bold">AutoGig Credit</h3>
                <p className="mt-1 text-muted-foreground">Credit that understands freelance income.</p>
                <ul className="my-5 space-y-2 text-sm">{CREDIT.map((f) => <li key={f} className="flex gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" />{f}</li>)}</ul>
                <Button variant="gradient" size="xl" className="w-full" onClick={() => setQuiz(true)} data-cta="credit-quiz-open">Get my personalised offer <ArrowRight className="size-4" /></Button>
                <p className="mt-2 text-center text-xs text-muted-foreground">4 quick questions · about 20 seconds · no credit check</p>
              </>
            )}
          </div>
        </div>

        <div className="mx-auto mt-8 flex max-w-3xl flex-wrap justify-center gap-2">
          {FOUNDING_PERKS.map((p) => <span key={p} className="inline-flex items-center gap-1.5 rounded-full bg-violet-400/10 px-3 py-1 text-xs font-medium text-violet-200"><Gift className="size-3.5" />{p}</span>)}
        </div>
        <p className="mx-auto mt-5 max-w-3xl text-center text-xs leading-relaxed text-zinc-300">
          Card images are illustrations. AutoGig Cards are not available yet and no provider is connected: features shown are planned and may change. Joining the waitlist is not an application for credit and does not affect your credit score. Cards will be issued by a partner bank, subject to approval; rates, fees and rewards will be disclosed at launch.
        </p>
      </div>
    </section>
  );
}
