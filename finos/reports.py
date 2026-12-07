"""Account-scoped synthetic spot reports and streamed integer-unit CSV exports."""

import csv
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from io import StringIO

from flask import Blueprint, Response, abort, current_app, g, redirect, render_template, request, url_for

from .calculators import Field
from .content import MARKET_STAGES
from .db import get_db
from .replay import balances, workspace_instruments, workspace_or_404
from .settlement import replay_pending_cash

reports = Blueprint("reports", __name__, url_prefix="/reports")


@dataclass(frozen=True)
class Export:
    label: str
    columns: tuple
    query: str


EXPORTS = {
    "fills": Export("Spot fills", (
        "fill_id", "executed_utc", "symbol", "side", "quantity_milliunits", "price_usd_cents",
        "gross_usd_cents", "fee_usd_cents", "settlement_due_session", "settled_utc",
    ),
        "SELECT t.id, t.executed_at, t.symbol, t.side, t.units, t.price, t.total, t.fee, "
        "s.due_session, r.released_at FROM trades t LEFT JOIN spot_settlements s ON s.trade_id = t.id "
        "LEFT JOIN spot_settlement_releases r ON r.trade_id = t.id WHERE t.user_id = ? ORDER BY t.id"),
    "cash-ledger": Export("Cash ledger", (
        "journal_id", "booked_utc", "kind", "fill_id", "account", "currency", "amount_cents",
    ),
        "SELECT j.id, j.created_at, j.kind, j.trade_id, e.account, e.currency, e.amount "
        "FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "WHERE j.user_id = ? AND j.posted = 1 ORDER BY j.id, e.account"),
    "realized-gains": Export("Realized gains by FIFO lot", (
        "sale_fill_id", "sale_utc", "purchase_fill_id", "purchase_utc", "symbol", "quantity_milliunits",
        "cost_basis_usd_cents", "net_proceeds_usd_cents", "realized_pnl_usd_cents",
    ),
        "SELECT s.id, s.executed_at, b.id, b.executed_at, s.symbol, m.units, m.cost, m.proceeds, "
        "m.proceeds - m.cost FROM trades s JOIN spot_lot_matches m ON m.sell_id = s.id "
        "JOIN trades b ON b.id = m.buy_id AND b.user_id = s.user_id "
        "WHERE s.user_id = ? ORDER BY s.id, b.id"),
}


REPLAY_EXPORTS = {
    "orders": Export("Orders and fills", (
        "order_id", "submitted_session", "resolved_session", "symbol", "venue", "side", "status",
        "requested_milliunits", "filled_milliunits", "price_usd_cents", "gross_usd_cents",
        "fee_usd_cents", "sale_settlement", "sale_settled_session",
    ),
        "SELECT o.id, o.submitted_on, o.resolved_on, i.symbol, i.venue, o.side, o.status, o.units, "
        "o.filled_units, o.fill_price, o.fill_total, o.fee, "
        "CASE WHEN s.order_id IS NULL THEN NULL WHEN s.released_on IS NULL THEN 'pending' ELSE 'settled' END, "
        "s.released_on FROM replay_workspaces w JOIN replay_orders o ON o.workspace_id = w.id "
        "JOIN instruments i ON i.id = COALESCE(o.instrument_id, w.instrument_id) "
        "LEFT JOIN replay_settlements s ON s.order_id = o.id WHERE w.id = ? AND w.user_id = ? ORDER BY o.id"),
    "cash-ledger": Export("Cash ledger", (
        "journal_id", "booked_utc", "kind", "order_id", "dividend_payment_id", "currency",
        "wallet_cents", "clearing_cents",
    ),
        "SELECT j.id, j.created_at, CASE WHEN j.order_id IS NOT NULL THEN 'fill' "
        "WHEN j.dividend_id IS NOT NULL THEN 'dividend' ELSE 'opening' END, j.order_id, j.dividend_id, "
        "'USD', j.wallet_amount, j.clearing_amount FROM replay_workspaces w "
        "JOIN replay_cash_journals j ON j.workspace_id = w.id WHERE w.id = ? AND w.user_id = ? ORDER BY j.id"),
    "realized-gains": Export("Realized gains by FIFO lot", (
        "sale_order_id", "sale_session", "purchase_order_id", "purchase_session", "symbol", "venue",
        "quantity_milliunits", "cost_basis_usd_cents", "net_proceeds_usd_cents", "realized_pnl_usd_cents",
    ),
        "SELECT s.id, s.resolved_on, b.id, b.resolved_on, i.symbol, i.venue, m.units, m.cost, m.proceeds, "
        "m.proceeds - m.cost FROM replay_workspaces w JOIN replay_orders s ON s.workspace_id = w.id "
        "JOIN replay_lot_matches m ON m.sell_id = s.id "
        "JOIN replay_orders b ON b.id = m.buy_id AND b.workspace_id = w.id "
        "JOIN instruments i ON i.id = COALESCE(s.instrument_id, w.instrument_id) "
        "WHERE w.id = ? AND w.user_id = ? ORDER BY s.id, b.id"),
}


@reports.before_request
def require_account():
    if g.user is None:
        return redirect(url_for("login"))


@reports.get("/")
def index():
    connection = get_db()
    user_id = g.user["id"]
    connection.execute("BEGIN")
    summary = connection.execute(
        "SELECT COUNT(*) AS fills, COALESCE(SUM(fee), 0) AS fill_fees FROM trades WHERE user_id = ?", (user_id,),
    ).fetchone()
    gains = connection.execute(
        "SELECT COALESCE(SUM(m.proceeds - m.cost), 0) FROM trades t JOIN spot_lot_matches m ON m.sell_id = t.id "
        "WHERE t.user_id = ?", (user_id,),
    ).fetchone()[0]
    balance = connection.execute(
        "SELECT COALESCE(SUM(e.amount), 0) FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "WHERE j.user_id = ? AND j.posted = 1 AND e.account = 'wallet'", (user_id,),
    ).fetchone()[0]
    marks = connection.execute(
        "WITH mine AS (SELECT * FROM spot_equity_snapshots WHERE user_id = ?) "
        "SELECT first.event AS start_event, first.cash + first.marked_holdings AS initial_equity, "
        "last.cash + last.marked_holdings AS equity, last.stage, last.captured_at, u.session_closed "
        "FROM mine first JOIN mine last JOIN users u ON u.id = first.user_id "
        "WHERE first.id = (SELECT MIN(id) FROM mine) AND last.id = (SELECT MAX(id) FROM mine)", (user_id,),
    ).fetchone()
    pending = connection.execute(
        "SELECT COALESCE(SUM(t.total - t.fee), 0) FROM trades t JOIN spot_settlements s ON s.trade_id = t.id "
        "LEFT JOIN spot_settlement_releases r ON r.trade_id = s.trade_id "
        "WHERE t.user_id = ? AND t.side = 'sell' AND r.trade_id IS NULL", (user_id,),
    ).fetchone()[0]
    return render_template("reports.html", summary=summary, gains=gains, balance=balance, exports=EXPORTS,
                           marks=marks, stages=MARKET_STAGES, pending=pending)


def csv_rows(database, definition, parameters):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    with closing(sqlite3.connect(database, timeout=5)) as connection:
        cursor = connection.execute(definition.query, parameters)
        writer.writerow(definition.columns)
        yield buffer.getvalue()
        for batch in iter(lambda: cursor.fetchmany(250), []):
            buffer.seek(0)
            buffer.truncate(0)
            writer.writerows(batch)
            yield buffer.getvalue()


@reports.get("/<key>.csv")
def export(key):
    definition = EXPORTS.get(key)
    if definition is None:
        abort(404)
    return csv_response(definition, (g.user["id"],), f"finos-{key}")


def csv_response(definition, parameters, filename):
    payload = csv_rows(current_app.config["DATABASE"], definition, parameters)
    return Response(payload, content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'})


@reports.get("/replay/<int:workspace_id>")
def replay_report(workspace_id):
    if workspace_id > 2**63 - 1:
        abort(404)
    connection = get_db()
    with connection:
        connection.execute("BEGIN")
        workspace = workspace_or_404(connection, workspace_id)
        cash, units = balances(connection, workspace)
        marked_value = sum((units[item["id"]] * item["close"] + 500) // 1000
                           for item in workspace_instruments(connection, workspace) if units.get(item["id"]))
        pending = replay_pending_cash(connection, workspace_id)
        summary = connection.execute(
            "SELECT COUNT(*) AS orders, COUNT(CASE WHEN filled_units > 0 THEN 1 END) AS fills, "
            "COALESCE(SUM(fee), 0) AS fees FROM replay_orders WHERE workspace_id = ?", (workspace_id,),
        ).fetchone()
        gains = connection.execute(
            "SELECT COALESCE(SUM(m.proceeds - m.cost), 0) FROM replay_lot_matches m "
            "JOIN replay_orders o ON o.id = m.sell_id WHERE o.workspace_id = ?", (workspace_id,),
        ).fetchone()[0]
        dividends = connection.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM replay_dividend_payments WHERE workspace_id = ?", (workspace_id,),
        ).fetchone()[0]
    return render_template("replay_report.html", workspace=workspace, summary=summary, cash=cash, pending=pending,
                           equity=cash + marked_value, gains=gains, dividends=dividends, exports=REPLAY_EXPORTS)


@reports.get("/replay/<int:workspace_id>/<key>.csv")
def replay_export(workspace_id, key):
    definition = REPLAY_EXPORTS.get(key)
    if definition is None or workspace_id > 2**63 - 1:
        abort(404)
    workspace_or_404(get_db(), workspace_id)
    return csv_response(definition, (workspace_id, g.user["id"]), f"finos-replay-{workspace_id}-{key}")


TAX_FIELDS = (
    Field("short_rate", "Short-hold rate (%)", "0", "100"),
    Field("long_rate", "Long-hold rate (%)", "0", "100"),
    Field("long_days", "Minimum days for long holds", "1", "36500", True),
)


def optional_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Enter valid sale dates.") from None


@reports.route("/tax-exercise", methods=["GET", "POST"])
def tax_exercise():
    values = dict(short_rate="20", long_rate="10", long_days="365", start="", end="")
    estimate, error = None, None
    if request.method == "POST":
        values = {key: request.form.get(key, "")[:41] for key in values}
        try:
            short_rate, long_rate, long_days = (field.parse(values[field.key]) for field in TAX_FIELDS)
            start = optional_date(values["start"])
            end = optional_date(values["end"])
            if start and end and start > end:
                raise ValueError("First sale date must come before or match last sale date.")
        except ValueError as exc:
            error = str(exc)
        else:
            groups = get_db().execute(
                "SELECT CASE WHEN julianday(date(s.executed_at)) - julianday(date(b.executed_at)) >= ? "
                "THEN 'long' ELSE 'short' END AS bucket, SUM(m.proceeds - m.cost) AS net, COUNT(*) AS lots "
                "FROM trades s JOIN spot_lot_matches m ON m.sell_id = s.id "
                "JOIN trades b ON b.id = m.buy_id AND b.user_id = s.user_id "
                "WHERE s.user_id = ? AND (? IS NULL OR date(s.executed_at) >= ?) "
                "AND (? IS NULL OR date(s.executed_at) <= ?) GROUP BY bucket",
                (long_days, g.user["id"], start, start, end, end),
            ).fetchall()
            buckets = {row["bucket"]: (row["net"], row["lots"]) for row in groups}
            estimate = []
            for name, rate in (("short", short_rate), ("long", long_rate)):
                gains, lots = buckets.get(name, (0, 0))
                tax = round(max(gains, 0) * rate / 100)
                estimate.append(dict(name=name, gains=gains, lots=lots, tax=tax))
    return render_template("tax_exercise.html", fields=TAX_FIELDS, values=values,
                           estimate=estimate, error=error), 422 if error else 200
