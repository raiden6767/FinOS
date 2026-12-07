"""Synthetic IPO calendar: subscribe before listing, receive a partial allocation at the offer price."""

import re
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .content import ASSETS, IPO_ALLOCATION, MARKET_STAGES
from .db import get_db
from .spot import available_cash, execute_fill, wallet

ipo = Blueprint("ipo", __name__)


def ipo_assets():
    return [asset for asset in ASSETS.values() if asset.is_ipo]


def allocate_ipos(connection, user_id, stage):
    """Allocate every open subscription whose instrument lists at or before `stage`; return how many."""
    count = 0
    rows = connection.execute(
        "SELECT * FROM ipo_subscriptions WHERE user_id = ? AND status = 'open'", (user_id,),
    ).fetchall()
    for row in rows:
        asset = ASSETS[row["symbol"]]
        if not asset.listed(stage):
            continue
        shares = min(row["shares"], max(1, row["shares"] * IPO_ALLOCATION[asset.symbol] // 100))
        # Closing the subscription first releases its cash reservation for the fill below.
        connection.execute(
            "UPDATE ipo_subscriptions SET status = 'allocated', allocated_shares = ? WHERE id = ?", (shares, row["id"]),
        )
        execute_fill(connection, wallet(connection, user_id), user_id, secrets.token_hex(16), asset, "buy",
                     shares * 1000, asset.offer, 0, False)
        count += 1
    return count


@ipo.get("/ipo")
def index():
    if g.user is None:
        return redirect(url_for("login"))
    connection = get_db()
    stage = g.user["stage"]
    subscriptions = {row["symbol"]: row for row in connection.execute(
        "SELECT * FROM ipo_subscriptions WHERE user_id = ?", (g.user["id"],))}
    available = available_cash(connection, g.user["id"], g.user["cash"])
    return render_template("ipo.html", offerings=ipo_assets(), stage=stage, stages=MARKET_STAGES,
                           subscriptions=subscriptions, allocation=IPO_ALLOCATION, available=available,
                           closed=g.user["session_closed"])


@ipo.post("/ipo/<symbol>")
def subscribe(symbol):
    if g.user is None:
        return redirect(url_for("login"))
    asset = ASSETS.get(symbol)
    if asset is None or not asset.is_ipo:
        abort(404)
    action = request.form.get("action", "subscribe")
    connection = get_db()
    user_id = g.user["id"]
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        account = wallet(connection, user_id)
        if account["session_closed"] or asset.listed(account["stage"]):
            flash(f"{asset.symbol} is no longer open for subscription.", "error")
        elif action == "cancel":
            connection.execute("DELETE FROM ipo_subscriptions WHERE user_id = ? AND symbol = ? AND status = 'open'",
                               (user_id, symbol))
            flash(f"Subscription to {asset.symbol} cancelled and cash released.", "success")
        else:
            raw = request.form.get("shares", "").strip()
            if not re.fullmatch(r"[0-9]{1,5}", raw) or not 1 <= int(raw) <= 10_000:
                flash("Enter a whole number of shares from 1 to 10,000.", "error")
            else:
                shares = int(raw)
                connection.execute("DELETE FROM ipo_subscriptions WHERE user_id = ? AND symbol = ? AND status = 'open'",
                                   (user_id, symbol))
                cost = shares * asset.offer
                if connection.execute("SELECT 1 FROM ipo_subscriptions WHERE user_id = ? AND symbol = ?",
                                      (user_id, symbol)).fetchone():
                    flash("You already received an allocation in this offering.", "error")
                elif available_cash(connection, user_id, account["cash"]) < cost:
                    flash("Your buying power cannot cover that subscription. Try fewer shares.", "error")
                else:
                    connection.execute(
                        "INSERT INTO ipo_subscriptions (user_id, symbol, shares, reserved_cash) VALUES (?, ?, ?, ?)",
                        (user_id, symbol, shares, cost))
                    flash(f"Subscribed to {shares:,} {asset.symbol} shares. Cash is held until the listing.", "success")
    return redirect(url_for("ipo.index"), code=303)
