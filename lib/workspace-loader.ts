/**
 * Loads a signed-in user's workspace (GET /api/state) and plan (GET /api/user-monetization), retrying while the
 * server is waking up. Kept free of React and of the api client so the rules can be tested on their own.
 *
 * The rules this exists to keep:
 *  - A failed load is never an empty workspace: the result is "failed", and the caller must not save anything.
 *  - Temporary failures (network error, 5xx, 408, 425, 429) are retried with a growing pause, for about 70 seconds in
 *    total, so a cold start of the free Render instance (up to ~50 s) is waited out.
 *  - A 401 means the session ended: no retry, the api client already signs the user out.
 *  - Any other 4xx will not change by asking again: stop and report "failed" at once.
 *  - A cancelled load (sign-out, another user, unmount) stops retrying and never reports a result.
 */

/** Pauses between attempts, in ms. 1+2+3+5+8 s, then 10 s steps: 69 s of waiting before giving up (11 attempts). */
export const RETRY_DELAYS_MS: readonly number[] = [1000, 2000, 3000, 5000, 8000, 10000, 10000, 10000, 10000, 10000];

export type LoadResult<W, M> =
  | { status: "ok"; workspace: W; monetization: M }
  | { status: "unauthorized" }
  | { status: "failed" }
  | { status: "cancelled" };

/** The part of a fetch Response the loader needs. */
export interface Reply {
  status: number;
  ok: boolean;
  json: () => Promise<unknown>;
}

export interface LoaderDeps {
  /** Rejects on a network failure. */
  fetchState: () => Promise<Reply>;
  fetchMonetization: () => Promise<Reply>;
  sleep: (ms: number) => Promise<void>;
  /** True once the caller no longer wants the result (sign-out, a different user, unmount). */
  isCancelled: () => boolean;
  delays?: readonly number[];
}

const TRANSIENT = new Set([408, 425, 429]);
const isTransient = (status: number) => status >= 500 || TRANSIENT.has(status);

async function once(deps: LoaderDeps): Promise<"unauthorized" | "retry" | "failed" | { ws: Reply; mon: Reply }> {
  let ws: Reply, mon: Reply;
  try {
    [ws, mon] = await Promise.all([deps.fetchState(), deps.fetchMonetization()]);
  } catch {
    return "retry";                       // network failure or timeout
  }
  if (ws.status === 401 || mon.status === 401) return "unauthorized";
  if (ws.ok && mon.ok) return { ws, mon };
  const bad = [ws, mon].filter((r) => !r.ok);
  return bad.some((r) => isTransient(r.status)) ? "retry" : "failed";
}

export async function loadWorkspace<W = unknown, M = unknown>(deps: LoaderDeps): Promise<LoadResult<W, M>> {
  const delays = deps.delays ?? RETRY_DELAYS_MS;
  for (let attempt = 0; ; attempt++) {
    if (deps.isCancelled()) return { status: "cancelled" };
    const r = await once(deps);
    if (deps.isCancelled()) return { status: "cancelled" };     // a late answer for a user who is gone is dropped
    if (r === "unauthorized") return { status: "unauthorized" };
    if (r === "failed") return { status: "failed" };
    if (r !== "retry") {
      try {
        const [workspace, monetization] = (await Promise.all([r.ws.json(), r.mon.json()])) as [W, M];
        if (deps.isCancelled()) return { status: "cancelled" };
        if (!workspace || typeof workspace !== "object") return { status: "failed" };   // never read garbage as "empty"
        return { status: "ok", workspace, monetization };
      } catch {
        return { status: "failed" };
      }
    }
    if (attempt >= delays.length) return { status: "failed" };
    await deps.sleep(delays[attempt]);
  }
}
