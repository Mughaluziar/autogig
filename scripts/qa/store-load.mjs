// How the shared data store behaves when loading the workspace (GET /api/state) fails or is slow.
// Real local stack, synthetic users; only /api/state is intercepted. Takes about 5 minutes (it waits out the retry window once).
//   node scripts/qa/store-load.mjs <web-url> <api-url>      API: OWNER_EMAILS irrelevant, any local-api.py stack
import { chromium } from "playwright";

const [WEB = "http://localhost:3201", API = "http://localhost:8010"] = process.argv.slice(2);
const PW = "Demo-Synthetic-Pass-2026";
const U = { a: ["store.load.a@example.test", "admin", "Agency / Admin"], b: ["store.load.b2@example.test", "admin", "Agency / Admin"] };
let pass = 0, total = 0;
const check = (name, ok, detail = "") => { total++; if (ok) pass++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " | " + detail : ""}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const terms = JSON.parse(await (await fetch(`${API}/api/legal/versions`)).text());
for (const [email, role] of Object.values(U)) {
  const r = await fetch(`${API}/api/auth/signup`, { method: "POST", headers: { "Content-Type": "application/json", Origin: WEB },
    body: JSON.stringify({ name: "Store load", email, password: PW, role, acceptedTerms: terms }) });
  if (![200, 409].includes(r.status)) console.log("signup", email, r.status);
}
const browser = await chromium.launch();

/** A fresh signed-in page whose /api/state is controlled by `ctl.mode`. */
const tokens = {};
async function resetWorkspace(who) {   // every scenario starts from an empty server-side workspace
  if (!tokens[who]) {
    const lg = await fetch(`${API}/api/auth/login`, { method: "POST", headers: { "Content-Type": "application/json", Origin: WEB, "X-Session-Mode": "bearer" },
      body: JSON.stringify({ email: U[who][0], password: PW }) });
    tokens[who] = (await lg.json()).token;
  }
  const token = tokens[who]; const h = { "Content-Type": "application/json", Origin: WEB, Authorization: `Bearer ${token}` };
  const cur = await (await fetch(`${API}/api/state`, { headers: h })).json();
  await fetch(`${API}/api/state`, { method: "PUT", headers: h, body: JSON.stringify({ state: {}, version: cur.version }) });
}
async function open(who, ctl) {
  await resetWorkspace(who);
  const ctx = await browser.newContext({ baseURL: WEB });
  await ctx.request.post("/api/auth/login", { headers: { Origin: WEB, "X-Session-Mode": "cookie" }, data: { email: U[who][0], password: PW } });
  const page = await ctx.newPage();
  await install(page, ctl);
  return { ctx, page };
}
async function install(page, ctl) {
  await page.route("**/api/state", async (route) => {
    const req = route.request();
    if (req.method() === "PUT") { ctl.puts.push({ body: req.postData() ?? "", t: Date.now() }); return route.continue(); }
    ctl.gets.push(Date.now());
    const n = ctl.gets.length;
    const mode = typeof ctl.mode === "function" ? ctl.mode(n) : ctl.mode;
    if (mode === "503") return route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Service unavailable"}' });
    if (mode === "500") return route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' });
    if (mode === "network") return route.abort("failed");
    if (mode === "401") return route.fulfill({ status: 401, contentType: "application/json", body: '{"detail":"Not authenticated"}' });
    if (mode === "hold") { await ctl.release; return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(ctl.lateBody) }); }
    return route.continue();
  });
}
const ctl = (mode) => ({ mode, gets: [], puts: [] });
const banner = (page) => page.getByRole("alert").filter({ hasText: /couldn.t load your workspace/i });
// A save trigger that writes to the workspace: a new gig draft on the accounts page.
const addEvent = async (page, title) => { try {
  await page.getByRole("button", { name: /New gig/ }).first().click({ timeout: 15000 });
  await page.locator("#gtitle").fill(title);
  await page.locator("#gprice").fill("100");
  const saveBtn = page.getByRole("button", { name: /^Save draft$/ });
  if (await saveBtn.isDisabled()) await page.getByRole("button", { name: "Upwork", exact: true }).click();   // the chip stays selected between dialogs
  await saveBtn.click();
  await page.waitForTimeout(3000);   // saves are debounced
  await page.keyboard.press("Escape"); await page.waitForTimeout(500);   // the dialog stays open for the next draft
} catch (e) { console.log("  addEvent failed:", e.message.replace(/\s+/g, " ").slice(0, 520), "| page:", (await page.locator("body").innerText()).replace(/\n+/g, " | ").slice(0, 260)); throw e; } };
const CAL = "/dashboard/accounts";
const go = async (page, path = CAL) => { await page.goto(path, { waitUntil: "domcontentloaded", timeout: 240000 }); await page.waitForTimeout(3000); };

// 1. The reported bug: a failing load must not leave the store silently stuck.
{
  const c = ctl("503"); const { ctx, page } = await open("a", c); await go(page); await sleep(14000);
  check("1 a failing load is retried instead of giving up silently", c.gets.length >= 3, `${c.gets.length} GET /api/state in 17s`);
  await ctx.close();
}
// 2. Slow start: the server answers 503 for a while, then recovers. No error shown, data loads, saving works afterwards.
{
  const c = ctl((n) => (n <= 4 ? "503" : "ok")); const { ctx, page } = await open("a", c); await go(page); await sleep(16000);
  check("2 slow start: retried until the server came up", c.gets.length >= 5, `${c.gets.length} attempts`);
  check("2 slow start: no error banner once it recovered", (await banner(page).count()) === 0);
  await addEvent(page, "after slow start");
  check("2 slow start: saving works after the load succeeded", c.puts.length >= 1, `${c.puts.length} PUT`);
  await ctx.close();
}
// 3. Network failure: connection errors are retried too.
{
  const c = ctl((n) => (n <= 3 ? "network" : "ok")); const { ctx, page } = await open("a", c); await go(page); await sleep(12000);
  check("3 network failure: retried and recovered", c.gets.length >= 4 && (await banner(page).count()) === 0, `${c.gets.length} attempts`);
  await ctx.close();
}
// 4. Repeated 5xx for longer than a 50 s cold start: keep trying, then show an error with Retry. Nothing is saved meanwhile.
{
  const c = ctl("500"); const { ctx, page } = await open("a", c); await go(page);
  const t0 = c.gets[0] ?? Date.now();
  await banner(page).waitFor({ timeout: 120000 }).catch(() => {});
  const shown = (await banner(page).count()) > 0; const spanS = ((c.gets.at(-1) ?? t0) - t0) / 1000;
  check("4 repeated 5xx: error with a Retry button is shown", shown && (await banner(page).getByRole("button", { name: /Retry/ }).count()) === 1);
  check("4 repeated 5xx: kept trying for longer than a 50 s cold start", spanS >= 55, `${spanS.toFixed(0)} s over ${c.gets.length} attempts`);
  await addEvent(page, "must not be saved");
  check("4 failed load: nothing is saved (no PUT, workspace not treated as empty)", c.puts.length === 0, `${c.puts.length} PUT`);
  const before = c.gets.length; c.mode = "ok";
  await banner(page).getByRole("button", { name: /Retry/ }).click(); await page.waitForTimeout(5000);
  check("5 Retry loads the workspace and clears the error", c.gets.length > before && (await banner(page).count()) === 0);
  await addEvent(page, "after retry");
  check("5 after Retry, saving works", c.puts.length >= 1 && !c.puts.some((p) => p.body.includes("must not be saved")), `${c.puts.length} PUT`);
  await ctx.close();
}
// 6. 401: signed out, never retried.
{
  const c = ctl("401"); const { ctx, page } = await open("a", c);
  await page.addInitScript(() => { window.addEventListener("auth:expired", () => { window.__expired = (window.__expired || 0) + 1; }); });
  await go(page); await sleep(9000);
  check("6 401 is not retried", c.gets.length === 1, `${c.gets.length} GET`);
  const expired = await page.evaluate(() => window.__expired || 0);
  check("6 401 still ends the session (auth:expired is raised for the app to sign out)", expired >= 1, `${expired} event(s)`);
  await ctx.close();
}
// 7. Sign-out stops the retries.
{
  const c = ctl("503"); const { ctx, page } = await open("a", c); await go(page); await sleep(4000);
  await page.locator("button:has(p.text-sm.font-medium)").first().click(); await page.getByText("Log out", { exact: true }).click();
  await page.waitForFunction(() => location.pathname.startsWith("/login"), null, { timeout: 30000 });
  const n = c.gets.length; await sleep(12000);
  check("7 retries stop on sign-out", c.gets.length === n, `${n} -> ${c.gets.length}`);
  await ctx.close();
}
// 8. Role switch in one tab + a late answer for the previous user.
{
  const c = ctl("hold"); let open1; c.release = new Promise((r) => (open1 = r));
  c.lateBody = { version: 7, state: { calendarEvents: [{ id: "leak1", title: "LEAK-FROM-USER-A", date: "2026-12-30", kind: "meeting", allDay: true, start: "", end: "", notes: "" }] } };
  const { ctx, page } = await open("a", c); await go(page); await sleep(2500);     // user A's load is now waiting on the server
  await page.locator("button:has(p.text-sm.font-medium)").first().click(); await page.getByText("Log out", { exact: true }).click();
  await page.waitForFunction(() => location.pathname.startsWith("/login"), null, { timeout: 30000 });
  c.mode = "ok"; await sleep(2000);
  await page.getByRole("button", { name: U.b[2] }).click();
  await page.locator('input[type="email"]').fill(U.b[0]); await page.locator('input[type="password"]').fill(PW);
  await page.getByRole("button", { name: /Sign in with Email/ }).click(); await page.waitForTimeout(6000);
  open1();                                                                        // now A's stale answer arrives
  await page.waitForTimeout(3000);
  await page.goto(CAL, { waitUntil: "domcontentloaded" }).catch(() => {}); await page.waitForTimeout(5000);
  await addEvent(page, "user B event");
  check("8 late answer from the previous user is ignored", !(await page.locator("body").innerText()).includes("LEAK-FROM-USER-A") && !c.puts.some((p) => p.body.includes("LEAK-FROM-USER-A")), `${c.puts.length} PUT`);
  await ctx.close();
}
await browser.close();
console.log(`${pass}/${total} passed`);
process.exit(pass === total ? 0 : 1);
