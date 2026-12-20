"use client";
import { ShieldCheck } from "lucide-react";
import { SectionHero } from "@/components/shared/section-hero";
import { ProtectionAdmin } from "@/components/protection/admin";

export default function ProtectionAdminPage() {
  return (
    <>
      <SectionHero className="mb-5" eyebrow="Financial Safety Net" icon={ShieldCheck} title="Benefits" accent="operations"
        description="Enrollments, claims, products, partner statements, funds and the Safety Net liquidity facility. Money decisions are made in the compliance approval queue." />
      <ProtectionAdmin />
    </>
  );
}
