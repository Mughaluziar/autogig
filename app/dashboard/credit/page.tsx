"use client";
import Link from "next/link";
import { HandCoins } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";
import { SectionHero } from "@/components/shared/section-hero";
import { CreditBorrower } from "@/components/credit/borrower";

export default function CreditPage() {
  const { user } = useAuth();
  return (
    <>
      <SectionHero className="mb-5" eyebrow="Funding" icon={HandCoins} title="Project" accent="credit"
        description="Ask for funds before a project starts. The platform reviews your application and may make an example offer."
        actions={user?.owner ? <Button asChild variant="outline" size="sm" className="bg-background/60"><Link href="/dashboard/credit/admin">Treasury and review</Link></Button> : undefined} />
      <CreditBorrower />
    </>
  );
}
