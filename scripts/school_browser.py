"""Exercise the school pages with a temporary account and a stub provider."""

import logging
import shutil
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from finos import tutor
from tests.test_finos import FinOSTest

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
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def visit(page_name):
                page.goto(host + "/learn/lab/" + page_name)
                page.locator(".school h1").wait_for()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth+1"
                ), page_name

            visit("workspace")
            cursor = page.locator("#cursor")
            end = page.locator("#readout").inner_text()
            cursor.press("ArrowLeft")
            assert page.locator("#readout").inner_text() != end
            page.select_option("#timescale", "5m")
            page.get_by_text("Simulated intraday snapshot", exact=False).wait_for()
            assert page.locator("#cursor").get_attribute("max") == "59"
            page.keyboard.press("F8")
            assert not page.locator("#scanner").is_visible()
            page.keyboard.press("F8")
            page.select_option("#layout", label="Review")
            page.locator("#save-layout").click()
            page.reload()
            assert page.input_value("#layout") == "Review"
            with page.expect_popup() as popup:
                page.locator("#charts a").first.click()
            detached = popup.value
            detached.wait_for_selector("#charts.detached")
            assert not detached.locator("#scanner").is_visible()
            detached.close()
            page.goto(host + "/learn/compounding")
            page.get_by_text("Quick compound growth calculator").click()
            page.fill("#inline-growth [name=years]", "1")
            assert "1,080" in page.inner_text("#inline-growth output")
            visit("firm")
            page.select_option("select[name=mode]", "balanced")
            page.check("[name=auto]")
            page.get_by_text("Invest virtual funds").click()
            page.get_by_text("Mandates complete").wait_for()
            with patch.object(tutor, "explain", return_value="Practice feedback"):
                visit("seminar")
                page.locator(".school textarea[name=text]").fill("What is a limit?")
                page.locator("button[value=lesson]").click()
                page.get_by_text("Tutor · Practice feedback").wait_for()
            visit("course")
            page.keyboard.press("/")
            search = page.locator(".palette-card input")
            search.fill("Microsoft")
            page.locator(".palette-card a").filter(
                has_text="Microsoft"
            ).first.wait_for()
            search.fill("volatility")
            page.locator(".palette-card a").filter(
                has_text="Definition"
            ).first.wait_for()
            page.keyboard.press("Escape")
            for i, (margin, fcf) in enumerate([("24.0", "108807"), ("36.0", "74071")]):
                form = page.locator("#reports form").nth(i)
                form.locator("[name=margin]").fill(margin)
                form.locator("[name=fcf]").fill(fcf)
                form.locator("textarea").fill(
                    "Check how receivables and capital expenditure changed."
                )
                form.locator("button").click()
                page.get_by_text("Margin correct.", exact=False).nth(i).wait_for()
            for key, choices in (("flags", (1, 0, 2)), ("final", (1, 0, 2, 1, 0, 2))):
                for i, choice in enumerate(choices):
                    page.locator(f"#{key} [name=q{i}]").nth(choice).check()
                page.locator(f"#{key} button").click()
            page.get_by_text("Decisions 3/3", exact=False).wait_for()
            visit("exchange")
            page.locator(".school input[name=qty]").fill("20")
            page.locator(".school input[name=limit]").fill("101")
            page.get_by_role("button", name="Buy shares", exact=True).click()
            page.get_by_text("18/20 shares", exact=False).wait_for()
            advance = page.locator('.school button[value="advance"]')
            for i in range(10):
                advance.click()
                if i == 1:
                    assert not page.locator(".school input[name=qty]").count()
                if i == 3:
                    page.locator('.school button[value="exercise"]').click()
            page.get_by_text("Session result", exact=False).wait_for()
            visit("quant")
            page.locator("#frontier [name=cap]").fill("0")
            page.get_by_text("Compare allocations", exact=True).click()
            page.get_by_text("No mix fits", exact=False).wait_for()
            visit("india")
            page.get_by_text("Check settlement and tax", exact=True).click()
            page.get_by_text("settlement 2024-10-03", exact=False).wait_for()
            page.goto(host + "/learn/progress")
            assert page.locator(".skill-map a").count() == 22
            assert page.locator(".revision-list li").count() == 7
            visit("analyst")
            page.locator("#model [name=rate]").fill("8")
            page.get_by_text("Recalculate", exact=True).click()
            page.get_by_text("Equity value today · 500.00").wait_for()
            for i, answer in enumerate(["120", "40", "400", "600", "333.33", "180"]):
                page.locator(f'#final [name="{i}"]').fill(answer)
            page.get_by_text("Get competency report").click()
            page.get_by_text("Competency report · 6/6").wait_for()
            page.goto(host + "/markets/AAPL")
            page.locator("#order-size").fill("9999")
            assert page.locator("[data-exposure]").is_visible()
            visit("visual")
            chart = page.locator("#compound-demo")
            initial = chart.locator("[aria-live]").inner_text()
            chart.locator("input").first.press("ArrowRight")
            assert initial != chart.locator("[aria-live]").inner_text()
            visit("roadmap")
            for group in page.locator(".school fieldset").all():
                group.locator("input").first.check()
            page.get_by_text("Build my roadmap").click()
            page.get_by_text("Review placement answers").wait_for()
            visit("review")
            visit("story")
            for i in range(6):
                page.locator(".school button[name=choice]").first.click()
            page.get_by_text("Opening bell").wait_for()
            visit("arena")
            page.get_by_text("2008 · Credit crisis").click()
            assert "2008-09-15" not in page.content()
            page.select_option("[name=weight]", "50")
            page.get_by_text("Commit and reveal").click()
            page.get_by_text("2008-09-15", exact=False).first.wait_for()
            visit("india")
            page.select_option(".school [name=kind]", "Call")
            page.get_by_text("Simulate round trip").click()
            page.locator("#deal-result").wait_for()
            visit("access")
            page.select_option("[name=lang]", "hi")
            page.select_option("[name=size]", "130")
            page.get_by_text("Save my preferences").click()
            page.locator('html[data-size="130"]').wait_for()
            with (
                patch.object(
                    tutor,
                    "configuration",
                    return_value=(tutor.ENDPOINT, "test", "test", False),
                ),
                patch.object(
                    tutor, "_post_model", return_value={"output_text": "Explain why."}
                ) as send,
            ):
                visit("exam")
                page.locator("[data-translate]").first.click()
                page.locator("[data-localized]").first.get_by_text(
                    "Explain why."
                ).wait_for()
                assert "No solution" in str(send.call_args.args[1])
                page.locator("#oral textarea").first.fill(
                    "I want to control the price."
                )
                page.get_by_text("Ask examiner", exact=True).first.click()
                page.locator(".exam-reply").first.get_by_text("Explain why.").wait_for()
                assert "Hindi" in str(send.call_args.args[1])
                page.get_by_text("Next question", exact=True).first.click()
                assert page.locator("#oral textarea").nth(1).is_visible()
            print("Learning lab browser checks passed")
            assert not errors, errors
            browser.close()
            s.shutdown()
    finally:
        case.doCleanups()
