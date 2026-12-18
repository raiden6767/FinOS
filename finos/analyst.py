"""Local, reproducible classroom calculations. Providers supply inputs only."""

import itertools
import json
import math
from statistics import pstdev

from flask import flash, g

from . import agent_runtime, tutor
from .content import ASSETS
from .fees import total_cents
from .options import european
from .orchestrator import remember
from .sim_school import HISTORY

FIELDS = [
    ("sales", "Revenue", 100, 500, 200),
    ("cost", "Total expenses including tax", 10, 95, 80),
    ("cash", "Operating cash flow", 30, 90, 60),
    ("capex", "Capital spending", 5, 25, 20),
    ("rate", "Required annual return (%)", 6, 20, 10),
    ("multiple", "Peer price / earnings", 3, 25, 5),
    ("hike", "Policy rate increase (percentage points)", 0, 5, 2),
    ("weight", "Portfolio in shares (%)", 0, 100, 60),
    ("drop", "Stock decline (%)", 5, 60, 30),
]
DEFAULT = {key: value for key, _, _, _, value in FIELDS}


def validate(data):
    if not isinstance(data, dict) or any(
        type(data.get(k)) is not int or not lo <= data[k] <= hi
        for k, _, lo, hi, _ in FIELDS
    ):
        raise ValueError
    return {k: data[k] for k in DEFAULT}


def questions(c):
    profit = c["sales"] - c["cost"]
    flow = c["cash"] - c["capex"]
    base = flow * 100 / c["rate"]
    return [
        ("Statements", "Net income", "Revenue − expenses", profit),
        ("Cash flow", "Free cash flow", "Operating cash flow − capital spending", flow),
        (
            "Valuation",
            "Equity value today",
            "Annual free cash flow ÷ required return as a decimal. The first payment is in one year.",
            base,
        ),
        (
            "Comparables",
            "Peer-based equity value",
            "Net income × peer P/E. Differences in growth and risk can make peers misleading.",
            profit * c["multiple"],
        ),
        (
            "Monetary policy",
            "Equity value after tightening",
            "Divide the same cash flow by the higher return. In this model the required return rises point for point with policy rates.",
            flow * 100 / (c["rate"] + c["hike"]),
        ),
        (
            "Risk",
            "Loss on 1,000 (positive amount)",
            "1,000 × share weight × decline, using decimals. Cash stays flat.",
            c["weight"] * c["drop"] / 10,
        ),
    ]


def generate(focus):
    schema = {k: [lo, hi] for k, _, lo, hi, _ in FIELDS}
    if not agent_runtime.begin("analyst exam"):
        raise ValueError
    try:
        raw = tutor.explain(
            "Generate a fictional analyst exam. Emphasize "
            + focus
            + ". Choose challenging but realistic integers in these inclusive ranges. Return a flat JSON object with exactly these keys and integer values. "
            + json.dumps(schema),
            {"intent": "education"},
            True,
        )
        case = validate(json.loads(raw))
        agent_runtime.status("completed")
        return case, "AI-generated"
    except (tutor.TutorUnavailable, ValueError, TypeError, RecursionError):
        agent_runtime.status("failed")
        flash("AI case unavailable. A local practice case is ready instead.", "error")
        return DEFAULT.copy(), "Local"


def update(state, form, db, focus):
    op = form.get("op")
    if op == "generate":
        case, source = generate(focus)
        state.update(case=case, source=source)
        state.pop("report", None)
    elif op == "grade" and "report" not in state:
        report = []
        for i, (skill, label, hint, expected) in enumerate(
            questions(state.get("case", DEFAULT))
        ):
            actual = float(form.get(str(i), ""))
            if not math.isfinite(actual) or abs(actual) > 1e8:
                raise ValueError
            ok = abs(expected - actual) <= 0.005001
            if not ok:
                remember(
                    db,
                    g.user["id"],
                    "Analyst · " + skill,
                    label + " needs practice. " + hint,
                )
            report.append(
                {
                    "skill": skill,
                    "label": label,
                    "hint": hint,
                    "expected": round(expected, 2),
                    "actual": actual,
                    "ok": ok,
                }
            )
        state["report"] = report
        state["scores"] = [sum(r["ok"] for r in report), *state.get("scores", [])][:10]
    elif op == "model":
        state["model"] = validate({k: int(form.get(k, "")) for k in DEFAULT})
    else:
        raise ValueError
    return state


def stress(db):
    uid = g.user["id"]
    cash, stage = db.execute(
        "SELECT cash,stage FROM users WHERE id=?", (uid,)
    ).fetchone()
    exposure = sum(
        total_cents(ASSETS[s].price(stage), u)
        for s, u in db.execute(
            "SELECT symbol,units FROM positions WHERE user_id=?", (uid,)
        )
    )
    rows = []
    for series in HISTORY.values():
        start = series[0]
        low = min(series, key=lambda p: p[1])
        shock = 1 - low[1] / start[1]
        rows.append(
            (
                start[0],
                low[0],
                round(100 * shock, 2),
                round(exposure * shock),
                cash + exposure - round(exposure * shock),
            )
        )
    return exposure, rows


def compare(year, weight):
    prices = [p[1] for p in HISTORY[year]]
    returns = [b / a - 1 for a, b in itertools.pairwise(prices)]
    for label, fraction in [
        ("Fully invested", 1),
        ("Your mix", weight / 100),
        ("Cash", 0),
    ]:
        path = [1000]
        for r in returns:
            path.append(path[-1] * (1 + fraction * r))
        yield (
            label,
            round(path[-1], 2),
            round(pstdev(returns) * fraction * 100, 2),
            round(100 * max(1 - v / max(path[: i + 1]) for i, v in enumerate(path)), 2),
        )


def view(state, db, args):
    model = state.get("model", DEFAULT)
    year = args.get("year", "2020")
    if year not in HISTORY:
        year = "2020"
    spot = min(200, max(1, args.get("spot", 110, type=int)))
    days = min(365, max(1, args.get("days", 30, type=int)))
    call = european(spot, 100, days, 0.04, 0, 0.25, 1)
    return {
        "fields": FIELDS,
        "case": state.get("case", DEFAULT),
        "model": model,
        "solutions": questions(model),
        "tasks": questions(state.get("case", DEFAULT)),
        "stress": stress(db),
        "years": HISTORY.keys(),
        "year": year,
        "comparison": list(compare(year, model["weight"])),
        "spot": spot,
        "days": days,
        "call": call,
    }
