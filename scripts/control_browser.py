"""Desktop control regression with a temporary account and stub provider."""

import json
import logging
import shutil
from threading import Event, Thread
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
            page.goto(host + "/learn/orders")
            with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
                tutor, "_post_model", return_value={"output_text": "A limit sets your price boundary."}
            ) as provider:
                page.locator(".teach-here").click()
                dock = page.locator("#coach")
                dock.get_by_text("A limit sets your price boundary.", exact=False).first.wait_for()
                dock.get_by_role("button", name="Check my understanding").click()
                dock.get_by_role("button", name="Market buy", exact=True).click()
                dock.get_by_text("Let’s revisit that.", exact=False).wait_for()
                provider.assert_called_once()
                dock.get_by_role("button", name="Explain my answer").click()
                dock.get_by_text("A limit sets your price boundary.", exact=False).nth(1).wait_for()
                assert "Market buy" in str(provider.call_args.args[1])
                assert "tools" not in provider.call_args.args[1]
                dock.locator(".teach-back summary").last.click()
                dock.get_by_placeholder("I think this works because…").last.fill("A limit lets me set my price.")
                dock.get_by_role("button", name="Check my reasoning").click()
                dock.get_by_text("A limit sets your price boundary.", exact=False).nth(2).wait_for()
                assert "A limit lets me set my price." in str(provider.call_args.args[1])
                page.keyboard.press("Escape")
                print("Inline lesson, local check and focused feedback passed")
            page.goto(host + "/agent")
            release = Event()

            def review_file(url, payload, *args, **kwargs):
                assert "annual_return" in str(payload)
                release.wait(10)
                return {"output_text": "Your fund returned eight percent."}

            with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
                tutor, "_post_model", side_effect=review_file
            ):
                page.locator("[data-coach-open]").click()
                dock = page.locator("#coach")
                dock.locator("input[type=file]").set_input_files(
                    {"name": "fund.csv", "mimeType": "text/csv", "buffer": b"annual_return\n8%"}
                )
                dock.locator("textarea").fill("Review my fund.")
                dock.locator("textarea").press("Enter")
                try:
                    dock.locator(".tutor-dots").wait_for(timeout=7000)
                finally:
                    release.set()
                dock.get_by_text("Your fund returned eight percent.").wait_for()
                page.keyboard.press("Escape")

            page.get_by_role("button", name="Stop direct control").wait_for()

            page.locator('[data-tour="ticket"]').click()
            page.locator("#order-kind.coach-spot").wait_for()
            page.locator("#order-size").fill("3")
            card = page.locator(".coach-step")
            with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
                tutor, "_post_model", return_value={"output_text": "A buy limit sets the most you will pay per share. At a $190 limit, you could pay $190 or less. Your order may stay open."}
            ):
                card.get_by_text("Ask tutor").click()
                field = card.get_by_placeholder("Ask about this step…")
                field.fill("How does a limit order work?")
                field.press("Enter")
                card.get_by_text("A buy limit sets", exact=False).wait_for()
                assert page.locator("#order-size").input_value() == "3"
                assert card.evaluate("(el) => el.scrollWidth <= el.clientWidth")
                field.press("Escape")
                card.get_by_text("Ask tutor").click()
                card.get_by_text("A buy limit sets", exact=False).wait_for()
                card.locator("[data-guide-next]").click()
                page.locator("#order-size.coach-spot").wait_for()
                assert not card.locator("#step-chat").is_visible()
                card.locator("[data-guide-end]").click()
            print("Walkthrough question, close, reopen and next step passed")

            def ask(text):
                page.locator("[data-coach-open]").click()
                page.locator(".coach-form textarea").fill(text)
                page.locator(".coach-form button[type=submit]").click()

            page.goto(host + "/learn/")
            ask("help me learn about mutual funds")
            for i, answer in enumerate(("10%", "₹20", "₹50")):
                if i:
                    dock.get_by_role("button",name="Next step",exact=True).last.click()
                dock.locator(".lesson-step").nth(i).get_by_role("button",name=answer,exact=True).click()
                dock.locator(".lesson-score" if i==2 else ".reply-actions button:enabled").last.wait_for()
            dock.get_by_text("Lesson complete · 3 of 3 correct").wait_for()
            assert dock.get_by_text("Explore mutual funds").get_attribute("href").endswith("kind=Fund")
            page.keyboard.press("Escape")
            from tests.test_chat_lessons import sample
            with patch.object(tutor,"configuration",return_value=(tutor.ENDPOINT,"test","test",False)),patch.object(
                tutor,"_post_model",return_value={"output_text":sample()}
            ) as lesson_provider:
                page.get_by_text("Interactive tutor lessons",exact=False).first.click()
                page.locator("#topic-lesson input").fill("Credit spreads")
                page.locator("#topic-lesson button[type=submit]").click()
                dock.locator(".lesson-step").last.get_by_text("2 points",exact=True).click()
                dock.get_by_text("The gap is two percentage points.",exact=False).wait_for()
                page.reload()
                page.get_by_text("Interactive tutor lessons",exact=False).first.click()
                page.get_by_text("Credit spreads · Resume").click()
                dock.get_by_text("AI lesson · Verify examples · 2 of 3").wait_for()
                assert lesson_provider.call_count==1
                page.keyboard.press("Escape")
            print("Interactive lessons and saved generation passed")

            def call(op, **fields):
                args = json.dumps(dict(operation=op, **fields))
                return {
                    "choices": [
                        {
                            "message": {
                                "content": None,
                                "reasoning_content": "tool",
                                "tool_calls": [
                                    {
                                        "id": op,
                                        "type": "function",
                                        "function": {
                                            "name": "finos_control",
                                            "arguments": args,
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                }

            done = {"choices": [{"message": {"content": '{"answer":"Prepared."}'}}]}
            with (
                patch.object(
                    tutor,
                    "configuration",
                    return_value=tutor.build(
                        "https://api.deepseek.com", "deepseek-flash", "fake-key"
                    ),
                ),
                patch.object(
                    tutor,
                    "_post_model",
                    side_effect=[
                        call("command", command="deposit 50"),
                        done,
                        call("inspect"),
                        call("fill", form=0, values='{"amount":"321"}'),
                        done,
                    ],
                ),
            ):
                before = case.rows("SELECT cash FROM users")[0][0]
                ask("Put fifty dollars in my wallet")
                page.wait_for_url("**/funding")
                assert case.rows("SELECT cash FROM users")[0][0] == before + 5000
                print("Native simulated deposit passed")
                ask("Fill the amount with 321")
                page.get_by_role("button", name="Fill and review").click()
                assert (
                    page.locator("#funding-form [name=amount]").input_value() == "321"
                )
                assert case.rows("SELECT cash FROM users")[0][0] == before + 5000
                print("Native form review passed")
            page.goto(host + "/markets")
            for width in (1024, 1200, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                edges = [page.locator(selector).first.bounding_box()["x"]
                         for selector in (".market-views", ".chips a", "#market-search")]
                assert max(edges) - min(edges) < 1, edges
            page.locator("[data-help-open]").click()
            page.locator("#help-panel").wait_for()
            page.keyboard.press("Escape")
            for command, status in (("buy 1 TCS at 1", "open"), ("cancel order 1", "cancelled")):
                with page.expect_response(lambda response: response.url.endswith("/tutor/confirm")):
                    ask(command)
                page.wait_for_load_state("networkidle")
                assert case.rows("SELECT status FROM spot_limits WHERE symbol='TCS'") == [(status,)]
            print("Market alignment, Info and automatic order submission and cancellation passed")
            for command, status in (
                ("Please submit a virtual buy limit order for exactly one share of AAPL "
                 "with a limit price of one dollar, good till cancelled.", "open"),
                ("cancel order 2", "cancelled"),
            ):
                with page.expect_response(lambda r: r.url.endswith("/tutor/confirm")):
                    ask(command)
                page.wait_for_load_state("networkidle")
                assert case.rows("SELECT side, units, limit_price, status FROM spot_limits WHERE symbol='AAPL'") == [
                    ("buy", 1000, 100, status)
                ]
            print("Conversational limit order and cancellation passed")
            ask("reset everything")
            page.get_by_placeholder("Type RESET", exact=True).fill("RESET")
            page.get_by_text("Confirm reset", exact=True).click()
            page.wait_for_url("**/markets")
            assert case.rows("SELECT cash FROM users WHERE archived=0") == [(1000000,)]
            print("Reset passed")
            browser.close()
            s.shutdown()
    finally:
        case.doCleanups()
