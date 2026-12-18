import unittest
from unittest.mock import patch

from werkzeug.datastructures import MultiDict

from finos import exchange_lab as exchange
from finos import quant_lab as quant
from finos import tutor
from finos.workshop import SERIES
from tests import test_finos as base


class MarketCases(unittest.TestCase):
    def test_book(self):
        s = exchange.initial()
        exchange.update(s, {"op": "buy", "qty": "20", "limit": "101"})
        self.assertEqual((s["cash"], s["shares"]), (8182, 58))
        self.assertEqual(exchange.levels(s, "buy")[0], (102, 36))
        exchange.update(s, {"op": "sell", "qty": "999"})
        self.assertEqual(s["shares"], 0)
        self.assertIn("941 cancelled", s["history"][0][1])
        exchange.advance(s)
        self.assertEqual(exchange.levels(s, "buy")[0], (108, 6))
        exchange.advance(s)
        self.assertFalse(exchange.levels(s, "sell"))
        with self.assertRaises(ValueError):
            exchange.update(s, {"op": "buy", "qty": "1"})

    def test_capital_events(self):
        s = exchange.initial()

        def value():
            return s["cash"] + s["price"] * s["shares"]

        for _ in range(4):
            exchange.advance(s)
        self.assertEqual(s["rights"], 10)
        exchange.update(s, {"op": "exercise"})
        self.assertEqual((s["shares"], s["cash"]), (50, 9200))
        with self.assertRaises(ValueError):
            exchange.update(s, {"op": "exercise"})
        exchange.advance(s)
        before = value()
        exchange.advance(s)
        self.assertEqual(s["shares"], 100)
        self.assertEqual(value(), before)
        exchange.update(s, {"op": "sell", "qty": "1"})
        before = value()
        for _ in range(2):
            exchange.advance(s)
            self.assertEqual(value(), before)
        self.assertEqual(s["issuer"], "Summit")
        exchange.advance(s)
        final = s["cash"] + s["shares"] * 95
        exchange.advance(s)
        self.assertEqual((s["cash"], s["shares"]), (final, 0))
        self.assertEqual(exchange.update(s, {"op": "restart"}), exchange.initial())

    def test_settlement_and_tax(self):
        fields = {
            "date": "2024-10-01",
            "cost": 100000,
            "proceeds": 150000,
            "months": 13,
            "prior": 100000,
        }
        r = exchange.delivery(fields)
        self.assertEqual((r["settle"], r["tax"]), ("2024-10-03", "3125.00"))
        fields.update(date="2024-10-04", months=12)
        r = exchange.delivery(fields)
        self.assertEqual((r["settle"], r["tax"]), ("2024-10-07", "10000.00"))
        for closed in ("2024-10-02", "2024-10-05"):
            with self.assertRaises(ValueError):
                exchange.delivery({**fields, "date": closed})

    def test_halts(self):
        for level, clock, expected in [
            (10, "10:00", "11:00"),
            (10, "13:00", "13:30"),
            (10, "14:30", "No halt"),
            (15, "12:59", "14:59"),
            (15, "13:00", "14:00"),
            (15, "14:00", "Closed"),
            (20, "10:00", "Closed"),
        ]:
            self.assertIn(
                expected, exchange.breaker({"threshold": level, "clock": clock})
            )
        with self.assertRaises(ValueError):
            exchange.breaker({"threshold": 10, "clock": "17:00"})
        self.assertEqual(
            exchange.delivery(
                {
                    "date": "2024-10-31",
                    "cost": 10,
                    "proceeds": 10,
                    "months": 1,
                    "prior": 0,
                }
            )["settle"],
            "2024-11-04",
        )

    def test_forward_only(self):
        altered = [
            {**row, "MSFT": "120"} if i >= 131 else row for i, row in enumerate(SERIES)
        ]
        a = quant.walk(SERIES, "MSFT", 10)["folds"]
        b = quant.walk(altered, "MSFT", 10)["folds"]
        self.assertEqual(len(a), 4)
        for k in ("training", "window"):
            self.assertEqual(a[0][k], b[0][k])
        self.assertNotEqual(a[0]["hold"], b[0]["hold"])
        self.assertAlmostEqual(quant.run([100] * 10, 2, 10, 0, 100)[0], 0.99**2)

    def test_frontier(self):
        result = quant.view(MultiDict([("cap", "0")]))
        self.assertIsNone(result["target"])
        for a, b in zip(result["edge"], result["edge"][1:]):
            self.assertLess(a["vol"], b["vol"])
            self.assertLess(a["annual"], b["annual"])
            self.assertEqual(sum(a["weights"]), 100)


class Routes(unittest.TestCase):
    post, register, hidden, rows = (
        getattr(base.FinOSTest, k) for k in ("post", "register", "hidden", "rows")
    )

    def setUp(self):
        base.FinOSTest.setUp(self)
        self.register()

    def test_mix_and_tutor(self):
        url = "/learn/lab/india"
        self.post(url, version="0", op="breaker", threshold="20", clock="10:00")
        result = self.post(
            url,
            version="1",
            op="delivery",
            date="2024-10-01",
            cost="100000",
            proceeds="150000",
            months="13",
            prior="100000",
        )
        self.assertIn("Closed for the rest", result.text)
        self.assertIn("3125.00", result.text)
        result = self.post(
            "/tutor/teach",
            subject="page",
            screen="learn.school.lab",
            module="quant",
            symbol="AAPL",
            cap="0",
        )
        self.assertIn("No eligible allocation", result.json["answer"])

    def test_market_isolation(self):
        before = self.rows("SELECT cash FROM users")
        url = "/learn/lab/exchange"
        fields = {"version": "0", "op": "buy", "qty": "21"}
        self.assertIn("21/21 shares", self.post(url, **fields).text)
        self.assertEqual(self.post(url, **fields).status_code, 409)
        self.assertEqual(before, self.rows("SELECT cash FROM users"))
        self.assertFalse(self.rows("SELECT * FROM trades"))
        self.assertIn("No mix fits", self.client.get("/learn/lab/quant?cap=0").text)

    def test_report_and_memo(self):
        for i, name in enumerate(("Apple", "Microsoft")):
            note = name + " evidence on receivables and customer payments."
            self.post(
                "/learn/lab/course",
                version=str(i),
                op="report",
                company=name,
                margin="24",
                fcf="108807",
                note=note,
            )
        with (
            patch.object(tutor, "enabled", return_value=True),
            patch.object(tutor, "explain", return_value="Check the note.") as explain,
        ):
            r = self.post("/tutor/teach", subject="memo", company="Apple")
            self.assertEqual(r.status_code, 200)
            self.assertIn("Apple evidence", str(explain.call_args))
            self.assertNotIn("Microsoft evidence", str(explain.call_args))
            with patch("finos.teaching.preferences", return_value={"sharing": 0}):
                self.assertEqual(
                    self.post(
                        "/tutor/teach", subject="memo", company="Apple"
                    ).status_code,
                    403,
                )
            self.assertEqual(explain.call_count, 1)
        result = self.client.get("/learn/progress.csv")
        self.assertIn("Revision date", result.text)
        self.assertNotIn("receivables and customer", result.text)
        self.assertIn("Skill Map", self.client.get("/learn/progress").text.title())
