import unittest
from unittest.mock import patch

from finos import tutor
from finos.lessons import BY_SLUG
from finos.school import PAGES, PLACING
from finos.sim_school import HISTORY, behavior, india_trade
from tests import test_finos as base


class SchoolTests(unittest.TestCase):
    setUp, register, post, rows, hidden = (
        getattr(base.FinOSTest, key)
        for key in ("setUp", "register", "post", "rows", "hidden")
    )

    def command(self, page, version=0, **data):
        return self.post("/learn/lab/" + page, version=str(version), **data)

    def test_placement(self):
        for page in PAGES:
            self.assertEqual(self.client.get("/learn/lab/" + page).status_code, 302)
        self.register()
        for page in PAGES:
            self.assertEqual(self.client.get("/learn/lab/" + page).status_code, 200)
        choices = {k: str(BY_SLUG[k][8][0][2]) for k in PLACING}
        choices["orders"] = "0"
        result = self.command("roadmap", **choices)
        self.assertIn("Start with Market, limit", result.text)
        self.assertIn("Review", result.text)
        self.assertFalse(self.rows("SELECT * FROM lesson_progress"))
        self.assertEqual(self.command("roadmap", **choices).status_code, 409)
        self.assertIn("1 MISS", self.client.get("/learn/lab/review").text)
        self.assertEqual(
            self.rows("SELECT question FROM review_cards"), [("lesson/orders/0",)]
        )

    def test_rounds(self):
        self.register()
        version = 0
        for key in [*HISTORY, "news"]:
            start = self.command("arena", version, op="start", scenario=key)
            if key in HISTORY:
                self.assertNotIn(HISTORY[key][1][0], start.text)
            self.assertEqual(
                self.command("arena", version, weight=25, mood="Calm").status_code, 409
            )
            version += 1
            for step in range(8 if key == "news" else len(HISTORY[key]) - 1):
                result = self.command("arena", version, weight=0, mood="Calm")
                self.assertIn("1000.00", result.text)
                version += 1
            self.assertIn("Round complete", result.text)
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1000000,)])
        self.assertTrue(
            behavior([{"weight": 25, "pnl": -10, "move": -4}, {"weight": 100}])
        )

    def test_story(self):
        self.register()
        for i in range(6):
            result = self.command("story", i, choice=0)
            self.assertEqual(result.status_code, 200)
        self.assertIn("175 shares", result.text)
        self.assertIn("Opening bell", result.text)
        self.assertIn("₹490 cash", result.text)
        self.assertIn(
            "Open a lemonade stand", self.command("story", 6, op="restart").text
        )

    def test_contracts(self):
        self.register()
        for i, kind in enumerate(("Call", "Put", "Delivery", "Intraday", "Future")):
            result = self.command(
                "india",
                i,
                venue="NSE",
                symbol="TCS",
                kind=kind,
                qty=1,
                entry=1000,
                exit=1100,
                tax=20,
            )
            self.assertIn("Net ₹", result.text)
            self.assertIn("GST", result.text)
        self.assertEqual(india_trade("NSE", "Call", 1000, 1, 1100, 20)["gross"], 1500)
        self.assertEqual(india_trade("BSE", "Put", 1000, 1, 1100, 20)["gross"], -1000)
        self.assertEqual(india_trade("BSE", "Future", 1000, 1, 1100, 20)["gross"], 2500)
        self.assertFalse(self.rows("SELECT * FROM trades"))

    def test_reuse_language_and_oral(self):
        self.register()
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
            for _ in range(2):
                r = self.post("/tutor/teach", subject="lesson", topic="orders")
            self.assertEqual(send.call_count, 1)
            self.assertEqual(r.json["source"], "Saved explanation")
            self.command("access", lang="ml", size=130, depth="simple", pace="0.8")
            self.post("/tutor/teach", subject="lesson", topic="orders")
            self.assertEqual(send.call_count, 2)
            self.assertIn("Malayalam", str(send.call_args.args[1]))
            for _ in range(2):
                self.post(
                    "/tutor/teach",
                    subject="oral",
                    topic="orders",
                    index=0,
                    reasoning="I choose a limit.",
                )
            self.assertEqual(send.call_count, 4)
            payload = str(send.call_args.args[1])
            self.assertIn("I choose a limit", payload)
            self.assertNotIn("finos_control", payload)
            self.assertNotIn("portfolio_value", payload)
            self.command("arena", op="start", scenario="2008")
            self.post(
                "/tutor/teach",
                screen="learn.school.lab",
                subject="page",
                module="arena",
            )
            payload = str(send.call_args.args[1])
            self.assertIn("1251.7", payload)
            self.assertNotIn("1192.7", payload)
            self.assertNotIn("I choose a limit", payload)

    def test_learning_policy_and_margin(self):
        from finos.sim_school import adaptive_weight

        rises = [{"move": 3}, {"move": 1}]
        self.assertEqual(adaptive_weight(rises), 67)
        self.assertEqual(adaptive_weight([*rises, {"move": -5}]), 50)
        loss = india_trade("NSE", "Future", 1000, 1, 700, 20)
        self.assertEqual(loss["capital"], "3750.00")
        self.assertLess(float(loss["return_pct"]), -100)
        self.assertEqual(loss["charges"]["Illustrative income tax"], "0.00")

    def test_analyst(self):
        import json

        from finos.analyst import DEFAULT, compare

        self.register()
        with patch.object(
            tutor, "explain", return_value=json.dumps(DEFAULT)
        ) as provider:
            result = self.command("analyst", op="generate")
            self.assertIn("AI-generated", result.text)
            self.assertEqual(provider.call_args.args[1], {"intent": "education"})
        answers = dict(enumerate(["120", "40", "400", "600", "333.33", "180"]))
        result = self.command(
            "analyst", 1, op="grade", **{str(i): a for i, a in answers.items()}
        )
        self.assertIn("Competency report · 6/6", result.text)
        self.assertEqual(list(compare("2008", 0))[1][1:], (1000, 0, 0))
        self.assertIn(
            "Competency report · 6/6",
            self.command("analyst", 2, op="model", rate="0").text,
        )
        with patch.object(tutor, "explain", return_value='{"sales":0}'):
            self.assertIn(
                "AI case unavailable", self.command("analyst", 2, op="generate").text
            )
        wrong = self.command(
            "analyst", 3, op="grade", **{str(i): "0" for i in range(6)}
        )
        self.assertIn("Competency report · 0/6", wrong.text)
        self.assertIn(
            "Review your last exam gaps", self.client.get("/learn/lab/roadmap").text
        )

    def test_snapshots(self):
        from finos.backup import daily_snapshot, verify_recovery

        self.register()
        first = daily_snapshot(self.path)
        for i in range(1, 9):
            (first.parent / f"2001-01-{i:02}.sqlite3").touch()
        self.assertEqual(first, daily_snapshot(self.path))
        self.assertEqual(len(list(first.parent.glob("*.sqlite3"))), 7)
        verify_recovery(first)

    def test_plan_uses_closed_sales(self):
        self.register()
        for side in ("buy", "sell"):
            self.post(
                "/markets/AAPL",
                side=side,
                units="1",
                **base.FinOSTest.order(self, "AAPL"),
            )
            page = self.client.get("/learn/lab/roadmap")
            self.assertEqual("Last 1 simulated spot" in page.text, side == "sell")
