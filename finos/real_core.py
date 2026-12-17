"""Shared deterministic math and validation for real-data FinOS features."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from math import sqrt
from statistics import fmean, pstdev

PRICE_SCALE = 1_000_000          # micro units per whole currency unit
UNITS_SCALE = 1_000              # milliunits per whole instrument unit
PRICE_UNITS_PER_MINOR = PRICE_SCALE * UNITS_SCALE // 100  # 10_000_000
REAL_FEE_BPS = 10
REAL_SPREAD_BPS = 5
REAL_SLIPPAGE_BPS = 5
MAX_QUOTE_AGE_SECONDS = 7 * 24 * 3600


def price_micro(value):
    if value is None:
        raise ValueError("Price is unavailable.")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid quote price.") from exc
    if not number.is_finite() or number < Decimal("0.000001") or number >= 10**12:
        raise ValueError("Price must be positive.")
    return int((number * PRICE_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def micro_price(value):
    return float(value) / PRICE_SCALE


def amount_minor(price_micro_value, units_milliunits):
    """Convert micro price and milliunits into integer minor currency units (half up)."""
    numerator = int(price_micro_value) * int(units_milliunits)
    return (numerator + PRICE_UNITS_PER_MINOR // 2) // PRICE_UNITS_PER_MINOR


def cents(value):
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def fee_minor(amount, bps=REAL_FEE_BPS):
    return max(0, (int(amount) * int(bps) + 5000) // 10000)


def source_summary(meta):
    meta = meta or {}
    return {
        "provider": meta.get("provider"),
        "source": meta.get("source"),
        "fetched_at": meta.get("fetched_at"),
        "as_of": meta.get("as_of"),
        "currency": meta.get("currency"),
        "market_status": meta.get("market_status"),
        "realtime": bool(meta.get("realtime")),
        "delayed": bool(meta.get("delayed")),
        "adjusted": meta.get("adjusted"),
        "attribution": meta.get("attribution"),
        "license": meta.get("license"),
        "cached": bool(meta.get("cached")),
        "is_synthetic": bool(meta.get("is_synthetic")),
        "fallback_used": bool(meta.get("fallback_used")),
        "adjustment_note": meta.get("adjustment_note"),
    }


def legacy_bars(result):
    """Convert an engine history envelope to integer-cent bars used by FinOS calculators."""
    meta = (result or {}).get("meta") or {}
    if meta.get("is_synthetic"):
        raise ValueError("Synthetic data cannot be used in real-data calculations.")
    bars = []
    seen = set()
    for row in (result or {}).get("data") or []:
        day = str(row.get("date") or "")[:10]
        if len(day) != 10 or day in seen:
            continue
        seen.add(day)
        values = {}
        for key in ("open", "high", "low", "close"):
            try:
                values[key] = cents(row.get(key))
            except Exception as error:  # noqa: BLE001
                raise ValueError("Provider returned an incomplete OHLC bar.") from error
        if values["low"] > min(values["open"], values["close"]) or values["high"] < max(values["open"], values["close"]):
            raise ValueError("Provider returned inconsistent OHLC values.")
        volume = row.get("volume")
        volume = int(volume) if volume is not None and float(volume) >= 0 else None
        bars.append({
            "trade_date": day, "date": day, "batch_id": 0,
            "open_cents": values["open"], "high_cents": values["high"],
            "low_cents": values["low"], "close_cents": values["close"],
            "open": values["open"], "high": values["high"], "low": values["low"], "close": values["close"],
            "volume": volume,
        })
    bars.sort(key=lambda item: item["trade_date"])
    if not bars:
        raise ValueError("Provider returned no usable daily bars.")
    return bars


def closes(bars):
    return [bar["close_cents"] for bar in bars]


def daily_returns(values):
    return [(values[i] / values[i - 1] - 1) for i in range(1, len(values)) if values[i - 1]]


def annualized_volatility(values, periods=252):
    returns = daily_returns(values)
    if len(returns) < 2:
        return None
    return pstdev(returns) * sqrt(periods)


def cagr(start_value, end_value, sessions, periods_per_year=252):
    if sessions <= 0 or start_value <= 0 or end_value <= 0:
        return None
    years = sessions / periods_per_year
    if years <= 0:
        return None
    return (end_value / start_value) ** (1 / years) - 1


def max_drawdown(values, dates=None):
    if not values:
        return None
    peak = values[0]
    peak_index = 0
    worst = 0.0
    peak_at = trough_at = 0
    for index, value in enumerate(values):
        if value > peak:
            peak, peak_index = value, index
        drawdown = (peak - value) / peak if peak else 0
        if drawdown > worst:
            worst, peak_at, trough_at = drawdown, peak_index, index
    return {
        "drawdown": worst,
        "peak_index": peak_at,
        "trough_index": trough_at,
        "peak_date": dates[peak_at] if dates else None,
        "trough_date": dates[trough_at] if dates else None,
    }


def correlation(first, second):
    pairs = [(a, b) for a, b in zip(first, second) if a is not None and b is not None]
    if len(pairs) < 2:
        return None
    xs = [a for a, _ in pairs]
    ys = [b for _, b in pairs]
    mx, my = fmean(xs), fmean(ys)
    variance_x = sum((x - mx) ** 2 for x in xs)
    variance_y = sum((y - my) ** 2 for y in ys)
    if variance_x <= 0 or variance_y <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in pairs) / sqrt(variance_x * variance_y)


def covariance(first, second):
    pairs = [(a, b) for a, b in zip(first, second) if a is not None and b is not None]
    if not pairs:
        return 0.0
    mx = fmean(a for a, _ in pairs)
    my = fmean(b for _, b in pairs)
    return sum((a - mx) * (b - my) for a, b in pairs) / len(pairs)


def portfolio_statistics(series_map, weights, periods_per_year=252):
    """Compute aligned historical portfolio metrics from close series keyed by symbol."""
    symbols = [symbol for symbol in series_map if series_map[symbol]]
    if not symbols:
        return None
    common_dates = None
    for symbol in symbols:
        dates = {bar["trade_date"] for bar in series_map[symbol]}
        common_dates = dates if common_dates is None else common_dates & dates
    dates = sorted(common_dates or [])
    if len(dates) < 3:
        return {"error": "At least three shared observation dates are required."}
    closes_by_symbol = {
        symbol: {bar["trade_date"]: bar["close_cents"] for bar in series_map[symbol]} for symbol in symbols
    }
    normalized = {symbol: [] for symbol in symbols}
    for symbol in symbols:
        base = closes_by_symbol[symbol][dates[0]]
        for day in dates:
            normalized[symbol].append(closes_by_symbol[symbol][day] / base if base else 0)
    portfolio_values = []
    for index in range(len(dates)):
        portfolio_values.append(sum(weights.get(symbol, 0) * normalized[symbol][index] for symbol in symbols))
    returns_by_symbol = {symbol: daily_returns(normalized[symbol]) for symbol in symbols}
    portfolio_returns = daily_returns(portfolio_values)
    correlations = {}
    for first in symbols:
        correlations[first] = {}
        for second in symbols:
            correlations[first][second] = correlation(returns_by_symbol[first], returns_by_symbol[second])
    volatility = annualized_volatility([value * 10000 for value in portfolio_values], periods_per_year)
    drawdown = max_drawdown(portfolio_values, dates)
    try:
        cov_matrix = {
            first: {second: covariance(returns_by_symbol[first], returns_by_symbol[second]) for second in symbols}
            for first in symbols
        }
        variance = sum(weights.get(first, 0) * weights.get(second, 0) * cov_matrix[first][second]
                       for first in symbols for second in symbols)
        risk_contribution = {}
        for symbol in symbols:
            marginal = sum(weights.get(other, 0) * cov_matrix[symbol][other] for other in symbols)
            risk_contribution[symbol] = (weights.get(symbol, 0) * marginal / variance) if variance > 0 else None
    except Exception:  # noqa: BLE001
        risk_contribution = {symbol: None for symbol in symbols}
    return {
        "dates": dates,
        "portfolio_values": portfolio_values,
        "returns": portfolio_returns,
        "annualized_volatility": volatility,
        "cagr": cagr(1.0, portfolio_values[-1], len(dates) - 1, periods_per_year),
        "max_drawdown": drawdown,
        "correlations": correlations,
        "risk_contribution": risk_contribution,
        "asset_volatility": {symbol: annualized_volatility([value * 10000 for value in normalized[symbol]], periods_per_year)
                             for symbol in symbols},
        "asset_cagr": {symbol: cagr(1.0, normalized[symbol][-1], len(dates) - 1, periods_per_year) for symbol in symbols},
    }


def augment_backtest_metrics(result, bars, periods_per_year=252):
    """Add CAGR, annualized volatility and benchmark-relative figures to a segment result."""
    equity = result.get("equity") or []
    if not equity:
        return result
    values = [row["close"] for row in equity]
    sessions = len(bars)
    result["cagr"] = cagr(values[0], values[-1], max(1, sessions - 1), periods_per_year)
    result["annualized_volatility"] = annualized_volatility(values, periods_per_year)
    result["benchmark_relative"] = result.get("total_return", 0) - result.get("benchmark", 0)
    return result


def chart_points(values, width=640, height=180):
    if not values:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = width / max(1, len(values) - 1)
    return " ".join(
        f"{index * step:.1f},{height - 8 - (value - low) * (height - 16) / span:.1f}"
        for index, value in enumerate(values)
    )
