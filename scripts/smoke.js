// Browser smoke test: node scripts/smoke.js [baseUrl]. Needs `playwright`; set AXE=/path/to/axe.min.js to also scan accessibility.
const { chromium } = require("playwright");
const fs = require("fs");
const base = process.argv[2] || "http://127.0.0.1:5000";
const PAGES = ["/overview", "/markets", "/markets/AAPL", "/portfolio", "/options?symbol=AAPL", "/shorts", "/funding", "/analytics",
  "/alerts", "/leaderboard", "/learn/", "/learn/orders", "/learn/glossary", "/goals/", "/settings", "/ipo", "/labs/", "/journal/", "/replay", "/charts"];
let failed = 0;
const check = (ok, what) => { if (!ok) { failed++; console.log("FAIL", what); } else console.log("ok  ", what); };
(async () => {
  const browser = await chromium.launch();
  for (const [name, width] of [["desktop", 1300], ["mobile", 390]]) {
    const page = await (await browser.newContext({ viewport: { width, height: 850 }, bypassCSP: !!process.env.AXE })).newPage();
    const errors = [];
    page.on("console", m => m.type() === "error" && errors.push(m.text().slice(0, 100)));
    page.on("pageerror", e => errors.push(e.message));
    await page.goto(base + "/register");
    await page.fill("[name=username]", `smoke${name}${Date.now() % 1e6}`);
    await page.fill("[name=password]", "secure-dummy-pass");
    await page.getByRole("button", {name: "Create account", exact: true}).click();
    await page.goto(base + "/markets");
    check(await page.locator("#tour").isVisible(), `${name} first-run tour shows`);
    await page.click("[data-tour-skip]");
    for (const path of PAGES) {
      const response = await page.goto(base + path);
      await page.waitForTimeout(250);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      check(response.status() === 200 && over <= 0, `${name} ${path} renders without horizontal overflow`);
      if (process.env.AXE && fs.existsSync(process.env.AXE)) {
        await page.addScriptTag({ content: fs.readFileSync(process.env.AXE, "utf8") });
        const v = (await page.evaluate(() => axe.run())).violations;
        check(v.length === 0, `${name} ${path} axe ${v.map(x => x.id + ":" + x.nodes.length).join(",")}`);
      }
    }
    await page.goto(base + "/markets");
    const before = await page.locator(".session-top").first().innerText();
    await page.click(".session-card button");
    await page.waitForLoadState();
    check((await page.locator(".session-top").first().innerText()) !== before, `${name} Advance market moves the session`);
    await page.click("[data-help-open]");
    check(await page.locator("#help-panel").isVisible(), `${name} Help drawer opens`);
    await page.keyboard.press("Escape");
    await page.locator("#help-panel").waitFor({state: "hidden"});
    check(!(await page.locator("#help-panel").isVisible()), `${name} Help drawer closes with Escape`);
    await page.goto(base + "/overview");
    check((await page.locator("[class*=heat] a, [class*=heat] [data-live]").count()) > 0 || (await page.locator("text=Heatmap").count()) > 0, `${name} heatmap present`);
    check(errors.length === 0, `${name} no console errors ${errors.join("|")}`);
  }
  await browser.close();
  process.exit(failed ? 1 : 0);
})();
