import unittest

import tests.test_finos as base


class ProTest(unittest.TestCase):
    setUp, hidden, post, register = (base.FinOSTest.__dict__[n] for n in ("setUp", "hidden", "post", "register"))

    def test_pages_render(self):
        self.register("pro1")
        for path in ("/overview", "/analytics", "/alerts", "/leaderboard", "/api/quotes"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_alert_fires_on_advance(self):
        self.register("pro2")
        self.post("/alerts", symbol="AAPL", direction="above", price="200.00")
        self.assertIn(b"above $200.00", self.client.get("/alerts").data)
        self.post("/portfolio/advance", stage="0")
        self.assertIn(b"Triggered", self.client.get("/alerts").data)

    def test_alert_rejects_already_met(self):
        self.register("pro3")
        r = self.post("/alerts", symbol="AAPL", direction="above", price="100")
        self.assertIn(b"already above", r.data)

    def test_overview_news_after_advance(self):
        self.register("pro4")
        self.post("/portfolio/advance", stage="0")
        self.assertIn(b"news", self.client.get("/overview").data.lower())

    def test_quotes_requires_login(self):
        self.assertEqual(self.client.get("/api/quotes").status_code, 401)


if __name__ == "__main__":
    unittest.main()
