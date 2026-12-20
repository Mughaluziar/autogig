"use client";
import * as React from "react";
import { apiGet } from "@/lib/api";

/** The website can be released before the API. Until the API asks people to accept this page's version, say so. */
export const PRIVACY_PAGE_VERSION = "draft-2026-12-20";

export function PrivacyVersionNotice() {
  const [accepted, setAccepted] = React.useState<string | null>(null);
  React.useEffect(() => {
    void apiGet<{ privacy: string }>("/api/legal/versions").then((v) => setAccepted(v?.privacy ?? null));
  }, []);
  if (!accepted || accepted === PRIVACY_PAGE_VERSION) return null;
  return (
    <p role="note" className="rounded-lg border border-border bg-muted/40 px-4 py-3 text-sm text-foreground">
      Accounts are currently recorded against version {accepted}. This page is version {PRIVACY_PAGE_VERSION}, which is
      not in effect yet: the AI data removal described in section 3 applies once the server has been updated, and AutoBot
      chat stays switched off until you have accepted the new version.
    </p>
  );
}
