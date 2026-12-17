"""Authenticated historical strategy reports with reproducible input provenance."""

import json
from datetime import date

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from .backtest import MAX_BARS, run, run_dca, run_rules
from .calculators import CALCULATORS, Field
from .copy_strategy import PROFILES, run_copy
from .db import get_db
from .grid import run_grid
from .monte_carlo import DEFAULTS, FIELDS, simulate
from .rebalance import run_rebalance
from .strategy_rules import INDICATORS, OPERATORS, Rules

labs = Blueprint("labs", __name__, url_prefix="/labs")


@labs.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))


@labs.get("/")
def index():
    connection = get_db()
    instruments = connection.execute(
        "SELECT i.id, i.symbol, i.venue FROM instruments i WHERE i.currency = 'USD' AND "
        "EXISTS (SELECT 1 FROM historical_daily_bars b WHERE b.instrument_id = i.id) "
        "ORDER BY i.symbol, i.venue"
    ).fetchall()
    runs = connection.execute(
        "SELECT r.id, i.symbol, r.created_at FROM backtest_runs r JOIN instruments i ON i.id = r.instrument_id "
        "WHERE r.user_id = ? ORDER BY r.id DESC LIMIT 30", (g.user["id"],),
    ).fetchall()
    return render_template("labs.html", instruments=instruments, runs=runs,
                           indicators=INDICATORS, operators=OPERATORS, profiles=PROFILES)


def history_for(connection, instrument_id, start, end):
    instrument = connection.execute(
        "SELECT asset_class, symbol, venue FROM instruments WHERE id = ? AND currency = 'USD'", (instrument_id,),
    ).fetchone()
    if instrument is None:
        abort(404)
    bars = connection.execute(
        "SELECT trade_date, open_cents, close_cents, volume, batch_id FROM historical_daily_bars "
        "WHERE instrument_id = ? AND trade_date BETWEEN ? AND ? ORDER BY trade_date LIMIT ?",
        (instrument_id, start, end, MAX_BARS + 1),
    ).fetchall()
    return instrument, bars


@labs.post("/backtests")
def create():
    try:
        instrument_id = int(request.form.get("instrument", ""))
        if not 0 < instrument_id <= 2**63 - 1:
            raise ValueError
        start, end = (date.fromisoformat(request.form.get(field, "")).isoformat() for field in ("start", "end"))
        if end < start:
            raise ValueError

    except ValueError:
        abort(400, "Choose an instrument, chronological date range, and integer windows.")
    connection = get_db()
    instrument, bars = history_for(connection, instrument_id, start, end)
    try:
        periods = 365 if instrument["asset_class"] == "crypto" else 252
        mode = request.form.get("strategy", "sma")
        if mode == "rules":
            result = run_rules(bars, Rules.parse(request.form), periods)
        elif mode == "dca":
            installment = Field("installment", "Installment (USD)", "1", "100000").parse(
                request.form.get("installment", ""),
            )
            if installment * 100 != round(installment * 100):
                raise ValueError("Enter an installment with at most two decimal places.")
            cadence = Field("cadence", "Interval", "1", "120", True).parse(request.form.get("cadence", ""))
            result = run_dca(bars, round(installment * 100), cadence, periods)
        elif mode == "grid":
            prices = []
            for key, label in (("lower", "Lower price"), ("upper", "Upper price"), ("budget", "Budget per interval")):
                cents = Field(key, label, "0.01", "100000000").parse(request.form.get(key, "")) * 100
                if cents != round(cents):
                    raise ValueError(f"{label} supports at most two decimal places.")
                prices.append(round(cents))
            rungs = Field("rungs", "Grid intervals", "2", "20", True).parse(request.form.get("rungs", ""))
            lower, upper, budget = prices
            result = run_grid(bars, lower, upper, rungs, budget, periods)
        elif mode == "rebalance":
            second_id = int(request.form.get("second_instrument", ""))
            if not 0 < second_id <= 2**63 - 1 or second_id == instrument_id:
                raise ValueError("Choose two distinct instruments.")
            second, second_bars = history_for(connection, second_id, start, end)
            names = [f"{item['symbol']} · {item['venue']}" for item in (instrument, second)]
            weight = Field("weight", "First instrument weight", "1", "99", True).parse(request.form.get("weight", ""))
            cadence = Field("cadence", "Interval", "1", "120", True).parse(request.form.get("cadence", ""))
            periods = 365 if periods == 365 and second["asset_class"] == "crypto" else 252
            result = run_rebalance(bars, second_bars, names, weight, cadence, periods)
        elif mode == "copy":
            profile = PROFILES.get(request.form.get("profile"))
            if profile is None:
                raise ValueError("Choose a supported trader profile.")
            allocation = Field("allocation", "Follower exposure cap", "1", "100", True).parse(
                request.form.get("allocation", ""),
            )
            result = run_copy(bars, profile, allocation, periods)
        elif mode == "sma":
            search = request.form.get("search", "")
            if search not in ("", "nearby"):
                raise ValueError("Choose a supported parameter search.")
            try:
                fast, slow = (int(request.form.get(field, "")) for field in ("fast", "slow"))
            except ValueError:
                raise ValueError("Choose integer SMA windows.") from None
            result = run(bars, fast, slow, periods, optimize=search == "nearby")
        else:
            raise ValueError("Choose a supported strategy.")
    except ValueError as error:
        abort(400, str(error))
    with connection:
        saved = connection.execute(
            "INSERT INTO backtest_runs (user_id, instrument_id, start_date, end_date, fast, slow, result) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (g.user["id"], instrument_id, start, end, result.get("fast", 0), result.get("slow", 0), json.dumps(result, allow_nan=False)),
        )
    return redirect(url_for("labs.report", run_id=saved.lastrowid), code=303)


@labs.get("/backtests/<int:run_id>")
def report(run_id):
    if run_id > 2**63 - 1:
        abort(404)
    saved = get_db().execute(
        "SELECT r.*, i.symbol, i.venue FROM backtest_runs r JOIN instruments i ON i.id = r.instrument_id "
        "WHERE r.id = ? AND r.user_id = ?", (run_id, g.user["id"]),
    ).fetchone()
    if saved is None:
        abort(404)
    return render_template("labs.html", saved=saved, report=json.loads(saved["result"]))


@labs.get("/calculators")
def calculators():
    return render_template("calculators.html", calculators=CALCULATORS)


@labs.route("/calculators/<key>", methods=["GET", "POST"])
def calculator(key):
    definition = CALCULATORS.get(key)
    if definition is None:
        abort(404)
    values, results, error = {}, (), None
    if request.method == "POST":
        values = {field.key: request.form.get(field.key, "")[:5001 if field.multiline else 41]
                  for field in definition.fields}
        try:
            parsed = [field.parse(values[field.key]) for field in definition.fields]
            results = definition.compute(*parsed)
        except ValueError as exc:
            error = str(exc)
            from .orchestrator import remember
            with get_db() as db:
                remember(db,g.user["id"],"calculator/"+key,error)
    return render_template("calculators.html", definition=definition, values=values,
                           results=results, error=error), 422 if error else 200


@labs.route("/monte-carlo", methods=["GET", "POST"])
def monte_carlo():
    connection = get_db()
    user_id = g.user["id"]
    values, error = DEFAULTS, None
    if request.method == "POST":
        values = {field.key: request.form.get(field.key, "")[:41] for field in FIELDS}
        try:
            result = simulate(*(field.parse(values[field.key]) for field in FIELDS))
        except ValueError as exc:
            error = str(exc)
        else:
            with connection:
                saved = connection.execute(
                    "INSERT INTO monte_carlo_runs (user_id, inputs, result) VALUES (?, ?, ?)",
                    (user_id, json.dumps(values), json.dumps(result, allow_nan=False)),
                )
            return redirect(url_for("labs.monte_carlo_report", run_id=saved.lastrowid), code=303)
    runs = connection.execute(
        "SELECT id, created_at FROM monte_carlo_runs WHERE user_id = ? ORDER BY id DESC LIMIT 30", (user_id,),
    ).fetchall()
    return render_template("monte_carlo.html", fields=FIELDS, values=values, error=error, runs=runs), 422 if error else 200


@labs.get("/monte-carlo/<int:run_id>")
def monte_carlo_report(run_id):
    if run_id > 2**63 - 1:
        abort(404)
    saved = get_db().execute(
        "SELECT inputs, result FROM monte_carlo_runs WHERE id = ? AND user_id = ?", (run_id, g.user["id"]),
    ).fetchone()
    if saved is None:
        abort(404)
    return render_template("monte_carlo.html", fields=FIELDS, values=json.loads(saved["inputs"]),
                           result=json.loads(saved["result"]))
