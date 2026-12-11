"""Observed synthetic portfolio marks, captured in the originating transaction."""

from .content import ASSETS, market_day
from .fees import total_cents


def mark_equity(connection, user_id, event):
    from .derivs import extra_equity  # noqa: PLC0415  (derivs imports db, which imports this module)
    account = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    holdings = connection.execute("SELECT symbol, units FROM positions WHERE user_id = ?", (user_id,))
    with market_day(account["day"] if "day" in account.keys() else 0):  # old schemas (migration backfill) have no day
        value = sum(total_cents(ASSETS[row["symbol"]].price(account["stage"]), row["units"]) for row in holdings)
        value += extra_equity(connection, user_id, account["stage"])
    cash = account["cash"]
    if value < 0:  # short liabilities exceed holdings: fold the excess into cash so cash + holdings stays true equity
        cash, value = max(0, cash + value), 0
    connection.execute(
        "INSERT INTO spot_equity_snapshots (user_id, stage, event, cash, marked_holdings) VALUES (?, ?, ?, ?, ?)",
        (user_id, account["stage"], event, cash, value),
    )


def backfill_equity_baselines(connection):
    for row in connection.execute("SELECT id FROM users ORDER BY id"):
        mark_equity(connection, row["id"], "baseline")


def equity_history(connection, user_id):
    return list(reversed(connection.execute(
        "SELECT stage, event, cash, marked_holdings, captured_at FROM spot_equity_snapshots "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 60", (user_id,),
    ).fetchall()))
