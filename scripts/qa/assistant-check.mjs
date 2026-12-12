// AutoBot browser checks on desktop (1440) and phone (390): guests never call the API, signed-in chat goes through the
// protected endpoint, keyboard use works, private values are removed, and the launcher covers no control.
// Same local stack as e2e.mjs (scripts/qa/local-api.py stubs the provider). AI_LOG must match the API's.
//   BASE=... CHROME=... PLAYWRIGHT_MODULE=... AI_LOG=ai.log node scripts/qa/assistant-check.mjs
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
import fs from "node:fs";

const BASE = process.env.BASE || "http://localhost:3100";
const PASSWORD = "Assistant-Check-Pass-2026";
let passed = 0, failed = 0;
const check = (name, ok, detail = "") => { ok ? passed++ : failed++; console.log(`${ok ? "PASS" : "FAIL"}  ${name}${ok ? "" : "  -> " + detail}`); };

// Controls whose centre is under the launcher while the page is scrolled to the bottom.
const covered = (page) => page.evaluate(async () => {
  for (const el of [document.scrollingElement, ...document.querySelectorAll("main")]) el && (el.scrollTop = el.scrollHeight);
  await new Promise((r) => setTimeout(r, 300));
  const bot = document.querySelector('[aria-label="Open AutoBot help"]')?.closest("div.fixed");
  if (!bot) return [];
  return [...document.querySelectorAll("a[href],button,input,select,textarea,[role=button],[role=tab]")].filter((el) => {
    if (bot.contains(el)) return false;
    const r = el.getBoundingClientRect();
    if (!r.width || r.bottom < 0 || r.top > innerHeight) return false;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    return bot.contains(document.elementFromPoint(x, y));
  }).map((el) => (el.getAttribute("aria-label") || el.textContent || el.tagName).trim().slice(0, 40));
});

const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--disable-dev-shm-usage"] });
for (const [tag, viewport] of [["desktop", { width: 1440, height: 900 }], ["phone", { width: 390, height: 844 }]]) {
  const ctx = await browser.newContext({ viewport, baseURL: BASE, reducedMotion: "reduce" });   // also checks that motion stops
  const page = await ctx.newPage();
  const calls = [];
  page.on("request", (r) => { if (r.url().includes("/api/assistant")) calls.push(r.url()); });
  const launcher = page.getByRole("button", { name: "Open AutoBot help" });
  const panel = page.getByRole("dialog", { name: "AutoBot AI Assistant" });

  await page.goto("/", { waitUntil: "networkidle" });
  check(`${tag}: no splash screen blocks the first visit`, await page.evaluate(() => !document.elementFromPoint(innerWidth / 2, innerHeight / 2)?.closest('[style*="z-index: 9999"]')));
  check(`${tag}: brand reads AutoGig`, /AutoGig/.test(await page.title()) && !/Autopilot/i.test(await page.locator("body").innerText()), await page.title());

  await launcher.focus(); await page.keyboard.press("Enter");
  check(`${tag}: keyboard opens the guest panel`, await panel.isVisible());
  check(`${tag}: guests have no free-text box`, (await panel.getByRole("textbox").count()) === 0 && (await panel.getByRole("link", { name: "Sign in to chat" }).isVisible()));
  await panel.getByRole("button", { name: /order protection work/ }).first().click();
  check(`${tag}: guest gets a scripted answer`, /simulation/i.test(await panel.getByRole("log").innerText()));
  check(`${tag}: guest use makes no assistant request`, calls.length === 0, calls.join(","));
  await page.keyboard.press("Escape");
  check(`${tag}: Escape closes the panel`, !(await panel.isVisible()));

  const email = `bot-${tag}-${Date.now()}@example.test`;
  const legal = await (await ctx.request.get("/api/legal/versions")).json();
  const made = await ctx.request.post("/api/auth/signup", { headers: { Origin: BASE }, data: { name: "Bot Tester", email, password: PASSWORD, role: "admin", acceptedTerms: { terms: legal.terms, privacy: legal.privacy } } });
  check(`${tag}: test account created`, made.ok(), String(made.status()));
  await ctx.clearCookies();
  await page.goto("/login", { waitUntil: "networkidle" });
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in with Email", exact: true }).click();
  await page.waitForURL(/dashboard/, { timeout: 45000 });
  await page.waitForLoadState("networkidle");

  const expand = async () => { if (!(await panel.isVisible())) { const open = page.getByRole("button", { name: /^Open AutoBot( help| AI Assistant)$/ }); await open.click(); } };
  await expand();
  const box = panel.getByRole("textbox", { name: "Message AutoBot" });
  await box.fill("I am owed $4,250 and my email is private.person@example.com - where do I approve?");
  await box.press("Enter");
  await panel.getByText("Open Approvals to review it.").waitFor({ timeout: 30000 }).catch(() => {});
  check(`${tag}: signed-in chat gets a reply`, await panel.getByText("Open Approvals to review it.").isVisible());
  const sentLines = fs.existsSync(process.env.AI_LOG || "") ? fs.readFileSync(process.env.AI_LOG, "utf8") : "";
  const last = sentLines.trim().split("\n").filter((l) => l.includes('"assistant"')).pop() || "";
  check(`${tag}: provider receives no email, amount or name`, last.includes("[email]") && last.includes("[amount]") && !/private\.person|4,250|Bot Tester|bot-/.test(last), last.slice(-300));
  for (let i = 0; i < 13; i++) { await box.fill(`question ${i}`); await box.press("Enter"); await page.waitForTimeout(400); }   // >12: the window may roll over once
  check(`${tag}: the per-minute limit is shown to the user`, /asking quickly/i.test(await panel.getByRole("log").innerText()));
  await page.keyboard.press("Escape");

  await page.evaluate(() => localStorage.setItem("ag-mascot-minimized", "1"));
  for (const path of ["/dashboard/command", "/dashboard/job-radar", "/dashboard/settings", "/dashboard/pool", "/dashboard/conversations", "/", "/pricing", "/about"]) {
    await page.goto(path, { waitUntil: "networkidle" }); await page.waitForTimeout(600);
    const hit = await covered(page);
    check(`${tag}: ${path} no control under the launcher`, hit.length === 0, hit.join(" | "));
  }
  for (const path of ["/dashboard/agents", "/checkout", "/login", "/signup/freelancer"]) {
    await page.goto(path, { waitUntil: "networkidle" }); await page.waitForTimeout(600);
    check(`${tag}: ${path} has no floating assistant`, (await launcher.count()) === 0);
  }
  await ctx.close();
}
await browser.close();
console.log(`${passed}/${passed + failed} checks passed; ${failed} failed`);
process.exit(failed ? 1 : 0);
