import unittest
from math import exp

from finos.options import european, implied_volatility
from finos.xirr import calculate


class PricingTest(unittest.TestCase):
    def test_black_scholes_reference_and_parity(self):
        call = european(100, 100, 365, 0.05, 0, 0.2, 1)
        self.assertAlmostEqual(call.price, 10.45058357)
        self.assertAlmostEqual(call.delta, 0.63683065)
        self.assertAlmostEqual(call.gamma, 0.01876202)
        self.assertAlmostEqual(call.theta, -0.01757268)
        self.assertAlmostEqual(call.vega, 0.37524035)
        self.assertAlmostEqual(call.rho, 0.53232482)
        call = european(100, 110, 180, -0.02, 0.04, 0.35, 1)
        put = european(100, 110, 180, -0.02, 0.04, 0.35, -1)
        self.assertAlmostEqual(call.price - put.price, 100 * exp(-0.04 * 180 / 365) - 110 * exp(0.02 * 180 / 365))
        self.assertAlmostEqual(implied_volatility(100, 110, 180, -0.02, 0.04, put.price, -1), 0.35)
        self.assertAlmostEqual(implied_volatility(100, 110, 180, -0.02, 0.04, call.price, 1), 0.35)

    def test_option_expiry_zero_volatility_and_invalid_premium(self):
        quote = european(90, 100, 0, 0.05, 0, 0.2, -1)
        self.assertEqual(quote.price, 10)
        self.assertIsNone(quote.delta)
        self.assertAlmostEqual(european(100, 100, 365, 0.05, 0, 0, 1).price, 100 * (1 - exp(-0.05)))
        for days, premium in [(0, 5), (365, 0), (365, 100), (365, 99)]:
            with self.subTest(days=days, premium=premium), self.assertRaises(ValueError):
                implied_volatility(100, 100, days, 0, 0, premium, 1)


class XIRRTest(unittest.TestCase):
    def test_dated_and_unsorted_flows_with_same_day_netting(self):
        flows = "2021-01-01, 1100\n2020-01-02,-1200\n2020-01-02,200"
        self.assertAlmostEqual(calculate(flows)[0][1], 10)
        self.assertAlmostEqual(calculate("2020-01-02,-1000\n2021-01-01,900")[0][1], -10)
        half_year = "2020-01-02,-1000\n2020-07-02,1100"
        self.assertAlmostEqual(calculate(half_year)[0][1], (1.1 ** (365 / 182) - 1) * 100)

    def test_ambiguous_invalid_and_out_of_range(self):
        for flows in (
            "2020-01-02,-100\n2021-01-02,230\n2022-01-02,-132",
            "2020-01-02,100\n2021-01-02,130",
            "2020-02-31,-100\n2021-01-02,130",
            "2020-01-02,-100\n2020-01-02,130",
            "2020-01-02,-100\n2020-01-03,130",
        ):
            with self.subTest(flows=flows), self.assertRaises(ValueError):
                calculate(flows)
