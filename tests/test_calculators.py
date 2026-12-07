from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from finos import create_app
from finos.calculators import CALCULATORS


class CalculatorTest(unittest.TestCase):
    def calculate(self, name, inputs):
        calculator = CALCULATORS[name]
        return [value for _, value, _ in calculator.compute(
            *(field.parse(raw) for field, raw in zip(calculator.fields, inputs, strict=True))
        )]

    def test_savings_and_inflation_vectors(self):
        cases = [
            ("compound-interest", ("1000", "10", "2", "1"), ("1210", "210")),
            ("sip", ("100", "0", "12"), ("1200", "1200", "0")),
            ("sip", ("100", "12", "2"), ("201", "200", "1")),
            ("cagr", ("100", "121", "2"), ("10",)),
            ("cagr", ("100", "0", "2"), ("-100",)),
            ("inflation", ("110", "10", "1"), ("121", "100")),
        ]
        for name, inputs, expected in cases:
            with self.subTest(name=name, inputs=inputs):
                self.assertEqual(self.calculate(name, inputs), list(map(Decimal, expected)))

    def test_portfolio_and_trading_vectors(self):
        cases = [
            ("position-size", ("1000", "2", "10", "9.50"), ("40", "400", "20")),
            ("position-size", ("1000", "5", "100", "99"), ("10", "1000", "10")),
            ("margin", ("1000", "40", "25"), ("400", "250")),
            ("short-pnl", ("10", "100", "120", "36.5", "10", "5"), ("-200", "10", "-215")),
            ("dividend", ("10", "2", "25"), ("20", "8")),
            ("brokerage", ("1000", "10", "2"), ("3",)),
            ("allocation", ("1000", "20", "250"), ("200", "-50")),
            ("option-payoff", ("100", "5", "80", "2", "100", "2", "2"), ("4000", "-3000")),
        ]
        for name, inputs, expected in cases:
            with self.subTest(name=name, inputs=inputs):
                self.assertEqual(self.calculate(name, inputs), list(map(Decimal, expected)))

    def test_bond_at_par_discount_and_premium(self):
        for price, check in [("1000", self.assertAlmostEqual), ("900", self.assertGreater),
                             ("1100", self.assertLess)]:
            annual_yield, coupon = self.calculate("bond-yield", (price, "1000", "5", "10"))
            check(annual_yield, Decimal(5))
            self.assertEqual(coupon, 50)

    def test_inputs_and_related_constraints(self):
        for name, inputs in [
            ("sip", ("100", "Infinity", "12")),
            ("compound-interest", ("NaN", "10", "2", "12")),
            ("sip", ("100", "0", "0.5")),
            ("position-size", ("1000", "2", "10", "10")),
            ("margin", ("1000", "20", "25")),
            ("allocation", ("1000", "20", "1250")),
            ("cagr", ("0", "100", "2")),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.calculate(name, inputs)

    def test_browser_forms_validate_and_calculate(self):
        with TemporaryDirectory() as directory:
            app = create_app({"TESTING": True, "DATABASE": Path(directory) / "test.sqlite3"})
            client = app.test_client()
            url = "/labs/calculators/sip"
            self.assertEqual(client.get(url).status_code, 302)
            with client.session_transaction() as session:
                csrf = session["csrf"]
            client.post("/register", data={"username": "calculator_user",
                                           "password": "test-password", "csrf": csrf})
            self.assertIn(b"Monthly SIP", client.get("/labs/calculators").data)
            with client.session_transaction() as session:
                csrf = session["csrf"]
            data = dict(csrf=csrf, payment="100", rate="0", months="12")
            result = client.post(url, data=data)
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"$1,200.00", result.data)
            data["months"] = "0"
            result = client.post(url, data=data)
            self.assertEqual(result.status_code, 422)
            self.assertIn(b"Months must be between", result.data)
            xirr_url = "/labs/calculators/xirr"
            self.assertIn(b"<textarea", client.get(xirr_url).data)
            data = dict(csrf=csrf, cashflows="2020-01-02,-1000\n2021-01-01,1100")
            self.assertIn(b"10.00%", client.post(xirr_url, data=data).data)
            price_url = "/labs/calculators/option-pricing"
            data = dict(csrf=csrf, spot="100", strike="100", days="365", rate="5",
                        dividends="0", volatility="20", kind="1")
            self.assertIn(b"$10.45", client.post(price_url, data=data).data)
            data["days"] = "0"
            self.assertIn(b"Unavailable", client.post(price_url, data=data).data)
