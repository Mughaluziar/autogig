import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";

const base = process.env.BASE || "http://127.0.0.1:3001";
const out = process.env.SHOTS || "/tmp/autogig-dec18-screenshots";
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ headless: true, args: ["--disable-dev-shm-usage"] });
const report = [];
const routes = {
  agency: ["/dashboard", "/dashboard/agents", "/dashboard/job-radar", "/dashboard/gigs", "/dashboard/contracts", "/dashboard/money", "/dashboard/banking", "/dashboard/insurance", "/dashboard/connected-accounts", "/dashboard/account-settings"],
  freelancer: ["/freelancer", "/freelancer/agents", "/freelancer/job-radar", "/freelancer/gig-radar", "/freelancer/contracts", "/freelancer/earnings", "/freelancer/banking", "/freelancer/insurance", "/freelancer/connected-accounts", "/freelancer/settings"],
};

async function account(role) {
  const context = await browser.newContext({ baseURL: base });
  const legal = await (await context.request.get("/api/legal/versions")).json();
  const email = `dec18-${role}-${Date.now()}@example.test`;
  const signup = await context.request.post("/api/auth/signup", { headers: { "X-Session-Mode": "cookie" }, data: { name: `QA ${role}`, email, password: "Qa-Synthetic-Pass-9182", role: role === "agency" ? "admin" : "freelancer", company: role === "agency" ? "QA Agency" : "", acceptedTerms: legal } });
  report.push({ check: `${role} signup`, status: signup.status(), response: await signup.json() });
  console.log(role, signup.status(), (await context.cookies()).map(c => c.name));
  return context;
}

async function capture(context, path, role, mode, size) {
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  const response = await page.goto(path, { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForTimeout(900);
  const name = `${role}-${path.replaceAll("/", "-") || "home"}-${mode}-${size}.png`;
  await page.screenshot({ path: `${out}/${name}`, fullPage: true });
  const body = await page.locator("body").innerText();
  report.push({ check: `${role} ${path} ${mode} ${size}`, status: response?.status(), url: page.url(), heading: await page.locator("h1").first().innerText().catch(() => ""), errors, overflow: await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2), empty: body.length < 50 });
  await page.close();
}

try {
  for (const role of ["agency", "freelancer"]) {
    const context = await account(role);
    for (const mode of ["light", "dark"]) for (const size of ["desktop", "mobile"]) {
      await context.setDefaultTimeout(15000);
      const viewport = size === "desktop" ? { width: 1440, height: 900 } : { width: 390, height: 844 };
      const themed = await browser.newContext({ baseURL: base, viewport, colorScheme: mode, storageState: await context.storageState() });
      for (const path of routes[role]) await capture(themed, path, role, mode, size);
      if (role === "agency") await capture(themed, "/", "public", mode, size);
      await themed.close();
    }
    await context.close();
  }
} finally {
  writeFileSync(`${out}/report.json`, JSON.stringify(report, null, 2));
  await browser.close();
}
const failures = report.filter(x => x.status >= 400 || x.errors?.length || x.overflow || x.empty || x.url?.includes("/login"));
console.log(JSON.stringify({ screenshots: report.length - 2, failures, out }));
if (failures.length || report.length !== 86) process.exitCode = 1;
