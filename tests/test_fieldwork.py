import json
import unittest
from datetime import date
from unittest.mock import patch

from finos import chat_lessons, tutor
from tests import test_finos as base
from tests.test_chat_lessons import sample


class Fieldwork(unittest.TestCase):
    register, post, rows, hidden, order = (
        getattr(base.FinOSTest, k)
        for k in ("register", "post", "rows", "hidden", "order")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def act(self, version, op, **params):
        return self.post("/learn/fieldwork", version=str(version), op=op, **params)

    def ask(self, msg):
        return self.post("/tutor/chat", message="Teach me " + msg).json["lesson_card"]

    def test_path(self):
        self.assertEqual(self.act(0, "answer", pick="0").status_code, 400)
        self.assertIn("₹9,800", self.act(0, "choose", pick="0").text)
        self.assertEqual(self.act(0, "answer", pick="0").status_code, 409)
        self.assertIn("Try this level again", self.act(1, "answer", pick="1").text)
        for i, correct in enumerate((1, 1, 2, 2)):
            self.act(2 + 2 * i, "choose", pick="1")
            result = self.act(3 + 2 * i, "answer", pick=str(correct))
            self.assertIn("Passed.", result.text)
        self.assertIn("All four cases passed", result.text)
        self.assertIn("Protect tuition", self.act(10, "restart").text)

    def test_assignment(self):
        def trade(symbol):
            self.post("/markets/" + symbol, side="buy", units="1", **self.order(symbol))

        trade("AAPL")
        self.assertNotIn("Total paid in USD", self.act(0, "assign").text)
        trade("MSFT")
        self.assertEqual(self.act(1, "evaluate", amount="190").status_code, 400)
        trade("AAPL")
        self.assertIn("Try again", self.act(1, "evaluate", amount="0").text)
        self.assertIn(
            "Passed · total debit", self.act(2, "evaluate", amount="190.00").text
        )

    def test_recovery_and_review(self):
        with (
            patch.object(tutor, "enabled", return_value=True),
            patch.object(tutor, "explain", return_value=sample()) as ask,
            patch("finos.lesson_tools.today", return_value=date(2026, 1, 1)),
        ):
            c = self.ask("credit spreads")
            self.assertEqual(
                c["resume_key"], self.ask("credit-spreads for beginners")["resume_key"]
            )
            self.assertEqual(ask.call_count, 1)
            with patch.object(
                tutor, "explain", return_value="A yield is a rate."
            ) as explain:
                self.assertEqual(
                    self.post(
                        "/tutor/lesson-question",
                        token=c["token"],
                        question="What is yield?",
                    ).status_code,
                    200,
                )
                self.assertNotIn("correct", str(explain.call_args.args[1]))
            for i in range(3):
                r = self.post(
                    "/tutor/lesson-check", token=c["token"], pick=str(min(i, 1))
                ).json
                if i == 0:
                    self.assertIn("retry", r)
                    resumed = self.post(
                        "/tutor/lesson-resume", key=c["resume_key"]
                    ).json["lesson_card"]
                    self.assertTrue(resumed["simplified"])
                    self.assertEqual(resumed["number"], 2)
                c = r.get("next")
            self.assertEqual(r["due"], "2026-01-02")
            self.assertEqual(r["weak"], ["Bond 0"])
        with patch("finos.lesson_tools.today", return_value=date(2026, 1, 2)):
            self.assertIn("Review due", self.client.get("/learn/").text)
            self.assertTrue(self.ask("Credit spreads")["simplified"])

    def test_replace(self):
        with (
            patch.object(tutor, "enabled", return_value=True),
            patch.object(tutor, "explain", side_effect=[sample(), "{}", sample()]),
        ):
            c = self.ask("credit spreads")
            key = c["resume_key"]
            self.assertEqual(
                self.post(
                    "/tutor/lesson-refresh", topic="credit spreads", version="1"
                ).status_code,
                502,
            )
            self.assertIn(
                "lesson_card", self.post("/tutor/lesson-resume", key=key).json
            )
            self.assertEqual(
                self.post(
                    "/tutor/lesson-refresh", topic="credit spreads", version="1"
                ).status_code,
                200,
            )
            self.assertEqual(
                self.post("/learn/remove-lesson", key=key, version="1").status_code, 409
            )
            self.post("/learn/remove-lesson", key=key, version="2")
            self.assertTrue(self.post("/tutor/lesson-resume", key=key).json["finished"])

    def test_labelled_calculation(self):
        data = json.loads(sample())
        step = data["steps"][0]
        step.update(calculation="100*0.04", answer_text="4 units")
        step["choices"][1] = "4 units"
        chat_lessons.parse(json.dumps(data))
        for choice in ("40 units", "4 units or 5", "4 times 3"):
            step["choices"][1] = step["answer_text"] = choice
            with self.assertRaises(ValueError):
                chat_lessons.parse(json.dumps(data))

    def test_verification(self):
        for changes in (
            dict(answer_text="1 point"),
            dict(why="You get 3 × 2 = 7."),
            dict(choices=["1", "2", "3"], calculation="10/0"),
            dict(choices=["1", "2", "3"], calculation="4-1"),
        ):
            data = json.loads(sample())
            data["steps"][0].update(changes)
            with self.assertRaises(ValueError):
                chat_lessons.parse(json.dumps(data))
