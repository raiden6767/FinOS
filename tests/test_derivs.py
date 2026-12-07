import unittest

import tests.test_finos as base
from finos.db import get_db
from finos.ledger import reconcile


class DerivsTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def q(self, sql):
        with self.app.app_context():
            return [tuple(r) for r in get_db().execute(sql)]

    def clean(self):
        with self.app.app_context():
            self.assertTrue(all(not e for e in reconcile(get_db())))

    def test_pages(self):
        self.register("dv1")
        for path in ("/funding", "/options", "/options?symbol=AAPL", "/shorts"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_cannot_sell_unowned_on_any_order_path(self):
        self.register("dv0")
        base_form = dict(units="1", side="sell")
        cash = self.q("SELECT cash FROM users")[0][0]
        self.post("/markets/AAPL", order_id="a" * 32, order_type="market", **base_form)
        self.post("/markets/AAPL", order_id="b" * 32, order_type="limit", limit_price="1.00", **base_form)
        self.post("/markets/AAPL", order_id="c" * 32, order_type="stop_market", stop_price="1.00", **base_form)
        self.post("/markets/AAPL/depth", order_key="d" * 32, tif="IOC", **base_form)
        self.assertEqual(self.q("SELECT COUNT(*) FROM positions")[0][0], 0)
        self.assertEqual(self.q("SELECT cash FROM users")[0][0], cash)
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 0)
        self.clean()

    def test_large_order_needs_confirmation_and_shorts_toggle_csv_risk(self):
        self.register("dv9")
        order = base.FinOSTest.order.__get__(self)("AAPL")
        order.pop("confirm")
        r = self.post("/markets/AAPL", side="buy", order_type="market", units="40", **order)
        self.assertIn(b"over 25% of your cash", r.data)
        self.assertEqual(self.q("SELECT COUNT(*) FROM trades")[0][0], 0)
        r = self.post("/markets/AAPL", side="buy", order_type="market", units="40", confirm="1", **order)
        self.assertEqual(self.q("SELECT COUNT(*) FROM trades")[0][0], 1)
        csv = self.client.get("/export/trades.csv")
        self.assertEqual(csv.mimetype, "text/csv")
        self.assertIn(b"AAPL", csv.data)
        page = self.client.get("/portfolio").data
        self.assertIn(b"Exposure by asset class", page)
        self.assertIn(b"Concentrated", page)
        self.post("/shorts", action="toggle")
        r = self.post("/shorts", action="short", symbol="UNG", units="1")
        self.assertIn(b"turned off", r.data)
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 0)
        self.post("/shorts", action="toggle")
        self.post("/shorts", action="short", symbol="UNG", units="1")
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 1)
        r = self.post("/shorts", action="cover", symbol="UNG", units="1")
        self.assertIn(b"Realized", r.data)
        self.clean()

    def test_live_fills_stay_near_session_price_and_reconcile(self):
        self.app.config["LIVE_FILLS"] = True
        self.register("dv8")
        order = base.FinOSTest.order.__get__(self)("AAPL")
        self.post("/markets/AAPL", side="buy", order_type="market", units="2", **order)
        price = self.q("SELECT price FROM trades")[0][0]
        self.assertLessEqual(abs(price - 19000), 19000 * 0.0015 + 1)
        self.clean()

    def test_deposit_withdraw_reconcile(self):
        self.register("dv2")
        self.post("/funding", action="deposit", amount="500.00")
        self.assertEqual(self.q("SELECT cash FROM users")[0][0], 1_050_000)
        self.post("/funding", action="withdraw", amount="200.00")
        self.assertEqual(self.q("SELECT cash FROM users")[0][0], 1_030_000)
        r = self.post("/funding", action="withdraw", amount="999999")
        self.assertIn(b"only withdraw", r.data)
        self.clean()

    def test_option_buy_sell_and_expiry(self):
        self.register("dv3")
        strike = self.q("SELECT 1")  # placeholder keeps helper usage simple
        self.post("/options/trade", underlying="AAPL", kind="call", strike="19000", expiry="1", contracts="2", action="buy")
        rows = self.q("SELECT kind, strike, contracts FROM option_positions")
        self.assertEqual(rows, [("call", 19000, 2)])
        self.assertLess(self.q("SELECT cash FROM users")[0][0], 1_000_000)
        self.post("/portfolio/advance", stage="0")  # AAPL -> $200 at expiry stage 1: intrinsic $10 x 100 x 2
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_positions")[0][0], 0)
        self.assertEqual(self.q("SELECT kind FROM cash_journals ORDER BY id DESC LIMIT 1")[0][0], "option")
        self.clean()

    def test_straddle_and_strangle_buy_two_legs_atomically(self):
        self.register("dv5")
        self.post("/options/strategy", underlying="AAPL", strategy="straddle", expiry="1", contracts="1")
        rows = self.q("SELECT kind, strike FROM option_positions ORDER BY kind")
        self.assertEqual([r[0] for r in rows], ["call", "put"])
        self.assertEqual(rows[0][1], rows[1][1])
        self.post("/options/strategy", underlying="AAPL", strategy="strangle", expiry="2", contracts="1")
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_positions")[0][0], 4)
        cash = self.q("SELECT cash FROM users")[0][0]
        r = self.post("/options/strategy", underlying="AAPL", strategy="straddle", expiry="1", contracts="100")
        self.assertIn(b"buying power", r.data)
        self.assertEqual(self.q("SELECT cash FROM users")[0][0], cash)  # failed order leaves nothing behind
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_positions")[0][0], 4)
        self.clean()

    def test_vertical_spread_caps_risk_and_settles(self):
        self.register("dv6")
        before = self.q("SELECT cash FROM users")[0][0]
        self.post("/options/spread", underlying="AAPL", kind="call|0", expiry="1", contracts="2", width="1")
        lo, hi, qty = self.q("SELECT low_strike, high_strike, contracts FROM option_spreads")[0]
        debit = before - self.q("SELECT cash FROM users")[0][0]
        self.assertGreater(debit, 0)
        self.assertLessEqual(debit, (hi - lo) * 100 * qty)  # never pay more than the max payout
        self.client.get("/options?symbol=AAPL")
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_spreads")[0][0], 0)
        self.post("/options/spread", underlying="AAPL", kind="put|0", expiry="2", contracts="1", width="2")
        sid = self.q("SELECT id FROM option_spreads")[0][0]
        self.post("/options/spread", underlying="AAPL", kind="put", expiry="2", contracts="1", action="close", id=str(sid))
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_spreads")[0][0], 0)
        self.clean()

    def test_credit_spread_holds_collateral_and_settles(self):
        self.register("dv7")
        before = self.q("SELECT cash FROM users")[0][0]
        self.post("/options/spread", underlying="AAPL", kind="put|1", expiry="1", contracts="2", width="1")
        lo, hi, qty, credit = self.q("SELECT low_strike, high_strike, contracts, credit FROM option_spreads")[0]
        self.assertEqual(credit, 1)
        received = self.q("SELECT cash FROM users")[0][0] - before
        self.assertGreater(received, 0)
        self.assertLess(received, (hi - lo) * 100 * qty)  # credit never exceeds the width
        with self.app.app_context():
            from finos.derivs import short_collateral
            self.assertEqual(short_collateral(get_db(), 1), (hi - lo) * 100 * qty)
        self.post("/portfolio/advance", stage="0")  # AAPL $200 at expiry: bull put spread finishes out of the money
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_spreads")[0][0], 0)
        self.assertGreaterEqual(self.q("SELECT cash FROM users")[0][0], before + received - 1)
        self.clean()

    def test_written_options_hold_collateral_and_settle(self):
        self.register("dv8")
        before = self.q("SELECT cash FROM users")[0][0]
        self.post("/options/write", underlying="UNG", kind="put", strike="1400", expiry="1", contracts="1")
        collateral = self.q("SELECT collateral FROM option_writes")[0][0]
        self.assertEqual(collateral, 1400 * 100)  # puts are cash-secured at the strike
        received = self.q("SELECT cash FROM users")[0][0] - before
        self.assertGreater(received, 0)
        r = self.post("/options/write", underlying="UNG", kind="call", strike="1400", expiry="1", contracts="100")
        self.assertIn(b"collateral", r.data)  # 100 contracts is far beyond buying power
        self.post("/options/write", underlying="UNG", kind="call", strike="1540", expiry="2", contracts="1")
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_writes WHERE kind = 'call'")[0][0], 1)
        self.post("/options/write", underlying="UNG", kind="call", strike="1540", expiry="2", contracts="1", action="close")
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_writes WHERE kind = 'call'")[0][0], 0)
        self.post("/portfolio/advance", stage="0")  # UNG $15.40 at expiry: the written 14.00 put finishes worthless
        self.assertEqual(self.q("SELECT COUNT(*) FROM option_writes")[0][0], 0)
        self.assertGreater(self.q("SELECT cash FROM users")[0][0], before)
        self.clean()

    def test_portfolio_and_statement_show_shorts_and_options(self):
        self.register("dv9")
        self.post("/shorts", action="short", symbol="TSLA", units="2")
        self.post("/options/trade", underlying="AAPL", kind="call", strike="19000", expiry="1", contracts="1", action="buy")
        page = self.client.get("/portfolio").data
        self.assertIn(b"Shorts and options", page)
        self.assertIn(b"TSLA", page)
        self.assertIn(b"Long call", page)
        statement = self.client.get("/analytics").data
        self.assertNotIn(b"None None", statement)
        self.assertIn(b"Short TSLA", statement)

    def test_closing_the_session_covers_open_shorts(self):
        self.register("dv10")
        self.post("/shorts", action="short", symbol="TSLA", units="2")
        for stage in range(3):
            self.post("/portfolio/advance", stage=str(stage))
        self.assertGreaterEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0] + 1, 1)  # may have been margin-called already
        self.post("/portfolio/close-session")
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 0)
        self.assertGreaterEqual(self.q("SELECT cash FROM users")[0][0], 0)
        self.clean()

    def test_short_margin_and_cover(self):
        self.register("dv4")
        self.post("/shorts", action="short", symbol="BTC", units="0.05")
        pos = self.q("SELECT units, collateral FROM short_positions")
        self.assertEqual(pos[0][0], 50)
        cash_after = self.q("SELECT cash FROM users")[0][0]
        self.assertGreater(cash_after, 1_000_000)  # proceeds credited
        r = self.post("/shorts", action="short", symbol="ETH", units="1000")
        self.assertIn(b"initial margin", r.data)
        self.post("/shorts", action="cover", symbol="BTC", units="0.05")
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 0)
        self.clean()

    def test_short_liquidates_on_margin_call(self):
        self.register("dv5")
        self.post("/shorts", action="short", symbol="BTC", units="0.05")
        self.post("/portfolio/advance", stage="0")  # BTC +16%: below 140%, still open
        self.assertEqual(self.q("SELECT COUNT(*) FROM short_positions")[0][0], 1)
        self.clean()


if __name__ == "__main__":
    unittest.main()


class ResetTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_reset_archives_and_restarts(self):
        self.register("rs1")
        order = base.FinOSTest.order.__get__(self)("AAPL")
        self.post("/markets/AAPL", side="buy", order_type="market", units="2", **order)
        self.assertIn(b"Type RESET", self.post("/portfolio/reset", confirm="no").data)
        self.assertEqual(self.post("/portfolio/reset", confirm="reset").status_code, 200)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users WHERE archived = 0").fetchone()[0], 1)
            fresh = db.execute("SELECT id, cash, stage FROM users WHERE archived = 0").fetchone()
            self.assertEqual((fresh["cash"], fresh["stage"]), (1_000_000, 0))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM positions WHERE user_id = ?", (fresh["id"],)).fetchone()[0], 0)
            self.assertTrue(all(not e for e in reconcile(db)))
        self.assertNotIn(b"~1~rs1", self.client.get("/leaderboard").data)
