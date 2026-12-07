"""Long-only grid strategy with segregated lots and causal close crossings."""

from .backtest import MAX_BARS, START_CASH, FEE_BPS, fill_price, summarize
from .fees import affordable_shares, execution_fee


def levels_between(lower, upper, rungs):
    if not 0 < lower < upper or not 2 <= rungs <= 20 or upper - lower < rungs:
        raise ValueError("Choose two increasing prices with at least one cent per step and 2 to 20 grid intervals.")
    return [lower + (upper - lower) * index // rungs for index in range(rungs + 1)]


def crossed_rungs(levels, before, after):
    if after < before:
        return [(index, True) for index in reversed(range(len(levels) - 1))
                if after <= levels[index] < before]
    return [(index, False) for index in range(len(levels) - 1) if before < levels[index + 1] <= after]


def evaluate(bars, start, end, levels, budget, periods):
    cash, fees, turnover = START_CASH, 0, 0
    previous, peak, drawdown = cash, cash, 0
    trades, equity, realized, returns = [], [], [], []
    lots = {}
    benchmark_shares, benchmark_cash = divmod(cash, bars[start]["open_cents"])

    for index in range(start, end):
        bar = bars[index]
        if index >= start + 2:
            prior = bars[index - 1]
            earlier = bars[index - 2]
            cap = prior["volume"] // 100
            opening = bar["open_cents"]
            for rung, buying in crossed_rungs(levels, earlier["close_cents"], prior["close_cents"]):
                if not cap:
                    break
                held, basis = lots.get(rung, (0, 0))
                price = fill_price(opening, buying)
                target = levels[rung if buying else rung + 1]
                if buying:
                    if held or price > target:
                        continue
                    quantity = min(cap, affordable_shares(min(cash, budget), price, FEE_BPS))
                else:
                    if price < target:
                        continue
                    quantity = min(cap, held)
                if not quantity:
                    continue
                total = price * quantity
                fee = execution_fee(total, FEE_BPS)
                if buying:
                    lots[rung] = (quantity, total + fee)
                    cash -= total + fee
                else:
                    allocated = basis * quantity // held
                    lots[rung] = (held - quantity, basis - allocated)
                    cash += total - fee
                    realized.append(total - fee - allocated)
                cap -= quantity
                fees += fee + abs(price - opening) * quantity
                turnover += total
                trades.append(dict(signal=prior["trade_date"], date=bar["trade_date"],
                                   side="Buy" if buying else "Sell", quantity=quantity,
                                   price=price, fee=fee, level=target))

        value = cash + sum(held for held, _ in lots.values()) * bar["close_cents"]
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak)
        returns.append(value / previous - 1)
        previous = value
        equity.append(dict(date=bar["trade_date"], close=value))
    benchmark = benchmark_cash + benchmark_shares * bars[end - 1]["close_cents"]
    return summarize(trades, equity, realized, returns, fees, turnover, drawdown, benchmark, periods)


def run_grid(bars, lower, upper, rungs, budget, periods):
    levels = levels_between(lower, upper, rungs)
    if not 100 <= budget <= START_CASH:
        raise ValueError("Choose a budget of $1 to $100,000 per grid interval.")
    split = len(bars) * 7 // 10
    if not 10 <= len(bars) <= MAX_BARS:
        raise ValueError(f"Select between 10 and {MAX_BARS} historical bars.")
    return dict(training=evaluate(bars, 0, split, levels, budget, periods),
                holdout=evaluate(bars, split, len(bars), levels, budget, periods),
                batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                periods_per_year=periods, grid=dict(levels=levels, budget=budget))
