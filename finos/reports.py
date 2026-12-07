"""Account-scoped synthetic spot reports and streamed integer-unit CSV exports."""

import csv
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from io import StringIO

from flask import Blueprint, Response, abort, current_app, g, redirect, render_template, url_for

from .db import get_db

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
    return render_template("reports.html", summary=summary, gains=gains, balance=balance, exports=EXPORTS)


def csv_rows(database, definition, user_id):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    with closing(sqlite3.connect(database, timeout=5)) as connection:
        cursor = connection.execute(definition.query, (user_id,))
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
    payload = csv_rows(current_app.config["DATABASE"], definition, g.user["id"])
    return Response(payload,
                    content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="finos-{key}.csv"'})
