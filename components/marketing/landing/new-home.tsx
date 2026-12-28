import Link from "next/link";
import { ArrowRight, Bell, Bot, Check, ChevronDown, ClipboardCheck, PenLine, Search, Target, Users } from "lucide-react";
import { LANDING_PLANS, SUBSCRIPTIONS_LIVE } from "@/lib/landing";
import { EmailCapture } from "./email-capture";
import { ScanDemo } from "./scan-demo";
import { GigArt, RadarArt, WorkforceArt } from "./art";
import { CardsShowcase } from "./cards-showcase";

// Every statement here has to stay true of the product: docs/landing-page.md.

const SECTION = "container scroll-mt-20 py-16 md:py-24";
const H2 = "text-3xl font-extrabold tracking-tight md:text-4xl";
const LEAD = "mt-4 max-w-2xl text-base leading-relaxed text-muted-foreground md:text-lg";
const CARD = "rounded-2xl border border-white/10 bg-card shadow-[0_24px_60px_-48px_rgba(124,58,237,0.9)]";

const PROOF = ["Job and gig matches ranked against your skills", "AI-assisted proposals you edit before sending", "Nothing is sent to a client without your approval"];

const HOW = [
  ["Say what you do", "Add your skills, rate and the kind of work you want."],
  ["Run a scan", "AutoGig searches the sources you chose and ranks what it finds."],
  ["Review the draft", "Edit the proposal or reply until it sounds like you."],
  ["Send and track", "Send it yourself, then follow it from interview to contract and earnings."],
];

const AUDIENCES = [
  { icon: Users, title: "For freelancers", items: ["Job Radar and Gig Radar in one place", "Proposal drafts in your tone", "Contracts, milestones and recorded earnings", "Direct messages with the agencies you work with"], href: "/signup/freelancer", cta: "Join as a freelancer" },
  { icon: Bot, title: "For agencies", items: ["AI assistants with daily limits you set", "Freelancer Pool with blind bids and milestones", "Invoices with shareable pay links", "A Mission Control view of bids, contracts and approvals"], href: "/signup", cta: "Start your agency" },
];

const FAQ = [
  ["Does AutoGig send proposals for me?", "No. It drafts them. You review each one and submit it yourself on the site where the work was posted."],
  ["Does it run all day and night?", "Run a scan or an agent whenever you want results. Continuous round-the-clock automation is not part of this release."],
  ["Which sites does it search?", "Public job boards and company career pages that AutoGig supports, which you can switch on or off. It does not sign in to Upwork or Fiverr or act there for you."],
  ["Is the demo on this page real data?", "No. It is a simulation built in your browser to show the steps. Your own scans after signup use live public listings."],
  ["Are the AutoGig cards available?", "Not yet. You can join the waitlist for the debit and credit cards. No card has been issued and no provider is connected. Joining is not a credit application."],
  ["Can I move money or buy insurance here?", "No. The banking, insurance and credit screens are simulations for trying out the workflow. No money moves and no cover is provided."],
  ["What does it cost?", "Basic is free. Plus and Pro are priced below." + (SUBSCRIPTIONS_LIVE ? "" : " Paid checkout is not open yet.")],
];

const gradientButton = "inline-flex h-12 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-fuchsia-600 px-7 text-base font-semibold text-white shadow-lg shadow-violet-600/30 transition hover:brightness-110";

export function NewHome() {
  return (
    <div className="overflow-hidden">
      <section className="relative isolate border-b border-white/10">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(rgba(255,255,255,0.09)_1px,transparent_1px)] bg-[size:26px_26px] [mask-image:linear-gradient(black_55%,transparent)]" />
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_60%_50%_at_18%_0%,rgba(124,58,237,0.32),transparent_70%),radial-gradient(ellipse_45%_45%_at_90%_60%,rgba(34,211,238,0.14),transparent_70%)]" />
        <div className="container grid items-center gap-12 py-14 md:py-20 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
          <div className="min-w-0 text-center lg:text-left">
            <h1 className="text-[2.5rem] font-black leading-[1.06] tracking-tight [text-wrap:balance] sm:text-6xl lg:text-[2.6rem] xl:text-[3.75rem]">
              Stop hunting for work.{" "}
              <span className="block [text-wrap:balance] bg-gradient-to-r from-violet-400 via-fuchsia-400 to-cyan-300 bg-clip-text pb-1 text-transparent">Let the work find you.</span>
            </h1>
            <p className="mx-auto mt-6 max-w-xl text-lg leading-relaxed text-muted-foreground lg:mx-0">
              AutoGig searches the job sources you choose, ranks each job and gig against your skills, and drafts the proposal. You review it and send it yourself.
            </p>
            <ul className="mx-auto mt-6 max-w-xl space-y-2 text-left text-sm font-medium lg:mx-0">
              {PROOF.map((p) => <li key={p} className="flex items-start gap-2.5"><Check className="mt-0.5 size-4 shrink-0 text-emerald-400" />{p}</li>)}
            </ul>
            <EmailCapture id="hero-email" cta="Find my matches" className="mx-auto mt-8 lg:mx-0" />
            <p className="mt-3 text-sm text-muted-foreground">Free Basic plan. No card needed to sign up.</p>
            <a href="#demo" className="mt-4 inline-flex items-center gap-1 text-sm font-semibold text-violet-300 hover:text-violet-200 lg:hidden">Watch it scan <ChevronDown className="size-4" /></a>
          </div>
          <ScanDemo />
        </div>
      </section>

      <section id="radar" className="relative scroll-mt-20 overflow-hidden">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_50%_60%_at_15%_50%,rgba(34,211,238,0.10),transparent_70%)]" />
        <div className="container grid items-center gap-12 py-16 md:py-24 lg:grid-cols-2 lg:gap-16">
          <RadarArt />
          <div>
            <p className="text-sm font-semibold text-cyan-300">Job Radar</p>
            <h2 className={`${H2} mt-3 [text-wrap:balance]`}>A radar for roles that fit you.</h2>
            <p className={LEAD}>Tell it your skills once. It scans the job boards and career pages you choose and surfaces the roles worth your time, best match first.</p>
            <ul className="mt-8 space-y-4">
              {[[Target, "A match score on every listing", "See at a glance which roles are really for you."], [Search, "Only sources you choose", "Switch boards on or off. Every result links to the original post."], [ClipboardCheck, "From saved to applied", "Keep each application's stage in one place."]].map(([Icon, t, d]) => (
                <li key={t as string} className="flex gap-4"><span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-cyan-400/10 text-cyan-300"><Icon className="size-5" /></span><span><span className="block font-semibold">{t as string}</span><span className="text-sm text-muted-foreground">{d as string}</span></span></li>
              ))}
            </ul>
            <Link href="/signup" className="mt-8 inline-flex items-center gap-2 text-sm font-semibold text-cyan-300 hover:text-cyan-200">Start scanning for free <ArrowRight className="size-4" /></Link>
          </div>
        </div>
      </section>

      <section className="relative overflow-hidden border-y border-white/10">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_50%_60%_at_85%_50%,rgba(217,70,239,0.12),transparent_70%)]" />
        <div className="container grid items-center gap-12 py-16 md:py-24 lg:grid-cols-2 lg:gap-16">
          <div className="lg:order-2"><GigArt /></div>
          <div className="lg:order-1">
            <p className="text-sm font-semibold text-fuchsia-300">Gig Radar</p>
            <h2 className={`${H2} mt-3 [text-wrap:balance]`}>Freelance gigs, matched to your skills.</h2>
            <p className={LEAD}>Projects with a budget and a brief, scored against what you do best. Pick the ones you want and let AutoGig draft the pitch.</p>
            <ul className="mt-8 space-y-4">
              {[[Target, "Skill-by-skill matching", "See which skills line up and which do not."], [PenLine, "A draft for every pitch", "Start from a tailored proposal instead of a blank page."], [ClipboardCheck, "Follow every bid", "Saved, drafted, sent, interview, won."]].map(([Icon, t, d]) => (
                <li key={t as string} className="flex gap-4"><span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-fuchsia-400/10 text-fuchsia-300"><Icon className="size-5" /></span><span><span className="block font-semibold">{t as string}</span><span className="text-sm text-muted-foreground">{d as string}</span></span></li>
              ))}
            </ul>
            <Link href="/signup" className="mt-8 inline-flex items-center gap-2 text-sm font-semibold text-fuchsia-300 hover:text-fuchsia-200">Find my first gig <ArrowRight className="size-4" /></Link>
          </div>
        </div>
      </section>

      <section className="border-y border-white/10 bg-white/[0.02]">
        <div className={`${SECTION} grid items-center gap-10 lg:grid-cols-2`}>
          <div>
            <h2 className={H2}>Proposals drafted, decisions yours</h2>
            <p className={LEAD}>AI drafting starts from the listing and your profile, so you edit instead of staring at an empty box. Wording that says a draft was AI-assisted is added when you copy it.</p>
            <Link href="/signup" className={`${gradientButton} mt-8`}>Draft your first proposal <ArrowRight className="size-4" /></Link>
          </div>
          <div className={`${CARD} p-6`}>
            <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm font-semibold">Proposal draft</p><span className="rounded-full border border-amber-300/30 bg-amber-300/10 px-2.5 py-0.5 text-xs text-amber-200">Example</span></div>
            <p className="mt-4 text-sm leading-relaxed text-muted-foreground">Hello, your post asks for a dashboard that your team can read at a glance. I build React interfaces and would start by agreeing the three numbers that matter most to you, then share a first screen for comment within a few days.</p>
            <div className="mt-5 grid gap-2 sm:grid-cols-3">
              {["Edit the draft", "Copy it", "Send it on the source site"].map((s, i) => (
                <p key={s} className="rounded-lg border px-3 py-2 text-xs font-medium"><span className="mr-1.5 text-violet-300">{i + 1}.</span>{s}</p>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section id="workforce" className="relative scroll-mt-20 overflow-hidden">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_60%_60%_at_80%_50%,rgba(124,58,237,0.22),transparent_70%)]" />
        <div className="container grid items-center gap-12 py-16 md:py-24 lg:grid-cols-2 lg:gap-16">
          <div>
            <p className="text-sm font-semibold text-violet-300">Your AI-powered workforce</p>
            <h2 className={`${H2} mt-3 [text-wrap:balance]`}>Meet the assistants that do the legwork.</h2>
            <p className={LEAD}>Searching, drafting, chasing and tidying take hours you would rather spend on the work itself. AutoGig does the groundwork when you ask, and hands you the result.</p>
            <ul className="mt-8 grid gap-4 sm:grid-cols-2">
              {[[Search, "Finds work that fits", "Matches from the sources you choose."], [PenLine, "Drafts in your voice", "Proposals and replies you edit."], [Bell, "Keeps follow-ups in view", "Nothing slips off your pipeline."], [Check, "You stay in charge", "Nothing leaves your account without your approval."]].map(([Icon, t, d]) => (
                <li key={t as string} className="rounded-2xl border border-white/10 bg-white/[0.03] p-4"><Icon className="size-5 text-cyan-300" /><p className="mt-3 font-semibold">{t as string}</p><p className="mt-1 text-sm text-muted-foreground">{d as string}</p></li>
              ))}
            </ul>
          </div>
          <div className="order-first lg:order-none"><WorkforceArt /></div>
        </div>
      </section>

      <CardsShowcase />

      <section id="how-it-works" className="scroll-mt-20 border-y border-white/10 bg-white/[0.02]">
        <div className={SECTION}>
          <h2 className={H2}>How it works</h2>
          <ol className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {HOW.map(([title, text], i) => (
              <li key={title} className="border-t-2 border-primary/50 pt-4">
                <span className="text-sm font-bold text-cyan-300">Step {i + 1}</span>
                <h3 className="mt-2 text-lg font-bold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className={SECTION}>
        <h2 className={H2}>Built for both sides of the work</h2>
        <div className="mt-10 grid gap-6 md:grid-cols-2">
          {AUDIENCES.map((a) => (
            <article key={a.title} className={`${CARD} flex flex-col p-6 md:p-8`}>
              <h3 className="flex items-center gap-2.5 text-xl font-bold"><a.icon className="size-5 text-violet-300" /> {a.title}</h3>
              <ul className="mt-5 flex-1 space-y-3 text-sm">
                {a.items.map((item) => <li key={item} className="flex items-start gap-2.5"><Check className="mt-0.5 size-4 shrink-0 text-emerald-400" />{item}</li>)}
              </ul>
              <Link href={a.href} className="mt-7 inline-flex h-11 w-fit items-center gap-2 rounded-xl border border-white/15 px-5 text-sm font-semibold transition-colors hover:border-primary">{a.cta} <ArrowRight className="size-4" /></Link>
            </article>
          ))}
        </div>
      </section>

      <section id="pricing" className="scroll-mt-20 border-y border-white/10 bg-white/[0.02]">
        <div className={SECTION}>
          <h2 className={H2}>Pricing</h2>
          <p className={LEAD}>Start on Basic for free.{SUBSCRIPTIONS_LIVE ? "" : " Paid plan prices are shown for information: checkout is not open yet."}</p>
          <div className="mt-10 grid gap-6 md:grid-cols-3">
            {LANDING_PLANS.map((plan) => (
              <article key={plan.id} className={`${CARD} flex flex-col p-6 ${plan.hot ? "border-primary/70" : ""}`}>
                <h3 className="text-lg font-bold">{plan.name}</h3>
                <p className="mt-1 text-sm text-muted-foreground">{plan.who}</p>
                <p className="mt-5 text-4xl font-black tracking-tight">{plan.price ? `$${plan.price}` : "$0"}<span className="text-sm font-medium text-muted-foreground"> a month</span></p>
                <ul className="mt-6 flex-1 space-y-2.5 text-sm">
                  {plan.features.map((f) => <li key={f} className="flex items-start gap-2.5"><Check className="mt-0.5 size-4 shrink-0 text-emerald-400" />{f}</li>)}
                </ul>
                <Link href={SUBSCRIPTIONS_LIVE ? plan.href : "/signup"}
                  className={plan.hot ? `${gradientButton} mt-7 h-11` : "mt-7 inline-flex h-11 items-center justify-center rounded-xl border border-white/15 text-sm font-semibold transition-colors hover:border-primary"}>
                  {SUBSCRIPTIONS_LIVE ? plan.cta : "Start free"}
                </Link>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="faq" className={SECTION}>
        <h2 className={H2}>Questions</h2>
        <div className="mt-8 max-w-3xl divide-y border-y">
          {FAQ.map(([q, a]) => (
            <details key={q} className="group py-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-semibold [&::-webkit-details-marker]:hidden">
                {q}<ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" />
              </summary>
              <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{a}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="relative isolate border-t border-white/10 text-center">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_60%_90%_at_50%_100%,rgba(124,58,237,0.38),transparent_70%)]" />
        <div className={`${SECTION} flex flex-col items-center`}>
          <h2 className={`${H2} max-w-2xl`}>Run your first scan today</h2>
          <p className={LEAD}>Create a free account, add your skills and see what matches.</p>
          <EmailCapture id="final-email" cta="Find my matches" className="mt-8" />
          <p className="mt-4 text-sm text-muted-foreground">Already with us? <Link href="/login" className="font-semibold text-violet-300 hover:underline">Log in</Link></p>
        </div>
      </section>
    </div>
  );
}
