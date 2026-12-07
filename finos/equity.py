"""Observed synthetic portfolio marks, captured in the originating transaction."""

from .content import ASSETS
from .fees import total_cents


def mark_equity(connection, user_id, event):
    account = connection.execute("SELECT cash, stage FROM users WHERE id = ?", (user_id,)).fetchone()
    holdings = connection.execute("SELECT symbol, units FROM positions WHERE user_id = ?", (user_id,))
    value = sum(total_cents(ASSETS[row["symbol"]].price(account["stage"]), row["units"]) for row in holdings)
    connection.execute(
        "INSERT INTO spot_equity_snapshots (user_id, stage, event, cash, marked_holdings) VALUES (?, ?, ?, ?, ?)",
        (user_id, account["stage"], event, account["cash"], value),
    )


def backfill_equity_baselines(connection):
    for row in connection.execute("SELECT id FROM users ORDER BY id"):
        mark_equity(connection, row["id"], "baseline")


def equity_history(connection, user_id):
    return list(reversed(connection.execute(
        "SELECT stage, event, cash, marked_holdings, captured_at FROM spot_equity_snapshots "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 60", (user_id,),
    ).fetchall()))
