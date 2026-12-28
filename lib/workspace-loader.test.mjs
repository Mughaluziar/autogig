import assert from "node:assert/strict";
import test from "node:test";
import { RETRY_DELAYS_MS, loadWorkspace } from "./workspace-loader.ts";

const reply = (status, body = {}) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
const WS = { version: 3, state: { calendarEvents: [] } };
const MON = { plan: "free" };

/** A loader harness: scripted answers for state, a fake clock that records waiting, a cancel flag. */
function harness(stateScript, { monScript = () => reply(200, MON) } = {}) {
  const h = { calls: 0, monCalls: 0, waited: 0, cancelled: false, sleeps: [] };
  h.deps = {
    fetchState: async () => { const r = stateScript(++h.calls, h); if (r instanceof Error) throw r; return r; },
    fetchMonetization: async () => { const r = monScript(++h.monCalls, h); if (r instanceof Error) throw r; return r; },
    sleep: async (ms) => { h.waited += ms; h.sleeps.push(ms); },
    isCancelled: () => h.cancelled,
  };
  return h;
}

test("the retry window is longer than a 50 s cold start", () => {
  const total = RETRY_DELAYS_MS.reduce((a, b) => a + b, 0);
  assert.ok(total >= 60_000, `only ${total} ms of waiting`);
});

test("a healthy server loads on the first try with no waiting", async () => {
  const h = harness(() => reply(200, WS));
  const r = await loadWorkspace(h.deps);
  assert.deepEqual(r, { status: "ok", workspace: WS, monetization: MON });
  assert.equal(h.calls, 1);
  assert.equal(h.waited, 0);
});

test("slow start: 503s while the server wakes up, then it loads", async () => {
  const h = harness((n) => (n <= 5 ? reply(503) : reply(200, WS)));
  const r = await loadWorkspace(h.deps);
  assert.equal(r.status, "ok");
  assert.equal(h.calls, 6);
  assert.deepEqual(h.sleeps, [1000, 2000, 3000, 5000, 8000]);
});

test("network failures are retried", async () => {
  const h = harness((n) => (n <= 3 ? new TypeError("Failed to fetch") : reply(200, WS)));
  assert.equal((await loadWorkspace(h.deps)).status, "ok");
  assert.equal(h.calls, 4);
});

test("repeated 5xx: keeps trying for longer than a cold start, then reports failed (never an empty workspace)", async () => {
  const h = harness(() => reply(500));
  const r = await loadWorkspace(h.deps);
  assert.deepEqual(r, { status: "failed" });
  assert.ok(h.waited >= 60_000, `gave up after only ${h.waited} ms`);
  assert.equal(h.calls, RETRY_DELAYS_MS.length + 1);
});

test("a monetization failure is not read as 'free plan': it is retried like the workspace", async () => {
  const h = harness(() => reply(200, WS), { monScript: (n) => (n <= 2 ? reply(502) : reply(200, MON)) });
  const r = await loadWorkspace(h.deps);
  assert.equal(r.status, "ok");
  assert.equal(h.monCalls, 3);
});

test("401 is not retried and is reported as unauthorized", async () => {
  const h = harness(() => reply(401));
  assert.deepEqual(await loadWorkspace(h.deps), { status: "unauthorized" });
  assert.equal(h.calls, 1);
  assert.equal(h.waited, 0);
});

test("401 from the plan call alone is also unauthorized", async () => {
  const h = harness(() => reply(200, WS), { monScript: () => reply(401) });
  assert.deepEqual(await loadWorkspace(h.deps), { status: "unauthorized" });
});

test("other 4xx (403, 404, 422) will not change by retrying: failed at once", async () => {
  for (const code of [403, 404, 422]) {
    const h = harness(() => reply(code));
    assert.deepEqual(await loadWorkspace(h.deps), { status: "failed" }, String(code));
    assert.equal(h.calls, 1, String(code));
  }
});

test("429 and 408 are treated as temporary", async () => {
  for (const code of [429, 408]) {
    const h = harness((n) => (n === 1 ? reply(code) : reply(200, WS)));
    assert.equal((await loadWorkspace(h.deps)).status, "ok", String(code));
  }
});

test("cancelling (sign-out or role switch) stops further attempts", async () => {
  const h = harness(() => reply(503));
  h.deps.sleep = async (ms) => { h.waited += ms; if (h.calls === 2) h.cancelled = true; };
  assert.deepEqual(await loadWorkspace(h.deps), { status: "cancelled" });
  assert.equal(h.calls, 2, "no request after the cancel");
});

test("a late answer for a previous user is dropped, not applied", async () => {
  const h = harness(() => reply(200, { version: 9, state: { calendarEvents: ["LEAK"] } }));
  h.deps.fetchState = async () => { h.cancelled = true; return reply(200, { version: 9, state: { x: "LEAK" } }); };  // user changed while it was in flight
  assert.deepEqual(await loadWorkspace(h.deps), { status: "cancelled" });
});

test("cancelled before the first request: nothing is sent", async () => {
  const h = harness(() => reply(200, WS));
  h.cancelled = true;
  assert.deepEqual(await loadWorkspace(h.deps), { status: "cancelled" });
  assert.equal(h.calls, 0);
});

test("an unreadable body is failed, not an empty workspace", async () => {
  const bad = { status: 200, ok: true, json: async () => { throw new SyntaxError("bad json"); } };
  assert.deepEqual(await loadWorkspace(harness(() => bad).deps), { status: "failed" });
  assert.deepEqual(await loadWorkspace(harness(() => reply(200, null)).deps), { status: "failed" });
});

test("recovery after Retry: a fresh load after a failed one succeeds", async () => {
  let up = false;
  const h = harness(() => (up ? reply(200, WS) : reply(503)));
  assert.equal((await loadWorkspace(h.deps)).status, "failed");
  up = true;                                   // server is back; the user presses Retry
  const again = harness(() => reply(200, WS));
  assert.equal((await loadWorkspace(again.deps)).status, "ok");
});
