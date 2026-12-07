"""Single-instrument daily replay with next-open execution and a 1% volume cap."""

import re
import secrets
from datetime import date

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .db import get_db
from .fees import affordable_shares, execution_fee

replay = Blueprint("replay", __name__, url_prefix="/replay")
STARTING_CASH = 1_000_000


@replay.before_request
def require_sign_in():
    if g.user is None:
        return redirect(url_for("login"))


def workspace_or_404(connection, workspace_id):
    workspace = connection.execute(
        "SELECT w.*, i.symbol, i.name, i.venue FROM replay_workspaces w JOIN instruments i "
        "ON i.id = w.instrument_id WHERE w.id = ? AND w.user_id = ?", (workspace_id, g.user["id"]),
    ).fetchone()
    if workspace is None:
        abort(404)
    return workspace


def balances(connection, workspace):
    movement = connection.execute(
        "SELECT COALESCE(SUM((CASE side WHEN 'buy' THEN -fill_total ELSE fill_total END) - fee), 0) AS cash, "
        "COALESCE(SUM(CASE side WHEN 'buy' THEN filled_units ELSE -filled_units END), 0) AS units "
        "FROM replay_orders WHERE workspace_id = ?", (workspace["id"],),
    ).fetchone()
    return workspace["starting_cash"] + movement["cash"], movement["units"]


@replay.route("", methods=["GET", "POST"])
def index():
    connection = get_db()
    if request.method == "POST":
        instrument = request.form.get("instrument_id", "")
        start = request.form.get("start_date", "")
        if not re.fullmatch("[0-9]{1,18}", instrument):
            abort(400, "Choose an instrument with imported daily price data.")
        if start:
            try:
                if date.fromisoformat(start).isoformat() != start:
                    raise ValueError
            except ValueError:
                abort(400, "Enter a valid calendar start date.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            coverage = connection.execute(
                "SELECT MIN(CASE WHEN trade_date >= ? THEN trade_date END) AS first, "
                "MAX(batch_id) AS ceiling FROM historical_daily_bars WHERE instrument_id = ?",
                (start, int(instrument)),
            ).fetchone()
            if coverage["first"] is None:
                abort(400, "There is no imported session on or after the selected start date.")
            workspace_id = connection.execute(
                "INSERT INTO replay_workspaces (user_id, instrument_id, as_of, batch_ceiling, starting_cash) "
                "VALUES (?, ?, ?, ?, ?)", (g.user["id"], int(instrument), coverage["first"], coverage["ceiling"], STARTING_CASH),
            ).lastrowid
        return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
    instruments = connection.execute(
        "SELECT id, symbol, name, venue FROM instruments i WHERE EXISTS "
        "(SELECT 1 FROM historical_daily_bars b WHERE b.instrument_id = i.id) ORDER BY symbol, venue"
    ).fetchall()
    workspaces = connection.execute(
        "SELECT w.id, w.as_of, i.symbol, i.venue FROM replay_workspaces w JOIN instruments i "
        "ON i.id = w.instrument_id WHERE w.user_id = ? ORDER BY w.id DESC", (g.user["id"],),
    ).fetchall()
    return render_template("replay_index.html", instruments=instruments, workspaces=workspaces)


@replay.get("/<int:workspace_id>")
def detail(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        workspace = workspace_or_404(connection, workspace_id)
        bars = connection.execute(
            "SELECT trade_date AS date, open_cents AS open, high_cents AS high, low_cents AS low, "
            "close_cents AS close, volume, source_url, retrieved_on FROM historical_daily_bars b "
            "JOIN historical_batches s ON s.id = b.batch_id WHERE instrument_id = ? AND trade_date <= ? "
            "AND batch_id <= ? ORDER BY trade_date DESC LIMIT 120",
            (workspace["instrument_id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchall()
        has_next = connection.execute(
            "SELECT 1 FROM historical_daily_bars WHERE instrument_id = ? AND trade_date > ? AND batch_id <= ? LIMIT 1",
            (workspace["instrument_id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone() is not None
        cash, units = balances(connection, workspace)
        orders = connection.execute(
            "SELECT * FROM replay_orders WHERE workspace_id = ? ORDER BY id DESC LIMIT 25", (workspace_id,),
        ).fetchall()
    series = [{key: row[key] for key in ("date", "open", "high", "low", "close", "volume")}
              for row in reversed(bars)]
    return render_template("replay.html", workspace=workspace, bars=series, mark=bars[0],
                           cash=cash, units=units, equity=cash + (units * bars[0]["close"] + 500) // 1000,
                           orders=orders, pending=orders and orders[0]["status"] == "open",
                           has_next=has_next, order_key=secrets.token_hex(16),
                           fee_bps=current_app.config["SPOT_FEE_BPS"])


@replay.post("/<int:workspace_id>/order")
def submit(workspace_id):
    side = request.form.get("side")
    raw = request.form.get("units", "")
    key = request.form.get("order_key", "")
    if side not in ("buy", "sell") or not re.fullmatch(r"[0-9]{1,5}", raw) or int(raw) == 0 or not re.fullmatch("[0-9a-f]{32}", key):
        abort(400, "Enter a positive whole-share quantity and a valid order side.")
    units = int(raw) * 1000
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = workspace_or_404(connection, workspace_id)
        if connection.execute("SELECT 1 FROM replay_orders WHERE workspace_id = ? AND order_key = ?",
                              (workspace_id, key)).fetchone():
            return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
        if request.form.get("as_of") != workspace["as_of"]:
            abort(409, "Replay advanced. Reload the workspace before submitting.")
        if connection.execute("SELECT 1 FROM replay_orders WHERE workspace_id = ? AND status = 'open'",
                              (workspace_id,)).fetchone():
            abort(409, "Resolve the existing order first.")
        next_bar = connection.execute(
            "SELECT 1 FROM historical_daily_bars WHERE instrument_id = ? AND trade_date > ? AND batch_id <= ? LIMIT 1",
            (workspace["instrument_id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone()
        if next_bar is None:
            abort(409, "The imported history has reached its last session.")
        cash, owned = balances(connection, workspace)
        if (side == "sell" and units > owned) or (side == "buy" and cash <= 0):
            abort(400, "Insufficient holdings or cash.")
        connection.execute(
            "INSERT INTO replay_orders (workspace_id, order_key, side, units, submitted_on) VALUES (?, ?, ?, ?, ?)",
            (workspace_id, key, side, units, workspace["as_of"]),
        )
    flash("Order queued for the next session.", "success")
    return redirect(url_for(".detail", workspace_id=workspace_id), code=303)


@replay.post("/<int:workspace_id>/step")
def step(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = workspace_or_404(connection, workspace_id)
        if request.form.get("as_of") != workspace["as_of"]:
            return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
        bar = connection.execute(
            "SELECT trade_date, open_cents FROM historical_daily_bars "
            "WHERE instrument_id = ? AND trade_date > ? AND batch_id <= ? ORDER BY trade_date LIMIT 1",
            (workspace["instrument_id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone()
        if bar is None:
            return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
        order = connection.execute("SELECT * FROM replay_orders WHERE workspace_id = ? AND status = 'open'",
                                   (workspace_id,)).fetchone()
        if order:
            resolve_order(connection, workspace, order, bar)
        connection.execute("UPDATE replay_workspaces SET as_of = ? WHERE id = ?", (bar["trade_date"], workspace_id))
    return redirect(url_for(".detail", workspace_id=workspace_id), code=303)


def resolve_order(connection, workspace, order, bar):
    cash, owned = balances(connection, workspace)
    price = bar["open_cents"]
    prior_volume = connection.execute(
        "SELECT volume FROM historical_daily_bars WHERE instrument_id = ? AND trade_date = ?",
        (workspace["instrument_id"], workspace["as_of"]),
    ).fetchone()["volume"]
    volume_cap = prior_volume // 100
    fee_bps = current_app.config["SPOT_FEE_BPS"]
    capacity = affordable_shares(cash, price, fee_bps) if order["side"] == "buy" else owned // 1000
    shares = min(order["units"] // 1000, volume_cap, capacity)
    if shares:
        status = "filled" if shares * 1000 == order["units"] else "partial"
        reason = None if status == "filled" else "Remainder cancelled under the next-session fill policy."
    elif not volume_cap:
        status, reason = "expired", "The prior session's modeled capacity was below one share."
    else:
        status, reason = "rejected", "Insufficient cash or holdings at the next open."
    connection.execute(
        "UPDATE replay_orders SET status = ?, filled_units = ?, fill_price = ?, fill_total = ?, fee = ?, "
        "resolved_on = ?, reason = ? WHERE id = ?",
        (status, shares * 1000, price if shares else None, shares * price,
         execution_fee(shares * price, fee_bps), bar["trade_date"], reason, order["id"]),
    )


@replay.post("/<int:workspace_id>/cancel/<int:order_id>")
def cancel(workspace_id, order_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = workspace_or_404(connection, workspace_id)
        changed = connection.execute(
            "UPDATE replay_orders SET status = 'cancelled', resolved_on = ? "
            "WHERE id = ? AND workspace_id = ? AND status = 'open'", (workspace["as_of"], order_id, workspace_id),
        ).rowcount
    if not changed:
        abort(404)
    return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
