// Read-only crawl of a deployed site: every public page at phone, tablet and desktop widths. Reports HTTP errors,
// console errors, horizontal overflow, broken images, dead in-page anchors, broken links and placeholder content.
//   BASE=https://... CHROME=... PLAYWRIGHT_MODULE=... [SHOTS=dir] node scripts/qa/live-review.mjs
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const BASE = (process.env.BASE || "https://autogig-pi.vercel.app").replace(/\/+$/, "");
const SEEDS = ["/", "/about", "/services", "/pricing", "/contact", "/beta", "/portfolio", "/transparency", "/login", "/signup",
  "/signup/freelancer", "/forgot-password", "/legal/privacy", "/legal/terms", "/legal/ai-disclosure", "/checkout", "/no-such-page"];
const PLACEHOLDER = /[Ll]orem ipsum|555-0\d{3}|[Pp]laceholder\b|TODO|[Aa]uto[Pp]ilot-|Autopilot|\bundefined\b|\bNaN\b|\[object/;
const browser = await chromium.launch({ executablePath: process.env.CHROME });
const problems = [], links = new Map(), queue = [...SEEDS];
const add = (where, what) => problems.push(`${where}  ${what}`);
for (const [tag, width, height] of [["desktop", 1440, 900], ["tablet", 768, 1024], ["phone", 390, 844]]) {
  const ctx = await browser.newContext({ viewport: { width, height }, reducedMotion: "reduce" });
  const page = await ctx.newPage();
  let errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(`${m.text()} ${m.location().url || ""}`));
  for (let i = 0; i < queue.length && i < 40; i++) {
    const path = queue[i];
    errors = [];
    let res;
    const open = () => page.goto(BASE + path, { waitUntil: "networkidle", timeout: 60000 });
    try { res = await open().catch(async () => { await page.waitForTimeout(3000); errors = []; return open(); }); } catch (e) { add(`${tag} ${path}`, `did not load: ${e.message.slice(0, 80)}`); continue; }
    for (let y = 0; y < 30000; y += height) { await page.mouse.wheel(0, height); await page.waitForTimeout(40); if (await page.evaluate(() => innerHeight + scrollY >= document.body.scrollHeight)) break; }
    await page.waitForTimeout(500);
    const want404 = path === "/no-such-page";
    if (want404 ? res.status() !== 404 : res.status() >= 400) add(`${tag} ${path}`, `HTTP ${res.status()}`);
    const info = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth - innerWidth,
      images: [...document.images].filter((i) => i.complete && !i.naturalWidth).map((i) => i.src),
      hrefs: [...document.querySelectorAll("a[href]")].map((a) => a.getAttribute("href")),
      ids: [...document.querySelectorAll("[id]")].map((e) => e.id),
      text: document.body.innerText,
      unnamed: [...document.querySelectorAll("button,a[href]")].filter((e) => e.getClientRects().length && !(e.textContent.trim() || e.getAttribute("aria-label") || e.getAttribute("title") || e.labels?.length || e.querySelector("img[alt]:not([alt=''])"))).map((e) => e.outerHTML.slice(0, 110)),
    }));
    if (info.over > 0) add(`${tag} ${path}`, `scrolls sideways by ${info.over}px`);
    for (const src of info.images) add(`${tag} ${path}`, `broken image ${src}`);
    if (info.unnamed.length) add(`${tag} ${path}`, `control without an accessible name: ${info.unnamed[0]}`);
    const bad = PLACEHOLDER.exec(info.text);
    if (bad) add(`${tag} ${path}`, `suspicious text: …${info.text.slice(Math.max(0, bad.index - 40), bad.index + 40).replace(/\n/g, " ")}…`);
    for (const e of errors.filter((e) => !/ERR_NETWORK_CHANGED|fetch RSC payload/.test(e) && !(want404 && /404/.test(e))).slice(0, 3)) add(`${tag} ${path}`, `console: ${e.slice(0, 160)}`);
    for (const href of info.hrefs) {
      if (/^(mailto:|tel:|javascript:)/.test(href)) continue;
      const url = new URL(href, BASE + path);
      if (url.origin !== new URL(BASE).origin) { links.set(url.href, path); continue; }
      if (url.hash && url.pathname === path && !info.ids.includes(url.hash.slice(1))) add(`${tag} ${path}`, `dead anchor ${url.hash}`);
      links.set(url.origin + url.pathname, path);
      if (tag === "desktop" && !url.pathname.startsWith("/dashboard") && !url.pathname.startsWith("/api") && !queue.includes(url.pathname)) queue.push(url.pathname);
    }
    if (process.env.SHOTS && ["/", "/pricing", "/contact", "/legal/privacy", "/signup"].includes(path))
      await page.screenshot({ path: `${process.env.SHOTS}/${tag}${path.replace(/\//g, "_")}.png`, fullPage: path === "/" });
  }
  await ctx.close();
}
const req = await (await browser.newContext()).request;
for (const [href, from] of links) {
  const res = await req.get(href, { timeout: 30000, maxRedirects: 5 }).catch(() => null);
  if (!res || res.status() === 404 || res.status() >= 500) add(from, `broken link ${href} (${res ? res.status() : "no response"})`);
}
await browser.close();
console.log([...new Set(problems)].join("\n") || "no problems found");
console.log(`${queue.length} pages x 3 widths, ${links.size} links; ${new Set(problems).size} finding(s)`);
