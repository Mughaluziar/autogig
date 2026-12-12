// Read-only browser verification of the seeded simulated investor and operator journey.
// One Chromium process, one page at a time. Run after crypto-pools-seed.mjs.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const BASE = process.env.BASE || 'http://localhost:3100';
if (!/^http:\/\/(localhost|127\.0\.0\.1):\d+$/.test(BASE)) throw new Error('Local demo only');
const PW = process.env.DEMO_PASSWORD || 'Demo-Synthetic-Pass-2026';
const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--disable-dev-shm-usage', '--renderer-process-limit=4'] });
let passed = 0;
function check(label, ok, detail = '') {
  console.log(`${ok ? 'PASS' : 'FAIL'} ${label}${ok ? '' : `: ${detail.slice(0, 160)}`}`);
  if (!ok) process.exitCode = 1;
  else passed++;
}
async function role(email, kind, routes, viewport = { width: 1280, height: 860 }) {
  const ctx = await browser.newContext({ baseURL: BASE, viewport });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto('/login');
  if (kind === 'investor') await page.getByRole('button', { name: /^Investor$/ }).click();
  await page.fill('#email', email);
  await page.fill('#password', PW);
  await page.getByRole('button', { name: /^Sign in with Email$/ }).click();
  await page.waitForURL((u) => u.pathname !== '/login', { timeout: 20000 });
  for (const [path, expected] of routes) {
    await page.goto(path, { waitUntil: 'domcontentloaded' });
    await page.getByText(expected).first().waitFor({ timeout: 15000 });
    const body = (await page.innerText('body')).replace(/\s+/g, ' ');
    check(`${email} ${path}`, /simulat/i.test(body) && !/Application error|Something went wrong/i.test(body), body);
    check(`${email} ${path} fits`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  }
  check(`${email} browser errors`, errors.length === 0, errors.join(' | '));
  await ctx.close();
}
try {
  await role('owner@example.test', 'admin', [['/dashboard/crypto-pools', 'USDC Early-Payment Pool'], ['/dashboard/compliance', 'Compliance']]);
  await role('ava.investor@demo.example.test', 'investor', [['/investor/pools', 'USDC Early-Payment Pool'], ['/investor/pools/early_pay_usdc', 'USDC Early-Payment Pool'], ['/investor/pools/marketplace_usdc', 'USDC Marketplace Pool']]);
  await role('iris.investor@demo.example.test', 'investor', [['/investor/pools', 'USDC Early-Payment Pool'], ['/investor/pools/early_pay_usdc', 'USDC Early-Payment Pool']], { width: 390, height: 844 });
  await role('carla.compliance@demo.example.test', 'admin', [['/dashboard/compliance', 'Compliance']]);
} finally { await browser.close(); }
console.log(`${passed} checks passed`);
