"""Reproducible monthly geometric Brownian motion experiments."""

from math import exp, floor, log1p, sqrt
from random import Random

from .calculators import Field

FIELDS = (
    Field("starting", "Starting balance (USD)", "1", "10000000"),
    Field("growth", "Annual expected return (%)", "-50", "50"),
    Field("volatility", "Annual volatility (%)", "0", "100"),
    Field("months", "Months", "1", "120", True),
    Field("paths", "Simulation paths", "100", "1000", True),
    Field("seed", "Random seed", "0", "2147483647", True),
)
DEFAULTS = dict(starting="10000", growth="6", volatility="20", months="36", paths="500", seed="42")


def percentile(ordered, fraction):
    rank = fraction * (len(ordered) - 1)
    left = floor(rank)
    right = min(left + 1, len(ordered) - 1)
    return round(ordered[left] + (ordered[right] - ordered[left]) * (rank - left))


def simulate(starting, growth, volatility, months, paths, seed):
    starting_cents = round(starting * 100)
    rng = Random(seed)
    annual_volatility = float(volatility / 100)
    variance = annual_volatility ** 2
    drift = (log1p(float(growth / 100)) - variance / 2) / 12
    step_volatility = annual_volatility / sqrt(12)
    balances = [float(starting_cents)] * paths
    rows = []
    for month in range(months + 1):
        if month:
            balances = [balance * exp(drift + step_volatility * rng.gauss(0, 1)) for balance in balances]
        ordered = sorted(balances)
        rows.append(dict(date=f"Month {month}", low=percentile(ordered, .10), close=percentile(ordered, .50),
                         high=percentile(ordered, .90)))
    return dict(rows=rows, loss_count=sum(round(value) < starting_cents for value in balances),
                paths=paths, version="gbm-monthly-v1")
