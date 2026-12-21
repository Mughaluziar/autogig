"use client";
import * as React from "react";
import { API_URL, apiCall } from "@/lib/api";
import { DEMO_MODE } from "@/lib/auth";
import { useDemoStore } from "@/lib/demo-store";

const IMPORT_CHUNK = 50;
/** One import at a time across pages and components; after a refusal, wait for the next page load. */
let importing = false;
let refused = false;

/**
 * Once per account: move the browser's saved profiles (`state.accounts`) to the server, then clear them from the
 * workspace with the normal save (docs/marketplace-accounts.md "Moving the browser's profiles").
 */
export function useProfileImport(onImported?: () => void) {
  const demo = useDemoStore();
  const rows = demo?.state.accounts;
  const hydrated = demo?.hydrated ?? false;
  const clear = demo?.clearMigrated;
  React.useEffect(() => {
    if (!API_URL || DEMO_MODE || !hydrated || !rows?.length || !clear || importing || refused) return;
    importing = true;
    void (async () => {
      let imported = 0;
      for (let i = 0; i < rows.length; i += IMPORT_CHUNK) {
        const res = await apiCall<{ imported?: number }>("/api/marketplace-accounts/import", { accounts: rows.slice(i, i + IMPORT_CHUNK) });
        if (!res || res.status >= 400) { importing = false; refused = true; return; } // keep them; the next page load retries
        imported += res.data.imported ?? 0;
      }
      clear("accounts");
      importing = false;
      if (imported) onImported?.();
    })();
  }, [hydrated, rows, clear, onImported]);
}

