"""Trailing stops, OCO exits and day orders, layered on the resting-order engine via `order_extras`."""

import re
import secrets
from decimal import Decimal

from flask import Blueprint, abort, flash, g, redirect, request, url_for

from .content import ASSETS
from .db import get_db

advanced = Blueprint("advanced", __name__)


def tick_round(asset, cents):
    return max(asset.tick, ((cents + asset.tick // 2) // asset.tick) * asset.tick)


def pre_match(connection, user_id, stage):
    """Expire day orders, then ratchet trailing stops to the new high-water mark."""
    connection.execute(
        "UPDATE spot_limits SET status = 'expired', failure_reason = 'Day order expired at the session change.' "
        "WHERE user_id = ? AND status = 'open' AND id IN (SELECT order_id FROM order_extras "
        "WHERE expires_stage IS NOT NULL AND expires_stage < ?)", (user_id, stage))
    rows = connection.execute(
        "SELECT o.id, o.symbol, o.stop_price, o.triggered_stage, x.trail_bps FROM spot_limits o "
        "JOIN order_extras x ON x.order_id = o.id WHERE o.user_id = ? AND o.status = 'open' "
        "AND x.trail_bps IS NOT NULL AND o.triggered_stage IS NULL", (user_id,)).fetchall()
    for row in rows:
        asset = ASSETS[row["symbol"]]
        stop = tick_round(asset, asset.price(stage) * (10_000 - row["trail_bps"]) // 10_000)
        if stop > row["stop_price"]:
            connection.execute("UPDATE spot_limits SET stop_price = ?, limit_price = ? WHERE id = ?", (stop, stop, row["id"]))


def after_fill(connection, order_id):
    """Cancel the sibling of a filled OCO leg."""
    group = connection.execute("SELECT oco_group FROM order_extras WHERE order_id = ?", (order_id,)).fetchone()
    if group and group["oco_group"]:
        connection.execute(
            "UPDATE spot_limits SET status = 'cancelled' WHERE status = 'open' AND id != ? AND id IN "
            "(SELECT order_id FROM order_extras WHERE oco_group = ?)", (order_id, group["oco_group"]))


def extras(connection, key, user_id, **fields):
    order = connection.execute("SELECT id FROM spot_limits WHERE user_id = ? AND order_key = ?", (user_id, key)).fetchone()
    cols = ["order_id", *fields]
    connection.execute(f"INSERT INTO order_extras ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       (order["id"], *fields.values()))


def price_arg(raw):
    if not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", raw.strip()):
        raise ValueError("Enter positive USD prices with up to two decimal places.")
    return int(Decimal(raw.strip()) * 100)


def place_oco(connection, account, user_id, asset, units, take, stop):
    from .spot import submit_order  # noqa: PLC0415
    group, stop_key, take_key = secrets.token_hex(8), secrets.token_hex(16), secrets.token_hex(16)
    # Stop leg first and excluded from reservations, so both legs can cover the same units.
    submit_order(connection, account, user_id, stop_key, asset, "sell", units, stop, 0, False,
                 order_type="stop_market", stop_price=stop)
    extras(connection, stop_key, user_id, oco_group=group, oco_role="stop")
    submit_order(connection, account, user_id, take_key, asset, "sell", units, take, 0, False)
    extras(connection, take_key, user_id, oco_group=group, oco_role="take")


def activate_brackets(connection, user_id, stage):
    """Turn pending bracket exits into live OCO orders once the entry units are sellable."""
    from .spot import held_units, sellable_units, wallet  # noqa: PLC0415
    notes = []
    for row in connection.execute("SELECT * FROM bracket_pending WHERE user_id = ? ORDER BY id", (user_id,)).fetchall():
        asset = ASSETS[row["symbol"]]
        quote = asset.price(stage)
        if not row["stop"] < quote < row["take"]:
            connection.execute("DELETE FROM bracket_pending WHERE id = ?", (row["id"],))
            notes.append(f"{row['symbol']} bracket skipped: price left the exit range")
            continue
        if sellable_units(connection, user_id, row["symbol"], held_units(connection, user_id, row["symbol"])) < row["units"]:
            continue  # entry still settling; try again next session
        place_oco(connection, wallet(connection, user_id), user_id, asset, row["units"], row["take"], row["stop"])
        connection.execute("DELETE FROM bracket_pending WHERE id = ?", (row["id"],))
        notes.append(f"{row['symbol']} bracket exits are live")
    return notes


@advanced.post("/markets/<symbol>/advanced")
def place(symbol):
    from . import parse_units  # noqa: PLC0415
    from .spot import held_units, sellable_units, submit_order, wallet  # noqa: PLC0415
    if g.user is None:
        return redirect(url_for("login"))
    asset = ASSETS.get(symbol)
    if asset is None or not asset.listed(g.user["stage"]):
        abort(404)
    if asset.kind == "Fund":
        flash("Mutual funds trade at net asset value and do not support stop or limit exits.", "error")
        return redirect(url_for("ticket", symbol=symbol), code=303)
    kind, user_id, connection = request.form.get("kind"), g.user["id"], get_db()
    fee_bps = 0
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            account = wallet(connection, user_id)
            if account["session_closed"]:
                raise ValueError("Trading has closed for this synthetic session.")
            quote = asset.price(account["stage"])
            units = parse_units(request.form.get("units", "").strip())
            held = held_units(connection, user_id, symbol)
            if sellable_units(connection, user_id, symbol, held) < units:
                raise ValueError("Advanced exit orders need settled units you own and have not reserved elsewhere.")
            delayed = False
            if kind == "trailing":
                pct = Decimal(request.form.get("trail", "0") or "0")
                bps = int(pct * 100)
                if not 10 <= bps <= 5000:
                    raise ValueError("Choose a trail between 0.1% and 50%.")
                stop = tick_round(asset, quote * (10_000 - bps) // 10_000)
                key = secrets.token_hex(16)
                submit_order(connection, account, user_id, key, asset, "sell", units, stop, fee_bps, delayed,
                             order_type="stop_market", stop_price=stop)
                extras(connection, key, user_id, trail_bps=bps)
                flash(f"Trailing stop set {pct}% below the high-water mark.", "success")
            elif kind == "oco":
                take, stop = price_arg(request.form.get("take", "")), price_arg(request.form.get("stop", ""))
                if not stop < quote < take:
                    raise ValueError("Set the stop below the current price and the take-profit above it.")
                place_oco(connection, account, user_id, asset, units, take, stop)
                flash("Exit protection set. Whichever level is reached first cancels the other.", "success")
            else:
                raise ValueError("Choose an advanced order type.")
    except (ValueError, ArithmeticError) as error:
        flash(str(error) or "Invalid advanced order.", "error")
        return redirect(url_for("ticket", symbol=symbol), code=303)
    return redirect(url_for("spot_orders"), code=303)
