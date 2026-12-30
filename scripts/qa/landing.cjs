const assert = require("node:assert/strict");
const { chromium, webkit } = require("playwright");
const baseURL = "http://127.0.0.1:3187",
  out = process.env.QA_OUT;
const sizes = [320, 360, 375, 390, 414, 430, 768, 1024, 1440, 1920];
async function run(engine) {
  const browser = engine === "chrome" ? await chromium.launch({ channel: "chrome" }) : await webkit.launch();
  try {
    const ctx = await browser.newContext({
      baseURL,
      colorScheme: "light",
      reducedMotion: "reduce",
      hasTouch: engine === "webkit",
      isMobile: engine === "webkit",
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on("requestfailed", (req) => console.log("Failed request", req.url().slice(0, 180), req.failure()));
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => {
      if (m.type() === "error") errors.push(m.text().slice(0, 170));
    });
    await ctx.route("**/*", (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== baseURL) return route.abort();
      if (url.pathname.startsWith("/api/")) {
        errors.push("Public API " + url.pathname);
        return route.abort();
      }
      return route.continue();
    });
    const snap = async (name, fullPage = false) => {
      if (out)
        await page.screenshot({
          path: out + "/" + engine + "-" + name + ".png",
          fullPage,
          animations: "disabled",
        });
    };
    const btn = (name) => page.getByRole("button", { name, exact: true });
    const check = async (note) => {
      const broken = await page.evaluate(() => {
        const bad = [];
        const form = document.querySelector(".ag-stage form");
        if (document.documentElement.scrollWidth > innerWidth + 1) bad.push("page overflow");
        if (form && form.scrollWidth > form.clientWidth + 1) bad.push("skill field overflow");
        for (const el of document.querySelectorAll(
          ".ag-home :is(button,a,summary,input,textarea,select,h1,h2,h3)",
        )) {
          let r = el.getBoundingClientRect();
          if (!r.width || !r.height || el.closest("nav.ag-expanded")) continue;
          if (r.left < -1 || r.right > innerWidth + 1 || (el.matches("button,a,summary") && r.height < 43))
            bad.push(el.textContent.trim().slice(0, 30) + " " + Math.round(r.width) + "x" + Math.round(r.height));
        }
        const cards = [...document.querySelectorAll(".ag-scope button,.ag-orbit .ag-core")].map((el) =>
          el.getBoundingClientRect(),
        );
        if (
          cards.some((r, i) =>
            cards
              .slice(i + 1)
              .some(
                (t) =>
                  Math.min(r.right, t.right) > Math.max(r.left, t.left) &&
                  Math.min(r.bottom, t.bottom) > Math.max(r.top, t.top),
              ),
          )
        )
          bad.push("radar overlap " + JSON.stringify(cards));
        return bad;
      });
      if (broken.length) errors.push(note + ": " + broken.join(","));
    };
    await page.goto("/");
    await page.locator(".ag-hub").waitFor();
    for (const id of ["radar", "workforce", "demo", "cards", "debit-email", "final-email"]) {
      assert.equal(await page.locator("#" + id).count(), 1, id);
    }
    await page.evaluate(() => document.fonts.ready);
    for (const width of sizes) {
      await page.setViewportSize({ width, height: width > 900 ? 900 : 844 });
      await page.waitForTimeout(310);
      await check(width);
      if ([390, 1440].includes(width)) {
        await snap("after-" + width, true);
        await snap("hero-" + width);
        await btn("Toggle theme").click();
        await page.locator("html.dark").waitFor();
        await check(width + " dark");
        await snap("dark-" + width);
        await btn("Toggle theme").click();
        await page.locator("html:not(.dark)").waitFor();
      }
    }
    // Test the largest rotated bounds of the radar, including in mobile WebKit.
    await page.emulateMedia({ reducedMotion: "no-preference" });
    await page.setViewportSize({ width: 320, height: 730 });
    await page.locator(".ag-sweep").evaluate((el) => {
      const rotation = el.getAnimations()[0];
      if (rotation) {
        rotation.pause();
        rotation.currentTime = Number(rotation.effect.getTiming().duration) / 8;
      }
    });
    await page.waitForTimeout(150);
    await check("320 with motion");
    await page.emulateMedia({ reducedMotion: "reduce" });
    console.log(engine, "layouts", errors);
    await page.setViewportSize({ width: 375, height: 812 });
    await btn("Menu").click();
    await page.locator("#ag-nav").getByText("AI agents").click();
    await page.waitForURL("**/#agents");
    await btn("Menu").click();
    await page.keyboard.press("Escape");
    assert.equal(await btn("Menu").getAttribute("aria-expanded"), "false");
    for (const name of ["Writer", "Applier", "Closer", "Account Keeper", "Scout"]) {
      await btn(name).click();
      assert.equal(await page.locator(".ag-agent-copy h3").innerText(), name);
      await check(name);
    }
    for (const name of ["Gig Radar", "Proposals", "Contracts", "Earnings", "Job Radar"]) {
      await btn(name).click();
      assert.equal(await page.locator(".ag-panel h3").innerText(), name);
      await check(name);
    }
    await btn("Save").click();
    await btn("Saved").click();
    await page.locator(".ag-intro a").last().click();
    await page.waitForURL("**/#how-it-works");
    // Chromium rechecks the favicon after a fragment change, even with a loaded page.
    await page.waitForTimeout(650);
    await page.waitForLoadState("networkidle");
    await ctx.setOffline(true);
    await btn("Shopify").click();
    await page.locator(".ag-match").nth(1).click();
    const editor = page.getByRole("textbox", { name: "Example proposal" });
    await page.getByRole("combobox").selectOption("Friendly");
    await page.waitForFunction(() => document.querySelector(".ag-editor textarea")?.value.startsWith("Hi there!"));
    await editor.fill("My own edit");
    page.once("dialog", (d) => d.dismiss());
    await btn("Regenerate").click();
    assert.equal(await editor.inputValue(), "My own edit");
    page.once("dialog", (d) => d.accept());
    await btn("Regenerate").click();
    await page.waitForFunction(() =>
      document.querySelector(".ag-editor textarea")?.value.toLowerCase().includes("shopify"),
    );
    await btn("Copy").click();
    await page
      .locator(".ag-editor [role=status]")
      .filter({ hasText: /copied|selected/i })
      .waitFor();
    await check("editor");
    await btn("Back to matches").click();
    await btn("Restart demo").click();
    await page.getByLabel("Enter a skill").fill("Accessibility");
    await btn("Scan").click();
    await page.locator(".ag-match").first().waitFor();
    await btn("Restart demo").click();
    await ctx.setOffline(false);
    await page.locator(".ag-float0").click();
    await editor.waitFor();
    await check("hero to draft");
    for (const q of await page.locator("summary").all()) {
      await q.click();
      assert.equal(await q.evaluate((el) => el.parentNode.open), true);
    }
    await page.locator(".ag-help").click();
    await page.getByRole("dialog", { name: "AutoBot AI Assistant" }).waitFor();
    await btn("Close assistant").click();
    const targets = await page
      .locator(".ag-home a")
      .evaluateAll((links) => [...new Set(links.map((a) => a.getAttribute("href")))]);
    for (const path of targets) {
      if (path.startsWith("#")) assert(await page.locator(path).count(), path);
      else {
        assert(path.startsWith("/"));
        const res = await ctx.request.get(path, { maxRedirects: 0 });
        assert(res.status() < 400, path + " " + res.status());
      }
    }
    await page.locator("[data-cta=credit-quiz-open]").click();
    await page.locator("#cards").getByRole("button", { name: "Back", exact: true }).click();
    await page.locator(".ag-intro a").first().click();
    await page.waitForURL("**/signup");
    console.log(engine, "targets", targets, "errors", errors);
    assert.equal(errors.length, 0);
  } finally {
    await browser.close();
  }
}
(async () => {
  for (const engine of process.env.QA_BROWSER ? [process.env.QA_BROWSER] : ["chrome", "webkit"]) await run(engine);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
