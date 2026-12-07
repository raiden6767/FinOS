"""Two-asset scheduled rebalancing on shared, ascending sessions."""

from .backtest import FEE_BPS, MAX_BARS, START_CASH, fill_price, summarize
from .fees import affordable_shares, execution_fee


def target_quantities(value, prices, weights):
    return [value * weight // (100 * price) for price, weight in zip(prices, weights, strict=True)]


def segment(sessions, instruments, weights, cadence, periods):
    cash, costs, turnover = START_CASH, 0, 0
    quantities, bases = [0, 0], [0, 0]
    trades, equity, realized, returns = [], [], [], []
    peak, previous, drawdown = cash, cash, 0
    opening = [bar["open_cents"] for bar in sessions[0]]
    benchmark_units = target_quantities(cash, opening, weights)
    benchmark_cash = cash - sum(amount * price for amount, price in zip(benchmark_units, opening, strict=True))

    for index, bars in enumerate(sessions):
        if index and (index - 1) % cadence == 0:
            prior = sessions[index - 1]
            targets = target_quantities(previous, [bar["close_cents"] for bar in prior], weights)
            differences = [target - held for target, held in zip(targets, quantities, strict=True)]
            for asset in sorted(range(2), key=lambda item: (differences[item] > 0, item)):
                difference = differences[asset]
                if not difference:
                    continue
                buying = difference > 0
                bar = bars[asset]
                opening = bar["open_cents"]
                price = fill_price(opening, buying)
                cap = prior[asset]["volume"] // 100
                available = affordable_shares(cash, price, FEE_BPS) if buying else quantities[asset]
                amount = min(abs(difference), cap, available)
                if not amount:
                    continue
                total = price * amount
                fee = execution_fee(total, FEE_BPS)
                if buying:
                    cash -= total + fee
                    bases[asset] += total + fee
                    quantities[asset] += amount
                else:
                    allocated = bases[asset] * amount // quantities[asset]
                    bases[asset] -= allocated
                    cash += total - fee
                    quantities[asset] -= amount
                    realized.append(total - fee - allocated)
                costs += fee + abs(price - opening) * amount
                turnover += total
                trades.append(dict(signal=prior[asset]["trade_date"], date=bar["trade_date"],
                                   side="Buy" if buying else "Sell", quantity=amount, price=price,
                                   fee=fee, instrument=instruments[asset]))
        value = cash + sum(amount * bar["close_cents"] for amount, bar in zip(quantities, bars, strict=True))
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak)
        returns.append(value / previous - 1)
        previous = value
        equity.append(dict(date=bars[0]["trade_date"], close=value))
    benchmark = benchmark_cash + sum(
        amount * bar["close_cents"] for amount, bar in zip(benchmark_units, sessions[-1], strict=True)
    )
    result = summarize(trades, equity, realized, returns, costs, turnover, drawdown, benchmark, periods)
    result["ending_cash"] = cash
    result["ending_quantities"] = quantities
    return result


def run_rebalance(first, second, instruments, weight, cadence, periods):
    if not 1 <= weight <= 99 or not 1 <= cadence <= 120:
        raise ValueError("Choose a weight from 1% to 99% and an interval of 1 to 120 sessions.")
    if max(len(first), len(second)) > MAX_BARS:
        raise ValueError(f"Select at most {MAX_BARS} bars per instrument.")
    by_date = {bar["trade_date"]: bar for bar in second}
    sessions = [(bar, by_date[bar["trade_date"]]) for bar in first if bar["trade_date"] in by_date]
    if len(sessions) < 6:
        raise ValueError("Select a date range with at least six shared recorded sessions.")
    split = len(sessions) * 7 // 10
    weights = [weight, 100 - weight]
    return dict(training=segment(sessions[:split], instruments, weights, cadence, periods),
                holdout=segment(sessions[split:], instruments, weights, cadence, periods),
                batches=sorted({bar["batch_id"] for rows in sessions for bar in rows}),
                count=len(sessions), periods_per_year=periods,
                rebalance=dict(instruments=instruments, weights=weights, cadence=cadence))
