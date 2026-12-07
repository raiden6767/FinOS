import unittest

from finos.db import get_db
import tests.test_finos as base


class AdvancedTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def buy(self, symbol, units):
        r = self.client.get(f"/markets/{symbol}")
        self.post(f"/markets/{symbol}", side="buy", order_type="market", units=units, stage="0", confirm="1", order_id=self.hidden(r, "order_id"))

    def rows(self):
        with self.app.app_context():
            return [tuple(r) for r in get_db().execute("SELECT status, order_type, stop_price FROM spot_limits ORDER BY id")]

    def test_oco_cancels_sibling_and_reconciles(self):
        self.register("adv1")
        self.buy("BTC", "0.1")  # crypto settles immediately
        self.post("/markets/BTC/advanced", kind="oco", units="0.1", take="70000", stop="60000")
        self.assertEqual([r[0] for r in self.rows()], ["open", "open"])
        self.post("/portfolio/advance", stage="0")  # BTC 116% -> take-profit fills
        self.assertEqual(sorted(r[0] for r in self.rows()), ["cancelled", "filled"])
        with self.app.app_context():
            from finos.ledger import reconcile
            self.assertTrue(all(not errors for errors in reconcile(get_db())))

    def test_trailing_stop_ratchets_then_triggers(self):
        self.register("adv2")
        self.buy("BTC", "0.1")
        self.post("/markets/BTC/advanced", kind="trailing", units="0.1", trail="10")
        before = self.rows()[0][2]
        self.post("/portfolio/advance", stage="0")  # price rises 16%: stop ratchets up
        self.assertGreater(self.rows()[0][2], before)
        self.post("/portfolio/advance", stage="1")  # price falls to 80% -> stop hit
        self.assertEqual(self.rows()[0][0], "filled")

    def test_day_order_expires(self):
        self.register("adv3")
        r = self.client.get("/markets/AAPL")
        self.post("/markets/AAPL", side="buy", order_type="limit", limit_price="100", units="1", stage="0", tif="day",
                  order_id=self.hidden(r, "order_id"))
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.rows()[0][0], "expired")

    def test_ioc_rejects_non_marketable(self):
        self.register("adv4")
        r = self.client.get("/markets/AAPL")
        res = self.post("/markets/AAPL", side="buy", order_type="limit", limit_price="100", units="1", stage="0", tif="ioc",
                        order_id=self.hidden(r, "order_id"))
        self.assertIn(b"Immediate-or-cancel", res.data)
        self.assertEqual(self.rows(), [])


if __name__ == "__main__":
    unittest.main()


class BracketTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_bracket_places_oco_after_crypto_buy(self):
        self.register("brk1")
        r = self.client.get("/markets/BTC")
        self.post("/markets/BTC", side="buy", order_type="market", units="0.1", stage="0", confirm="1", order_id=self.hidden(r, "order_id"),
                  bracket_take="75000", bracket_stop="60000")
        with self.app.app_context():
            from finos.db import get_db
            rows = get_db().execute("SELECT status, order_type FROM spot_limits ORDER BY id").fetchall()
            self.assertEqual([tuple(x) for x in rows], [("open", "stop_market"), ("open", "limit")])
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM bracket_pending").fetchone()[0], 0)
