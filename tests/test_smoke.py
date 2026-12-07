import unittest

import tests.test_finos as base
from finos.content import ASSETS


class SmokeTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    PAGES = ("/", "/overview", "/markets", "/portfolio", "/orders", "/ipo", "/analytics", "/alerts", "/leaderboard",
             "/funding", "/options", "/shorts", "/charts", "/replay", "/labs", "/api/quotes", "/watchlist" )

    def test_every_page_and_instrument_at_every_stage(self):
        self.register("smoke1")
        for stage in range(4):
            for path in self.PAGES:
                code = self.client.get(path).status_code
                self.assertIn(code, (200, 301, 302, 308, 404, 405), f"{path} stage {stage} -> {code}")
                self.assertLess(code, 500, f"{path} stage {stage}")
            for kind in ("Stock", "ETF", "Fund", "Bond", "Forex", "Crypto", "Future"):
                self.assertEqual(self.client.get(f"/markets?kind={kind}").status_code, 200)
            for symbol in ASSETS:
                for path in (f"/markets/{symbol}", f"/markets/{symbol}/depth", f"/api/market/{symbol}/candles"):
                    self.assertLess(self.client.get(path).status_code, 500, f"{path} stage {stage}")
            for symbol in ("AAPL", "EURUSD", "FXAIX"):
                self.assertLess(self.client.get(f"/options?symbol={symbol}").status_code, 500)
            if stage < 3:
                self.post("/portfolio/advance", stage=str(stage))

    def test_history_ends_at_session_price_and_calm_assets_stay_calm(self):
        from finos.market_series import daily_bars
        for asset in ASSETS.values():
            bars = daily_bars(asset, 2)
            self.assertEqual(bars[-1]["close"], asset.price(2))
        fx = daily_bars(ASSETS["EURUSD"], 0)
        self.assertLess(max(b["high"] for b in fx), ASSETS["EURUSD"].price(0) * 1.02)

    def test_errors_render_a_branded_page_and_api_errors_are_json(self):
        self.register("err1x")
        page = self.client.get("/definitely-missing")
        self.assertEqual(page.status_code, 404)
        self.assertIn(b"That page does not exist", page.data)
        api = self.client.get("/api/definitely-missing")
        self.assertEqual(api.status_code, 404)
        self.assertEqual(api.get_json()["error"], "Not Found")


if __name__ == "__main__":
    unittest.main()
