import Link from "next/link";
import localFont from "next/font/local";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronDown,
  LockKeyhole,
  ShieldCheck,
  Sparkles,
  SlidersHorizontal,
} from "lucide-react";
import { LANDING_PLANS, SUBSCRIPTIONS_LIVE } from "@/lib/landing";
import { PACK_PRICE } from "@/lib/pricing";
import { Brand, Navigation, Help } from "./navigation";
import { ProductTour } from "./product-tour";
import { CardsShowcase } from "./cards-showcase";
import { EmailCapture } from "./email-capture";
import "./home.css";

const geist = localFont({ src: "./geist.woff2", weight: "100 900", display: "swap" });

const faq = [
  [
    "What is AutoGig?",
    "AutoGig brings job searches, freelance projects and proposals together. You can save an opportunity, draft a response and track the next step in one workspace.",
  ],
  [
    "How does matching work?",
    "Set your skills and choose sources. Job Radar and Gig Radar compare your skills with each listing and show a match score. Use the score to decide which briefs deserve a closer look.",
  ],
  [
    "Can I edit a proposal before sending it?",
    "Yes. Pick a tone, edit the draft, check it against the brief and save it for later. Check that every example reflects your own experience.",
  ],
  [
    "Does AutoGig send applications automatically?",
    "You control submission. A draft waits for your review. For manual platforms such as Upwork, copy the proposal and submit it yourself on the original site. AutoGig does not sign in to those sites for you.",
  ],
  [
    "Which marketplaces can I use?",
    "Available feeds include public job boards such as Remote OK and We Work Remotely. Marketplace access depends on the platform and its permissions. Your Radar shows which sources are available to you.",
  ],
  [
    "When do I use a bid credit?",
    "Credits apply to eligible bids, including bids for open specs. Drafting a proposal or tracking a bid you submitted yourself uses no AutoGig credit. A marketplace may have separate fees.",
  ],
  [
    "Can I cancel a subscription?",
    "If you have an active paid subscription, open Billing & Plan and use the subscription management option. Check the renewal date and terms there.",
  ],
  [
    "Can I use AutoGig on my phone?",
    "Yes. Open the website on your phone to review matches, edit proposals and track applications. The interactive preview on this page also works on mobile.",
  ],
];
const footer = [
  [
    "Product",
    ["Workspace", "#features"],
    ["AI agents", "#agents"],
    ["All features", "/services"],
    ["Plan details", "/pricing"],
    ["Card waitlist", "#cards"],
  ],
  [
    "Resources",
    ["Try the demo", "#how-it-works"],
    ["Product tour", "/welcome"],
    ["Questions", "#faq"],
    ["Freelancer portal", "/freelancer"],
  ],
  [
    "Company",
    ["Start an agency", "/signup"],
    ["About us", "/about"],
    ["Transparency", "/transparency"],
    ["Contact support", "/contact"],
  ],
  ["Legal", ["Terms", "/legal/terms"], ["Privacy", "/legal/privacy"], ["AI disclosure", "/legal/ai-disclosure"]],
] as const;

export function NewHome() {
  return (
    <div className={"ag-home " + geist.className} id="home">
      <Navigation />
      <main>
        <ProductTour />
        <section className="ag-bound ag-benefits ag-reveal" aria-label="Your controls">
          {(
            [
              [ShieldCheck, "You approve every pitch", "Check the words and the price before you submit."],
              [SlidersHorizontal, "You set the rules", "Choose your sources, quiet hours and daily limits."],
              [LockKeyhole, "Your accounts stay separate", "Verifying a profile never grants API access."],
            ] as const
          ).map(([Icon, title, copy]) => (
            <div key={String(title)}>
              <Icon size={24} />
              <div>
                <h3>{String(title)}</h3>
                <p>{String(copy)}</p>
              </div>
            </div>
          ))}
        </section>
        <section id="pricing" className="ag-section ag-alt">
          <div className="ag-bound ag-reveal">
            <div className="ag-center">
              <p className="ag-kicker">Plans &amp; credits</p>
              <h2>Start free. Grow at your pace.</h2>
              <p>
                {SUBSCRIPTIONS_LIVE
                  ? "Paid plans renew monthly. Check your trial eligibility and first charge at checkout."
                  : "Compare monthly plans during the beta. You can start with Basic for free."}
              </p>
            </div>
            <div className="ag-prices">
              {LANDING_PLANS.map((plan) => (
                <article className={plan.hot ? "ag-pro" : ""} key={plan.id}>
                  <h3>
                    {plan.name}
                    {plan.hot && (
                      <span>
                        <Sparkles size={14} /> Recommended
                      </span>
                    )}
                  </h3>
                  <p>{plan.who}</p>
                  <div className="ag-money">
                    {plan.price ? "$" + plan.price.toFixed(2) : "$0"} <small>/ month</small>
                  </div>
                  <ul>
                    {plan.features.map((f) => (
                      <li key={f}>
                        <Check size={17} />
                        {f}
                      </li>
                    ))}
                  </ul>
                  <Link
                    className={"ag-btn " + (plan.hot ? "ag-primary" : "")}
                    href={plan.price && !SUBSCRIPTIONS_LIVE ? "/pricing" : plan.href}
                  >
                    {plan.price && !SUBSCRIPTIONS_LIVE ? "View " + plan.name + " details" : plan.cta}
                    <ArrowRight size={17} />
                  </Link>
                </article>
              ))}
            </div>
            <p className="ag-credits">
              10 additional bids for ${PACK_PRICE.bids.toFixed(2)} where available.{" "}
              <Link href={SUBSCRIPTIONS_LIVE ? "/checkout?pack=bids" : "/pricing"}>
                {SUBSCRIPTIONS_LIVE ? "Buy credits" : "Compare plans"} <ArrowUpRight size={15} />
              </Link>
            </p>
            <p className="ag-notice" data-testid="beta-notice" role="note">
              <strong>Beta</strong>{" "}
              {SUBSCRIPTIONS_LIVE ? "Financial services are simulated." : "Online payments are off."} No real money
              moves through the financial demo. Protection, early pay, investing and crypto are simulated. Cards
              and lending are unavailable.
            </p>
          </div>
        </section>
        <div className="dark ag-cards bg-background text-foreground">
          <CardsShowcase />
        </div>
        <section id="faq" className="ag-bound ag-section ag-faq ag-reveal">
          <div>
            <p className="ag-kicker">FAQ</p>
            <h2>Good questions.</h2>
            <p>
              Need a hand?{" "}
              <Link href="/contact">
                Contact us <ArrowUpRight size={16} />
              </Link>
            </p>
          </div>
          <div>
            {faq.map(([q, a]) => (
              <details name="autogig-faq" key={q}>
                <summary>
                  {q}
                  <ChevronDown size={19} />
                </summary>
                <p>{a}</p>
              </details>
            ))}
          </div>
        </section>
        <section className="ag-final ag-center">
          <div className="ag-bound ag-reveal">
            <h2>Your next opportunity starts here.</h2>
            <p>Choose your skills and see what turns up on your radar.</p>
            <EmailCapture id="final-email" cta="Get started free" dark className="mx-auto mt-7" />
            <div className="ag-actions">
              <Link className="ag-btn" href="/signup/freelancer">
                Join as a freelancer
              </Link>
              <a href="#pricing" className="ag-btn">
                Explore plans
              </a>
            </div>
          </div>
        </section>
      </main>
      <footer className="ag-bound ag-footer">
        <div>
          <Brand />
          <p>Find work, prepare your pitch and keep track of every opportunity.</p>
          <Help />
        </div>
        {footer.map(([heading, ...links]) => (
          <div key={heading}>
            <h3>{heading}</h3>
            {links.map(([text, href]) => (
              <Link key={href} href={href}>
                {text}
              </Link>
            ))}
          </div>
        ))}
        <small>© {new Date().getFullYear()} AutoGig Agency. All rights reserved.</small>
      </footer>
    </div>
  );
}
