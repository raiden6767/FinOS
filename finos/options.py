"""European options with constant rates, volatility and continuous dividend yield."""

from math import erfc, exp, log, pi, sqrt
from typing import NamedTuple


class Quote(NamedTuple):
    price: float
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None
    rho: float | None


def normal(value):
    return erfc(-value / sqrt(2)) / 2


def european(spot, strike, days, rate, dividends, volatility, direction):
    years = days / 365
    discount = exp(-rate * years)
    carry = exp(-dividends * years)
    if not days or not volatility:
        intrinsic = direction * (spot * carry - strike * discount)
        return Quote(max(0.0, intrinsic), None, None, None, None, None)

    width = volatility * sqrt(years)
    d1 = (log(spot / strike) + (rate - dividends) * years) / width + width / 2
    d2 = d1 - width
    density = exp(-d1 * d1 / 2) / sqrt(2 * pi)
    share_weight = direction * carry * normal(direction * d1)
    strike_weight = direction * discount * normal(direction * d2)
    price = max(0.0, spot * share_weight - strike * strike_weight)
    theta = (-spot * carry * density * volatility / (2 * sqrt(years))
             + dividends * spot * share_weight - rate * strike * strike_weight)
    return Quote(price, share_weight, carry * density / (spot * width), theta / 365,
                 spot * carry * density * sqrt(years) / 100, strike * years * strike_weight / 100)


def implied_volatility(spot, strike, days, rate, dividends, premium, direction):
    if days == 0:
        raise ValueError("Implied volatility is undefined at expiry.")
    lower = european(spot, strike, days, rate, dividends, 0, direction).price
    upper = spot * exp(-dividends * days / 365) if direction == 1 else strike * exp(-rate * days / 365)
    if not lower < premium < upper:
        raise ValueError("Premium must be strictly between the model’s no-arbitrage bounds.")
    low, high = 0.0, 5.0
    if european(spot, strike, days, rate, dividends, high, direction).price < premium:
        raise ValueError("Implied volatility exceeds the supported 500% annual limit.")
    for _ in range(60):
        midpoint = (low + high) / 2
        if european(spot, strike, days, rate, dividends, midpoint, direction).price < premium:
            low = midpoint
        else:
            high = midpoint
    return (low + high) / 2
