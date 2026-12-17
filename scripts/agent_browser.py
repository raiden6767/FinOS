"""Optional desktop acceptance check. Run as python -m scripts.agent_browser with Playwright and Chromium."""

import shutil
from threading import Thread
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from tests.test_replay import ReplayTest


def check_spacing(page, host):
    """Check wrapped rows and the sidebar at laptop and desktop widths."""
    page.emulate_media(reduced_motion="reduce")
    for path, group in (
        ("/learn/tutor", ".action-row"),
        ("/learn/orders", ".action-row"),
        ("/markets/AAPL", "#chart-view"),
        ("/practice-hub", ".action-row"),
        ("/practice-hub/exam", "#exam-form"),
        ("/agent", ".agent-center .coach-actions"),
    ):
        page.goto(host + path)
        page.evaluate("document.fonts.ready")
        for width in (1024, 1440):
            page.set_viewport_size({"width": width, "height": 768})
            issues = page.evaluate(
                """selector => {
              const problems = [];
              const main = document.querySelector('main').getBoundingClientRect();
              if (document.documentElement.scrollWidth > innerWidth) problems.push('page overflow');
              for (const button of document.querySelectorAll('.side-assistance button')) {
                const r = button.getBoundingClientRect();
                if (r.right > main.left || r.bottom > innerHeight || r.top < 0)
                  problems.push('assistance outside sidebar');
              }
              if (!document.querySelector(selector)) problems.push('missing action row');
              for (const row of document.querySelectorAll(selector + ', .side-assistance')) {
                const items = [...row.querySelectorAll('button, .button')].filter(el => el.getClientRects().length);
                for (const [i, item] of items.entries()) {
                  const a = item.getBoundingClientRect();
                  for (const next of items.slice(i+1)) {
                    const b = next.getBoundingClientRect();
                    if (Math.max(a.left-b.right,b.left-a.right,a.top-b.bottom,b.top-a.bottom) < 8)
                      problems.push(item.innerText + ' too close to ' + next.innerText);
                  }
                }
              }
              return problems;
            }""",
                group,
            )
            assert not issues, (path, width, issues)
    page.emulate_media(reduced_motion="no-preference")


def check(host):
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.goto(host + "/register")
        page.request.post(host + "/demo", form={"csrf": page.locator("[name=csrf]").first.input_value()})
        check_spacing(page, host)

        def ask(message):
            page.locator("[data-coach-open]").click()
            page.locator(".coach-form textarea").fill(message)
            page.locator(".coach-form button[type=submit]").click()

        ask("Show me how a stop-loss order works.")
        page.get_by_text("Cash $9979.64", exact=False).wait_for()
        page.keyboard.press("Escape")
        ask("How do I use the historical replay feature?")
        page.get_by_text("Practice with a separate wallet", exact=False).wait_for()
        page.get_by_text("Start walkthrough", exact=True).click()
        page.wait_for_url("**/replay")
        for target in (
            "replay-pick",
            "replay-date",
            "replay-create",
            "replay-order",
            "replay-advance",
            "replay-results",
        ):
            page.locator("#" + target + ".coach-spot").wait_for()
            if target in ("replay-pick", "replay-date"):
                page.locator("[data-guide-next]").click()
            elif target == "replay-order":
                page.locator("#replay-order button").click()
            elif target != "replay-results":
                page.locator("#" + target).click()
        page.locator("#replay-results").get_by_text("Filled", exact=True).last.wait_for()
        page.locator("#replay-results a").filter(has_text="Receipt").first.wait_for()
        page.locator("[data-guide-next]").click()
        assert not page.locator(".coach-step").is_visible()
        page.goto(host + "/agent")
        page.locator('[data-tour="stress"]').click()
        page.locator("#stress-start.coach-spot").click()
        page.locator("#stress-actions.coach-spot [value=hold]").click()
        page.locator("#stress-book.coach-spot").wait_for()
        page.locator("[data-guide-next]").click()
        page.locator("#stress-actions [value=undo]").click()
        page.locator('#stress-book[data-year="0"]').wait_for()
        page.goto(host + "/agent")
        page.locator('[data-tour="exam"]').click()
        page.locator("#exam-start.coach-spot").click()
        page.locator("#exam-form.coach-spot").wait_for()
        for group in page.locator("#exam-form fieldset").all():
            group.locator("input").first.check()
        page.locator("#exam-form button").click()
        page.locator("#exam-result.coach-spot").wait_for()
        page.locator("[data-guide-next]").click()
        page.goto(host + "/markets/AAPL")
        canvas = page.locator("[data-chart] canvas").first
        canvas.press("Home")
        first = page.locator("[data-chart-readout]").first.inner_text()
        canvas.press("End")
        assert first and first != page.locator("[data-chart-readout]").first.inner_text()
        browser.close()
    assert not errors, errors


if __name__ == "__main__":
    case = ReplayTest()
    case.setUp()
    try:
        with make_server("127.0.0.1", 0, case.app, threaded=True) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                check(f"http://127.0.0.1:{server.server_port}")
            finally:
                server.shutdown()
                thread.join()
    finally:
        case.doCleanups()
    print("Spacing, stop-loss, replay, crash lab, assessment and chart keyboard checks passed")
