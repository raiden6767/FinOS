"""Deterministic daily synthetic bars limited to the account's current stage."""

from datetime import date, timedelta
from random import Random

OPENING_DATE = date(2025, 1, 1)


def daily_bars(asset, stage):
    random = Random(asset.symbol)
    initial = asset.price(0)
    close = initial
    bars = []
    for index in range(-19, stage + 1):
        opening = close
        close = (initial * random.randint(9400, 10200) // 10000
                 if index < 0 else asset.price(index))
        wick = max(1, initial * random.randint(10, 75) // 10000)
        bars.append({
            "date": (OPENING_DATE + timedelta(days=index)).isoformat(),
            "open": opening, "high": max(opening, close) + wick,
            "low": max(1, min(opening, close) - wick), "close": close,
        })
    return bars
