"""Exercise the learning path and tutor dock in Chromium with a temporary account."""

import logging
import shutil
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from finos import tutor
from tests.test_finos import FinOSTest, seed_capabilities

if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    case = FinOSTest()
    case.setUp()
    try:
        with (
            make_server("127.0.0.1", 0, case.app, threaded=True) as s,
            sync_playwright() as pw,
        ):
            Thread(target=s.serve_forever, daemon=True).start()
            host = f"http://127.0.0.1:{s.server_port}"
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page()
            page.set_default_timeout(30000)
            page.on("pageerror", lambda e: print(str(e)[:100]))
            page.goto(host + "/register")
            page.request.post(
                host + "/demo",
                form={"csrf": page.locator("[name=csrf]").first.input_value()},
            )
            # Exercise advanced screens on the temporary demo account.
            seed_capabilities(case.path, case.rows("SELECT username FROM users")[0][0])
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_viewport_size({"width": 1280, "height": 768})
            page.goto(host + "/portfolio")
            dock = page.locator("#coach")
            page.locator("[data-coach-open]").click()
            page.fill(
                ".coach-form textarea", "Help me learn about mutual fund investing"
            )
            page.press(".coach-form textarea", "Enter")
            dock.locator(".lesson-step").wait_for()
            page.evaluate("window.scrollTo(0, 180)")
            page.wait_for_timeout(500)
            initial = page.evaluate("scrollY")
            assert initial > 0
            log = dock.locator(".coach-log")
            log.evaluate("el => el.scrollTop = el.scrollHeight")
            for target in [
                log,
                dock.locator("header").first,
                dock.locator("textarea").first,
            ]:
                target.hover()
                page.mouse.wheel(0, 610)
                page.wait_for_timeout(180)
                assert page.evaluate("scrollY") == initial
            log.hover()
            page.mouse.wheel(0, -1500)
            page.wait_for_timeout(250)
            assert page.evaluate("scrollY") == initial
            print("Scroll isolation passed")
            old = dock.bounding_box()["width"]
            dock.locator(".tutor-grip").press("ArrowLeft")
            assert dock.bounding_box()["width"] > old
            dock.locator("[data-expand-tutor]").click()
            assert dock.bounding_box()["width"] >= 1279
            dock.get_by_text("Explore fund value").click()
            slider = dock.locator("input[type=range]")
            slider.wait_for(state="visible")
            slider.focus()
            slider.press("ArrowLeft")
            dock.locator("output").filter(has_text="1150").wait_for()
            dock.locator("[data-expand-tutor]").click()
            with (
                patch.object(
                    tutor,
                    "configuration",
                    return_value=(tutor.ENDPOINT, "test", "test", False),
                ),
                patch.object(
                    tutor,
                    "_post_model",
                    return_value={
                        "output_text": "**Example**\n\n| Item | Value |\n| --- | --- |\n| NAV | 10 |\n\\(10 \\times 2\\)"
                    },
                ),
            ):
                dock.get_by_text("Ask about this step").click()
                dock.locator(".step-tools input:not([type=range])").fill(
                    "What is a unit?"
                )
                dock.locator(".step-tools button").click()
                dock.locator("td").first.wait_for()
                assert "10 × 2" in dock.locator("code").inner_text()
            dock.get_by_role("button", name="1%", exact=True).click()
            dock.get_by_text("Try a follow-up").wait_for()
            page.reload()
            page.locator("[data-coach-open]").click()
            dock.get_by_text("One idea at a time", exact=False).wait_for()
            assert "2 of 3" in dock.locator(".lesson-step").inner_text()
            page.goto(host + "/learn/fieldwork")
            page.locator("#case button").first.click()
            page.locator("#case button").first.click()
            page.locator("#case h2").filter(
                has_text="Intermediate · Execution"
            ).wait_for()
            page.locator("#assignment button").click()
            page.locator("#assignment [data-tour]").click()
            page.locator("#order-kind.coach-spot").wait_for()
            assert not errors, errors
            print(
                "Dock resize, chart, follow-up, formatted results, recovery, branching and guided assignment passed"
            )
            browser.close()
            s.shutdown()
    finally:
        case.doCleanups()
