import Link from "next/link";
import { BadgeCheck, ChevronRight, HandCoins } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * Identity verification and project credit are steps inside the work and money flow, not menu pages: they are
 * offered where they matter (dashboard, contracts, earnings). Both are simulated programs; nothing here moves money.
 */
export function NextSteps({ base }: { base: "/dashboard" | "/freelancer" }) {
  const steps = [
    { href: `${base}/verification`, icon: BadgeCheck, title: "Verify your identity", sub: "Needed before payouts and early pay" },
    { href: `${base}/credit`, icon: HandCoins, title: "Project credit", sub: "Borrow against a verified project" },
  ];
  return (
    <Card data-testid="next-steps">
      <CardHeader><CardTitle className="text-sm">Get paid faster</CardTitle></CardHeader>
      <CardContent className="space-y-1.5">
        {steps.map((s) => (
          <Link key={s.href} href={s.href} className="flex items-center gap-2.5 rounded-lg border p-2.5 hover:border-primary/50">
            <span className="rounded-md bg-primary/10 p-1.5 text-primary"><s.icon className="size-3.5" /></span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{s.title}</span><span className="block truncate text-xs text-muted-foreground">{s.sub}</span></span>
            <ChevronRight className="size-3.5 text-muted-foreground" />
          </Link>
        ))}
      </CardContent>
    </Card>
  );
}
