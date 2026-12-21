"use client";
import { RequireVerifiedEmail } from "@/components/auth/require-verified-email";
import { RoleGate } from "@/components/auth/role-gate";
import { InsurerShell } from "@/components/insurer/shell";

export default function InsurerLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireVerifiedEmail>
      <RoleGate>
        <InsurerShell>{children}</InsurerShell>
      </RoleGate>
    </RequireVerifiedEmail>
  );
}
