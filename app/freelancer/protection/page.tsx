"use client";
import { PageHeader } from "@/components/shared/page-header";
import { ProtectionCenter } from "@/components/protection/center";

export default function FreelancerProtectionPage() {
  return (
    <>
      <PageHeader title="Protection & Benefits"
        description="Insurance from licensed partners, emergency help, savings, Safety Net advances, legal and cyber support in one place. Simulated with sandbox partners." />
      <ProtectionCenter basePath="/freelancer" />
    </>
  );
}
