"use client";
import Link from "next/link";
import { PageHeader } from "@/components/shared/page-header";
import { ProtectionCenter } from "@/components/protection/center";

export default function FreelancerInsurancePage() {
  return (
    <>
      <PageHeader title="Insurance Marketplace"
        description="Compare plans from licensed partners, ask for quotes and track claims. AutoGig is not an insurer. Simulated with sandbox partners: no premium is collected."
        actions={<Link href="/freelancer/protection" className="text-sm font-medium text-primary hover:underline">All protection &amp; benefits</Link>} />
      <ProtectionCenter basePath="/freelancer" only="insurance" />
    </>
  );
}
