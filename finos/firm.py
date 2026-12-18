"""Monthly client mandates in an isolated simulated account."""

from datetime import datetime, timezone
from random import Random

CLIENTS = [
    ("School bursary", 30, 20),
    ("Family endowment", 60, 10),
    ("Innovation trust", 90, 5),
]


def month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def desk(saved):
    now = month()
    if saved.get("month") == now:
        return saved
    archive = saved.get("archive", [])
    if saved.get("history"):
        archive = (
            archive + [[saved["month"], saved["balances"], len(saved["history"])]]
        )[-12:]
    return dict(month=now, history=[], balances=[100000] * 3, archive=archive)


def mandate(state):
    return CLIENTS[min(2, len(state["history"]) // 4)]


def update(saved, form):
    state = desk(saved)
    history = state["history"]
    if form.get("month") != state["month"] or len(history) >= 12:
        raise ValueError
    mode = form.get("mode")
    for _ in range(12 - len(history) if form.get("auto") and mode != "manual" else 1):
        name, cap, floor = mandate(state)
        # A two-arm learner estimates returns using observations available before this round.
        avg = sum(h["stocks"] - h["bonds"] for h in history)
        choices = {
            "balanced": cap // 2,
            "adaptive": cap if avg > 0 else 0,
            "momentum": cap
            if history and history[-1]["stocks"] > history[-1]["bonds"]
            else 0,
        }
        if mode == "manual":
            weight = int(form.get("weight", ""))
            cash = int(form.get("cash", ""))
        elif mode in choices:
            weight, cash = choices[mode], floor
        else:
            raise ValueError
        if not 0 <= weight <= cap or not floor <= cash <= 100 - weight:
            raise ValueError
        rng = Random(f"{state['month']}/{len(history)}")
        stocks, bonds = rng.randint(-12, 15), rng.randint(-4, 6)
        for i, (w, c) in enumerate(
            ((weight, cash), (choices["balanced"], floor), (choices["adaptive"], floor))
        ):
            state["balances"][i] = round(
                state["balances"][i]
                * (1 + (stocks * w + bonds * (100 - w - c)) / 10000),
                2,
            )
        history.append(
            dict(
                client=name,
                weight=weight,
                cash=cash,
                stocks=stocks,
                bonds=bonds,
                nav=state["balances"][0],
                mode=mode,
            )
        )
    return state
