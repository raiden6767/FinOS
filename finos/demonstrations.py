"""Deterministic local lessons. Never pass an application DB handle to these recipes."""

import secrets
import sqlite3
from contextlib import closing
from decimal import Decimal

from . import academy, backtest, calculators, indicators, market_series, spot
from .content import ASSETS, market_day
from .db import migrate
from .ledger import post_cash

RECIPES = {
    "stop": "Stop-loss and gap risk",
    "limit": "Resting buy limit",
    "market": "Market execution and fees",
    "portfolio": "Two-stock allocation",
    "replay": "Next-open historical replay",
    "backtest": "Moving-average holdout",
    "compound": "Compound interest",
    "risk": "Position sizing",
    "inflation": "Purchasing power",
    "indicators": "RSI on synthetic closes",
}


def demonstrate(recipe, checkpoint):
    steps = []

    def record(text):
        steps.append(text)
        if not checkpoint(steps):
            raise InterruptedError

    with market_day(0):
        if recipe in ("stop", "limit", "market", "portfolio"):
            with closing(sqlite3.connect(":memory:")) as db:
                db.row_factory = sqlite3.Row
                migrate(db)
                uid = db.execute(
                    "INSERT INTO users(username,password_hash,cash) VALUES('Demo',?,1000000)",
                    (secrets.token_hex(32),),
                ).lastrowid
                post_cash(db, uid, 1000000)
                record(
                    "Separate $10,000 wallet. Synthetic sessions, immediate settlement and 10 bps per fill."
                )
                asset = ASSETS["AAPL"]
                for stock in (
                    ["AAPL", "MSFT"] if recipe == "portfolio" else [] if recipe == "limit" else ["AAPL"]
                ):
                    quote = ASSETS[stock].price(0)
                    spot.execute_fill(
                        db,
                        spot.wallet(db, uid),
                        uid,
                        secrets.token_hex(16),
                        ASSETS[stock],
                        "buy",
                        1000,
                        quote,
                        10,
                        False,
                        immediate_order_type="market",
                    )
                    record(
                        f"Bought one {stock} at ${quote / 100:.2f}. Cash now ${spot.wallet(db, uid)['cash'] / 100:.2f}."
                    )
                if recipe in ("stop", "limit"):
                    db.execute("UPDATE users SET stage=1")
                    stop = recipe == "stop"
                    target = asset.price(1) - 100
                    spot.submit_order(
                        db,
                        spot.wallet(db, uid),
                        uid,
                        secrets.token_hex(16),
                        asset,
                        "sell" if stop else "buy",
                        1000,
                        target,
                        10,
                        False,
                        order_type="stop_market" if stop else "limit",
                        stop_price=target if stop else None,
                    )
                    status = db.execute("SELECT status FROM spot_limits").fetchone()[0]
                    record(
                        f"AAPL reached ${asset.price(1) / 100:.2f}. {'Sell stop' if stop else 'Buy limit'} at ${target / 100:.2f} is {status}."
                    )
                    db.execute("UPDATE users SET stage=2")
                    if spot.match_spot_orders(db, uid, 2, False) != 1:
                        raise ValueError("Expected one fill")
                    side, price = db.execute(
                        "SELECT side,price FROM trades ORDER BY id DESC LIMIT 1"
                    ).fetchone()
                    record(
                        f"Next session · {side} filled at ${price / 100:.2f}. "
                        + (
                            "The market gapped below the trigger. A stop cannot guarantee price."
                            if stop
                            else "The lower quote improved the execution price. A limit can also remain unfilled."
                        )
                    )
                fees = db.execute("SELECT SUM(fee) FROM trades").fetchone()[0]
                positions = dict(db.execute("SELECT symbol,units/1000 FROM positions"))
                record(
                    f"Cash ${spot.wallet(db, uid)['cash'] / 100:.2f} after ${fees / 100:.2f} in fees. Shares held: {positions or 'none'}."
                )
                if recipe == "portfolio":
                    record(
                        "Equal share counts give unequal weights because the two prices differ. Both stocks still carry technology sector risk."
                    )
        elif recipe == "replay":
            book = academy.wallet({}, "demo")
            record(
                "Apple · 2015 historical sample. Buy one share, then sell on the following session. No costs in this exercise."
            )
            for bar, side in zip(academy.HISTORY["2015"][1:3], ("buy", "sell")):
                academy.advance(book, "AAPL", side, "1", bar["open_cents"], bar["trade_date"])
                day, _, _, price = book["fills"][-1]
                record(f"{day} · {side} at next open ${price / 100:.2f}. Cash ${book['cash'] / 100:.2f}.")
        elif recipe == "backtest":
            record(
                "Apple 2015 sample · compare 3 and 10 session moving averages. Reserve the final segment for evaluation."
            )
            result = backtest.run(academy.HISTORY["2015"], 3, 10, 252)
            for period in ("training", "holdout"):
                record(
                    f"{period} return {result[period]['total_return']:.2%}. Compare unseen performance before choosing rules."
                )
        elif recipe == "indicators":
            bars = market_series.daily_bars(ASSETS["AAPL"], 2)
            record(f"Computed momentum over {len(bars)} synthetic AAPL bars.")
            record(
                f"Final RSI {indicators.calculate(bars)[-1]['indicators']['rsi']}. High readings reflect recent strength and do not guarantee a reversal."
            )
        else:
            fn, values, label = {
                "compound": (
                    calculators.compound,
                    [1000, 5, 2, 1],
                    "$1,000 at 5% annually for two years. Year two earns interest on year one’s interest.",
                ),
                "risk": (
                    calculators.position,
                    [10000, 1, 100, 95],
                    "$10,000 account, risk 1%, enter at $100 with a $95 stop. Gaps can exceed this budget.",
                ),
                "inflation": (
                    calculators.inflation,
                    [1000, 3, 5],
                    "$1,000 over five years at 3% annual inflation.",
                ),
            }[recipe]
            record(label)
            for name, value, unit in fn(*map(Decimal, values)):
                record(f"{name} · {value:,.2f} {unit}")
    return steps
