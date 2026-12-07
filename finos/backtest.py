"""Chronological, whole-share historical experiments with integer-cent execution."""

from math import sqrt
from statistics import fmean, pstdev

from .fees import affordable_shares, execution_fee

START_CASH = 10_000_000
FEE_BPS = 10
SPREAD_BPS = 5
SLIPPAGE_BPS = 5
MAX_BARS = 1000


def segment(bars, signals, start, end, periods_per_year):
    cash, shares, entry_cost, costs, turnover = START_CASH, 0, 0, 0, 0
    trades, equity, realized, returns = [], [], [], []
    peak, previous, drawdown = cash, cash, 0
    benchmark_shares, benchmark_cash = divmod(cash, bars[start]["open_cents"])
    for index in range(start, end):
        bar = bars[index]
        if index:
            prior = bars[index - 1]
            cap = prior["volume"] // 100
            buying = signals[index - 1] is True and not shares
            selling = signals[index - 1] is False and shares > 0
            if cap and (buying or selling):
                raw = bar["open_cents"]
                spread = (raw * SPREAD_BPS + 9999) // 10000
                slippage = (raw * SLIPPAGE_BPS + 9999) // 10000
                price = raw + spread + slippage if buying else max(1, raw - spread - slippage)
                quantity = min(cap, affordable_shares(cash, price, FEE_BPS) if buying else shares)
                if quantity:
                    total = quantity * price
                    fee = execution_fee(total, FEE_BPS)
                    if buying:
                        entry_cost = total + fee
                        cash -= entry_cost
                        shares += quantity
                    else:
                        basis = entry_cost * quantity // shares
                        entry_cost -= basis
                        shares -= quantity
                        cash += total - fee
                        realized.append(total - fee - basis)
                    costs += fee + abs(price - raw) * quantity
                    turnover += total
                    trades.append(dict(signal=prior["trade_date"], date=bar["trade_date"],
                                       side="Buy" if buying else "Sell", quantity=quantity,
                                       price=price, fee=fee))
        value = cash + shares * bar["close_cents"]
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak)
        returns.append(value / previous - 1)
        previous = value
        equity.append(dict(date=bar["trade_date"], close=value))
    mean = fmean(returns)
    volatility = pstdev(returns)
    downside = sqrt(fmean(min(change, 0) ** 2 for change in returns))
    wins = sum(profit > 0 for profit in realized)
    losses = -sum(min(profit, 0) for profit in realized)
    return dict(
        trades=trades, equity=equity, costs=costs, turnover=turnover / START_CASH,
        total_return=previous / START_CASH - 1, drawdown=drawdown,
        benchmark=(benchmark_cash + benchmark_shares * bars[end - 1]["close_cents"]) / START_CASH - 1,
        sharpe=mean / volatility * sqrt(periods_per_year) if volatility else None,
        sortino=mean / downside * sqrt(periods_per_year) if downside else None,
        win_rate=wins / len(realized) if realized else None,
        profit_factor=sum(max(profit, 0) for profit in realized) / losses if losses else None,
    )


def run(bars, fast, slow, periods_per_year):
    split = len(bars) * 7 // 10
    if not 2 <= fast < slow <= 120:
        raise ValueError("Choose windows satisfying 2 ≤ fast < slow ≤ 120.")
    if len(bars) > MAX_BARS or split < slow + 1:
        raise ValueError(f"Select at most {MAX_BARS} bars and enough data to warm up the slow window before the split.")
    closes = [0]
    signals = []
    for bar in bars:
        closes.append(closes[-1] + bar["close_cents"])
        count = len(closes) - 1
        if count < slow:
            signals.append(None)
            continue
        signals.append((closes[-1] - closes[-1 - fast]) * slow >
                       (closes[-1] - closes[-1 - slow]) * fast)
    return dict(training=segment(bars, signals, 0, split, periods_per_year),
                holdout=segment(bars, signals, split, len(bars), periods_per_year),
                batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                periods_per_year=periods_per_year)
