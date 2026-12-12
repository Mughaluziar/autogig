"use client";
import * as React from "react";
import { ThemeProvider } from "@/components/theme-provider";
import { AuthProvider } from "@/lib/auth";
import { ToastProvider } from "@/components/ui/toast";
import { DemoStoreProvider } from "@/lib/demo-store";
import { SplashScreen } from "@/components/splash-screen";
import { AiMascotButton } from "@/components/ai-mascot-button";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <AuthProvider>
        <DemoStoreProvider>
          <ToastProvider>
            <SplashScreen>{children}</SplashScreen>
            <AiMascotButton />
          </ToastProvider>
        </DemoStoreProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
