import Link from "next/link";
import { ArrowRight, FileText, Landmark, Receipt, TrendingUp } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";

const records = [
  { href: "/investor/marketplace/portfolio", icon: TrendingUp, title: "Marketplace portfolio", desc: "Review existing positions and distributions." },
  { href: "/investor/marketplace/agreements", icon: FileText, title: "Agreements", desc: "Read existing funding agreements." },
  { href: "/investor/banking/transactions", icon: Receipt, title: "Transactions", desc: "Review your transaction history." },
  { href: "/investor/banking/statements", icon: Landmark, title: "Statements", desc: "Access historical statements." },
];

export default function InvestorHome() {
  return (
    <>
      <PageHeader title="Historical portfolio" description="Your existing records remain available. New investor activity is closed." actions={<Badge variant="warning">Historical access</Badge>} />
      <div className="grid gap-4 sm:grid-cols-2">
        {records.map(({ href, icon: Icon, title, desc }) => (
          <Link key={href} href={href} className="panel group flex items-start gap-4 p-5 transition-colors hover:border-primary/50">
            <Icon className="size-5 shrink-0 text-primary" />
            <div className="flex-1">
              <p className="flex items-center gap-2 font-semibold">{title}<ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" /></p>
              <p className="mt-1 text-sm text-muted-foreground">{desc}</p>
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}
