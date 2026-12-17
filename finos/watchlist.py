"""Account-scoped favorites in the synthetic trading catalog."""

from flask import Blueprint, abort, g, redirect, request, url_for

from .content import ASSETS
from .db import get_db

watchlist = Blueprint("watchlist", __name__)


def symbols(connection, user_id):
    return [row["symbol"] for row in connection.execute(
        "SELECT symbol FROM spot_watchlist WHERE user_id = ? ORDER BY position, symbol", (user_id,),
    )]


@watchlist.post("/watchlist/<symbol>")
def update(symbol, change=None):
    if g.user is None:
        return redirect(url_for("login"))
    if symbol not in ASSETS:
        abort(404)
    action = change or request.form.get("action")
    if action not in ("add", "remove", "up", "down"):
        abort(400, "Choose a valid watchlist action.")

    user_id = g.user["id"]
    connection = get_db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        current = symbols(connection, user_id)
        if action == "add":
            if symbol not in current:
                current.append(symbol)
        elif action == "remove":
            if symbol in current:
                current.remove(symbol)
                connection.execute("DELETE FROM spot_watchlist WHERE user_id = ? AND symbol = ?", (user_id, symbol))
        elif symbol in current:
            position = current.index(symbol)
            target = position + (-1 if action == "up" else 1)
            if 0 <= target < len(current):
                current[position], current[target] = current[target], current[position]
        connection.executemany(
            "INSERT INTO spot_watchlist (user_id, symbol, position) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, symbol) DO UPDATE SET position = excluded.position",
            [(user_id, value, position) for position, value in enumerate(current)],
        )
    if request.form.get("source") == "ticket":
        return redirect(url_for("ticket", symbol=symbol), code=303)
    return redirect(url_for("markets", view="watchlist" if request.form.get("view") == "watchlist" else None,
                            q=request.form.get("q", "")[:80] or None,
                            region=request.form.get("region", "")[:16] or None,
                            kind=request.form.get("kind", "")[:12] or None,
                            sort=request.form.get("sort", "")[:12] or None), code=303)
