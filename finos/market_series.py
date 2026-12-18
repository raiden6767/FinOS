"""Deterministic daily synthetic bars limited to the account's current stage."""

import math
from datetime import date, timedelta
from functools import lru_cache
from random import Random

from .content import current_day, market_day

OPENING_DATE = date(2025, 1, 1)


# (history low, history high, wick min, wick max) in basis points; calm asset classes get calmer history.
BANDS = {"Forex": (9940, 10040, 2, 12), "Bond": (9850, 10100, 5, 25)}


def daily_bars(asset, stage):
    random = Random(asset.symbol)
    low_band, high_band, wick_lo, wick_hi = BANDS.get(asset.kind, (9650, 10350, 10, 75))
    with market_day(0):
        initial = asset.price(0)
    close = initial
    bars = []
    sessions = len(asset.moves)
    for index in range(-19, current_day() * sessions + stage + 1):
        opening = close
        if index < 0:
            close = initial * random.randint(low_band, high_band) // 10000
        else:                       # every earlier day, then today up to the current session
            with market_day(index // sessions):
                close = asset.price(index % sessions)
        wick = max(1, initial * random.randint(wick_lo, wick_hi) // 10000)
        bars.append({
            "date": (OPENING_DATE + timedelta(days=index)).isoformat(),
            "open": opening, "high": max(opening, close) + wick,
            "low": max(1, min(opening, close) - wick), "close": close,
        })
    return bars


@lru_cache(maxsize=512)
def _opening_reference(asset):
    # Only cache the immutable pre-simulation close, never a learner's current quote.
    with market_day(0):
        return daily_bars(asset, 0)[-2]["close"]


def session_change(asset, stage):
    """Percent move since the previous session close; the opening session compares with the prior day's close."""
    day = current_day()
    if stage:
        previous = asset.price(stage - 1)
    elif day:
        with market_day(day - 1):
            previous = asset.price(len(asset.moves) - 1)
    else:
        previous = _opening_reference(asset)
    return 100 * (asset.price(stage) - previous) / previous if previous else 0.0


AMPLITUDE = {"Crypto": 0.004, "Forex": 0.0004, "Bond": 0.0006}


def live_price(asset, stage, now):
    """Session price with a small deterministic intraday wobble, in cents. Same curve as /api/quotes."""
    phase = sum(map(ord, asset.symbol))
    return _tick(asset.price(stage), phase, AMPLITUDE.get(asset.kind, 0.0015), now)


def _tick(base, phase, amplitude, now):
    wobble = (math.sin(now / 7 + phase) + 0.5 * math.sin(now / 2.3 + 2 * phase)) / 1.5
    return max(1, round(base * (1 + amplitude * wobble)))


@lru_cache(maxsize=4096)
def _ohlc(base, phase, amplitude, start, stop):
    # All inputs to the synthetic curve are part of the cache key, including
    # the last visible second, so an earlier request cannot see later prices.
    values = [_tick(base, phase, amplitude, tick) for tick in range(start, stop + 1)]
    return values[0], min(values), max(values), values[-1]


INTERVALS = {"1m": 60, "5m": 300, "15m": 900}


def chart_bars(asset, stage, timeframe, now):
    """Reconstruct 60 UTC buckets on this stage's synthetic curve, including the forming bar."""
    from datetime import datetime, timezone

    if timeframe == "1D":
        return daily_bars(asset, stage)
    width = INTERVALS[timeframe]
    end = int(now)
    bucket = end - end % width
    bars = []
    base = asset.price(stage)
    phase = sum(map(ord, asset.symbol))
    amplitude = AMPLITUDE.get(asset.kind, 0.0015)
    for start in range(bucket - 59 * width, bucket + 1, width):
        stop = min(end, start + width - 1)
        if asset.kind == "Fund":
            opening = low = high = close = base
        else:
            opening, low, high, close = _ohlc(base, phase, amplitude, start, stop)
        bars.append(dict(date=datetime.fromtimestamp(start, timezone.utc).isoformat(),
                         open=opening, low=low, high=high, close=close))
    return bars
