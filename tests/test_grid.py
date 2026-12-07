import unittest

from finos.grid import crossed_rungs, levels_between, run_grid


def fixture():
    return [
        dict(trade_date=f"2020-02-{index:02}", open_cents=opening, close_cents=close, volume=volume, batch_id=1)
        for index, (opening, close, volume) in enumerate([
            (12100, 12100, 1000), (12100, 10900, 1000), (10800, 9900, 1000),
            (9800, 12000, 300), (12100, 12000, 1000), (12000, 10900, 1000),
            (11300, 10900, 1000), (10900, 10500, 1000), (10500, 9900, 1000),
            (9800, 9800, 1000),
        ], 1)
    ]


class GridTest(unittest.TestCase):
    def test_level_order_and_unique_cent_ticks(self):
        self.assertEqual(levels_between(100, 105, 3), [100, 101, 103, 105])
        self.assertEqual(crossed_rungs([100, 110, 120], 125, 100), [(1, True), (0, True)])
        self.assertEqual(crossed_rungs([100, 110, 120], 100, 120), [(0, False), (1, False)])
        for levels in ((110, 100, 2), (100, 101, 2), (100, 200, 21)):
            with self.assertRaises(ValueError):
                levels_between(*levels)

    def test_rung_inventory_partial_exit_and_no_fill_after_adverse_gap(self):
        result = run_grid(fixture(), 10_000, 12_000, 2, 25_000, 252)
        training = result["training"]
        self.assertEqual([(fill["date"], fill["side"], fill["level"], fill["quantity"]) for fill in training["trades"]],
                         [("2020-02-03", "Buy", 11000, 2), ("2020-02-04", "Buy", 10000, 2),
                          ("2020-02-05", "Sell", 11000, 2), ("2020-02-05", "Sell", 12000, 1)])
        self.assertEqual(result["holdout"]["trades"][0]["date"], "2020-02-10")
        self.assertEqual(result["holdout"]["trades"][0]["quantity"], 2)
        self.assertEqual(training["win_rate"], 1)

    def test_holdout_prices_cannot_change_training(self):
        series = fixture()
        original = run_grid(series, 10_000, 12_000, 2, 25_000, 252)
        series[8]["close_cents"] = 15_000
        updated = run_grid(series, 10_000, 12_000, 2, 25_000, 252)
        self.assertEqual(original["training"], updated["training"])
        self.assertNotEqual(original["holdout"], updated["holdout"])

    def test_grid_does_not_buy_above_crossed_level(self):
        series = fixture()
        series[2]["open_cents"] = 11_000
        training = run_grid(series, 10_000, 12_000, 2, 25_000, 252)["training"]
        self.assertFalse(any(fill["date"] == "2020-02-03" for fill in training["trades"]))
        self.assertEqual(training["trades"][0]["date"], "2020-02-04")
