"""Multi-instrument daily replay with a shared wallet and next-open execution."""

import re
import secrets
from datetime import date

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .db import get_db
from .dividends import post_due_dividends
from .fees import affordable_shares, execution_fee
from .indicators import METRICS, OVERLAYS, calculate
from .inventory import allocate_replay_sale
from .ledger import post_replay_cash, replay_journal_cash
from .settlement import release_replay_sales, replay_pending_cash
from .scenarios import events_visible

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


def active_workspace(connection, workspace_id):
    workspace = workspace_or_404(connection, workspace_id)
    if workspace["checkpoint_name"] is not None:
        abort(409, "This checkpoint is read-only. Restore it into a workspace to continue.")
    return workspace


def balances(connection, workspace):
    movements = connection.execute(
        "SELECT COALESCE(instrument_id, ?) AS instrument, "
        "SUM(CASE side WHEN 'buy' THEN filled_units ELSE -filled_units END) AS units "
        "FROM replay_orders WHERE workspace_id = ? GROUP BY COALESCE(instrument_id, ?)",
        (workspace["instrument_id"], workspace["id"], workspace["instrument_id"]),
    ).fetchall()
    return replay_journal_cash(connection, workspace["id"]), {
        row["instrument"]: row["units"] for row in movements
    }


def workspace_instruments(connection, workspace):
    return connection.execute(
        "SELECT i.id, i.symbol, i.name, i.venue, (SELECT close_cents FROM historical_daily_bars "
        "WHERE instrument_id = i.id AND trade_date <= ? AND batch_id <= ? "
        "ORDER BY trade_date DESC LIMIT 1) AS close FROM replay_instruments a "
        "JOIN instruments i ON i.id = a.instrument_id WHERE a.workspace_id = ? ORDER BY i.symbol, i.venue",
        (workspace["as_of"], workspace["batch_ceiling"], workspace["id"]),
    ).fetchall()


def selected_instrument(workspace, instruments, value):
    if value and not re.fullmatch("[0-9]{1,18}", value):
        abort(404)
    instrument_id = int(value) if value else workspace["instrument_id"]
    instrument = next((item for item in instruments if item["id"] == instrument_id), None)
    if instrument is None:
        abort(404)
    return instrument


def next_date(connection, workspace):
    return connection.execute(
        "SELECT MIN(b.trade_date) FROM historical_daily_bars b JOIN replay_instruments a "
        "ON a.instrument_id = b.instrument_id WHERE a.workspace_id = ? AND b.trade_date > ? AND b.batch_id <= ?",
        (workspace["id"], workspace["as_of"], workspace["batch_ceiling"]),
    ).fetchone()[0]


@replay.route("", methods=["GET", "POST"])
def index():
    connection = get_db()
    if request.method == "POST":
        selection = request.form.getlist("instrument_id")
        start = request.form.get("start_date", "")
        if not 1 <= len(selection) <= 10 or any(not re.fullmatch("[0-9]{1,18}", item) for item in selection):
            abort(400, "Choose 1 to 10 instruments with imported daily price data.")
        instruments = list(dict.fromkeys(map(int, selection)))
        if start:
            try:
                if date.fromisoformat(start).isoformat() != start:
                    raise ValueError
            except ValueError:
                abort(400, "Enter a valid calendar start date.")
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            placeholders = ", ".join("?" for _ in instruments)
            coverage = connection.execute(
                "SELECT instrument_id, MIN(CASE WHEN trade_date >= ? THEN trade_date END) AS first, "
                f"MAX(batch_id) AS ceiling FROM historical_daily_bars WHERE instrument_id IN ({placeholders}) "
                "GROUP BY instrument_id", (start, *instruments),
            ).fetchall()
            if len(coverage) != len(instruments) or any(row["first"] is None for row in coverage):
                abort(400, "There is no imported session on or after the selected start date.")
            first = min(coverage, key=lambda row: (row["first"], row["instrument_id"]))
            workspace_id = connection.execute(
                "INSERT INTO replay_workspaces (user_id, instrument_id, as_of, start_on, batch_ceiling, starting_cash, dividend_ceiling) "
                "VALUES (?, ?, ?, ?, ?, ?, (SELECT COALESCE(MAX(id), 0) FROM replay_dividend_events))",
                (g.user["id"], first["instrument_id"], first["first"], first["first"],
                                          max(row["ceiling"] for row in coverage), STARTING_CASH),
            ).lastrowid
            connection.executemany("INSERT INTO replay_instruments VALUES (?, ?)",
                                   [(workspace_id, instrument) for instrument in instruments])
            post_replay_cash(connection, workspace_id, STARTING_CASH)
        return redirect(url_for(".detail", workspace_id=workspace_id), code=303)
    instruments = connection.execute(
        "SELECT id, symbol, name, venue FROM instruments i WHERE EXISTS "
        "(SELECT 1 FROM historical_daily_bars b WHERE b.instrument_id = i.id) ORDER BY symbol, venue"
    ).fetchall()
    workspaces = connection.execute(
        "SELECT w.id, w.as_of, w.checkpoint_name, i.symbol, i.venue FROM replay_workspaces w JOIN instruments i "
        "ON i.id = w.instrument_id WHERE w.user_id = ? ORDER BY w.id DESC", (g.user["id"],),
    ).fetchall()
    return render_template("replay_index.html", instruments=instruments,
                           workspaces=[w for w in workspaces if w["checkpoint_name"] is None],
                           checkpoints=[w for w in workspaces if w["checkpoint_name"] is not None])


@replay.get("/<int:workspace_id>")
def detail(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        workspace = workspace_or_404(connection, workspace_id)
        instruments = workspace_instruments(connection, workspace)
        instrument = selected_instrument(workspace, instruments, request.args.get("instrument", ""))
        bars = connection.execute(
            "SELECT trade_date AS date, open_cents AS open, high_cents AS high, low_cents AS low, "
            "close_cents AS close, volume, source_url, retrieved_on FROM historical_daily_bars b "
            "JOIN historical_batches s ON s.id = b.batch_id WHERE instrument_id = ? AND trade_date <= ? "
            "AND batch_id <= ? ORDER BY trade_date DESC LIMIT 500",
            (instrument["id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchall()
        has_next = next_date(connection, workspace) is not None
        instrument_has_next = connection.execute(
            "SELECT 1 FROM historical_daily_bars WHERE instrument_id = ? AND trade_date > ? AND batch_id <= ? LIMIT 1",
            (instrument["id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone() is not None
        cash, units = balances(connection, workspace)
        pending_cash = replay_pending_cash(connection, workspace_id)
        holdings = [(item, units[item["id"]]) for item in instruments if units.get(item["id"], 0)]
        orders = connection.execute(
            "SELECT o.*, i.symbol FROM replay_orders o JOIN instruments i ON i.id = COALESCE(o.instrument_id, ?) "
            "WHERE o.workspace_id = ? ORDER BY o.id DESC LIMIT 25", (workspace["instrument_id"], workspace_id),
        ).fetchall()
        realized = connection.execute(
            "SELECT COALESCE(SUM(m.proceeds - m.cost), 0) FROM replay_lot_matches m "
            "JOIN replay_orders o ON o.id = m.sell_id WHERE o.workspace_id = ?", (workspace_id,),
        ).fetchone()[0]
        dividend_income = connection.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM replay_dividend_payments WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()[0]
        dividends = connection.execute(
            "SELECT i.symbol, d.record_date, d.pay_date, d.source_url, p.credited_on, p.units, p.amount "
            "FROM replay_dividend_payments p JOIN replay_dividend_events d ON d.id = p.event_id "
            "JOIN instruments i ON i.id = d.instrument_id WHERE p.workspace_id = ? ORDER BY p.credited_on DESC, p.id DESC LIMIT 25",
            (workspace_id,),
        ).fetchall()
        start_date = workspace["start_on"] or workspace["as_of"]
        start_bar = connection.execute(
            "SELECT trade_date, close_cents FROM historical_daily_bars WHERE instrument_id = ? "
            "AND trade_date >= ? AND trade_date <= ? AND batch_id <= ? ORDER BY trade_date LIMIT 1",
            (instrument["id"], start_date, workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone()
    series = [{key: row[key] for key in ("date", "open", "high", "low", "close", "volume")}
              for row in reversed(bars)]
    benchmark_return = None
    if start_bar and bars:
        benchmark_return = bars[0]["close"] / start_bar["close_cents"] - 1 if start_bar["close_cents"] else None
    timeline_events = events_visible(workspace["as_of"], workspace["start_on"]) if workspace["start_on"] else events_visible(workspace["as_of"])
    equity = cash + sum((quantity * item["close"] + 500) // 1000 for item, quantity in holdings)
    return render_template("replay.html", workspace=workspace, bars=calculate(series)[-120:], mark=bars[0] if bars else None,
                           indicator_metrics=METRICS, indicator_overlays=OVERLAYS,
                           instrument=instrument, instruments=instruments, holdings=holdings,
                           cash=cash, units=units.get(instrument["id"], 0), equity=equity,
                           pending_cash=pending_cash,
                           realized=realized, unrealized=equity - workspace["starting_cash"] - realized - dividend_income,
                           dividend_income=dividend_income, dividends=dividends,
                           orders=orders, pending=orders and orders[0]["status"] == "open",
                           has_next=has_next, can_order=bool(bars) and instrument_has_next,
                           order_key=secrets.token_hex(16),
                           fee_bps=current_app.config["SPOT_FEE_BPS"],
                           benchmark_return=benchmark_return, benchmark_start=start_bar,
                           timeline_events=timeline_events)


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
        workspace = active_workspace(connection, workspace_id)
        instrument = selected_instrument(workspace, workspace_instruments(connection, workspace),
                                         request.form.get("instrument", ""))
        destination = url_for(".detail", workspace_id=workspace_id, instrument=instrument["id"])
        if connection.execute("SELECT 1 FROM replay_orders WHERE workspace_id = ? AND order_key = ?",
                              (workspace_id, key)).fetchone():
            return redirect(destination, code=303)
        if request.form.get("as_of") != workspace["as_of"]:
            abort(409, "Replay advanced. Reload the workspace before submitting.")
        if connection.execute("SELECT 1 FROM replay_orders WHERE workspace_id = ? AND status = 'open'",
                              (workspace_id,)).fetchone():
            abort(409, "Resolve the existing order first.")
        if instrument["close"] is None:
            abort(409, "Wait for the instrument's first visible session.")
        next_bar = connection.execute(
            "SELECT 1 FROM historical_daily_bars WHERE instrument_id = ? AND trade_date > ? AND batch_id <= ? LIMIT 1",
            (instrument["id"], workspace["as_of"], workspace["batch_ceiling"]),
        ).fetchone()
        if next_bar is None:
            abort(409, "The imported history has reached its last session.")
        cash, owned = balances(connection, workspace)
        if (side == "sell" and units > owned.get(instrument["id"], 0)) or (side == "buy" and cash <= 0):
            abort(400, "Insufficient holdings or cash.")
        connection.execute(
            "INSERT INTO replay_orders (workspace_id, order_key, side, units, submitted_on, instrument_id) VALUES (?, ?, ?, ?, ?, ?)",
            (workspace_id, key, side, units, workspace["as_of"], instrument["id"]),
        )
    flash("Order queued for the next session.", "success")
    return redirect(destination, code=303)


@replay.post("/<int:workspace_id>/step")
def step(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = active_workspace(connection, workspace_id)
        selected = selected_instrument(workspace, workspace_instruments(connection, workspace),
                                       request.form.get("instrument", ""))
        destination = url_for(".detail", workspace_id=workspace_id, instrument=selected["id"])
        if request.form.get("as_of") != workspace["as_of"]:
            return redirect(destination, code=303)
        new_date = next_date(connection, workspace)
        if new_date is None:
            return redirect(destination, code=303)
        release_replay_sales(connection, workspace, new_date)
        order = connection.execute("SELECT * FROM replay_orders WHERE workspace_id = ? AND status = 'open'",
                                   (workspace_id,)).fetchone()
        if order:
            instrument = order["instrument_id"] or workspace["instrument_id"]
            bar = connection.execute(
                "SELECT trade_date, open_cents FROM historical_daily_bars "
                "WHERE instrument_id = ? AND trade_date = ? AND batch_id <= ?",
                (instrument, new_date, workspace["batch_ceiling"]),
            ).fetchone()
            if bar:
                resolve_order(connection, workspace, order, instrument, bar)
        post_due_dividends(connection, workspace, new_date)
        connection.execute("UPDATE replay_workspaces SET as_of = ? WHERE id = ?", (new_date, workspace_id))
    return redirect(destination, code=303)


def resolve_order(connection, workspace, order, instrument, bar):
    cash, owned = balances(connection, workspace)
    price = bar["open_cents"]
    prior_volume = connection.execute(
        "SELECT volume FROM historical_daily_bars WHERE instrument_id = ? AND trade_date <= ? AND batch_id <= ? "
        "ORDER BY trade_date DESC LIMIT 1",
        (instrument, workspace["as_of"], workspace["batch_ceiling"]),
    ).fetchone()["volume"]
    volume_cap = prior_volume // 100
    fee_bps = current_app.config["SPOT_FEE_BPS"]
    buying_power = cash - replay_pending_cash(connection, workspace["id"])
    capacity = affordable_shares(buying_power, price, fee_bps) if order["side"] == "buy" else owned.get(instrument, 0) // 1000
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
    if shares:
        total = shares * price
        net = (-total if order["side"] == "buy" else total) - execution_fee(total, fee_bps)
        post_replay_cash(connection, workspace["id"], net, order["id"])
        if order["side"] == "sell":
            allocate_replay_sale(connection, order["id"], workspace["id"], instrument, shares * 1000, net)
            connection.execute("INSERT INTO replay_settlements (order_id) VALUES (?)", (order["id"],))


def copy_workspace_shell(connection, workspace, as_of, checkpoint_name=None):
    copied_id = connection.execute(
        "INSERT INTO replay_workspaces (user_id, instrument_id, as_of, start_on, batch_ceiling, starting_cash, dividend_ceiling, checkpoint_name) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (workspace["user_id"], workspace["instrument_id"], as_of, workspace["start_on"],
         workspace["batch_ceiling"], workspace["starting_cash"], workspace["dividend_ceiling"], checkpoint_name),
    ).lastrowid
    connection.execute(
        "INSERT INTO replay_instruments (workspace_id, instrument_id) "
        "SELECT ?, instrument_id FROM replay_instruments WHERE workspace_id = ?", (copied_id, workspace["id"]),
    )
    post_replay_cash(connection, copied_id, workspace["starting_cash"])
    return copied_id


@replay.post("/<int:workspace_id>/fork")
def fork(workspace_id):
    connection = get_db()
    mode = request.form.get("mode", "copy")
    if mode not in ("copy", "checkpoint", "restore"):
        abort(400, "Choose a workspace copy or checkpoint action.")
    checkpoint_name = request.form.get("checkpoint_name", "").strip() if mode == "checkpoint" else None
    if checkpoint_name is not None and (not 1 <= len(checkpoint_name) <= 48 or not checkpoint_name.isprintable()):
        abort(400, "Enter a checkpoint name between 1 and 48 characters.")
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = workspace_or_404(connection, workspace_id)
        if (workspace["checkpoint_name"] is not None) != (mode == "restore"):
            abort(409, "Choose a valid action for this workspace.")
        if request.form.get("as_of") != workspace["as_of"]:
            abort(409, "Replay advanced. Reload before forking this workspace.")
        fork_id = copy_workspace_shell(connection, workspace, workspace["as_of"], checkpoint_name)
        connection.execute(
            "INSERT INTO replay_orders (workspace_id, order_key, side, units, submitted_on, status, "
            "filled_units, fill_price, fill_total, resolved_on, reason, fee, instrument_id) "
            "SELECT ?, order_key, side, units, submitted_on, status, filled_units, fill_price, fill_total, "
            "resolved_on, reason, fee, COALESCE(instrument_id, ?) FROM replay_orders "
            "WHERE workspace_id = ? ORDER BY id", (fork_id, workspace["instrument_id"], workspace_id),
        )
        connection.execute(
            "INSERT INTO replay_cash_journals (workspace_id, order_id, wallet_amount, clearing_amount, created_at) "
            "SELECT ?, copied.id, j.wallet_amount, j.clearing_amount, j.created_at "
            "FROM replay_cash_journals j JOIN replay_orders source ON source.id = j.order_id "
            "JOIN replay_orders copied ON copied.workspace_id = ? AND copied.order_key = source.order_key "
            "WHERE j.workspace_id = ? ORDER BY j.id", (fork_id, fork_id, workspace_id),
        )
        connection.execute(
            "INSERT INTO replay_lot_matches (sell_id, buy_id, units, cost, proceeds) "
            "SELECT copied_sale.id, copied_buy.id, m.units, m.cost, m.proceeds FROM replay_lot_matches m "
            "JOIN replay_orders sale ON sale.id = m.sell_id JOIN replay_orders buy ON buy.id = m.buy_id "
            "JOIN replay_orders copied_sale ON copied_sale.workspace_id = ? AND copied_sale.order_key = sale.order_key "
            "JOIN replay_orders copied_buy ON copied_buy.workspace_id = ? AND copied_buy.order_key = buy.order_key "
            "WHERE sale.workspace_id = ?", (fork_id, fork_id, workspace_id),
        )
        connection.execute(
            "INSERT INTO replay_settlements (order_id, released_on) "
            "SELECT copied.id, s.released_on FROM replay_settlements s JOIN replay_orders source ON source.id = s.order_id "
            "JOIN replay_orders copied ON copied.workspace_id = ? AND copied.order_key = source.order_key "
            "WHERE source.workspace_id = ?", (fork_id, workspace_id),
        )
        connection.execute(
            "INSERT INTO replay_dividend_payments (workspace_id, event_id, credited_on, units, amount) "
            "SELECT ?, event_id, credited_on, units, amount FROM replay_dividend_payments WHERE workspace_id = ?",
            (fork_id, workspace_id),
        )
        connection.execute(
            "INSERT INTO replay_cash_journals (workspace_id, wallet_amount, clearing_amount, dividend_id) "
            "SELECT workspace_id, amount, -amount, id FROM replay_dividend_payments WHERE workspace_id = ?",
            (fork_id,),
        )
    message = {
        "copy": "Workspace copied with its wallet, holdings, and orders.",
        "checkpoint": "Saved a read-only checkpoint at the current session.",
        "restore": "Restored the checkpoint into a new workspace.",
    }
    flash(message[mode], "success")
    return redirect(url_for(".detail", workspace_id=fork_id), code=303)


@replay.post("/<int:workspace_id>/restart")
def restart(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = active_workspace(connection, workspace_id)
        if request.form.get("confirm") != "restart" or workspace["start_on"] is None:
            abort(400, "Confirm that you want a fresh account on the same dataset.")
        new_workspace = copy_workspace_shell(connection, workspace, workspace["start_on"])
    flash("Started a fresh replay. Your original workspace is still available.", "success")
    return redirect(url_for(".detail", workspace_id=new_workspace), code=303)


@replay.post("/<int:workspace_id>/cancel/<int:order_id>")
def cancel(workspace_id, order_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = active_workspace(connection, workspace_id)
        changed = connection.execute(
            "UPDATE replay_orders SET status = 'cancelled', resolved_on = ? "
            "WHERE id = ? AND workspace_id = ? AND status = 'open'", (workspace["as_of"], order_id, workspace_id),
        ).rowcount
    if not changed:
        abort(404)
    return redirect(url_for(".detail", workspace_id=workspace_id), code=303)


@replay.post("/<int:workspace_id>/settle")
def settle(workspace_id):
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        workspace = active_workspace(connection, workspace_id)
        if next_date(connection, workspace) is not None:
            abort(409, "Advance through the remaining sessions before final settlement.")
        if release_replay_sales(connection, workspace, workspace["as_of"], final=True):
            flash("Pending sale proceeds have settled.", "success")
    return redirect(url_for(".detail", workspace_id=workspace_id), code=303)


@replay.get("/<int:workspace_id>/fills/<int:order_id>")
def receipt(workspace_id, order_id):
    connection = get_db()
    workspace = workspace_or_404(connection, workspace_id)
    fill = connection.execute(
        "SELECT o.*, i.symbol, j.id AS journal_id, j.wallet_amount FROM replay_orders o "
        "JOIN instruments i ON i.id = COALESCE(o.instrument_id, ?) "
        "JOIN replay_cash_journals j ON j.order_id = o.id AND j.workspace_id = o.workspace_id "
        "WHERE o.id = ? AND o.workspace_id = ? AND o.filled_units > 0",
        (workspace["instrument_id"], order_id, workspace_id),
    ).fetchone()
    if fill is None:
        abort(404)
    realized = connection.execute(
        "SELECT SUM(proceeds - cost) FROM replay_lot_matches WHERE sell_id = ?", (order_id,),
    ).fetchone()[0]
    settlement = connection.execute("SELECT released_on FROM replay_settlements WHERE order_id = ?",
                                    (order_id,)).fetchone()
    return render_template("replay_receipt.html", workspace=workspace, fill=fill, realized=realized,
                           settlement=settlement)
