import math
import unittest

from finos.indicators import calculate


def bars(count, stride, volume=True):
    output = []
    for index in range(count):
        price = 100 + index * stride
        bar = {"close": price, "open": price, "high": price + 2, "low": price - 2}
        if volume:
            bar["volume"] = 100
        output.append(bar)
    return output


class IndicatorTest(unittest.TestCase):
    def test_trending_vector_and_warmup(self):
        data = calculate(bars(40, 10))
        self.assertIsNone(data[8]["indicators"]["sma"])
        first = data[9]["indicators"]
        self.assertEqual(first["sma"], 145)
        self.assertEqual(first["ema"], 145)
        self.assertEqual(first["wma"], 160)
        self.assertAlmostEqual(first["band_high"], 145 + 2 * math.sqrt(825))
        self.assertIsNone(data[13]["indicators"]["rsi"])
        self.assertEqual(data[14]["indicators"]["rsi"], 100)
        self.assertEqual(data[14]["indicators"]["mfi"], 100)
        self.assertEqual(data[14]["indicators"]["obv"], 1400)
        self.assertEqual(data[10]["indicators"]["roc"], 100)
        self.assertIsNone(data[24]["indicators"]["macd"])
        self.assertEqual(data[25]["indicators"]["macd"], 70)
        self.assertIsNone(data[32]["indicators"]["signal"])
        self.assertEqual(data[33]["indicators"]["signal"], 70)
        self.assertEqual(data[33]["indicators"]["histogram"], 0)

    def test_flat_and_missing_volume(self):
        result = calculate(bars(35, 0, volume=False))[-1]["indicators"]
        self.assertEqual(result["rsi"], 50)
        self.assertEqual(result["atr"], 4)
        self.assertEqual(result["stochastic"], 50)
        self.assertEqual(result["band_low"], 100)
        self.assertIsNone(result["obv"])
        self.assertIsNone(result["mfi"])

    def test_appending_bars_including_missing_volume_never_rewrites_prior_values(self):
        prefix = bars(35, 10)
        extended = bars(45, 10)
        extended[36].pop("volume")
        self.assertEqual(calculate(prefix), calculate(extended)[:35])
        self.assertIsNone(calculate(extended)[36]["indicators"]["obv"])
