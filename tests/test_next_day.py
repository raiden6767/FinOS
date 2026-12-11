import unittest

from finos.content import ASSETS, market_day
from finos.market_series import daily_bars
from tests.test_finos import FinOSTest


class NextDayTest(FinOSTest):
    def play_to_close(self):
        for _ in range(3):
            page = self.client.get("/portfolio")
            self.post("/portfolio/advance", stage=self.hidden(page, "stage"))
        self.post("/portfolio/close-session")

    def test_cannot_start_a_day_before_closing(self):
        self.register()
        self.post("/portfolio/next-day")
        self.assertEqual(self.rows("SELECT day, stage, session_closed FROM users"), [(0, 0, 0)])

    def test_next_day_reopens_trading_at_yesterdays_close(self):
        self.register()
        self.play_to_close()
        self.assertEqual(self.rows("SELECT day, stage, session_closed FROM users"), [(0, 3, 1)])
        page = self.client.get("/portfolio").get_data(as_text=True)
        self.assertIn("Start day 2", page)
        self.post("/portfolio/next-day")
        self.assertEqual(self.rows("SELECT day, stage, session_closed FROM users"), [(1, 0, 0)])
        self.assertIn("Advance market", self.client.get("/portfolio").get_data(as_text=True))
        asset = ASSETS["AAPL"]
        with market_day(1):
            opening = asset.price(0)
        self.assertEqual(opening, asset.price(3))            # day 1 opens exactly at day 0's close
        # it can be closed again and a third day opened
        self.play_to_close()
        self.post("/portfolio/next-day")
        self.assertEqual(self.rows("SELECT day FROM users"), [(2,)])

    def test_day_prices_are_deterministic_and_listed(self):
        with market_day(2):
            a = [ASSETS[s].price(i) for s in ("AAPL", "EURUSD" if "EURUSD" in ASSETS else "AAPL") for i in range(4)]
            self.assertTrue(all(price > 0 for price in a))
            self.assertTrue(all(asset.listed(0) for asset in ASSETS.values()))      # IPOs stay listed
        with market_day(2):
            self.assertEqual(a[:4], [ASSETS["AAPL"].price(i) for i in range(4)])
        self.assertEqual(len(daily_bars(ASSETS["AAPL"], 0)), 20)
        with market_day(1):
            self.assertEqual(len(daily_bars(ASSETS["AAPL"], 2)), 19 + 4 + 3)

    def test_holdings_and_equity_carry_over(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.play_to_close()
        self.post("/portfolio/next-day")
        self.assertEqual(self.rows("SELECT symbol FROM positions"), [("AAPL",)])
        self.assertEqual(self.client.get("/leaderboard").status_code, 200)


if __name__ == "__main__":
    unittest.main()
