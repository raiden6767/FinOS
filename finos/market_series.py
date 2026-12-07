"""Deterministic daily synthetic bars limited to the account's current stage."""

import math
from datetime import date, timedelta
from random import Random

OPENING_DATE = date(2025, 1, 1)


# (history low, history high, wick min, wick max) in basis points; calm asset classes get calmer history.
BANDS = {"Forex": (9940, 10040, 2, 12), "Bond": (9850, 10100, 5, 25)}


def daily_bars(asset, stage):
    random = Random(asset.symbol)
    low_band, high_band, wick_lo, wick_hi = BANDS.get(asset.kind, (9650, 10350, 10, 75))
    initial = asset.price(0)
    close = initial
    bars = []
    for index in range(-19, stage + 1):
        opening = close
        close = (initial * random.randint(low_band, high_band) // 10000
                 if index < 0 else asset.price(index))
        wick = max(1, initial * random.randint(wick_lo, wick_hi) // 10000)
        bars.append({
            "date": (OPENING_DATE + timedelta(days=index)).isoformat(),
            "open": opening, "high": max(opening, close) + wick,
            "low": max(1, min(opening, close) - wick), "close": close,
        })
    return bars


def session_change(asset, stage):
    """Percent move since the previous session close; the opening session compares with the prior day's close."""
    previous = asset.price(stage - 1) if stage else daily_bars(asset, 0)[-2]["close"]
    return 100 * (asset.price(stage) - previous) / previous if previous else 0.0


AMPLITUDE = {"Crypto": 0.004, "Forex": 0.0004, "Bond": 0.0006}


def live_price(asset, stage, now):
    """Session price with a small deterministic intraday wobble, in cents. Same curve as /api/quotes."""
    phase = sum(map(ord, asset.symbol))
    wobble = (math.sin(now / 7 + phase) + 0.5 * math.sin(now / 2.3 + 2 * phase)) / 1.5
    base = asset.price(stage)
    return max(1, round(base * (1 + AMPLITUDE.get(asset.kind, 0.0015) * wobble)))
