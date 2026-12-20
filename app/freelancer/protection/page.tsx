"use client";
import { LifeBuoy } from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { ProtectionCenter } from "@/components/protection/center";

export default function FreelancerProtectionPage() {
  return (
    <>
      <SectionHero className="mb-5" eyebrow="Financial Safety Net" icon={LifeBuoy} title="Protection &" accent="Benefits"
        description="Insurance from licensed partners, emergency help, savings, Safety Net advances, legal and cyber support in one place. Simulated with sandbox partners." />
      <ProtectionCenter basePath="/freelancer" />
    </>
  );
}
