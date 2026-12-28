import type { Metadata } from "next";
import { BadgeCheck, BarChart3, FileCheck2, Inbox, Lock, ShieldCheck, Sparkles } from "lucide-react";

export const metadata: Metadata = {
  title: "Become an Insurance Partner | AutoGig",
  description: "Licensed insurers can register to offer products to AutoGig freelancers and agencies. Every provider is verified before anything is published.",
};

const STEPS = [
  { icon: FileCheck2, title: "Register and verify", text: "Create a provider account, submit company details and upload your licence documents. AutoGig staff review them." },
  { icon: ShieldCheck, title: "Submit products", text: "Define coverage, eligibility, exclusions, application questions and your own pricing. Staff approve each product before it can be published." },
  { icon: Inbox, title: "Review applications", text: "See applications and expressions of interest from consenting members, message them, and record your preliminary decision." },
  { icon: BarChart3, title: "Track performance", text: "Real counts of views, applications and interest for each of your products." },
];

const REQUIREMENTS = ["A licence to underwrite or distribute the products you list, in the countries you target", "A licence document, and a registration document where your regulator issues one", "A named contact who can answer customer and staff questions", "Product wording that does not promise guaranteed payouts or approval"];

export default function InsurancePartnersPage() {
  return (
    <div>
      <section className="relative overflow-hidden border-b bg-gradient-to-br from-violet-600/10 via-background to-emerald-500/10 py-20">
        <div aria-hidden className="pointer-events-none absolute -left-24 -top-24 size-96 rounded-full bg-violet-500/15 blur-3xl" />
        <div aria-hidden className="pointer-events-none absolute -bottom-24 right-0 size-96 rounded-full bg-emerald-500/15 blur-3xl" />
        <div className="container relative max-w-3xl text-center">
          <span className="mx-auto mb-5 flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-violet-600 to-emerald-500 text-white shadow-lg"><ShieldCheck className="size-7" /></span>
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Insurance partner programme</p>
          <h1 className="mt-2 text-4xl font-bold tracking-tight sm:text-5xl">Become an <span className="bg-gradient-to-r from-violet-600 to-emerald-500 bg-clip-text text-transparent">Insurance Partner</span></h1>
          <p className="mt-4 text-lg text-muted-foreground">Offer your products to freelancers and agencies who work on AutoGig. You stay the insurer: you set the terms, the price and the decision on every application.</p>
          <div role="status" className="mx-auto mt-8 max-w-xl rounded-xl border border-amber-500/40 bg-amber-500/10 px-5 py-4 text-left text-sm">
            <p className="font-semibold">Provider registration is closed for now</p>
            <p className="mt-1 text-muted-foreground">We are not accepting insurance partner applications yet. Registration opens once licensed integrations are ready. Nothing on this page is an offer, and no insurance is sold through AutoGig today.</p>
          </div>
        </div>
      </section>

      <section className="container max-w-5xl py-16" aria-labelledby="how">
        <h2 id="how" className="text-center text-2xl font-bold tracking-tight">How it works</h2>
        <ol className="mt-8 grid gap-4 sm:grid-cols-2">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="rounded-2xl border bg-card p-5 shadow-sm">
              <span className="flex size-10 items-center justify-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-300"><Icon className="size-5" /></span>
              <h3 className="mt-3 font-semibold">{i + 1}. {title}</h3><p className="mt-1 text-sm text-muted-foreground">{text}</p>
            </li>))}
        </ol>
      </section>

      <section className="border-y bg-muted/30 py-16">
        <div className="container grid max-w-5xl gap-8 md:grid-cols-2">
          <div><h2 className="flex items-center gap-2 text-2xl font-bold tracking-tight"><BadgeCheck className="size-6 text-emerald-500" />What we ask of partners</h2>
            <ul className="mt-4 space-y-2 text-sm">{REQUIREMENTS.map((r) => <li key={r} className="flex gap-2"><span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-emerald-500" />{r}</li>)}</ul></div>
          <div><h2 className="flex items-center gap-2 text-2xl font-bold tracking-tight"><Lock className="size-6 text-violet-500" />Strict access</h2>
            <p className="mt-4 text-sm text-muted-foreground">Provider accounts are a separate role that cannot open any agency or freelancer page. Until staff verify your company you cannot publish products or see any customer information. Customers choose whether to share their details with you, application by application.</p></div>
        </div>
      </section>

      <section className="container max-w-3xl py-16" aria-labelledby="honest">
        <h2 id="honest" className="flex items-center gap-2 text-2xl font-bold tracking-tight"><Sparkles className="size-6 text-primary" />Honest disclosures</h2>
        <ul className="mt-4 space-y-2 text-sm text-muted-foreground">
          <li>AutoGig is not an insurer, broker or agent. It lists verified providers and passes on applications and expressions of interest.</li>
          <li>During this phase, AutoGig does not sell policies or collect premiums. Everything is labelled as simulated protection, not active insurance, until licensed integrations are live.</li>
          <li>Coverage amounts, limits and prices are entered and owned by you. AutoGig shows them as entered and does not invent or guarantee any figure.</li>
          <li>Registering is an expression of interest, not an agreement. Staff may decline or suspend a provider or product.</li>
        </ul>
        <p className="mt-8 text-sm font-medium">Provider registration is closed for now. Check back when licensed integrations are ready.</p>
      </section>
    </div>
  );
}
