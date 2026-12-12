"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ThemeToggle } from "@/components/theme-toggle";

export function AuthLogo() {
  return (
    <Link href="/" className="flex w-fit items-center gap-2.5">
      <span className="flex size-9 items-center justify-center rounded-xl bg-gradient-to-b from-blue-500 to-blue-600 text-white shadow-sm shadow-blue-500/25">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path d="M12 3l2.6 6.4L21 12l-6.4 2.6L12 21l-2.6-6.4L3 12l6.4-2.6L12 3z" fill="currentColor" />
        </svg>
      </span>
      <span className="leading-tight">
        <span className="block text-[15px] font-bold tracking-tight text-foreground">Autopilot</span>
        <span className="block text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">Workspace</span>
      </span>
    </Link>
  );
}

export function AuthTopBar() {
  const pathname = usePathname();
  const isLogin = pathname === "/login";
  return (
    <header className="flex items-center justify-between gap-4">
      <AuthLogo />
      <div className="flex items-center gap-2.5 text-xs">
        <span className="hidden text-muted-foreground sm:inline">
          {isLogin ? "New to Autopilot?" : "Already have an account?"}
        </span>
        <Link
          href={isLogin ? "/signup" : "/login"}
          className="inline-flex h-8 items-center justify-center rounded-lg border border-border/80 bg-card px-3 font-semibold text-foreground shadow-sm transition-colors hover:bg-muted"
        >
          {isLogin ? "Sign up" : "Login"}
        </Link>
      </div>
    </header>
  );
}

export function AuthFooter() {
  return (
    <footer className="flex items-center justify-between gap-4 text-xs text-muted-foreground">
      <p>&copy; {new Date().getFullYear()} Autopilot</p>
      <div className="flex items-center gap-2">
        <span className="rounded-md px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">ENG</span>
        <ThemeToggle />
      </div>
    </footer>
  );
}
