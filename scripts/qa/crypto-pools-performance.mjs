// Adds an idempotent loss and break-even history to the local simulated marketplace pool.
// Run after crypto-pools-seed.mjs. No provider or chain is contacted.
const BASE = (process.env.BASE || 'http://localhost:3100').replace(/\/+$/, '');
const API = (process.env.API || 'http://127.0.0.1:8010').replace(/\/+$/, '');
for (const url of [BASE, API]) if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(url)) throw new Error(`Local stack only: ${url}`);
const health = await (await fetch(`${API}/health`)).json();
if (health.environment !== 'test') throw new Error('Local test runner required');
const email = process.env.OWNER_EMAIL || 'owner@example.test';
const password = process.env.DEMO_PASSWORD || 'Demo-Synthetic-Pass-2026';
async function call(token, method, path, body) {
  const res = await fetch(`${BASE}${path}`, { method, headers: { 'content-type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(`${method} ${path}: ${res.status} ${JSON.stringify(data).slice(0, 200)}`);
  return data;
}
const token = (await call(null, 'POST', '/api/auth/login', { email, password, role: 'admin' })).token;
if (!token) throw new Error('Owner login did not return a token');
const slug = 'marketplace_usdc';
const scenarios = [
  { note: 'Demo performance: project-funded loss', deployed: 50000, returned: 40000 },
  { note: 'Demo performance: principal repaid at break-even', deployed: 10000, returned: 10000 },
];
for (const scenario of scenarios) {
  const view = await call(token, 'GET', '/api/crypto-pools/admin/overview');
  const pool = view.pools.find((p) => p.slug === slug);
  if (!pool) throw new Error('Marketplace pool missing; run crypto-pools-seed.mjs first');
  if (pool.allocations.some((a) => a.note === scenario.note)) continue;
  const allocation = await call(token, 'POST', `/api/crypto-pools/admin/${slug}/allocations`, { amountCents: scenario.deployed, program: 'project_funding', note: scenario.note });
  await call(token, 'POST', `/api/crypto-pools/admin/allocations/${allocation.id}/settle`, { returnedCents: scenario.returned, note: scenario.note });
}
const after = await call(token, 'GET', '/api/crypto-pools/admin/overview');
const failed = after.checks.filter((c) => !c.ok);
if (failed.length) throw new Error(`Pool ledger checks failed: ${JSON.stringify(failed)}`);
const pool = after.pools.find((p) => p.slug === slug);
console.log(`PASS: marketplace scenarios recorded in simulation; NAV ${(pool.navCents / 100).toFixed(2)} USDC, liquid ${(pool.liquidCents / 100).toFixed(2)} USDC, ledger checks balanced`);
