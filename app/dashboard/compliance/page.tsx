"use client";
import { PageHeader } from "@/components/shared/page-header";
import { ComplianceConsole } from "@/components/compliance/console";

export default function CompliancePage() {
  return (
    <>
      <PageHeader title="Compliance"
        description="Verification statuses, risk flags, approvals, disputes, fee configuration and the audit log. Every decision here is permission-checked and recorded." />
      <ComplianceConsole />
    </>
  );
}
