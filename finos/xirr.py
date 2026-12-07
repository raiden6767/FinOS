"""XIRR for conventional dated cash flows with exactly one sign change."""

from datetime import date
from math import exp, expm1, fsum, log1p
import re


def calculate(text):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(text) > 5000 or not 2 <= len(lines) <= 100:
        raise ValueError("Enter 2 to 100 cash flows, one per line.")
    totals = {}
    for number, line in enumerate(lines, 1):
        parsed = re.fullmatch(r"\s*(\d{4}-\d{2}-\d{2})\s*,\s*([+-]?)([0-9]{1,9})(?:\.([0-9]{1,2}))?\s*", line)
        if parsed is None:
            raise ValueError(f"Cash flow {number} needs a date and signed USD amount with at most two decimals.")
        day, sign, dollars, cents = parsed.groups()
        try:
            timestamp = date.fromisoformat(day)
        except ValueError:
            raise ValueError(f"Cash flow {number} has an invalid calendar date.") from None
        amount = int(dollars) * 100 + int((cents or "").ljust(2, "0"))
        totals[timestamp] = totals.get(timestamp, 0) + (-amount if sign == "-" else amount)
    ordered = sorted((day, amount) for day, amount in totals.items() if amount)
    if len(ordered) < 2:
        raise ValueError("Enter nonzero net cash flows on at least two dates.")
    signs = [amount > 0 for _, amount in ordered]
    if sum(left != right for left, right in zip(signs, signs[1:])) != 1:
        raise ValueError("Net cash flows must change sign exactly once. Other patterns may have multiple or no XIRRs.")
    first = ordered[0][0]
    years = [(day - first).days / 365 for day, _ in ordered]

    def discounted(log_rate):
        # Shift exponents by their maximum to preserve the sign without overflow.
        shift = max(0.0, -years[-1] * log_rate)
        return fsum(amount * exp(-elapsed * log_rate - shift)
                    for elapsed, (_, amount) in zip(years, ordered, strict=True))

    low, high = log1p(-0.9999), log1p(10000)
    at_low, at_high = discounted(low), discounted(high)
    if at_low == 0 or at_high == 0:
        endpoint = low if at_low == 0 else high
        return (("Annualized XIRR", expm1(endpoint) * 100, "%"),)
    if (at_low > 0) == (at_high > 0):
        raise ValueError("The annual XIRR is outside the supported range of −99.99% to 1,000,000%.")
    for _ in range(65):
        middle = (low + high) / 2
        if (discounted(middle) > 0) == signs[0]:
            high = middle
        else:
            low = middle
    return (("Annualized XIRR", expm1((low + high) / 2) * 100, "%"),)
