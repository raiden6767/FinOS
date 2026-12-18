"""Walk-forward tests and discrete mean-variance portfolios on bundled daily prices."""

from functools import lru_cache
from itertools import pairwise
from math import sqrt
from statistics import fmean, stdev

from .academy import curves

ASSETS = ("MSFT", "IBM", "SBUX", "AAPL")
WINDOWS = (5, 10, 15, 20, 30, 40)


def run(prices, start, end, window, bps):
    """At close i-1 execute using information through i-2. Start and finish flat."""
    balance = 1.0
    path = [0.0]
    position = False
    turnover = 0
    for i in range(start, end):
        target = not window or prices[i - 2] > fmean(prices[i - window - 1 : i - 1])
        if target != position:
            balance *= 1 - bps / 10000
            turnover += 1
        if target:
            balance *= prices[i] / prices[i - 1]
        position = target
        path.append(100 * (balance - 1))
    if position:
        balance *= 1 - bps / 10000
        path[-1] = 100 * (balance - 1)
        turnover += 1
    return balance, path, turnover


def walk(rows, symbol, bps):
    prices = [float(r[symbol]) for r in rows]
    results = []
    strategy = [0.0]
    benchmark = [0.0]
    for start in range(132, len(rows) - 29, 30):
        scores = {w: run(prices, start - 91, start - 1, w, bps)[0] for w in WINDOWS}
        best = max(scores, key=scores.get)
        end = start + 30
        out, path, trades = run(prices, start, end, best, bps)
        hold, baseline, _ = run(prices, start, end, 0, bps)
        # Score the alternatives only after freezing the rule. Never feed these ranks back.
        rank = 1 + sum(
            run(prices, start, end, w, bps)[0] > out for w in WINDOWS if w != best
        )
        for series, segment in ((strategy, path), (benchmark, baseline)):
            previous = 1 + series[-1] / 100
            series.extend([100 * (previous * (1 + x / 100) - 1) for x in segment[1:]])
        results.append(
            {
                "start": rows[start]["Date"],
                "end": rows[end - 1]["Date"],
                "window": best,
                "training": round(100 * (scores[best] - 1), 2),
                "test": round(100 * (out - 1), 2),
                "hold": round(100 * (hold - 1), 2),
                "trades": trades,
                "rank": rank,
            }
        )
    return {
        "folds": results,
        "faded": sum(f["rank"] > len(WINDOWS) // 2 for f in results),
        "warning": sum(f["test"] < f["hold"] for f in results),
        "chart": curves({"Selected rule": strategy, "Hold each window": benchmark}),
    }


def portfolios(rows, rate):
    returns = [
        [float(b[s]) / float(a[s]) - 1 for a, b in pairwise(rows)] for s in ASSETS
    ]
    points = []
    for a in range(11):
        for b in range(11 - a):
            for c in range(11 - a - b):
                w = (a, b, c, 10 - a - b - c)
                daily = [
                    sum(x * y for x, y in zip(w, changes)) / 10
                    for changes in zip(*returns)
                ]
                avg = fmean(daily) * 252 * 100
                vol = stdev(daily) * sqrt(252) * 100
                points.append(
                    {
                        "weights": [10 * x for x in w],
                        "annual": avg,
                        "vol": vol,
                        "ratio": (avg - rate) / vol if vol else 0,
                    }
                )
    points.sort(key=lambda p: (p["vol"], -p["annual"]))
    frontier = []
    for p in points:
        if not frontier or p["annual"] > frontier[-1]["annual"]:
            frontier.append(p)
    return frontier


@lru_cache(maxsize=8)
def frontier(rate):
    from .workshop import SERIES

    return portfolios(SERIES, rate)


def view(args):
    from .workshop import SERIES

    symbol = args.get("symbol", "MSFT")
    if symbol not in ASSETS:
        symbol = ASSETS[0]
    bps = min(100, max(0, args.get("bps", 10, type=int)))
    rate = min(15, max(0, args.get("rf", 3, type=int)))
    cap = min(100, max(0, args.get("cap", 25, type=int)))
    edge = frontier(rate)
    eligible = [p for p in edge if p["vol"] <= cap]
    return dict(
        symbol=symbol,
        bps=bps,
        rf=rate,
        cap=cap,
        assets=ASSETS,
        edge=edge,
        highest=max(edge, key=lambda p: p["ratio"]),
        target=eligible[-1] if eligible else None,
        **walk(SERIES, symbol, bps),
    )
