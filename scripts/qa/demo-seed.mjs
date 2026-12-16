// Seeds safe, synthetic accounts and data for the three client recordings (docs/client-demo-recordings.md):
//   1. First sale through the freelancer pool  2. Unified messaging  3. Agent Fleet customization
// Run it ONLY against the local credential-free stack (scripts/qa/local-api.py on a disposable loopback MongoDB):
// it refuses any other API. Every name, email and message is invented; *.example.test addresses can't receive mail.
// Nothing here touches money: the finance modules stay simulated and aren't part of these recordings.
//   BASE=http://localhost:3100 API=http://127.0.0.1:8010 HOOK=qa-hook-secret \
//   PLAYWRIGHT_MODULE=... CHROME=... node scripts/qa/demo-seed.mjs
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");

const BASE = process.env.BASE || "http://localhost:3100";
const API = process.env.API || "http://127.0.0.1:8010";
const HOOK = process.env.HOOK || "qa-hook-secret";
const PW = process.env.DEMO_PASSWORD || "Demo-Synthetic-Pass-2026";
for (const url of [BASE, API]) {
  if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error(`Refusing to seed a non-local server: ${url}`);
}
const health = await (await fetch(`${API}/health`)).json();
if (health.environment !== "test") throw new Error("Refusing to seed: the API is not the local test runner.");

const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ["--disable-dev-shm-usage"] });
const accounts = {
  agency: { role: "admin", first: "Hana", last: "Park", email: "hana.agency@demo.example.test", company: "Harbor Digital" },
  maya: { role: "freelancer", first: "Maya", last: "Lopez", email: "maya.freelancer@demo.example.test" },
  leo: { role: "freelancer", first: "Leo", last: "Chen", email: "leo.freelancer@demo.example.test" },
};

async function signup(u) {
  const ctx = await browser.newContext({ baseURL: BASE });
  const page = await ctx.newPage();
  await page.goto(`/signup/${u.role}`);
  await page.fill("#first", u.first); await page.fill("#last", u.last); await page.fill("#email", u.email);
  const country = page.locator("select#country");
  if (await country.count()) await country.selectOption({ label: "United States" }).catch(() => {});
  if (u.role === "freelancer") {
    await page.getByRole("spinbutton", { name: /Hourly rate/ }).fill("55");
    await page.getByRole("textbox", { name: "Primary skills" }).fill("Next.js, Tailwind, Figma");
    await page.getByRole("combobox", { name: "Years of experience" }).selectOption("3–5");
    await page.getByRole("combobox", { name: "Availability" }).selectOption("Full-time");
    await page.getByRole("textbox", { name: "Password" }).fill(PW);
  } else {
    await page.fill("#agency", u.company); await page.fill("#password", PW); await page.fill("#confirm", PW);
  }
  await page.getByRole("checkbox").first().check();
  await page.getByRole("button", { name: /^Sign up with Email$|Create account/ }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/signup"), { timeout: 20000 });
  await page.close();
  return ctx;
}
const call = async (ctx, method, path, data) => {
  const csrf = (await ctx.cookies()).find((c) => c.name === "autopilot_csrf")?.value ?? "";
  const res = await ctx.request.fetch(`${BASE}${path}`, { method, data, headers: { "X-Session-Mode": "cookie", Origin: BASE, "X-CSRF-Token": csrf } });
  const body = await res.json().catch(() => null);
  if (res.status() >= 400) throw new Error(`${method} ${path}: ${res.status()} ${JSON.stringify(body).slice(0, 200)}`);
  return body;
};

const ctx = {};
for (const [k, u] of Object.entries(accounts)) ctx[k] = await signup(u);
const inDays = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);

// Video 2: Harbor Digital already awarded Leo a contract, so the agency-freelancer conversation has a subject.
const spec = await call(ctx.agency, "POST", "/api/pool/admin/specs", {
  title: "Brand refresh for a neighbourhood bakery", summary: "New logo lockup, colour palette and a one-page menu site.",
  stack: ["Figma", "Next.js"], estHours: 24, deadline: inDays(21), maxRate: 70,
});
await call(ctx.leo, "POST", `/api/pool/specs/${spec.id}/bid`, { hours: 22, rate: 55, note: "I've done two bakery brands this year." });
const bid = (await call(ctx.agency, "GET", "/api/pool/admin/specs")).find((s) => s.id === spec.id).bids[0];
await call(ctx.agency, "POST", `/api/pool/admin/specs/${spec.id}/award`, { bidId: bid.id, milestones: [] });

// Representative history for Leo, built through the same routes the pages use: one job finished and recorded as paid,
// one delivered and waiting for review, and one open spec with his bid. "Paid" is a record; no money moves.
async function job(title, summary, estHours, hours, rate) {
  const s = await call(ctx.agency, "POST", "/api/pool/admin/specs", { title, summary, stack: ["Next.js"], estHours, deadline: inDays(30), maxRate: 80 });
  await call(ctx.leo, "POST", `/api/pool/specs/${s.id}/bid`, { hours, rate });
  return s;
}
async function awardAndDeliver(s, note) {
  const b = (await call(ctx.agency, "GET", "/api/pool/admin/specs")).find((x) => x.id === s.id).bids[0];
  await call(ctx.agency, "POST", `/api/pool/admin/specs/${s.id}/award`, { bidId: b.id, milestones: [] });
  const c = (await call(ctx.leo, "GET", "/api/pool/my-contracts")).find((x) => x.title === s.title);
  await call(ctx.leo, "POST", `/api/pool/contracts/${c.id}/milestones/${c.milestones[0].id}/deliver`, { note });
  return c;
}
const done = await awardAndDeliver(await job("Booking form for a dental clinic", "Appointment request form with email confirmation.", 16, 15, 55), "Deployed to the staging site.");
await call(ctx.agency, "POST", `/api/pool/admin/contracts/${done.id}/milestones/${done.milestones[0].id}/approve`, {});
const earned = (await call(ctx.agency, "GET", "/api/pool/admin/earnings")).entries[0];
await call(ctx.agency, "POST", `/api/pool/admin/earnings/${earned.id}/mark-paid`, {});
await awardAndDeliver(await job("Stock dashboard for a coffee roaster", "Low-stock alerts and a weekly summary.", 30, 28, 55), "First version is ready for your review.");
await job("Event page for a community theatre", "One page with dates and a ticket link.", 10, 9, 55);

// A short conversation on the bakery contract; the last message is left unread for the agency.
const { thread } = await call(ctx.leo, "POST", "/api/pool/threads", { specId: spec.id, message: "Hi Hana, I've started on the logo lockup. Do you have the current menu as a file?" });
await call(ctx.agency, "POST", `/api/pool/threads/${thread.id}/messages`, { body: "Yes, I'll send the menu PDF today. Warm colours, please." });
await call(ctx.leo, "POST", `/api/pool/threads/${thread.id}/messages`, { body: "Great. Expect two palette options on Thursday." });

// Video 2: three forwarded marketplace notifications in the agency's Unified Inbox (as the mail provider would post them).
const { address } = await call(ctx.agency, "GET", "/api/inbox/address");
const inbound = [
  ["Upwork <donotreply@upwork.com>", "New message from Dana R. (client)", "Hi! Are you available to start Monday on the analytics dashboard? Budget is flexible for the right team."],
  ["Fiverr <noreply@fiverr.com>", "You received a new message from sam_cafe", "Could you add a delivery-time badge to the menu page? Happy to extend the order by two days."],
  ["Freelancer <no-reply@freelancer.com>", "New message regarding your bid", "Thanks for the bid on the landing page project. Can you share two similar sites you've built?"],
];
for (const [i, [from, subject, text]] of inbound.entries()) {
  const res = await fetch(`${API}/api/inbox/inbound`, { method: "POST", headers: { "content-type": "application/json", Authorization: `Bearer ${HOOK}` },
    body: JSON.stringify({ To: address, From: from, Subject: subject, TextBody: text, MessageID: `<demo-${i}-${Date.now()}@demo.example.test>` }) });
  if (res.status >= 400) throw new Error(`inbound ${from}: ${res.status} ${await res.text()} (is INBOUND_EMAIL_PLATFORMS=upwork,fiverr,freelancer.com set?)`);
}

// The demo agency's own books (invented clients), so Mission Control has a real history to chart. Entered through the
// Money page; these are records in this demo workspace only.
const page = await ctx.agency.newPage();
await page.goto("/dashboard/money/transactions", { waitUntil: "networkidle" });
const monthsAgo = (n) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - n); if (!n) return inDays(0); d.setDate(12); return d.toISOString().slice(0, 10); };
const books = [["income", 3200, 4, "Bluebird Cafe"], ["income", 4100, 3, "Northwind Fitness"], ["income", 3800, 2, "Bluebird Cafe"],
  ["income", 5200, 1, "Cedar & Co"], ["income", 2600, 0, "Northwind Fitness"], ["expense", 900, 1, "Design tools"], ["expense", 825, 0, "Leo Chen"]];
for (const [type, amount, ago, party] of books) {
  await page.getByRole("button", { name: type === "income" ? /Record income|Income received/ : /Record expense|^Expense$/ }).first().click();
  await page.fill("#t-amt", String(amount)); await page.fill("#t-date", monthsAgo(ago)); await page.fill("#t-party", party);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.locator("#t-amt").waitFor({ state: "detached" });
}
await page.waitForTimeout(2000);   // saves are debounced; let the last record reach the server
// Scout skips every run until it knows what to look for.
await page.goto("/dashboard/agents", { waitUntil: "networkidle" });
await page.getByPlaceholder(/Your skills/).fill("react, next.js, figma");
await page.getByRole("button", { name: "Save", exact: true }).click();
await page.waitForTimeout(3000);   // let the workspace save reach the server
await page.close();

await browser.close();
console.log(`
Demo data ready (synthetic; password for every account: ${PW})
  Agency      ${accounts.agency.email}   Harbor Digital: contracts and a conversation with Leo, 3 forwarded inbox messages, the default Agent Fleet (5 starter agents)
  Freelancer  ${accounts.maya.email}  Maya Lopez: clean account for the first-sale recording
  Freelancer  ${accounts.leo.email}    Leo Chen: bakery contract, one paid job, one awaiting review, one open bid
`);
