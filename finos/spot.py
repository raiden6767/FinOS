"""Synthetic stage-quote execution and account-owned limit reservations."""

from .content import ASSETS
from .fees import execution_fee
from .inventory import allocate_sale
from .ledger import post_cash
from .settlement import pending_cash, pending_units


def total_cents(price, units):
    return (price * units + 500) // 1000


def wallet(connection, user_id):
    return connection.execute(
        "SELECT cash, stage, session_closed FROM users WHERE id = ?", (user_id,),
    ).fetchone()


def reserved_cash(connection, user_id, except_order=None):
    return connection.execute(
        "SELECT COALESCE(SUM(reserved_cash), 0) FROM spot_limits WHERE user_id = ? AND status = 'open' "
        "AND (? IS NULL OR id != ?)", (user_id, except_order, except_order),
    ).fetchone()[0]


def available_cash(connection, user_id, cash, except_order=None):
    return cash - pending_cash(connection, user_id) - reserved_cash(connection, user_id, except_order)


def held_units(connection, user_id, symbol):
    row = connection.execute(
        "SELECT units FROM positions WHERE user_id = ? AND symbol = ?", (user_id, symbol),
    ).fetchone()
    return row["units"] if row else 0


def reserved_units(connection, user_id, symbol, except_order=None):
    return connection.execute(
        "SELECT COALESCE(SUM(units), 0) FROM spot_limits WHERE user_id = ? AND symbol = ? "
        "AND side = 'sell' AND status = 'open' AND (? IS NULL OR id != ?)",
        (user_id, symbol, except_order, except_order),
    ).fetchone()[0]


def sellable_units(connection, user_id, symbol, held, except_order=None):
    return held - pending_units(connection, user_id, symbol) - reserved_units(connection, user_id, symbol, except_order)


def check_resources(connection, account, user_id, symbol, side, units, cost, held, except_order=None):
    if side == "buy":
        if available_cash(connection, user_id, account["cash"], except_order) < cost:
            raise ValueError("Your wallet cannot cover this order. Try a smaller quantity.")
    elif held < units:
        raise ValueError("You can only sell units you own.")
    elif sellable_units(connection, user_id, symbol, held, except_order) < units:
        raise ValueError("Some units have not settled or are reserved for another order.")


def execute_fill(connection, account, user_id, key, asset, side, units, price, fee_bps, delayed, except_order=None):
    total = total_cents(price, units)
    if total == 0:
        raise ValueError("The order total must be at least one cent.")
    fee = execution_fee(total, fee_bps)
    held = held_units(connection, user_id, asset.symbol)
    check_resources(connection, account, user_id, asset.symbol, side, units, total + fee, held, except_order)
    cash_delta = (-total if side == "buy" else total) - fee
    new_units = held + (units if side == "buy" else -units)
    connection.execute("UPDATE users SET cash = cash + ? WHERE id = ?", (cash_delta, user_id))
    if new_units:
        connection.execute(
            "INSERT INTO positions VALUES (?, ?, ?) ON CONFLICT(user_id, symbol) DO UPDATE SET units = excluded.units",
            (user_id, asset.symbol, new_units),
        )
    else:
        connection.execute("DELETE FROM positions WHERE user_id = ? AND symbol = ?", (user_id, asset.symbol))
    fill_id = connection.execute(
        "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total, fee) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, key, asset.symbol, side, units, price, total, fee),
    ).lastrowid
    post_cash(connection, user_id, cash_delta, fill_id)
    if side == "sell":
        allocate_sale(connection, fill_id, user_id, asset.symbol, units, cash_delta)
    if delayed and asset.kind != "Crypto":
        connection.execute("INSERT INTO spot_settlements VALUES (?, ?)", (fill_id, account["stage"] + 1))
    return fill_id


def crosses(side, quote, limit_price):
    return quote <= limit_price if side == "buy" else quote >= limit_price


def submit_limit(connection, account, user_id, key, asset, side, units, price, fee_bps, delayed, *, replaces_id=None):
    quote = asset.price(account["stage"])
    limit_total = total_cents(price, units)
    if limit_total == 0:
        raise ValueError("The limit order total must be at least one cent.")
    immediate = crosses(side, quote, price)
    reserve = limit_total + execution_fee(limit_total, fee_bps) if side == "buy" else 0
    if immediate:
        fill_id = execute_fill(connection, account, user_id, key, asset, side, units, quote, fee_bps, delayed)
    else:
        if account["stage"] == len(asset.moves) - 1:
            raise ValueError("There is no later synthetic stage to test this limit.")
        if connection.execute(
            "SELECT COUNT(*) FROM spot_limits WHERE user_id = ? AND status = 'open'", (user_id,),
        ).fetchone()[0] >= 100:
            raise ValueError("Cancel an open limit order before adding another.")
        held = held_units(connection, user_id, asset.symbol)
        check_resources(connection, account, user_id, asset.symbol, side, units, reserve, held)
        fill_id = None
    connection.execute(
        "INSERT INTO spot_limits (user_id, order_key, symbol, side, units, limit_price, fee_bps, reserved_cash, status, fill_id, replaces_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, key, asset.symbol, side, units, price, fee_bps, reserve, "filled" if fill_id else "open", fill_id, replaces_id),
    )
    return fill_id


def match_limits(connection, user_id, stage, delayed):
    fills = 0
    orders = connection.execute(
        "SELECT * FROM spot_limits WHERE user_id = ? AND status = 'open' ORDER BY id", (user_id,),
    ).fetchall()
    for order in orders:
        asset = ASSETS[order["symbol"]]
        price = asset.price(stage)
        if crosses(order["side"], price, order["limit_price"]):
            fill_id = execute_fill(connection, wallet(connection, user_id), user_id, order["order_key"],
                                   asset, order["side"], order["units"], price, order["fee_bps"], delayed, order["id"])
            connection.execute("UPDATE spot_limits SET status = 'filled', fill_id = ? WHERE id = ?", (fill_id, order["id"]))
            fills += 1
    return fills
