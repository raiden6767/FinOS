import unittest

import tests.test_finos as base
from finos.db import get_db
from finos.portfolio_challenge import allocation_result, recovery_result


class LearningExerciseTest(unittest.TestCase):
    setUp, hidden, post, register = (
        base.FinOSTest.__dict__[name] for name in ("setUp", "hidden", "post", "register")
    )

    def test_guided_lab_predictions_and_account_isolation(self):
        path = "/learn/trading-lab"
        self.assertEqual(self.client.get(path).status_code, 302)
        self.register("trading_lab_student")
        self.assertEqual(self.post(path, order="market", fill="invalid").status_code, 400)
        market = self.post(path, order="market", fill="Opening", settlement="Rally")
        self.assertIn(b"exceeds your price limit", market.data)
        self.assertIn(b"$105.11", market.data)
        self.assertIn(b"Needs practice", self.client.get("/learn/progress").data)
        limit = self.post(path, order="limit", fill="Pullback", settlement="Recovery")
        self.assertIn(b"Skill demonstrated.", limit.data)
        self.assertIn(b"$98.10", limit.data)
        self.post(path, order="market", fill="Opening", settlement="Rally")
        exported = self.client.get("/settings/export.json").get_json()
        self.assertEqual(exported["skills"], [{"activity": "trading-lab", "attempts": 3, "mastered": 1}])
        self.assertEqual(exported["cash_cents"], 1_000_000)
        self.assertEqual(exported["trades"], [])
        self.post("/portfolio/reset", confirm="RESET")
        self.assertEqual(self.client.get("/settings/export.json").get_json()["skills"], exported["skills"])
        self.client = self.app.test_client()
        self.register("other_student")
        self.assertEqual(self.client.get("/settings/export.json").get_json()["skills"], [])

    def test_company_and_recovery_are_recorded(self):
        self.register("comparison_student")
        response = self.post("/learn/company-comparison", preference="cedar", cash_flow="harbor",
                             valuation="harbor", evidence="maturities")
        self.assertIn(b"3 of 3 evidence questions correct", response.data)
        self.assertIn(b"Cedar has less total debt", response.data)
        fields = {"goal": "near-term", "stocks": "20", "bonds": "40", "cash": "40"}
        path = "/learn/portfolio-challenge"
        self.assertEqual(self.post(path, **fields, action="recover", revised_stocks="120").status_code, 400)
        self.post(path, **fields, action="reflect", driver="stocks")
        response = self.post(path, **fields, action="recover",
                             revised_stocks="40", revised_bonds="40", revised_cash="20")
        for amount in (b"$10,118.40", b"$9,676.00", b"$9,276.00"):
            self.assertIn(amount, response.data)
        with self.app.app_context():
            rows = get_db().execute("SELECT activity, attempts, mastered FROM skill_progress ORDER BY activity")
            self.assertEqual([tuple(row) for row in rows], [
                ("company-comparison", 1, 1), ("downturn/near-term", 1, 1), ("recovery/near-term", 1, 1),
            ])

    def test_practice_attempts_keep_a_previously_demonstrated_skill(self):
        self.register("practice_progress")
        path = "/learn/practice/limit-order"
        self.post(path, choice="1")
        self.post(path, choice="0")
        with self.app.app_context():
            row = get_db().execute("SELECT attempts, mastered FROM skill_progress").fetchone()
            self.assertEqual(tuple(row), (2, 1))

    def test_rebalance_conserves_cents_before_recovery(self):
        downturn = allocation_result((33, 33, 34), (-25, -5, 0))
        downturn["end"] += 1
        result = recovery_result(downturn, downturn, (33, 33, 34))
        self.assertEqual(sum(value for _, value, _ in result["rows"]), downturn["end"])
