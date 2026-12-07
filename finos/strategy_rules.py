"""Allowlisted, causal entry and exit conditions for historical backtests."""

from dataclasses import asdict, dataclass
from fractions import Fraction
from operator import ge, le

from .indicators import relative_index, smoothed

INDICATORS = {"sma_gap": "Close vs. SMA (10), %", "rsi": "RSI (14)", "roc": "Rate of change (10), %"}
OPERATORS = {"gte": "At or above", "lte": "At or below"}
COMPARE = {"gte": ge, "lte": le}


@dataclass(frozen=True)
class Condition:
    indicator: str
    operator: str
    threshold: int

    def check(self, value):
        return value is not None and COMPARE[self.operator](value, self.threshold)


@dataclass(frozen=True)
class Rules:
    entry: Condition
    exit: Condition
    allocation: int
    stop: int

    @classmethod
    def parse(cls, form):
        def condition(prefix):
            indicator = form.get(prefix + "_indicator")
            operator = form.get(prefix + "_operator")
            if indicator not in INDICATORS or operator not in OPERATORS:
                raise ValueError("Choose a supported indicator and comparison.")
            lower, upper = {"sma_gap": (-100, 1000), "roc": (-100, 1000), "rsi": (0, 100)}[indicator]
            return Condition(indicator, operator, number(prefix + "_threshold", lower, upper))

        def number(field, lower, upper):
            raw = form.get(field, "")
            if len(raw) > 5 or not raw.removeprefix("-").isascii() or not raw.removeprefix("-").isdigit():
                raise ValueError("Thresholds, allocation and stop must be whole numbers.")
            value = int(raw)
            if not lower <= value <= upper:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} must be between {lower} and {upper}.")
            return value

        return cls(condition("entry"), condition("exit"), number("allocation", 1, 100), number("stop", 0, 99))

    def signals(self, bars):
        closes = [bar["close_cents"] for bar in bars]
        changes = [closing - opening for opening, closing in zip(closes, closes[1:])]
        advances = smoothed([max(change, 0) for change in changes], 14, 1 / 14)
        declines = smoothed([max(-change, 0) for change in changes], 14, 1 / 14)
        signals = []
        for index, close in enumerate(closes):
            readings = dict(
                sma_gap=100 * (Fraction(10 * close, sum(closes[index - 9:index + 1])) - 1) if index >= 9 else None,
                roc=100 * (Fraction(close, closes[index - 10]) - 1) if index >= 10 else None,
                rsi=relative_index(advances[index - 1], declines[index - 1]) if index >= 14 else None,
            )
            exiting = self.exit.check(readings[self.exit.indicator])
            entering = self.entry.check(readings[self.entry.indicator])
            signals.append(False if exiting else True if entering else None)
        return signals

    def describe(self):
        return dict(rules=asdict(self), indicators=INDICATORS, operators=OPERATORS)
