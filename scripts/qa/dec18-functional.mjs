import { chromium } from "playwright";
import { writeFileSync } from "node:fs";

const base = process.env.BASE || "http://127.0.0.1:3001";
const browser = await chromium.launch({ headless: true, args: ["--disable-dev-shm-usage"] });
const checks = [];
let agencyBidId = "";
async function account(role) {
  const ctx = await browser.newContext({ baseURL: base });
  const acceptedTerms = await (await ctx.request.get("/api/legal/versions")).json();
  const email = `functional-${role}-${Date.now()}@example.test`;
  const res = await ctx.request.post("/api/auth/signup", { headers: { "X-Session-Mode": "cookie" }, data: { name: `Functional ${role}`, email, password: "Qa-Synthetic-Pass-9182", role: role === "agency" ? "admin" : "freelancer", company: role === "agency" ? "Functional QA" : "", acceptedTerms } });
  checks.push({ role, check: "signup", status: res.status() });
  return ctx;
}
async function api(ctx, method, path, data) {
  const csrf = (await ctx.cookies()).find(c => c.name === "autopilot_csrf")?.value || "";
  const res = await ctx.request.fetch(path, { method, headers: { "X-Session-Mode": "cookie", "X-CSRF-Token": csrf, Origin: base }, data });
  const body = await res.json().catch(() => null);
  return { status: res.status(), body };
}
try {
  for (const role of ["agency", "freelancer"]) {
    const ctx = await account(role);
    const page = await ctx.newPage();
    await page.goto(role === "agency" ? "/dashboard/agents" : "/freelancer/agents", { waitUntil: "domcontentloaded" });
    const fleet = await api(ctx, "GET", "/api/fleet");
    checks.push({ role, check: "fleet read", status: fleet.status, agents: fleet.body?.fleet?.agents?.length });
    const run = await api(ctx, "POST", "/api/fleet/agents/scout/run", { dryRun: true });
    checks.push({ role, check: "fleet run", status: run.status, detail: run.body?.detail, runId: run.body?.run?.id });
    const duplicate = await api(ctx, "POST", "/api/fleet/agents/scout/run", { dryRun: true });
    checks.push({ role, check: "duplicate run guarded", status: duplicate.status });
    await page.close();
    await new Promise(resolve => setTimeout(resolve, 2000));
    const afterClose = await api(ctx, "GET", "/api/fleet/runs");
    checks.push({ role, check: "run survives closed browser", status: afterClose.status, runFound: afterClose.body?.runs?.some(r => r.id === run.body?.run?.id) });
    const listing = { kind: "gig", title: "Synthetic QA gig", company: "QA", source: "qa", url: "https://example.test/qa-gig", tags: ["React"], description: "Synthetic test listing" };
    const bid = await api(ctx, "POST", "/api/bids", { listingId: `qa-${role}-${Date.now()}`, listing, stage: "Saved" });
    checks.push({ role, check: "gig bid created", status: bid.status, detail: bid.body?.detail, kind: bid.body?.kind, bidId: bid.body?.id });
    if (role === "agency") agencyBidId = bid.body?.id || "";
    if (role === "freelancer" && agencyBidId) {
      const isolated = await api(ctx, "GET", `/api/bids/${agencyBidId}`);
      checks.push({ role, check: "other account bid isolated", status: isolated.status });
    }
    if (bid.body?.id) {
      const update = await api(ctx, "PATCH", `/api/bids/${bid.body.id}`, { stage: "Drafted", proposal: "Synthetic draft" });
      checks.push({ role, check: "gig bid updated", status: update.status, stage: update.body?.stage });
    }
    const accounts = await api(ctx, "GET", "/api/marketplace-accounts");
    checks.push({ role, check: "connected accounts", status: accounts.status });
    const added = await api(ctx, "POST", "/api/marketplace-accounts", { platform: "upwork", handle: `qa-${role}-${Date.now()}` });
    checks.push({ role, check: "unverified marketplace profile added", status: added.status, level: added.body?.level, connection: added.body?.connection });
    const settings = await api(ctx, "GET", "/api/me/preferences");
    checks.push({ role, check: "account settings", status: settings.status });
    const changed = await api(ctx, "PATCH", "/api/me/preferences", { timeZone: "UTC", currency: "USD" });
    checks.push({ role, check: "account preferences save", status: changed.status });
    await ctx.close();
  }
} finally {
  writeFileSync("/tmp/autogig-dec18-functional.json", JSON.stringify(checks, null, 2));
  await browser.close();
}
console.log(JSON.stringify(checks));
const failed = checks.filter(x => x.check === "signup" ? x.status !== 200
  : x.check === "fleet run" ? x.status !== 202
  : x.check === "duplicate run guarded" ? ![202, 409, 429].includes(x.status)
  : x.check === "run survives closed browser" ? x.status !== 200 || !x.runFound
  : x.check === "gig bid created" ? x.status !== 201 || x.kind !== "gig"
  : x.check === "gig bid updated" ? x.status !== 200 || x.stage !== "Drafted"
  : x.check === "other account bid isolated" ? x.status !== 404
  : x.check === "unverified marketplace profile added" ? x.status !== 201 || x.level !== "self_declared" || !!x.connection
  : x.status !== 200);
if (failed.length) { console.error("Failures:", JSON.stringify(failed)); process.exitCode = 1; }
