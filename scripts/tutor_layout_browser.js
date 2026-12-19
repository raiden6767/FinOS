// On a disposable FinOS instance: node scripts/tutor_layout_browser.js [baseUrl]
// Requires playwright and its Chromium, or set CHROMIUM_EXECUTABLE. Uses synthetic accounts and replies.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const base = process.argv[2] || "http://127.0.0.1:5000";
const reply = Array.from({ length: 35 }, (_, i) => `Paragraph ${i + 1}. A simulated order may fill at a price different from its last quote.`).join("\n\n");

async function settle(page) {
  await page.evaluate(() => new Promise(resolve =>
    requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(resolve, 100)))));
}

async function wheel(page, target, dy) {
  const box = await target.boundingBox();
  assert.ok(box && box.height > 0 && box.width > 0, "wheel target must be visible");
  const y = Math.max(2, Math.min(box.y + box.height / 2, page.viewportSize().height - 2));
  await page.mouse.move(box.x + box.width / 2, y);
  await page.mouse.wheel(0, dy);
  await settle(page);
}

async function swipe(page, target) {
  const box = await target.boundingBox();
  const client = await page.context().newCDPSession(page);
  try {
    const x = Math.round(box.x + box.width / 2), y = Math.round(box.y + box.height * .72);
    const touch = (type, touchPoints) => client.send("Input.dispatchTouchEvent", { type, touchPoints });
    await touch("touchStart", [{ x, y }]);
    for (let i = 1; i <= 6; i++) await touch("touchMove", [{ x, y: y - i * Math.min(20, box.height / 12) }]);
    await touch("touchEnd", []);
  } finally {
    await client.detach();
  }
  await settle(page);
}

async function account(page, width) {
  await page.goto(new URL("/register", base).href);
  await page.locator("input[name=username]").fill(`layout${width}${Date.now().toString(36)}`);
  await page.locator("input[name=password]").fill("disposable-browser-test-password");
  await page.locator("form").filter({ has: page.locator("input[name=password]") }).locator("button").first().click();
  await page.waitForURL(url => url.pathname !== "/register");
  await page.goto(new URL("/learn/orders", base).href);
}

async function verify(browser, viewport, mobile) {
  const page = await browser.newPage({ viewport, isMobile: mobile, hasTouch: mobile, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", e => errors.push(String(e)));
  try {
    await account(page, viewport.width);
    const toggle = page.getByRole("button", { name: "Ask the AI tutor", exact: true });
    await toggle.click();
    const dock = page.locator("#coach");
    await dock.waitFor();
    await settle(page);
    const log = dock.locator(".coach-log");
    const y = () => page.evaluate(() => window.scrollY);
    const initial = await y();
    assert.ok(await page.evaluate(() => document.documentElement.scrollHeight > innerHeight + 150), "the background must be scrollable");
    await wheel(page, dock.locator(".coach-form textarea"), 440);
    assert.equal(await y(), initial, "scrolling over the composer must not move the page");
    await wheel(page, dock.locator("header"), 440);
    assert.equal(await y(), initial, "scrolling over the toolbar must not move the page");
    await wheel(page, log, 440);
    assert.equal(await y(), initial, "a short conversation must not scroll the page");

    await page.route("**/tutor/chat", route => route.fulfill({ json: { answer: reply } }));
    const input = dock.locator('[name="message"]');
    await input.fill("Explain a market order");
    await dock.getByRole("button", { name: "Send", exact: true }).click();
    await dock.getByText("Paragraph 35.", { exact: false }).waitFor();
    assert.ok(await log.evaluate(e => e.scrollHeight > e.clientHeight + 200), "long answers need an independent scrollbar");
    await log.evaluate(e => e.scrollTop = 0);
    if (mobile) await swipe(page, log);
    else await wheel(page, log, 210);
    assert.ok(await log.evaluate(e => e.scrollTop > 0), "the transcript must scroll");
    assert.equal(await y(), initial, "scrolling a long reply must not move the page");
    await log.evaluate(e => e.scrollTop = e.scrollHeight);
    await wheel(page, log, 500);
    assert.equal(await y(), initial, "reaching the end of a reply must not move the page");

    let resumeReply, requestStarted;
    const pending = new Promise(resolve => { resumeReply = resolve; });
    const requested = new Promise(resolve => { requestStarted = resolve; });
    await page.route("**/tutor/chat", async route => {
      requestStarted();
      await pending;
      await route.fulfill({ json: { answer: "Delayed follow-up answer." } });
    }, { times: 1 });
    await input.fill("Follow-up question");
    await dock.getByRole("button", { name: "Send", exact: true }).click();
    await requested;
    await log.evaluate(e => { e.scrollTop = 0; });
    resumeReply();
    await dock.locator(".coach-log .tutor").filter({ hasText: "Delayed follow-up answer." }).waitFor();
    assert.ok(await log.evaluate(e => e.scrollTop < 16), "a new reply must not interrupt someone reading older messages");

    await dock.getByRole("button", { name: "Full screen", exact: true }).click();
    await settle(page);
    const wide = await dock.boundingBox();
    assert.ok(wide.x >= -1 && wide.x + wide.width <= viewport.width + 1, "full-screen tutor fits horizontally");
    if (mobile) {
      // A short visual viewport approximates a landscape phone or a raised keyboard.
      await page.setViewportSize({ width: viewport.width, height: 320 });
      await input.fill("A longer draft\n".repeat(8));
      const data = Buffer.from("synthetic attachment");
      await dock.locator('input[type="file"]').setInputFiles([1,2,3].map(n =>
        ({ name: `attachment-${n}-${"long-filename-".repeat(5)}.txt`, mimeType: "text/plain", buffer: data })));
      const send = dock.getByRole("button", { name: "Send", exact: true });
      await send.scrollIntoViewIfNeeded();
      const box = await send.boundingBox();
      assert.ok(box.y >= 0 && box.y + box.height <= 321, "the composer remains reachable in a short viewport");
      assert.ok(await dock.evaluate(e => e.scrollWidth <= e.clientWidth + 1), "the dialog must not overflow horizontally");
    }
    const beforeClose = await y();
    await dock.getByRole("button", { name: "Close", exact: true }).click();
    await dock.waitFor({ state: "hidden" });
    await page.evaluate(top => window.scrollTo(0, top), beforeClose === 0 ? 160 : 0);
    await settle(page);
    assert.notEqual(await y(), beforeClose, "closing the tutor restores page scrolling");
    await page.setViewportSize(viewport);
    await page.goto(new URL("/agent", base).href);
    await page.locator('[data-tour="portfolio"]').click();
    await page.waitForURL(url => url.pathname === "/portfolio");
    const guide = page.locator(".coach-step");
    await guide.getByRole("button", { name: "Ask tutor", exact: true }).click();
    const guideInput = guide.locator('#step-chat [name="message"]');
    await guideInput.fill("What should I compare here?");
    await page.route("**/tutor/guide-chat", route => route.fulfill({ json: { answer: reply } }));
    await guide.locator("#step-chat").getByRole("button", { name: "Send", exact: true }).click();
    await guide.getByText("Paragraph 35.", { exact: false }).waitFor();
    const guideLog = guide.locator("#step-chat ol");
    await guideLog.evaluate(e => e.scrollTop = 0);
    // Force room to scroll both ways even when this learner's portfolio is empty.
    await page.evaluate(() => {
      const spacer = document.createElement("div");
      spacer.style.minHeight = "1200px";
      document.querySelector("main").append(spacer);
      window.scrollTo(0, 180);
    });
    await settle(page);
    const guideY = await y();
    await wheel(page, guideLog, 150);
    assert.ok(await guideLog.evaluate(e => e.scrollTop > 0), "a guide answer scrolls independently");
    await wheel(page, guideInput, 400);
    assert.equal(await y(), guideY, "scrolling on the guide composer must not move the background");
    await wheel(page, guide.getByRole("heading"), -400);
    assert.equal(await y(), guideY, "scrolling on guide controls must not move the background");
    await guide.getByRole("button", { name: "End", exact: true }).click();
    assert.deepEqual(errors, []);
    console.log(`Tutor layout and scroll passed at ${viewport.width}×${viewport.height}${mobile ? " (touch + short viewport)" : ""}`);
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
  try {
    await verify(browser, { width: 1440, height: 900 }, false);
    await verify(browser, { width: 390, height: 844 }, true);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
