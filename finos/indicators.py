"""Causal indicators for ascending OHLC data, using cents for price inputs."""

from math import sqrt


OVERLAYS = {
    "sma": "SMA (10)", "ema": "EMA (10)", "wma": "WMA (10)", "bands": "Bollinger Bands (10, 2)",
}
METRICS = {
    "rsi": ("RSI (14)", "index"),
    "atr": ("ATR (14)", "price"),
    "macd": ("MACD (12, 26)", "price"),
    "signal": ("MACD signal (9)", "price"),
    "histogram": ("MACD histogram", "price"),
    "roc": ("ROC (10)", "percent"),
    "stochastic": ("Stochastic %K (14)", "index"),
    "obv": ("OBV", "volume"),
    "mfi": ("MFI (14)", "index"),
}


def smoothed(values, period, weight):
    """Seed with the first full-window mean, then apply a recursive update."""
    output = [None] * len(values)
    if len(values) < period:
        return output
    output[period - 1] = sum(values[:period]) / period
    for index in range(period, len(values)):
        prior = output[index - 1]
        output[index] = prior + weight * (values[index] - prior)
    return output


def relative_index(positive, negative):
    return 100 * positive / (positive + negative) if positive or negative else 50


def calculate(bars):
    if not bars:
        return []
    closes = [bar["close"] for bar in bars]
    short_ema = smoothed(closes, 12, 2 / 13)
    long_ema = smoothed(closes, 26, 2 / 27)
    ema = smoothed(closes, 10, 2 / 11)
    changes = [closes[index] - closes[index - 1] for index in range(1, len(closes))]
    advances = smoothed([max(change, 0) for change in changes], 14, 1 / 14)
    declines = smoothed([max(-change, 0) for change in changes], 14, 1 / 14)
    true_ranges = [bars[0]["high"] - bars[0]["low"]]
    for index, bar in enumerate(bars[1:], start=1):
        previous = closes[index - 1]
        true_ranges.append(max(bar["high"] - bar["low"], abs(bar["high"] - previous), abs(bar["low"] - previous)))
    atr = smoothed(true_ranges, 14, 1 / 14)
    macd = [fast - slow for fast, slow in zip(short_ema[25:], long_ema[25:])]
    signal = smoothed(macd, 9, 2 / 10)

    typical = [bar["high"] + bar["low"] + bar["close"] for bar in bars]
    flow = []
    obv = None
    output = []
    for index, bar in enumerate(bars):
        values = {key: None for key in (*METRICS, "sma", "wma", "band_low", "band_high")}
        values.update(ema=ema[index], atr=atr[index])
        if index >= 9:
            window = closes[index - 9:index + 1]
            mean = sum(window) / 10
            sigma = sqrt(sum((value - mean) ** 2 for value in window) / 10)
            values.update(sma=mean, wma=sum(weight * value for weight, value in enumerate(window, 1)) / 55,
                          band_low=mean - 2 * sigma, band_high=mean + 2 * sigma)
        if index >= 10 and closes[index - 10]:
            values["roc"] = 100 * (closes[index] - closes[index - 10]) / closes[index - 10]
        if index >= 13:
            extrema = bars[index - 13:index + 1]
            low = min(item["low"] for item in extrema)
            high = max(item["high"] for item in extrema)
            values["stochastic"] = 100 * (bar["close"] - low) / (high - low) if high > low else None
        if index >= 14:
            values["rsi"] = relative_index(advances[index - 1], declines[index - 1])
        if index >= 25:
            values["macd"] = macd[index - 25]
            values["signal"] = signal[index - 25]
            if values["signal"] is not None:
                values["histogram"] = values["macd"] - values["signal"]
        volume = bar.get("volume")
        if volume is None:
            obv = None
            flow.clear()
        else:
            if obv is None:
                obv = 0
            elif index:
                obv += ((closes[index] > closes[index - 1]) - (closes[index] < closes[index - 1])) * volume
                trend = (typical[index] > typical[index - 1]) - (typical[index] < typical[index - 1])
                flow.append(trend * typical[index] * volume)
            values["obv"] = obv
            if len(flow) >= 14:
                recent = flow[-14:]
                values["mfi"] = relative_index(sum(amount for amount in recent if amount > 0),
                                               -sum(amount for amount in recent if amount < 0))
        output.append({**bar, "indicators": values})
    return output
