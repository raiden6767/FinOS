"""Simulated copying of published local strategy profiles with a one-session delay."""

from dataclasses import dataclass

from .backtest import MAX_BARS, segment, sma_signals


@dataclass(frozen=True)
class Profile:
    name: str
    fast: int
    slow: int
    allocation: int


PROFILES = {
    "short-trend": Profile("Short trend", 3, 8, 60),
    "medium-trend": Profile("Medium trend", 10, 25, 80),
}


def position_history(fills, dates):
    quantities = {fill["date"]: fill["quantity"] if fill["side"] == "Buy" else -fill["quantity"]
                  for fill in fills}
    shares = 0
    targets = []
    for day in dates:
        shares += quantities.get(day, 0)
        targets.append(shares)
    return targets


def run_copy(bars, profile, allocation, periods):
    if not 1 <= allocation <= 100:
        raise ValueError("Choose a follower exposure cap from 1% to 100%.")
    split = len(bars) * 7 // 10
    if len(bars) > MAX_BARS or split < profile.slow + 2:
        raise ValueError(f"Select at most {MAX_BARS} bars and at least {profile.slow + 2} training bars.")
    signals = sma_signals(bars, profile.fast, profile.slow, profile.slow)

    def evaluate(start, end):
        leader = segment(bars, signals, start, end, periods, allocation=profile.allocation)
        targets = position_history(leader["trades"], (bar["trade_date"] for bar in bars[start:end]))
        follower = segment(bars, signals, start, end, periods, allocation=allocation, targets=targets)
        follower["leader"] = dict(total_return=leader["total_return"], trades=leader["trades"])
        return follower

    return dict(training=evaluate(0, split), holdout=evaluate(split, len(bars)),
                batches=sorted({bar["batch_id"] for bar in bars}), count=len(bars),
                periods_per_year=periods, copy_strategy=dict(name=profile.name, fast=profile.fast,
                    slow=profile.slow, leader_allocation=profile.allocation, follower_allocation=allocation))
