// Seeds the simulated crypto investment pools for the live demonstration (docs/crypto-pools.md): the platform owner as
// pool operator, a compliance officer for the second-person approvals, and three verified investors with simulated
// USDC. It then gives the pools a short, plausible history so the screens aren't empty: deposits, one allocation repaid
// with income, one still outstanding, and a "November 2026" payout declared and approved.
// Run it ONLY against the local credential-free stack of docs/client-demo-recordings.md (scripts/qa/local-api.py on a
// throwaway loopback MongoDB, SIMULATED_MODULES=all, OWNER_EMAILS=owner@example.test). It refuses any other server.
// Plain HTTP through the website's /api proxy, which signs requests for the API, so no browser is needed. Every name,
// email and wallet address is invented, and *.example.test addresses can't receive mail. Nothing real moves: the pools,
// the bank and the USDC balance are all simulated.
//   BASE=http://localhost:3100 API=http://127.0.0.1:8010 node scripts/qa/crypto-pools-seed.mjs

const BASE = (process.env.BASE || "http://localhost:3100").replace(/\/+$/, "");
const API = (process.env.API || "http://127.0.0.1:8010").replace(/\/+$/, "");
const PW = process.env.DEMO_PASSWORD || "Demo-Synthetic-Pass-2026";
const OWNER = process.env.OWNER_EMAIL || "owner@example.test";
for (const url of [BASE, API]) {
  if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error(`Refusing to seed a non-local server: ${url}`);
}
const health = await (await fetch(`${API}/health`)).json();
if (health.environment !== "test") throw new Error("Refusing to seed: the API is not the local test runner.");

const EARLY = "early_pay_usdc";
const MARKET = "marketplace_usdc";
const usd = (dollars) => Math.round(dollars * 100);
const key = () => `seed-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

async function call(token, method, path, body) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { "content-type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (res.status >= 400) {
    const err = new Error(`${method} ${path}: ${res.status} ${JSON.stringify(data).slice(0, 300)}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// ---------------------------------------------------------------------------------------------------------- accounts
const versions = await call(null, "GET", "/api/legal/versions");
const acceptedTerms = { terms: versions.terms, privacy: versions.privacy };
const people = {
  owner: { name: "Olga Owner", email: OWNER, role: "admin", company: "Autopilot Demo Operator" },
  officer: { name: "Carla Reyes", email: "carla.compliance@demo.example.test", role: "admin", company: "Autopilot Compliance" },
  ava: { name: "Ava Thompson", email: "ava.investor@demo.example.test", role: "investor" },
  ben: { name: "Ben Okafor", email: "ben.investor@demo.example.test", role: "investor" },
  iris: { name: "Iris Novak", email: "iris.investor@demo.example.test", role: "investor" },
};

async function account(u) {
  try {
    const res = await call(null, "POST", "/api/auth/signup", {
      name: u.name, email: u.email, password: PW, role: u.role, company: u.company ?? "", acceptedTerms });
    if (res?.token) return res.token;
  } catch (e) {
    if (e.status !== 409) throw e; // already there from an earlier run: sign in instead
  }
  const res = await call(null, "POST", "/api/auth/login", { email: u.email, password: PW });
  if (!res?.token) throw new Error(`No session token for ${u.email}`);
  return res.token;
}

const t = {};
for (const [k, u] of Object.entries(people)) t[k] = await account(u);
const idOf = async (token) => (await call(token, "GET", "/api/auth/me")).user.id;
const me = await call(t.owner, "GET", "/api/auth/me");
if (!me.user.owner) throw new Error(`${OWNER} is not a platform owner: start the API with OWNER_EMAILS=${OWNER}.`);

const before = await call(t.owner, "GET", "/api/crypto-pools/admin/overview");
if (before.pools.some((p) => p.investors > 0 || p.allocations.length > 0)) {
  console.log("The pools already have history: nothing seeded. To start over, restart the API with a new MONGODB_DB.");
  printAccounts();
  process.exit(0);
}

await call(t.owner, "POST", `/api/compliance/staff/${await idOf(t.officer)}`, { roles: ["compliance_officer"] });

async function verifyInvestor(token, legalName) {
  await call(token, "POST", "/api/capital/verification", {
    legalName, country: "US", roles: ["investor"], investorBasis: "net_worth", accredited: true, riskAcknowledged: true });
  try {
    await call(t.owner, "POST", `/api/capital/admin/verifications/${await idOf(token)}`, { approve: true });
  } catch (e) {
    if (!/no pending/i.test(e.message)) throw e; // the simulated check may already be complete
  }
}

async function fundUsdc(token, holder, cents) {
  const acct = await call(token, "POST", "/api/banking/accounts", {
    holder, routing: "021000021", accountNumber: "000123456789", kind: "checking" });
  if (acct.status !== "verified") await call(token, "POST", `/api/banking/accounts/${acct.id}/verify`, { amounts: acct.simulatedDeposits });
  await call(token, "POST", "/api/banking/transfers", { kind: "deposit", amountCents: cents, idempotencyKey: key(), bankAccountId: acct.id });
  await call(token, "POST", "/api/banking/transfers", { kind: "to_usdc", amountCents: cents, idempotencyKey: key() });
}

for (const k of ["ava", "ben", "iris"]) await verifyInvestor(t[k], people[k].name);
await fundUsdc(t.ava, people.ava.name, usd(12_000));
await fundUsdc(t.ben, people.ben.name, usd(10_000));
await fundUsdc(t.iris, people.iris.name, usd(5_000));
// Iris links a self-custody wallet for the live "deposit from a linked wallet" step (synthetic address, never contacted).
await call(t.iris, "POST", "/api/banking/crypto/addresses", {
  label: "Iris's Base wallet", address: `0x${"de30".repeat(10)}`, source: "manual" });

// ------------------------------------------------------------------------------------------------------ pool history
const deposit = (token, pool, cents) => call(token, "POST", `/api/crypto-pools/${pool}/deposits`, {
  amountCents: cents, source: "usdc_balance", walletId: null, acceptTerms: true, idempotencyKey: key() });
const deploy = (pool, cents, program, note) => call(t.owner, "POST", `/api/crypto-pools/admin/${pool}/allocations`, {
  amountCents: cents, program, note });

await deposit(t.ava, EARLY, usd(10_000));
await deposit(t.ben, EARLY, usd(6_000));
await call(t.ben, "PUT", `/api/crypto-pools/${EARLY}/preference`, { payoutPreference: "reinvest" });

// Batch 1 of early payments went out and came back with 240 USDC of income; batch 2 is still outstanding.
const batch1 = await deploy(EARLY, usd(8_000), "early_payments", "Early payments on approved invoices, batch 1");
await call(t.owner, "POST", `/api/crypto-pools/admin/allocations/${batch1.id}/settle`, {
  returnedCents: usd(8_240), note: "Batch 1 repaid in full with fees" });
await deploy(EARLY, usd(9_000), "early_payments", "Early payments on approved invoices, batch 2");

// The November payout: the operator declares it from realised income, the compliance officer approves it.
const payout = await call(t.owner, "POST", `/api/crypto-pools/admin/${EARLY}/payouts`, {
  amountCents: usd(150), period: "November 2026", note: "From batch 1 income" });
const decision = await call(t.officer, "POST", `/api/compliance/approvals/${payout.approvalId}/decision`, {
  approve: true, note: "Within realised income; allocations checked." });
if (decision.status !== "executed") throw new Error(`The November payout wasn't paid: ${JSON.stringify(decision).slice(0, 200)}`);

// The marketplace pool: smaller, with a 72-hour withdrawal notice and most of its cash deployed.
await deposit(t.ben, MARKET, usd(2_500));
await deposit(t.ava, MARKET, usd(1_500));
await deploy(MARKET, usd(2_500), "platform_index", "Platform index allocation, December");

// ------------------------------------------------------------------------------------------------------------ report
const after = await call(t.owner, "GET", "/api/crypto-pools/admin/overview");
const failing = after.checks.filter((c) => !c.ok);
if (failing.length) throw new Error(`Ledger checks failing after the seed: ${JSON.stringify(failing)}`);
console.log("Crypto pools seeded (simulated). Ledger checks all pass.\n");
for (const p of after.pools) {
  const f = (c) => (c / 100).toLocaleString("en-US", { minimumFractionDigits: 2 });
  console.log(`${p.name}: value ${f(p.navCents)} USDC, liquid ${f(p.liquidCents)}, deployed ${f(p.deployedCents)}, `
    + `realised income ${f(p.incomeCents)}, undistributed ${f(p.undistributedCents)}, ${p.investors} investors`);
}
printAccounts();

function printAccounts() {
  console.log(`\nPassword for every account: ${PW}`);
  console.log(`  ${OWNER.padEnd(38)} operator (platform owner): /dashboard/crypto-pools`);
  console.log(`  ${people.officer.email.padEnd(38)} compliance officer: /dashboard/compliance`);
  console.log(`  ${people.ava.email.padEnd(38)} investor, both pools: /investor/pools`);
  console.log(`  ${people.ben.email.padEnd(38)} investor, both pools, reinvests payouts`);
  console.log(`  ${people.iris.email.padEnd(38)} investor, no position yet; 5,000 USDC and a linked wallet`);
}
