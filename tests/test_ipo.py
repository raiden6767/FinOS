import re
import unittest

from finos.db import get_db
import tests.test_finos as base


class IPOTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def sub(self, symbol, shares):
        return self.post(f"/ipo/{symbol}", shares=str(shares))

    def test_unlisted_ticket_redirects_and_trade_404(self):
        self.register("ipo1")
        self.assertEqual(self.client.get("/markets/NVRA").status_code, 302)
        self.assertNotIn(b"NVRA", self.client.get("/markets").data)

    def test_subscription_reserves_cash_and_allocates_on_listing(self):
        self.register("ipo2")
        self.sub("NVRA", 100)
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM ipo_subscriptions").fetchone()
            self.assertEqual(row["reserved_cash"], 240_000)
        self.post("/ipo/NVRA", action="cancel")
        self.sub("NVRA", 100)
        self.post("/portfolio/advance", stage="0")
        with self.app.app_context():
            db = get_db()
            row = db.execute("SELECT * FROM ipo_subscriptions").fetchone()
            self.assertEqual((row["status"], row["allocated_shares"]), ("allocated", 22))
            self.assertEqual(db.execute("SELECT cash FROM users").fetchone()[0], 1_000_000 - 22 * 2400)
            self.assertEqual(db.execute("SELECT units FROM positions WHERE symbol='NVRA'").fetchone()[0], 22_000)
        self.assertEqual(self.client.get("/markets/NVRA").status_code, 200)

    def test_cannot_oversubscribe(self):
        self.register("ipo3")
        self.sub("LUMA", 10_000)
        with self.app.app_context():
            self.assertIsNone(get_db().execute("SELECT 1 FROM ipo_subscriptions").fetchone())


if __name__ == "__main__":
    unittest.main()
