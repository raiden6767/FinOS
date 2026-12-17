"""Chronological, whole-share historical experiments with integer-cent execution."""

from math import sqrt
from statistics import fmean, pstdev

from .fees import affordable_shares, execution_fee

START_CASH = 10_000_000
FEE_BPS = 10
SPREAD_BPS = 5
SLIPPAGE_BPS = 5
MAX_BARS = 1000


def fill_price(raw, buying):
    spread = (raw * SPREAD_BPS + 9999) // 10000
    slippage = (raw * SLIPPAGE_BPS + 9999) // 10000
    return raw + spread + slippage if buying else max(1, raw - spread - slippage)


def segment(bars, signals, start, end, periods_per_year, allocation=100, stop=0, installment=None, targets=None):
    cash, shares, entry_cost, costs, turnover = START_CASH, 0, 0, 0, 0
    trades, equity, realized, returns = [], [], [], []
    stop_triggered = False
    peak, previous, drawdown = cash, cash, 0
    benchmark_shares, benchmark_cash = divmod(cash, bars[start]["open_cents"])
    for index in range(start, end):
        bar = bars[index]
        if index:
            prior = bars[index - 1]
            try:
                volume = prior["volume"]
            except (KeyError, IndexError):
                volume = None
            cap = volume // 100 if volume is not None else 10**12
            buying = signals[index - 1] is True and (installment is not None or not shares)
            if stop and shares and prior["close_cents"] * shares * 100 <= entry_cost * (100 - stop):
                stop_triggered = True
            selling = (signals[index - 1] is False or stop_triggered) and shares > 0
            if targets is not None:
                difference = targets[index - start - 1] - shares if index > start else 0
                buying, selling = difference > 0, difference < 0
                cap = min(cap, abs(difference))
            if cap and (buying or selling):
                raw = bar["open_cents"]
                price = fill_price(raw, buying)
                budget = min(cash, installment) if installment is not None else cash * allocation // 100
                if buying and targets is not None:
                    budget = min(cash, max(0, previous * allocation // 100 - shares * price))
                quantity = min(cap, affordable_shares(budget, price, FEE_BPS) if buying else shares)
                if quantity:
                    total = quantity * price
                    fee = execution_fee(total, FEE_BPS)
                    if buying:
                        entry_cost += total + fee
                        cash -= total + fee
                        shares += quantity
                    else:
                        basis = entry_cost * quantity // shares
                        entry_cost -= basis
                        shares -= quantity
                        stop_triggered = stop_triggered and shares > 0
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
    return summarize(trades, equity, realized, returns, costs, turnover, drawdown,
                     benchmark_cash + benchmark_shares * bars[end - 1]["close_cents"], periods_per_year)


def summarize(trades, equity, realized, returns, costs, turnover, drawdown, benchmark_value, periods_per_year):
    mean = fmean(returns)
    volatility = pstdev(returns)
    downside = sqrt(fmean(min(change, 0) ** 2 for change in returns))
    wins = sum(profit > 0 for profit in realized)
    losses = -sum(min(profit, 0) for profit in realized)
    return dict(
        trades=trades, equity=equity, costs=costs, turnover=turnover / START_CASH,
        total_return=equity[-1]["close"] / START_CASH - 1, drawdown=drawdown,
        benchmark=benchmark_value / START_CASH - 1,
        sharpe=mean / volatility * sqrt(periods_per_year) if volatility else None,
        sortino=mean / downside * sqrt(periods_per_year) if downside else None,
        win_rate=wins / len(realized) if realized else None,
        profit_factor=sum(max(profit, 0) for profit in realized) / losses if losses else None,
    )


def sma_signals(bars, fast, slow, warmup):
    closes = [0]
    signals = []
    for bar in bars:
        closes.append(closes[-1] + bar["close_cents"])
        count = len(closes) - 1
        if count < warmup:
            signals.append(None)
            continue
        signals.append((closes[-1] - closes[-1 - fast]) * slow >
                       (closes[-1] - closes[-1 - slow]) * fast)
    return signals


def nearby_windows(fast, slow, split):
    return [
        (short, long)
        for short in range(max(2, fast - 2), fast + 3)
        for long in range(max(3, slow - 2), min(120, slow + 2, split - 1) + 1)
        if short < long
    ]


def run(bars, fast, slow, periods_per_year, optimize=False):
    split = len(bars) * 7 // 10
    if not 2 <= fast < slow <= 120:
        raise ValueError("Choose windows satisfying 2 ≤ fast < slow ≤ 120.")
    if len(bars) > MAX_BARS or split < slow + 1:
        raise ValueError(f"Select at most {MAX_BARS} bars and enough data to warm up the slow window before the split.")

    pairs = nearby_windows(fast, slow, split) if optimize else [(fast, slow)]
    warmup = max(long for _, long in pairs)
    training_bars = bars[:split]
    records = []
    for short, long in pairs:
        signals = sma_signals(training_bars, short, long, warmup)
        training = segment(training_bars, signals, 0, split, periods_per_year)
        records.append((short, long, training))
    records.sort(key=lambda row: (-row[2]["equity"][-1]["close"], row[2]["drawdown"], row[0], row[1]))
    chosen_fast, chosen_slow, training = records[0]
    signals = sma_signals(bars, chosen_fast, chosen_slow, warmup)
    result = dict(training=training, holdout=segment(bars, signals, split, len(bars), periods_per_year),
                  batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                  periods_per_year=periods_per_year, fast=chosen_fast, slow=chosen_slow)
    if optimize:
        result["search"] = dict(fast=fast, slow=slow, warmup=warmup, candidates=[
            dict(fast=short, slow=long, total_return=metrics["total_return"],
                 drawdown=metrics["drawdown"], fills=len(metrics["trades"]))
            for short, long, metrics in records
        ])
    return result


def run_rules(bars, rules, periods_per_year):
    split = len(bars) * 7 // 10
    warmup = max(15 if condition.indicator == "rsi" else 11 if condition.indicator == "roc" else 10
                 for condition in (rules.entry, rules.exit))
    if len(bars) > MAX_BARS or split < warmup + 1:
        raise ValueError(f"Select at most {MAX_BARS} bars and at least {warmup + 1} training bars for these rules.")
    signals = rules.signals(bars)
    signals[:warmup - 1] = [None] * (warmup - 1)
    return dict(training=segment(bars, signals, 0, split, periods_per_year, rules.allocation, rules.stop),
                holdout=segment(bars, signals, split, len(bars), periods_per_year, rules.allocation, rules.stop),
                batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                periods_per_year=periods_per_year, **rules.describe())


def run_dca(bars, installment, cadence, periods_per_year):
    """Spend up to a fixed cash budget at each scheduled next-open opportunity."""
    if not 100 <= installment <= START_CASH or not 1 <= cadence <= 120:
        raise ValueError("Choose an installment of $1 to $100,000 and an interval of 1 to 120 sessions.")
    split = len(bars) * 7 // 10
    if not 6 <= len(bars) <= MAX_BARS:
        raise ValueError(f"Select between 6 and {MAX_BARS} historical bars.")

    def evaluate(start, end):
        signals = [None] * end
        for close_index in range(start, end - 1, cadence):
            signals[close_index] = True
        result = segment(bars, signals, start, end, periods_per_year, installment=installment)
        result["scheduled"] = sum(signal is True for signal in signals)
        return result

    return dict(training=evaluate(0, split), holdout=evaluate(split, len(bars)),
                batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                periods_per_year=periods_per_year, dca=dict(installment=installment, cadence=cadence))
