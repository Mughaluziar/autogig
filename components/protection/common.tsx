"use client";
import * as React from "react";
import Link from "next/link";
import { AlertTriangle, Info, Loader2 } from "lucide-react";
import { Button, type ButtonProps } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiCall } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { newIdempotencyKey } from "@/lib/capital";
import { tabFromHash, type Consent, type Disclosure, type Resource, type TabId } from "@/lib/protection";
import { cn } from "@/lib/utils";

// ------------------------------------------------------------------------------------------------- center context
export type CenterValue = {
  /** "/freelancer" or "/dashboard": where verification, billing and the other role-specific pages live. */
  basePath: string;
  /** Bumped after every successful action, so every mounted resource refetches. */
  version: number;
  refreshAll: () => void;
  /** Shows the disclosure for a 428 answer; resolves true once the member accepted it. */
  requestConsent: (kind: string) => Promise<boolean>;
  disclosures: Disclosure[];
  consents: Consent[];
};
export const CenterContext = React.createContext<CenterValue | null>(null);
export function useCenter(): CenterValue {
  const ctx = React.useContext(CenterContext);
  if (!ctx) throw new Error("useCenter needs the Protection & Benefits Center around it");
  return ctx;
}

/** Staff with protection.view can open the operations console; protection.manage can act there. Owners hold both. */
export function useProtectionStaff() {
  const { user } = useAuth();
  const held = new Set(user?.permissions ?? []);
  return { view: !!user?.owner || held.has("protection.view"), manage: !!user?.owner || held.has("protection.manage") };
}

// ------------------------------------------------------------------------------------------------- tab hash
const SECTION_EVENT = "protection:section";
function subscribeHash(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  window.addEventListener("popstate", onChange);
  window.addEventListener(SECTION_EVENT, onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
    window.removeEventListener("popstate", onChange);
    window.removeEventListener(SECTION_EVENT, onChange);
  };
}
/** The open tab is the URL hash (#insurance ...), so the backend's "next step" links and the Back button work. */
export function useActiveTab(): TabId {
  const hash = React.useSyncExternalStore(subscribeHash, () => window.location.hash, () => "");
  return tabFromHash(hash);
}
/** Open a tab. `push` adds a history entry (in-page links); tab clicks replace the current one. */
export function goToTab(id: TabId, { push = false, scroll = false } = {}) {
  const url = id === "overview" ? window.location.pathname + window.location.search : `#${id}`;
  if (push) window.history.pushState(null, "", url);
  else window.history.replaceState(null, "", url);
  window.dispatchEvent(new Event(SECTION_EVENT));
  if (scroll) document.getElementById("protection-tabs")?.scrollIntoView({ block: "start", behavior: "smooth" });
}

/** A link from the backend: "#insurance" opens a tab, "#verification" the verification page, "/..." a page. */
export function StepLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  const { basePath } = useCenter();
  const cls = cn("font-medium text-primary underline-offset-4 hover:underline", className);
  if (href === "#verification") return <Link className={cls} href={`${basePath}/verification`}>{children}</Link>;
  if (href.startsWith("#")) {
    const tab = tabFromHash(href);
    return (
      <a className={cls} href={`#${tab}`} onClick={(e) => { e.preventDefault(); goToTab(tab, { push: true, scroll: true }); }}>
        {children}
      </a>
    );
  }
  return <Link className={cls} href={href}>{children}</Link>;
}

// ------------------------------------------------------------------------------------------------- actions
type Detail = { detail?: string; consent?: string; reasons?: string[] };
export type ActResult<T> = { ok: boolean; status: number; data: T | null; error: string };
export const OFFLINE = "Can't reach the server. Nothing was changed; try again.";
export const describe = (data: unknown, status: number) => {
  const d = (data ?? {}) as Detail & { detail?: unknown };
  if (typeof d.detail === "string" && d.detail) return [d.detail, ...(d.reasons ?? [])].join(" ");
  if (Array.isArray(d.detail)) return "Some details are missing or not valid. Check the form and try again.";
  return status === 404 ? "Not found. Reload the page and try again." : `The request failed (${status}).`;
};

/**
 * One action at a time per form: `busy` disables its buttons, `error` is shown with role="alert". A 428 answer opens the
 * disclosure it names; once accepted, the same request (same body and idempotency key) is sent again.
 */
export function useAct() {
  const center = useCenter();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [status, setStatus] = React.useState(0);
  const run = React.useCallback(async <T,>(path: string, body?: unknown, method: "POST" | "PUT" | "PATCH" | "DELETE" = "POST",
    opts: { refresh?: boolean } = {}): Promise<ActResult<T>> => {
    setBusy(true);
    setError("");
    setStatus(0);
    const fail = (message: string, code: number, data: T | null = null): ActResult<T> => {
      setError(message);
      setStatus(code);
      return { ok: false, status: code, data, error: message };
    };
    try {
      for (let round = 0; round < 4; round += 1) {
        const res = await apiCall<T & Detail>(path, body, method);
        if (!res) return fail(OFFLINE, 0);
        if (res.status === 428 && res.data?.consent) {
          if (!(await center.requestConsent(res.data.consent))) {
            return fail("This needs your agreement to the disclosure first. Nothing was sent.", 428);
          }
          continue;
        }
        if (res.status >= 400) return fail(describe(res.data, res.status), res.status, res.data);
        if (opts.refresh !== false) center.refreshAll();
        return { ok: true, status: res.status, data: res.data, error: "" };
      }
      return fail("The disclosures changed while you were reading them. Try again.", 428);
    } finally {
      setBusy(false);
    }
  }, [center]);
  const clear = React.useCallback(() => { setError(""); setStatus(0); }, []);
  return { run, busy, error, status, clear };
}

/** One idempotency key per intent: kept across retries of a failed submission, renewed after a success. */
export function useIntentKey(): [string, () => void] {
  const [key, setKey] = React.useState(newIdempotencyKey);
  const renew = React.useCallback(() => setKey(newIdempotencyKey()), []);
  return [key, renew];
}

// ------------------------------------------------------------------------------------------------- ui helpers
export function ErrorText({ children, id }: { children?: React.ReactNode; id?: string }) {
  if (!children) return null;
  return <p id={id} role="alert" className="text-sm text-destructive">{children}</p>;
}

export function BusyButton({ busy, children, disabled, ...props }: ButtonProps & { busy?: boolean }) {
  return (
    <Button disabled={busy || disabled} aria-busy={busy || undefined} {...props}>
      {busy && <Loader2 className="animate-spin" aria-hidden />}
      {children}
    </Button>
  );
}

export function DemoTag({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex shrink-0 rounded-full bg-warning/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-warning", className)}>
      Demo
    </span>
  );
}

export function Note({ children, tone = "info", className, title }: {
  children: React.ReactNode; tone?: "info" | "warn"; className?: string; title?: string;
}) {
  const Icon = tone === "warn" ? AlertTriangle : Info;
  return (
    <div role="note" className={cn("flex items-start gap-2 rounded-lg border px-3 py-2.5 text-sm",
      tone === "warn" ? "border-warning/40 bg-warning/10" : "bg-muted/40", className)}>
      <Icon className={cn("mt-0.5 size-4 shrink-0", tone === "warn" ? "text-warning" : "text-primary")} aria-hidden />
      <div className="min-w-0">{title && <p className="font-medium">{title}</p>}{children}</div>
    </div>
  );
}

export function Panel({ title, description, children, actions, className, id }: {
  title: React.ReactNode; description?: React.ReactNode; children: React.ReactNode; actions?: React.ReactNode; className?: string; id?: string;
}) {
  return (
    <Card className={className} id={id}>
      <CardHeader className="flex flex-col gap-2 pb-3 sm:flex-row sm:items-start sm:justify-between sm:space-y-0">
        <div className="space-y-1">
          <CardTitle className="text-base"><h3>{title}</h3></CardTitle>
          {description && <CardDescription>{description}</CardDescription>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </CardHeader>
      <CardContent className="space-y-4">{children}</CardContent>
    </Card>
  );
}

/** Loading, error and retry for one resource; renders `children` with the data once it is there. */
export function Loadable<T>({ resource, what, children }: { resource: Resource<T>; what: string; children: (data: T) => React.ReactNode }) {
  if (!resource.loaded) return <p role="status" className="py-8 text-center text-sm text-muted-foreground">Loading {what}…</p>;
  if (resource.data === null) {
    return (
      <div role="alert" className="space-y-3 rounded-lg border p-4 text-sm">
        <p>{resource.status === 403 ? `You don't have access to ${what}.` : `${what[0].toUpperCase()}${what.slice(1)} could not be loaded.`}</p>
        <Button size="sm" variant="outline" onClick={resource.refresh}>Try again</Button>
      </div>
    );
  }
  return <>{children(resource.data)}</>;
}

export function Field({ label, htmlFor, hint, children, className }: {
  label: React.ReactNode; htmlFor: string; hint?: React.ReactNode; children: React.ReactNode; className?: string;
}) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={htmlFor} className="text-sm font-medium leading-none">{label}</label>
      {children}
      {hint && <p id={`${htmlFor}-hint`} className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function Row({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium tabular-nums">{children}</dd>
    </>
  );
}
