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

    def test_rules_allowlist_causal_equality_and_stop_after_gap(self):
        from finos.backtest import run_rules
        from finos.strategy_rules import Rules

        fields = dict(entry_indicator="roc", entry_operator="gte", entry_threshold="10",
                      exit_indicator="roc", exit_operator="lte", exit_threshold="-50", allocation="25", stop="5")
        rules = Rules.parse(fields)
        series = bars([10_000] * 10 + [11_000, 9_500, 10_500] + [10_000] * 12, volume=1_000_000)
        series[12]["open_cents"] = 8_000
        self.assertEqual(rules.signals(series)[10], True)
        result = run_rules(series, rules, 252)
        buy, sell = result["training"]["trades"][:2]
        self.assertEqual((buy["signal"], buy["date"], buy["quantity"]),
                         ("2020-01-11", "2020-01-12", 249))
        self.assertEqual((sell["signal"], sell["date"], sell["price"]),
                         ("2020-01-12", "2020-01-13", 7992))
        changed = [dict(row) for row in series]
        changed[17]["close_cents"] = 35_000
        self.assertEqual(result["training"], run_rules(changed, rules, 252)["training"])
        for update in (dict(entry_indicator="arbitrary"), dict(exit_operator="eval"),
                       dict(allocation="101"), dict(stop="-1"), dict(entry_threshold="1.1")):
            with self.subTest(update=update), self.assertRaises(ValueError):
                Rules.parse(dict(fields, **update))

    def test_conflicting_rule_signals_prioritize_exit(self):
        from finos.strategy_rules import Condition, Rules

        condition = Condition("sma_gap", "gte", 0)
        rules = Rules(condition, condition, 100, 0)
        self.assertEqual(rules.signals(bars([10_000] * 10)), [None] * 9 + [False])

    def test_dca_budget_and_period_reset(self):
        from finos.backtest import run_dca

        series = bars([10_000] * 10, volume=20000)
        result = run_dca(series, 50_000, 2, 252)
        training, holdout = result["training"], result["holdout"]
        self.assertEqual(training["scheduled"], 3)
        self.assertEqual([(trade["date"], trade["quantity"]) for trade in training["trades"]],
                         [("2020-01-02", 4), ("2020-01-04", 4), ("2020-01-06", 4)])
        self.assertEqual(holdout["scheduled"], 1)
        self.assertEqual(holdout["trades"][0]["date"], "2020-01-09")
        self.assertEqual(training["equity"][-1]["close"], START_CASH - 240)
        self.assertEqual(holdout["equity"][-1]["close"], START_CASH - 80)

    def test_dca_skips_illiquid_schedule_and_never_overspends(self):
        from finos.backtest import run_dca

        series = bars([10_000] * 10, volume=1_000_000)
        series[0]["volume"] = 0
        training = run_dca(series, START_CASH, 1, 252)["training"]
        self.assertEqual(training["scheduled"], 6)
        self.assertEqual(len(training["trades"]), 1)
        fill = training["trades"][0]
        self.assertEqual(fill["date"], "2020-01-03")
        self.assertLessEqual(fill["quantity"] * fill["price"] + fill["fee"], START_CASH)
        for cash, cadence in ((99, 1), (START_CASH + 1, 1), (100, 0)):
            with self.assertRaises(ValueError):
                run_dca(series, cash, cadence, 252)
