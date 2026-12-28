"use client";
import { HandCoins } from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { CreditBorrower } from "@/components/credit/borrower";

export default function FreelancerCreditPage() {
  return (
    <>
      <SectionHero className="mb-5" eyebrow="Funding" icon={HandCoins} title="Project" accent="credit"
        description="Ask for funds before a project starts. Simulated: the platform reviews your application and may make an example offer." />
      <CreditBorrower />
    </>
  );
}
