"""Shared synthetic market events and reproducible decision comparisons."""

from .fees import execution_fee
from .portfolio_challenge import ASSETS, STARTING_CENTS, allocation_result

EVENTS = {
    "rate-hike": {
        "title": "Unexpected rate hike",
        "story": "In this scenario the central bank raises rates unexpectedly. Equity valuations fall, existing bond prices decline as yields rise, and cash retains its face value.",
        "shock": (-12, -8, 0),
        "recovery": (15, 4, 0),
    },
    "earnings-miss": {
        "title": "Widespread earnings miss",
        "story": "Several large companies report weaker earnings than expected. The broad stock fund declines and the bond fund rises as investors seek lower risk.",
        "shock": (-18, 3, 0),
        "recovery": (-8, 2, 0),
    },
}
ASSIGNMENT_ID = "rate-hike-v1"
ASSIGNMENT_WEIGHTS = (60, 30, 10)
ACTIONS = {"hold": "Keep the stock fund", "sell": "Sell the stock fund after the shock"}
SELL_FEE_BPS = 10


def decision_paths(event, weights):
    shock = allocation_result(weights, event["shock"])
    stock_value = shock["rows"][0]["end"]
    fee = execution_fee(stock_value, SELL_FEE_BPS)
    hold = [row["end"] for row in shock["rows"]]
    sell = [0, hold[1], hold[2] + stock_value - fee]

    def finish(action, values):
        rows = []
        for (_, label), initial, value, rate in zip(ASSETS, shock["rows"], values, event["recovery"]):
            gain = (value * rate + 50) // 100
            rows.append({"asset": label, "initial_cents": initial["start"], "shock_cents": initial["end"],
                         "before_recovery_cents": value, "recovery_percent": rate, "ending_cents": value + gain})
        return {"action": ACTIONS[action], "sale_fee_cents": fee if action == "sell" else 0,
                "after_decision_cents": sum(values),
                "ending_cents": sum(row["ending_cents"] for row in rows), "holdings": rows}

    return {
        "starting_cents": STARTING_CENTS, "after_shock_cents": shock["end"],
        "hold": finish("hold", hold), "sell": finish("sell", sell),
    }
