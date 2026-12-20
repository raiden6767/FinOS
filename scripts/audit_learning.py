"""Run with python -m scripts.audit_learning /path/to/axe.min.js on a temporary demo account."""

import logging
import shutil
import sys
import time
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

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

            from finos.school import PAGES

            for path in [
                "/learn/",
                "/learn/progress",
                "/learn/academy/campaign",
                "/learn/workshop/plan",
                "/analytics",
                "/learn/fieldwork",
                "/markets/AAPL",
                "/portfolio",
                "/agent",
                "/labs/",
                "/replay",
                "/agent/usage",
                "/settings",
                "/markets",
                "/orders",
                "/options",
                *["/learn/lab/" + k for k in PAGES],
            ]:
                for width in (1024, 1440):
                    page.set_viewport_size({"width": width, "height": 900})
                    status = page.goto(host + path).status
                    overflow = page.evaluate(
                        "document.documentElement.scrollWidth - innerWidth"
                    )
                    assert overflow <= 0 and status == 200, (
                        path,
                        width,
                        overflow,
                        status,
                    )
                page.evaluate(Path(sys.argv[1]).read_text(encoding="utf-8"))
                issues = page.evaluate(
                    """async()=> (await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21aa']}})).violations.map(v=>[v.id,v.nodes.length,v.nodes[0].target])"""
                )
                print(path, issues, flush=True)
            session = page.context.new_cdp_session(page)
            duration = float(sys.argv[2]) if len(sys.argv) > 2 else 0
            start = time.monotonic()
            i = 0
            while i <= 100 or time.monotonic() - start < duration:
                path = ["/learn/lab/analyst", "/portfolio", "/markets/AAPL", "/learn/"][
                    i % 4
                ]
                assert page.goto(host + path).status == 200
                if i % 20 == 0:
                    session.send("HeapProfiler.collectGarbage")
                    print(
                        i,
                        round(time.monotonic() - start),
                        session.send("Runtime.getHeapUsage")["usedSize"],
                        flush=True,
                    )
                i += 1
                if duration:
                    page.wait_for_timeout(3000)
            print(
                "Elapsed seconds",
                round(time.monotonic() - start),
                "page loads",
                i,
                flush=True,
            )
            assert not errors, errors
            browser.close()
    finally:
        case.doCleanups()
