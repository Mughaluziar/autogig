import Link from "next/link";
import { Github, Linkedin, Twitter } from "lucide-react";

const columns = [
  {
    title: "Platform",
    links: [
      { href: "/#auto-find", label: "Auto-find jobs & gigs" },
      { href: "/#insurance", label: "Freelancer protection" },
      { href: "/#get-paid", label: "Invoices & milestones" },
      { href: "/#cards", label: "Debit & credit cards" },
      { href: "/#funding", label: "Business funding" },
      { href: "/#invest", label: "Investment marketplace" },
      { href: "/services", label: "Toolkit" },
      { href: "/pricing", label: "Pricing" },
    ],
  },
  {
    title: "Company",
    links: [
      { href: "/about", label: "About" },
      { href: "/transparency", label: "Transparency" },
      { href: "/contact", label: "Contact" },
      { href: "/legal/terms", label: "Terms" },
      { href: "/legal/privacy", label: "Privacy" },
    ],
  },
  {
    title: "Access",
    links: [
      { href: "/login", label: "Login" },
      { href: "/signup", label: "Sign Up" },
      { href: "/freelancer", label: "Freelancer Portal" },
    ],
  },
  {
    title: "Resources",
    links: [
      { href: "/legal/ai-disclosure", label: "AI Disclosure" },
      { href: "/welcome", label: "Product Tour" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="border-t bg-muted/30">
      <div className="container py-12">
        <div className="grid gap-8 md:grid-cols-5">
          <div className="md:col-span-1">
            <Link href="/" className="flex items-center gap-2.5 font-bold tracking-tight">
              <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm shadow-primary/20">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M12 3L3.5 8l8.5 5 8.5-5L12 3z" fill="currentColor" />
                  <path d="M3.5 12.5L12 17.5l8.5-5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" opacity="0.8" />
                  <path d="M3.5 16.5L12 21.5l8.5-5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" opacity="0.5" />
                </svg>
              </span>
              <span className="text-[17px] font-bold">Autopilot</span>
            </Link>
            <p className="mt-3 text-sm text-muted-foreground">
              Every platform. Every payment. One Autopilot for freelancers and agencies.
            </p>
            <div className="mt-4 flex gap-3 text-muted-foreground">
              <Twitter className="size-5 hover:text-primary" />
              <Linkedin className="size-5 hover:text-primary" />
              <Github className="size-5 hover:text-primary" />
            </div>
          </div>
          {columns.map((c: any) => (
            <div key={c.title}>
              <h4 className="mb-3 text-sm font-semibold">{c.title}</h4>
              <ul className="space-y-2">
                {c.links.map((l: any) => (
                  <li key={l.href}>
                    <Link href={l.href} className="text-sm text-muted-foreground hover:text-primary">
                      {l.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="mt-10 flex flex-col items-center justify-between gap-3 border-t pt-6 text-sm text-muted-foreground sm:flex-row">
          <p>&copy; {new Date().getFullYear()} Autopilot Agency. All rights reserved.</p>
          <p>Built with Next.js · Deployed on Vercel</p>
        </div>
        <p className="mt-6 text-[11px] leading-relaxed text-muted-foreground">
          Autopilot is not a bank. Cards and financing are not yet available; when they launch they will be provided by licensed partners,
          subject to approval. Order protection is backed by the Autopilot protection fund, not a licensed insurer. Investment features are for
          accredited or professional investors only, carry risk including loss of principal, and use simulated settlement during beta.
          Nothing on this site is an offer to sell securities.
        </p>
      </div>
    </footer>
  );
}
