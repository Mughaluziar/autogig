"use client";
import * as React from "react";
import { ThemeProvider } from "@/components/theme-provider";
import { AuthProvider } from "@/lib/auth";
import { ToastProvider } from "@/components/ui/toast";
import { DemoStoreProvider } from "@/lib/demo-store";
import { AiMascotButton } from "@/components/ai-mascot-button";
import { VerificationGateProvider } from "@/components/verification/verification-gate";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <AuthProvider>
        <DemoStoreProvider>
          <ToastProvider>
            <VerificationGateProvider>
              {children}
              <AiMascotButton />
            </VerificationGateProvider>
          </ToastProvider>
        </DemoStoreProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
