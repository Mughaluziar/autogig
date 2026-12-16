"use client";
import { PageHeader } from "@/components/shared/page-header";
import { ProtectionAdmin } from "@/components/protection/admin";

export default function ProtectionAdminPage() {
  return (
    <>
      <PageHeader title="Benefits operations"
        description="Partners, funds, reconciliation and the Safety Net liquidity facility. Money decisions are made in the compliance approval queue." />
      <ProtectionAdmin />
    </>
  );
}
