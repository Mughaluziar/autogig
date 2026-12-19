"use client";
import { BadgeCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { SectionHero } from "@/components/shared/section-hero";
import { VerificationCenter } from "@/components/verification/verification-center";

export default function FreelancerVerificationPage() {
  return (
    <>
      <SectionHero className="mb-5" eyebrow="Account" icon={BadgeCheck} title="Verification"
        description="Verify your identity, payout bank account and income, and authorize background and credit checks. Each level unlocks more of Capital."
        actions={<Badge variant="warning">Simulated provider</Badge>} />
      <VerificationCenter bankingHref="/freelancer/banking/accounts" />
    </>
  );
}
