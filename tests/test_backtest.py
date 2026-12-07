import unittest

from finos.backtest import START_CASH, run


def bars(prices, volume=200):
    return [
        dict(trade_date=f"2020-01-{day:02}", open_cents=10_000, close_cents=close, volume=volume, batch_id=1)
        for day, close in enumerate(prices, 1)
    ]


class BacktestTest(unittest.TestCase):
    def test_execution_uses_prior_close_at_next_open_with_exact_cost(self):
        prices = [9_000, 10_000, 11_000, 7_000, 7_000, 6_000, 7_000, 8_000, 9_000, 10_000]
        result = run(bars(prices), 2, 3, 252)
        training = result["training"]
        buy, sell = training["trades"]
        self.assertEqual((buy["signal"], buy["date"], buy["quantity"], buy["price"], buy["fee"]),
                         ("2020-01-03", "2020-01-04", 2, 10_010, 20))
        self.assertEqual((sell["date"], sell["quantity"], sell["price"], sell["fee"]),
                         ("2020-01-05", 2, 9_990, 20))
        self.assertEqual(training["costs"], 80)
        self.assertEqual(training["equity"][-1]["close"], START_CASH - 80)
        self.assertAlmostEqual(training["benchmark"], -0.3)
        self.assertEqual(training["win_rate"], 0)
        changed = run(bars(prices[:7] + [20_000] * 3), 2, 3, 252)
        self.assertEqual(training, changed["training"])

    def test_zero_liquidity_has_no_trades_or_undefined_ratios(self):
        result = run(bars([10_000] * 10, volume=0), 2, 3, 252)
        for segment in (result["training"], result["holdout"]):
            self.assertEqual(segment["trades"], [])
            self.assertEqual(segment["total_return"], 0)
            self.assertIsNone(segment["win_rate"])
            self.assertIsNone(segment["profit_factor"])
            self.assertIsNone(segment["sharpe"])
            self.assertIsNone(segment["sortino"])

    def test_short_range_and_invalid_windows_are_rejected(self):
        with self.assertRaises(ValueError):
            run(bars([10_000] * 4), 2, 3, 252)
        with self.assertRaises(ValueError):
            run(bars([10_000] * 10), 4, 3, 252)

    def test_selection_uses_only_training_and_shares_warmup(self):
        prices = [10_000 + (index % 6) * 250 for index in range(28)]
        first = run(bars(prices), 3, 6, 252, optimize=True)
        other = run(bars(prices[:19] + [25_000] * 9), 3, 6, 252, optimize=True)
        self.assertEqual(first["search"], other["search"])
        self.assertEqual(first["training"], other["training"])
        self.assertNotEqual(first["holdout"], other["holdout"])
        candidates = first["search"]["candidates"]
        self.assertLessEqual(len(candidates), 25)
        self.assertGreater(len(candidates), 1)
        self.assertEqual((first["fast"], first["slow"]), (candidates[0]["fast"], candidates[0]["slow"]))
        self.assertEqual(first["search"]["warmup"], max(row["slow"] for row in candidates))
        self.assertTrue(all(left["total_return"] >= right["total_return"] for left, right in zip(candidates, candidates[1:])))
