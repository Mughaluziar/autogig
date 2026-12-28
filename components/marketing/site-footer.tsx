import Link from "next/link";

const columns = [
  {
    title: "Platform",
    links: [
      { href: "/#workforce", label: "AI workforce" },
      { href: "/#radar", label: "Job Radar and Gig Radar" },
      { href: "/#how-it-works", label: "How it works" },
      { href: "/services", label: "Toolkit" },
      { href: "/pricing", label: "Pricing" },
    ],
  },
  {
    title: "Company",
    links: [
      { href: "/about", label: "About" },
      { href: "/transparency", label: "Transparency" },
      { href: "/insurance-partners", label: "Become an Insurance Partner" },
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
              <span className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-violet-600 to-fuchsia-600 text-white shadow-sm shadow-violet-600/30">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M12 3L3.5 8l8.5 5 8.5-5L12 3z" fill="currentColor" />
                  <path d="M3.5 12.5L12 17.5l8.5-5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" opacity="0.8" />
                  <path d="M3.5 16.5L12 21.5l8.5-5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" opacity="0.5" />
                </svg>
              </span>
              <span className="text-[17px] font-bold">AutoGig</span>
            </Link>
            <p className="mt-3 text-sm text-muted-foreground">
              Find matching work, prepare bids and track progress in one workspace.
            </p>
          </div>
          {columns.map((c: any) => (
            <div key={c.title}>
              <h4 className="mb-3 text-sm font-semibold">{c.title}</h4>
              <ul className="space-y-2">
                {c.links.map((l: any) => (
                  <li key={l.label}>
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
          <p>&copy; {new Date().getFullYear()} AutoGig Agency. All rights reserved.</p>
          <p>AI workforce · Job Radar · Gig Radar</p>
        </div>
        <p className="mt-6 text-[11px] leading-relaxed text-muted-foreground">
          AutoGig does not currently provide banking, insurance, investing or real-money transfers. Product demonstrations are simulated.
        </p>
      </div>
    </footer>
  );
}
