import unittest

import tests.test_finos as base
from finos.classroom_exercises import ASSIGNMENT_WEIGHTS, EVENTS, decision_paths
from finos.db import get_db


class ClassroomTest(unittest.TestCase):
    setUp, hidden, post, register, order = (
        base.FinOSTest.__dict__[name] for name in ("setUp", "hidden", "post", "register", "order")
    )

    def test_event_and_decision_replay(self):
        self.assertEqual(self.client.get("/learn/decision-replay").status_code, 302)
        self.register("event_student")
        event = self.post("/learn/market-events", event="rate-hike", stocks="60", bonds="30", cash="10")
        self.assertIn(b"$9,040.00", event.data)
        self.assertIn(b"Replay holding versus selling", event.data)
        replay = self.client.get("/learn/decision-replay?event=rate-hike&stocks=60&bonds=30&cash=10")
        self.assertIn(b"$9,942.40", replay.data)
        self.assertIn(b"$9,145.12", replay.data)
        self.assertEqual(self.client.get("/learn/decision-replay?stocks=200").status_code, 400)
        continued_decline = decision_paths(EVENTS["earnings-miss"], ASSIGNMENT_WEIGHTS)
        self.assertGreater(continued_decline["sell"]["ending_cents"], continued_decline["hold"]["ending_cents"])

    def test_review_queues_misses_and_schedules_without_changing_quiz_scores(self):
        self.register("review_student")
        self.post("/learn/orders", q0="0", q1="1", q2="2")
        self.post("/learn/practice/limit-order", choice="0")
        queue = self.client.get("/learn/review")
        self.assertIn(b"/learn/review/lesson/orders/0", queue.data)
        self.assertIn(b"/learn/review/practice/limit-order", queue.data)
        path = "/learn/review/lesson/orders/0"
        self.assertEqual(self.post(path, choice="8").status_code, 400)
        self.assertIn(b"Correct.", self.post(path, choice="1").data)
        self.assertEqual(self.post(path, choice="1").status_code, 404)
        with self.app.app_context():
            connection = get_db()
            row = connection.execute(
                "SELECT streak, attempts, due_on = DATE('now', '+1 day') FROM review_cards "
                "WHERE question = 'lesson/orders/0'"
            ).fetchone()
            self.assertEqual(tuple(row), (1, 1, 1))
            self.assertEqual(connection.execute("SELECT best FROM lesson_progress").fetchone()[0], 2)
            with connection:
                connection.execute("UPDATE review_cards SET due_on = DATE('now')")
        self.post(path, choice="1")
        with self.app.app_context():
            self.assertEqual(get_db().execute(
                "SELECT due_on = DATE('now', '+3 days') FROM review_cards WHERE question = 'lesson/orders/0'"
            ).fetchone()[0], 1)

    def test_assignment_report_is_private_and_retained_after_start_over(self):
        self.register("assignment_student")
        path = "/learn/assignment"
        self.assertEqual(self.post(path, decision="hold").status_code, 400)
        response = self.post(path, decision="hold", reasoning="Maintain exposure.",
                             reflection="A further decline could favor selling. <script>test</script>")
        self.assertIn(b"&lt;script&gt;test&lt;/script&gt;", response.data)
        export_url = path + "/1/export"
        export = self.client.get(export_url)
        self.assertIn("attachment", export.headers["Content-Disposition"])
        self.assertEqual(export.get_json()["calculations"]["hold"]["ending_cents"], 994240)
        self.post("/portfolio/reset", confirm="RESET")
        self.assertEqual(self.client.get(export_url).status_code, 200)
        self.client = self.app.test_client()
        self.register("another_student")
        self.assertEqual(self.client.get(export_url).status_code, 404)
        self.assertEqual(self.client.get(path + "/1").status_code, 404)
        self.assertEqual(self.client.get("/learn/review/practice/limit-order").status_code, 404)

    def test_trade_autopsy_uses_real_receipt_and_settlement_records(self):
        self.app = base.create_app({"TESTING": True, "DATABASE": self.path})
        self.client = self.app.test_client()
        self.register("autopsy_student")
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        receipt = self.client.get("/fills/1")
        self.assertIn(b"Trade autopsy", receipt.data)
        self.assertIn(b"Market order accepted and filled immediately", receipt.data)
        self.assertIn(b"Pending until Rally", receipt.data)
        self.post("/portfolio/advance", stage="0")
        receipt = self.client.get("/fills/1")
        self.assertIn(b"UTC in Rally", receipt.data)
        self.assertIn(b"$0.19", receipt.data)
