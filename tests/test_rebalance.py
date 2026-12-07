import unittest

from finos.backtest import START_CASH
from finos.rebalance import run_rebalance


def series(closes, opening=10_000, batch=1):
    return [
        dict(trade_date=f"2020-02-{day:02}", open_cents=opening, close_cents=close, volume=100_000, batch_id=batch)
        for day, close in enumerate(closes, 1)
    ]


class RebalanceTest(unittest.TestCase):
    def test_drifts_rebalance_with_sells_before_buys(self):
        first = series([10_000, 20_000, 20_000, 20_000, 20_000, 20_000, 20_000, 10_000, 10_000, 10_000])
        for row in first[2:7]:
            row["open_cents"] = 20_000
        second = series([10_000] * 10, batch=2)
        result = run_rebalance(first, second, ["A", "B"], 50, 1, 252)
        trades = result["training"]["trades"]
        self.assertEqual([(fill["instrument"], fill["side"], fill["quantity"]) for fill in trades[:4]],
                         [("A", "Buy", 500), ("B", "Buy", 498), ("A", "Sell", 126), ("B", "Buy", 250)])
        self.assertEqual([fill["date"] for fill in trades[:4]], ["2020-02-02"] * 2 + ["2020-02-03"] * 2)
        self.assertGreaterEqual(result["training"]["ending_cash"], 0)
        self.assertAlmostEqual(result["training"]["benchmark"], .5)
        self.assertEqual(result["batches"], [1, 2])

    def test_shared_calendar_and_independent_holdout(self):
        first = series([10_000] * 12)
        second = series([10_000] * 12, batch=2)
        del second[2]
        original = run_rebalance(first, second, ["A", "B"], 60, 2, 252)
        self.assertEqual(original["count"], 11)
        self.assertNotIn("2020-02-03", [row["date"] for row in original["training"]["equity"]])
        self.assertEqual(original["holdout"]["trades"][0]["signal"], "2020-02-09")
        second[-1]["close_cents"] = 30_000
        updated = run_rebalance(first, second, ["A", "B"], 60, 2, 252)
        self.assertEqual(original["training"], updated["training"])
        self.assertNotEqual(original["holdout"], updated["holdout"])

    def test_liquidity_is_capped_separately_per_asset(self):
        first = series([10_000] * 6)
        second = series([10_000] * 6, batch=2)
        first[0]["volume"] = 100
        second[0]["volume"] = 300
        result = run_rebalance(first, second, ["A", "B"], 50, 120, 252)
        self.assertEqual(result["training"]["ending_quantities"], [1, 3])
        self.assertEqual(result["training"]["ending_cash"], START_CASH - 40_080)
