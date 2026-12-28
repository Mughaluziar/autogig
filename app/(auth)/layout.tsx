import { AuthFooter, AuthTopBar } from "@/components/auth/auth-chrome";
import { AuthShowcase } from "@/components/auth/auth-showcase";
import { PageTransition } from "@/components/page-transition";
import { RefCapture } from "./signup/ref-capture";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="dark grid min-h-screen bg-background text-foreground [color-scheme:dark] lg:grid-cols-2">
      <RefCapture />

      {/* Left form column */}
      <div className="flex min-h-screen flex-col justify-between px-6 py-5 sm:px-8 lg:px-10">
        <AuthTopBar />
        <main className="mx-auto my-auto w-full max-w-[380px] py-8">
          <PageTransition>{children}</PageTransition>
        </main>
        <AuthFooter />
      </div>

      {/* Right showcase card */}
      <div className="hidden p-3 pl-0 lg:flex">
        <AuthShowcase />
      </div>
    </div>
  );
}
