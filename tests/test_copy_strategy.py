import unittest

from finos.copy_strategy import Profile, run_copy


def bars():
    prices = [9000, 10000, 11000, 11000, 8000, 8000] * 3
    return [dict(trade_date=f"2020-02-{index:02}", open_cents=10000, close_cents=price, volume=100000, batch_id=1)
            for index, price in enumerate(prices, 1)]


class CopyStrategyTest(unittest.TestCase):
    profile = Profile("Test trend", 2, 3, 60)

    def test_follower_waits_for_actual_leader_fill_and_uses_separate_cash(self):
        data = bars()
        result = run_copy(data, self.profile, 25, 252)
        training = result["training"]
        leader_buy = training["leader"]["trades"][0]
        follower_buy = training["trades"][0]
        self.assertEqual((leader_buy["date"], follower_buy["date"]), ("2020-02-04", "2020-02-05"))
        self.assertEqual(follower_buy["signal"], leader_buy["date"])
        self.assertLess(follower_buy["quantity"], leader_buy["quantity"])
        self.assertEqual(follower_buy["quantity"], 249)
        for segment in (training, result["holdout"]):
            for trade in segment["trades"]:
                self.assertLess(trade["signal"], trade["date"])

    def test_zero_liquidity_for_leader_delays_the_follower(self):
        data = bars()
        data[2]["volume"] = 0
        training = run_copy(data, self.profile, 25, 252)["training"]
        self.assertEqual(training["leader"]["trades"][0]["date"], "2020-02-05")
        self.assertEqual(training["trades"][0]["date"], "2020-02-06")

    def test_changing_holdout_prices_leaves_training_unchanged(self):
        data = bars()
        before = run_copy(data, self.profile, 25, 252)
        data[-1]["close_cents"] = 34000
        after = run_copy(data, self.profile, 25, 252)
        self.assertEqual(before["training"], after["training"])
        self.assertNotEqual(before["holdout"], after["holdout"])
