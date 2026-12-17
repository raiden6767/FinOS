import unittest
from unittest.mock import patch

from finos import tutor
from finos.content import REGIONS
from finos.handbook import DESK, EXAMPLES
from finos.learn import handbook
from finos.lessons import BY_SLUG
from tests import test_finos as base


class LearningGuideTest(unittest.TestCase):
    setUp, register, post, rows, hidden = (
        getattr(base.FinOSTest, key) for key in ("setUp", "register", "post", "rows", "hidden")
    )

    def test_path_and_local_practice(self):
        self.register()
        self.assertEqual(set(EXAMPLES), set(BY_SLUG))
        self.assertGreaterEqual(len(handbook()), 200)
        with patch.object(tutor, "_post_model") as send:
            for path in ("/learn/", "/learn/orders", "/learn/desk", "/learn/workshop/plan", "/learn/trading-lab"):
                self.assertIn(b'data-help-open', self.client.get(path).data)
            self.assertIn(b"American depositary receipt", self.client.get("/learn/study?q=ADR").data)
            self.assertIn(b"Vega", self.client.get("/learn/glossary?q=vega").data)
            self.assertIn(b"lemonade stand", self.client.get("/learn/").data)
            self.post("/learn/orders", q0="0", q1="1", q2="0")
            result = self.client.get("/learn/").data
            self.assertIn(b"REVIEW", result)
            self.assertIn(b"A toy costs", result)
            self.assertEqual(self.post("/learn/desk").status_code, 400)
            answers = {f"choice{i}": str(case[4]) for i, case in enumerate(DESK)}
            self.assertIn(b"7 / 7 correct", self.post("/learn/desk", **answers).data)
            self.assertEqual(self.rows("SELECT mastered FROM skill_progress WHERE activity='analyst-desk'"), [(1,)])
            send.assert_not_called()

    def test_unlimited_requests_and_lesson_context(self):
        self.register()
        with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
            tutor, "_post_model", return_value={"output_text": "Worked example."}
        ) as send:
            self.assertIn(b"Teach me this", self.client.get("/learn/tutor?lesson=orders&coach=1").data)
            send.assert_not_called()
            fields = dict(lesson="orders", question="Explain a buy limit")
            self.assertEqual(self.post("/learn/tutor", **fields).status_code, 200)
            self.assertIn("Limit order", str(send.call_args.args[1]))
            self.assertNotIn("Stop order", str(send.call_args.args[1]))
            self.assertIn("New", str(send.call_args.args[1]))
            for _ in range(21):
                self.assertEqual(self.post("/tutor/chat", message="Explain a bond").status_code, 200)
            self.assertEqual(send.call_count, 22)
            with patch.object(tutor, "configuration", return_value=("http://localhost:1234/v1/responses", "test", "", False)):
                self.assertEqual(self.post("/learn/tutor", **fields).status_code, 200)

    def test_companies_and_default_execution(self):
        self.register()
        self.assertGreaterEqual(sum(r == "India" for r in REGIONS.values()), 70)
        self.assertIn(b"/markets/RELIANCE", self.client.get("/markets?region=India&q=reliance").data)
        self.assertNotIn(b"/markets/RELIANCE", self.client.get("/markets?region=International&q=reliance").data)
        self.assertIn(b"/markets/SONY", self.client.get("/markets?region=International&q=sony").data)
        for cmd in ("buy 1 TCS at 1", "cancel order 1"):
            action = self.post("/tutor/chat", message=cmd).json["proposal"]
            self.assertTrue(action["direct"])
            self.post("/tutor/confirm", token=action["token"])
        self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("cancelled",)])
        self.post("/agent", op="direct", enable="no")
        self.assertFalse(self.post("/tutor/chat", message="buy 1 TCS").json["proposal"]["direct"])

    def test_scoped_teaching_and_checks(self):
        self.register()
        with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
            tutor, "_post_model", return_value={"output_text": "A limit sets your price boundary."}
        ) as send:
            result = self.post("/tutor/teach", subject="page", screen="ticket", page_text="private balance",
                               history="old secrets", forms="unused form", style="analyst").json
            payload = send.call_args.args[1]
            self.assertNotIn("tools", payload)
            self.assertIn("research analyst", str(payload))
            for text in ("private balance", "old secrets", "unused form", "finos_control"):
                self.assertNotIn(text, str(payload))
            check = result["check"]
            reply = self.post("/tutor/check", token=check["token"], pick="0")
            self.assertFalse(reply.json["correct"])
            self.assertIn("next", reply.json)
            self.assertEqual(self.post("/tutor/check", token=check["token"], pick="1").status_code, 409)
            self.assertIn(b"REVIEW", self.client.get("/learn/").data)
            self.assertEqual(self.rows("SELECT question FROM review_cards"), [("lesson/orders/0",)])
            self.assertFalse(self.rows("SELECT * FROM lesson_progress"))
            send.assert_called_once()
            self.post("/tutor/teach", subject="desk", index="2", pick="0")
            self.assertIn("Operating cash flow", str(send.call_args.args[1]))
            self.assertNotIn("modified duration", str(send.call_args.args[1]))
            self.post("/tutor/teach", subject="term", term="Vega")
            self.assertIn("implied volatility", str(send.call_args.args[1]))
            self.assertNotIn("Operating cash flow", str(send.call_args.args[1]))
            self.assertEqual(self.post("/tutor/teach", subject="page", screen="fake").status_code, 400)
            self.assertEqual(send.call_count, 3)

    def test_offline_explanation_and_provider_error(self):
        self.register()
        with patch.object(tutor, "configuration", return_value=None):
            result = self.post("/tutor/teach", subject="lesson", topic="orders").json
            self.assertEqual(result["source"], "Offline notes")
            self.assertIn("toy", result["answer"])
        with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
            tutor, "_post_model", side_effect=tutor.TutorUnavailable("Rate limited", 429)
        ):
            result = self.post("/tutor/teach", subject="lesson", topic="orders")
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.json["error"], "Rate limited")

    def test_all_screen_briefs_and_prediction(self):
        from finos.capabilities import registry
        self.register()
        with self.app.test_request_context("/"):
            pages = list(registry())
        with patch.object(tutor, "configuration", return_value=None):
            for endpoint in pages:
                with self.subTest(endpoint=endpoint):
                    result = self.post("/tutor/teach", subject="page", screen=endpoint)
                    self.assertEqual(result.status_code, 200)
                    self.assertTrue(result.json["answer"])
        with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
            tutor, "_post_model", return_value={"output_text": "The price fell below your limit."}
        ) as send:
            result = self.post("/tutor/teach", subject="lab", order="limit", fill="Rally",
                               settle="Pullback", price="fake price")
            self.assertEqual(result.status_code, 200)
            payload = str(send.call_args.args[1])
            self.assertIn("Predicted fill: Rally", payload)
            self.assertIn("filled at Pullback", payload)
            self.assertIn("Delivery at Recovery", payload)
            self.assertNotIn("fake price", payload)
            self.post("/agent", op="save", days="30")
            self.post("/tutor/teach", subject="lab", order="limit", fill="Rally", settle="Pullback")
            self.assertNotIn("Predicted fill", str(send.call_args.args[1]))

    def test_teach_back_is_not_a_trade(self):
        self.register()
        with patch.object(tutor, "configuration", return_value=(tutor.ENDPOINT, "test", "test", False)), patch.object(
            tutor, "_post_model", return_value={"output_text": "Check the order type."}
        ) as send:
            fields = dict(subject="lesson", topic="orders", reasoning="buy 1 AAPL")
            result = self.post("/tutor/teach", **fields)
            self.assertEqual(result.status_code, 200)
            payload = send.call_args.args[1]
            self.assertIn("buy 1 AAPL", str(payload))
            self.assertNotIn("tools", payload)
            self.assertNotIn("proposal", result.json)
            self.assertIn("Check the order type", result.json["answer"])
            self.assertFalse(self.rows("SELECT * FROM trades"))
            self.assertFalse(self.rows("SELECT * FROM lesson_progress"))
