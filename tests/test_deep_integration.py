"""Cross-boundary tests with isolated SQLite files and a real loopback HTTP socket."""

import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Barrier, Thread

from finos import backup, firm
from finos.content import ASSETS, market_day
from finos.market_series import chart_bars, live_price
from tests import test_finos as base


class IntegrationTests(unittest.TestCase):
    register, post, rows, hidden = (
        getattr(base.FinOSTest, k) for k in ("register", "post", "rows", "hidden")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def test_seminar_http_failure_and_recovery(self):
        received = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((self.path, self.headers.get("Authorization"), data))
                if len(received) == 1:
                    self.send_response(401)
                    body = {"error": {"message": "never-display-provider-detail"}}
                else:
                    self.send_response(200)
                    body = {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "Explain the limit price.",
                                },
                                "finish_reason": "stop",
                            }
                        ]
                    }
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

        with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                url = "/learn/lab/seminar"
                self.post(
                    url,
                    version="0",
                    op="settings",
                    routing="local",
                    url=f"http://127.0.0.1:{server.server_port}/v1",
                    model="classroom",
                )
                bad = self.post(url, version="1", op="lesson", topic="orders")
                self.assertNotIn("never-display-provider-detail", bad.text)
                good = self.post(
                    url,
                    version="2",
                    op="lesson",
                    topic="orders",
                    text="What is a limit order?",
                )
                self.assertIn("Explain the limit price.", good.text)
            finally:
                server.shutdown()
                worker.join()
        self.assertEqual(len(received), 2)
        path, auth, data = received[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertIsNone(auth)
        self.assertEqual(data["model"], "classroom")
        self.assertNotIn("tools", data)
        self.assertNotIn("secure-dummy-pass", str(data))
        self.assertEqual(
            self.rows(
                "SELECT status FROM agent_runs WHERE intent='seminar' ORDER BY rowid"
            ),
            [("failed",), ("completed",)],
        )

    def test_concurrent_client_decision_and_online_backup(self):
        with self.client.session_transaction() as session:
            auth = dict(session)
        gate = Barrier(4)

        def submit(_):
            with self.app.test_client() as client:
                with client.session_transaction() as session:
                    session.update(auth)
                gate.wait(timeout=10)
                return client.post(
                    "/learn/lab/firm",
                    data={
                        "csrf": auth["csrf"],
                        "version": "0",
                        "mode": "balanced",
                        "month": firm.month(),
                    },
                ).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sorted(pool.map(submit, range(4))), [303, 409, 409, 409])
        snapshot = self.path.with_name("verified.sqlite3")
        backup.copy_verified(self.path, snapshot)
        with closing(sqlite3.connect(snapshot)) as db:
            version, payload = db.execute(
                "SELECT version,payload FROM learning_lab WHERE page='firm'"
            ).fetchone()
            self.assertEqual(version, 1)
            self.assertEqual(len(json.loads(payload)["history"]), 1)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_cold_long_history_and_concurrent_cache_isolation(self):
        asset = ASSETS["MSFT"]
        with market_day(2000):
            opening = asset.price(0)
        with market_day(1999):
            self.assertEqual(opening, asset.price(len(asset.moves) - 1))

        def check(params):
            day, stage, now = params
            with market_day(day):
                bars = chart_bars(asset, stage, "1m", now)
                self.assertEqual(len(bars), 60)
                ticks = [
                    live_price(asset, stage, t) for t in range(now - now % 60, now + 1)
                ]
                self.assertEqual(
                    [bars[-1][k] for k in ("open", "high", "low", "close")],
                    [ticks[0], max(ticks), min(ticks), ticks[-1]],
                )
                bars[-1]["close"] = -1
                self.assertEqual(
                    chart_bars(asset, stage, "1m", now)[-1]["close"], ticks[-1]
                )

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(
                pool.map(
                    check,
                    [
                        (day, stage, 1760000330 + i)
                        for i in (3, 0, 1)
                        for day in (0, 38, 2000)
                        for stage in (0, 2)
                    ],
                )
            )
