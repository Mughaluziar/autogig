// Checks which workspace calls the shared data store makes per role, against a local stack (synthetic users only).
//   node scripts/qa/store-calls.mjs <web-url> <api-url>      API must run with OWNER_EMAILS=owner@example.test and PROTECTION_CENTER=all
import { chromium } from "playwright";

const [WEB = "http://localhost:3201", API = "http://localhost:8010"] = process.argv.slice(2);
const PW = "Demo-Synthetic-Pass-2026";
const USERS = {
  insurer: ["store.ins@example.test", "insurer", "/insurer"],
  agency: ["store.agency@example.test", "admin", "/dashboard/accounts"],
  freelancer: ["store.free@example.test", "freelancer", "/freelancer"],
  owner: ["owner@example.test", "admin", "/dashboard/accounts"],
};
let pass = 0, total = 0;
const check = (name, ok, detail = "") => { total++; if (ok) pass++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " | " + detail : ""}`); };

const terms = await (await fetch(`${API}/api/legal/versions`)).text();
for (const [email, role] of Object.values(USERS)) {
  const r = await fetch(`${API}/api/auth/signup`, { method: "POST", headers: { "Content-Type": "application/json", Origin: WEB },
    body: JSON.stringify({ name: "Store check", email, password: PW, role, acceptedTerms: JSON.parse(terms) }) });
  if (![200, 409].includes(r.status)) console.log("signup", email, r.status);
}

const browser = await chromium.launch();
const watch = (page, calls) => page.on("response", (r) => {
  const u = new URL(r.url());
  if (u.pathname.startsWith("/api/")) calls.push({ m: r.request().method(), p: u.pathname, s: r.status() });
});
const has = (calls, path) => calls.filter((c) => c.p === path);
const signInForm = async (page, email, chip = "Agency / Admin") => {
  if (!/\/login/.test(page.url())) await page.goto("/login", { waitUntil: "networkidle" });  // after an in-app sign-out we are already here, same SPA session
  await page.waitForTimeout(2500); // let React hydrate, or the form posts as a plain page load
  await page.getByRole("button", { name: chip }).click();
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(PW);
  const answered = page.waitForResponse((r) => r.url().includes("/api/auth/login"), { timeout: 30000 });
  await page.getByRole("button", { name: /Sign in with Email/ }).click();
  const res = await answered; if (res.status() !== 200) throw new Error(`login ${email} -> ${res.status()}`);
};

for (const [who, [email, , home]] of Object.entries(USERS)) {
  const ctx = await browser.newContext({ baseURL: WEB });
  const login = await ctx.request.post("/api/auth/login", { headers: { Origin: WEB, "X-Session-Mode": "cookie" }, data: { email, password: PW } });
  const page = await ctx.newPage(); const calls = []; watch(page, calls);
  await page.goto(home, { waitUntil: "networkidle", timeout: 240000 }); await page.waitForTimeout(6000);
  const state = has(calls, "/api/state"), mon = has(calls, "/api/user-monetization");
  if (who === "insurer") {
    check("insurer: neither /api/state nor /api/user-monetization is called", !state.length && !mon.length, `${state.length}+${mon.length} calls`);
    check("insurer: zero 4xx/5xx responses in normal use", !calls.some((c) => c.s >= 400), calls.filter((c) => c.s >= 400).map((c) => `${c.p} ${c.s}`).join(", "));
    check("insurer: page finished loading (not stuck on a loader)", (await page.locator("body").innerText()).length > 200 && !/Loading/i.test((await page.locator("h1").first().innerText().catch(() => "")) ));
  } else {
    check(`${who}: both calls still made and succeed`, state.some((c) => c.s === 200) && mon.some((c) => c.s === 200), `state ${state.map((c) => c.s)} monetization ${mon.map((c) => c.s)}`);
  }
  check(`${who}: login ok`, login.status() === 200, String(login.status()));
  await ctx.close();
}

// One tab, no reload: insurer -> sign out -> agency -> sign out -> insurer -> sign out -> freelancer.
const ctx = await browser.newContext({ baseURL: WEB }); const page = await ctx.newPage(); const calls = []; watch(page, calls);
const seen = () => { const c = calls.splice(0); return { state: has(c, "/api/state").length, mon: has(c, "/api/user-monetization").length }; };
const signOut = async () => {
  const direct = page.getByRole("button", { name: /sign out|log out/i }).first();     // insurer shell
  if (await direct.count()) await direct.click({ timeout: 8000 });
  else { await page.locator("button:has(p.text-sm.font-medium)").first().click({ timeout: 8000 }); await page.getByText("Log out", { exact: true }).click({ timeout: 8000 }); }  // dashboard user menu
 
  await page.waitForFunction(() => location.pathname.startsWith("/login"), null, { timeout: 30000 });
};
// The login form has no insurer option (the server demands it), so the insurer starts from a cookie session.
await ctx.request.post("/api/auth/login", { headers: { Origin: WEB, "X-Session-Mode": "cookie" }, data: { email: USERS.insurer[0], password: PW } });
await page.goto("/insurer", { waitUntil: "networkidle", timeout: 240000 }); await page.waitForTimeout(6000);
let s = seen(); check("same tab: insurer makes neither call", !s.state && !s.mon, JSON.stringify(s));
await signOut();                                                          // in-app sign-out, no page reload
await signInForm(page, USERS.agency[0]); await page.waitForTimeout(6000);
s = seen(); check("same tab: insurer -> agency loads both calls", s.state > 0 && s.mon > 0, JSON.stringify(s));
if (!(await page.locator("button:has(p.text-sm.font-medium)").count())) {       // sign-out sent us to /insurer ("no access"): go on in-app
  await page.getByText("Go to my dashboard").first().click({ timeout: 10000 }); await page.waitForTimeout(6000); seen();
}
await signOut();
await signInForm(page, USERS.freelancer[0], "Freelancer"); await page.waitForTimeout(6000);
s = seen(); check("same tab: agency -> freelancer loads both calls", s.state > 0 && s.mon > 0, JSON.stringify(s));
await signOut();
await ctx.request.post("/api/auth/login", { headers: { Origin: WEB, "X-Session-Mode": "cookie" }, data: { email: USERS.insurer[0], password: PW } });
await page.goto("/insurer", { waitUntil: "networkidle" }); await page.waitForTimeout(6000);
s = seen(); check("same tab: freelancer -> insurer makes neither call", !s.state && !s.mon, JSON.stringify(s));
await browser.close();
console.log(`${pass}/${total} passed`);
process.exit(pass === total ? 0 : 1);
