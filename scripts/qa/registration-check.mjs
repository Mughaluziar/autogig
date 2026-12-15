// Registration and sign-in with EMAIL_VERIFICATION_REQUIRED=false, through the website: each role signs up, signs in
// again, stays unverified and is refused money changes. The new agency and freelancer then use the freelancer pool. Creates accounts named "QA Check" at qa-reg-*@example.com
// (a reserved domain): delete them afterwards if you run it against a live site.
//   BASE=https://... CHROME=... PLAYWRIGHT_MODULE=... node scripts/qa/registration-check.mjs
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const BASE = (process.env.BASE || "http://localhost:3100").replace(/\/+$/, "");
const PW = `Qa-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
const RUN = Date.now().toString(36);
let ok = 0, bad = 0;
const check = (n, c, d = "") => { c ? ok++ : bad++; console.log(`${c ? "PASS" : "FAIL"}  ${n}${c ? "" : "  -> " + String(d).slice(0, 220)}`); };
const browser = await chromium.launch({ executablePath: process.env.CHROME });

// A call made by the page itself, so it carries the session and CSRF cookies exactly as the website does.
const call = (page, method, path, body = {}) => page.evaluate(async ([method, path, body]) => {
  const csrf = document.cookie.match(/(?:^|; )autopilot_csrf=([^;]*)/)?.[1] ?? "";
  const res = await fetch(path, { method, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: method === "GET" ? undefined : JSON.stringify(body) });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}, [method, path, body]);
const pages = {};

for (const role of ["freelancer", "admin", "investor"]) {
  const email = `qa-reg-${role}-${RUN}@example.com`;
  const page = await (await browser.newContext({ baseURL: BASE })).newPage();
  try {
    await page.goto(`/signup/${role}`, { waitUntil: "networkidle" });
    check(`${role}: no "registration paused" notice`, (await page.getByTestId("email-unavailable").count()) === 0);
    for (const [id, value] of [["#first", "QA"], ["#last", "Check"], ["#name", "QA Check"], ["#email", email], ["#agency", "QA Check"], ["#rate", "40"], ["#skills", "React"], ["#password", PW], ["#confirm", PW]]) {
      if (await page.locator(`input${id}`).count()) await page.fill(id, value);
    }
    for (const select of await page.locator("form select").all()) await select.selectOption({ index: 1 }).catch(() => {});
    await page.getByRole("checkbox").first().check();
    await page.getByRole("button", { name: /^Sign up with Email$|Create account/ }).click();
    await page.waitForURL((u) => !/^\/(signup|verify-email)/.test(u.pathname), { timeout: 45000 });
    let me = await call(page, "GET", "/api/auth/me");
    check(`${role}: registered and signed in at once (${new URL(page.url()).pathname})`, me.status === 200, me.status);
    check(`${role}: address is stored as unverified`, me.body.user?.emailVerified === false && me.body.user?.verificationRequired === false, JSON.stringify(me.body.user));
    check(`${role}: no owner rights`, me.body.user?.owner === false);
    const money = await call(page, "POST", "/api/banking/accounts");
    check(`${role}: money changes are refused`, money.status === 403, `${money.status} ${JSON.stringify(money.body)}`);

    await page.context().clearCookies();
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: role === "admin" ? /Agency|Admin/ : new RegExp(role, "i") }).first().click();
    await page.fill("#email", email); await page.fill("#password", PW);
    await page.getByRole("button", { name: "Sign in with Email", exact: true }).click();
    await page.waitForURL((u) => !/^\/(login|verify-email)/.test(u.pathname), { timeout: 45000 });
    me = await call(page, "GET", "/api/auth/me");
    check(`${role}: signs in again`, me.status === 200, me.status);
    pages[role] = page;
  } catch (e) {
    check(`${role}: flow completed`, false, `${page.url()} ${e.message}`);
  }
}

try {
  const { admin: agency, freelancer } = pages, title = `QA Check spec ${RUN}`;
  const spec = await call(agency, "POST", "/api/pool/admin/specs", { title, summary: "Test only.", stack: ["React"], estHours: 5, deadline: "2099-01-01", maxRate: 50 });
  check("pool: unverified agency publishes a spec", spec.status === 200, `${spec.status} ${JSON.stringify(spec.body)}`);
  await freelancer.goto("/freelancer/specs", { waitUntil: "networkidle" });
  check("pool: freelancer sees it on the Specs page", await freelancer.getByText(title).filter({ visible: true }).first().isVisible().catch(() => false));
  const bid = await call(freelancer, "POST", `/api/pool/specs/${spec.body.id}/bid`, { hours: 5, rate: 40 });
  check("pool: freelancer submits a proposal", bid.status === 200, `${bid.status} ${JSON.stringify(bid.body)}`);
  const thread = await call(freelancer, "POST", "/api/pool/threads", { specId: spec.body.id, message: "Hello" });
  const reply = await call(agency, "POST", `/api/pool/threads/${thread.body.thread?.id}/messages`, { body: "Hi" });
  check("pool: both sides can message", thread.status === 200 && reply.status === 200, `${thread.status} ${reply.status}`);
  await agency.goto("/dashboard/pool", { waitUntil: "networkidle" });
  check("pool: agency sees its spec", await agency.getByText(title).filter({ visible: true }).first().isVisible().catch(() => false));
  const award = await call(agency, "POST", `/api/pool/admin/specs/${spec.body.id}/award`, { bidId: bid.body.id });
  check("pool: awarding is refused until the email is verified", award.status === 403, `${award.status} ${JSON.stringify(award.body)}`);
  const closed = await call(agency, "POST", `/api/pool/admin/specs/${spec.body.id}/close`);
  check("pool: agency can close the spec", closed.status === 200, `${closed.status} ${JSON.stringify(closed.body)}`);
} catch (e) { check("pool: flow completed", false, e.message); }

// Locally (no email sender) the server shows the code on the page, so verifying an existing account can be followed too.
const offered = await call(pages.freelancer, "GET", "/api/auth/providers");
if (offered.body.emailVerification?.delivery !== "off") try {
  const f = pages.freelancer;
  await f.goto("/freelancer", { waitUntil: "networkidle" });
  await f.getByTestId("verify-email-prompt").getByRole("link", { name: "Verify" }).click();
  const code = (await f.getByText(/^\d{6}$/).first().textContent({ timeout: 15000 })).trim();
  await f.getByRole("textbox").first().pressSequentially(code);
  await f.waitForURL((u) => !u.pathname.startsWith("/verify-email"), { timeout: 30000 });
  const me = await call(f, "GET", "/api/auth/me");
  check("verify: an existing account verifies itself and stays signed in", me.body.user?.emailVerified === true, JSON.stringify(me.body.user));
} catch (e) { check("verify: flow completed", false, `${pages.freelancer.url()} ${e.message}`); }

const p = await (await browser.newContext({ baseURL: BASE })).newPage();
await p.goto("/forgot-password", { waitUntil: "networkidle" }); await p.waitForTimeout(800);
// Only production without an email sender reports reset as unavailable; a local stack hands out a development link.
const off = (await call(p, "GET", "/api/auth/providers")).body.passwordReset === false;
check(`password reset notice ${off ? "shown: email is not set up" : "not shown: reset is available here"}`, (await p.getByTestId("email-unavailable").isVisible().catch(() => false)) === off);
await browser.close();
console.log(`${ok} passed, ${bad} failed (accounts: qa-reg-*-${RUN}@example.com)`);
process.exit(bad ? 1 : 0);
