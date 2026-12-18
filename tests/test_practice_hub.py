import json
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from finos.lessons import BY_SLUG
from finos.practice_hub import exercise
from tests import test_finos as base


class HubTests(unittest.TestCase):
    hidden, post, register, rows, order = (
        getattr(base.FinOSTest, k) for k in ("hidden", "post", "register", "rows", "order")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def test_daily(self):
        page = self.client.get("/practice-hub")
        day = date.fromisoformat(self.hidden(page, "day"))
        slug = self.hidden(page, "slug")
        questions = BY_SLUG[slug][8]
        q = questions[day.toordinal() % len(questions)]
        *_, answer, bias = exercise(day)
        fields = dict(
            day=day.isoformat(), slug=slug, balance=str(answer), decision=str(bias[2]), choice=str(q[2])
        )
        for _ in range(2):
            result = self.post("/practice-hub", **fields)
            self.assertIn(b"3 of 3 correct", result.data)
        self.assertEqual(len(self.rows("SELECT * FROM proficiency")), 3)

    def test_exam(self):
        page = self.client.get("/practice-hub/exam")
        token = self.hidden(page, "attempt")
        fields = {slug: str(item[8][int(token, 16) % len(item[8])][2]) for slug, item in BY_SLUG.items()}
        for _ in range(2):
            result = self.post("/practice-hub/exam", attempt=token, **fields)
            self.assertIn(f"{len(BY_SLUG)} / {len(BY_SLUG)} correct", result.text)
        self.assertEqual(len(self.rows("SELECT * FROM proficiency")), len(BY_SLUG))
        self.post("/logout")
        self.register("second")
        self.assertEqual(self.client.get("/practice-hub/exam?report=" + token).status_code, 404)

    def test_stress(self):
        result = self.post("/practice-hub/stress", capital=10000, allocation=60, shock=35, inflation=5)
        path = result.request.path
        result = self.post(path, action="hold", revision="0")
        self.assertIn(b"$7,900.00", result.data)
        self.assertEqual(self.post(path, action="cash", revision="0").status_code, 409)
        self.assertIn(b"4 of 4", self.post(path, action="run", revision="1").data)
        self.assertIn(b"3 of 4", self.post(path, action="undo", revision="2").data)
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.post("/logout")
        self.register("second")
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_provider(self):
        requests = []

        class Server(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "choices": [{"message": {"content": "Test response"}}],
                            "usage": {"total_tokens": 1000},
                        }
                    ).encode()
                )

        with ThreadingHTTPServer(("127.0.0.1", 0), Server) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                self.post(
                    "/settings",
                    action="ai",
                    tutor_base_url=f"http://127.0.0.1:{server.server_port}",
                    tutor_model="fixture",
                    tutor_key="",
                )
                self.assertIn(b"Test response", self.post("/tutor/chat", message="What is an ETF?").data)
                self.assertEqual(requests[0][0], "/v1/chat/completions")
                self.assertIn(b"USD 0.002000", self.client.get("/agent/usage?rate=2").data)
            finally:
                server.shutdown()
                worker.join()

    def test_recovery(self):
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        before = self.rows("SELECT * FROM trades")
        result = self.app.test_cli_runner().invoke(args=["verify-recovery"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(before, self.rows("SELECT * FROM trades"))

    def test_followup(self):
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        answer = self.post(
            "/tutor/chat",
            message="What about the fees?",
            history=json.dumps([{"role": "learner", "text": "Review my last trade"}]),
        ).get_json()
        self.assertIn("5% drop", answer["answer"])
        self.assertIn("choices", self.post("/tutor/chat", message="Review").get_json())
        self.assertEqual(len(self.rows("SELECT * FROM trades")), 1)
