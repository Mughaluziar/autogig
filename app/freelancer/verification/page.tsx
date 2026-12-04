"use client";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/shared/page-header";
import { VerificationCenter } from "@/components/verification/verification-center";

export default function FreelancerVerificationPage() {
  return (
    <>
      <PageHeader title="Verification"
        description="Verify your identity, payout bank account and income, and authorize background and credit checks. Each level unlocks more of Capital."
        actions={<Badge variant="warning">Simulated provider</Badge>} />
      <VerificationCenter bankingHref="/dashboard/banking/accounts" />
    </>
  );
}
