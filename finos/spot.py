"""Synthetic stage-quote execution and account-owned order reservations."""

from .content import ASSETS
from .fees import execution_fee, total_cents
from .inventory import allocate_sale
from .advanced import after_fill, pre_match
from .ledger import post_cash
from .settlement import pending_cash, pending_units


def wallet(connection, user_id):
    return connection.execute(
        "SELECT cash, stage, session_closed FROM users WHERE id = ?", (user_id,),
    ).fetchone()


def reserved_cash(connection, user_id, except_order=None):
    from .derivs import short_collateral  # noqa: PLC0415
    return short_collateral(connection, user_id) + connection.execute(
        "SELECT COALESCE(SUM(reserved_cash), 0) FROM spot_limits WHERE user_id = ? AND status = 'open' "
        "AND (? IS NULL OR id != ?)", (user_id, except_order, except_order),
    ).fetchone()[0] + connection.execute(
        "SELECT COALESCE(SUM(reserved_cash), 0) FROM ipo_subscriptions WHERE user_id = ? AND status = 'open'", (user_id,),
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
        "AND side = 'sell' AND status = 'open' AND (? IS NULL OR id != ?) "
        "AND id NOT IN (SELECT order_id FROM order_extras WHERE oco_role = 'stop')",
        (user_id, symbol, except_order, except_order),
    ).fetchone()[0]


def sellable_units(connection, user_id, symbol, held, except_order=None):
    return held - pending_units(connection, user_id, symbol) - reserved_units(connection, user_id, symbol, except_order)


def check_resources(connection, account, user_id, symbol, side, units, cost, held, except_order=None):
    if side == "buy":
        if available_cash(connection, user_id, account["cash"], except_order) < cost:
            raise ValueError("Your wallet cannot cover this order. Try a smaller quantity.")
    elif held < units:
        raise ValueError("You can only sell units you own. To profit from a fall, open a position on the Short selling page.")
    elif sellable_units(connection, user_id, symbol, held, except_order) < units:
        raise ValueError("Some units have not settled or are reserved for another order.")


def execute_fill(connection, account, user_id, key, asset, side, units, price, fee_bps, delayed,
                 except_order=None, *, immediate_order_type=None):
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
        "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total, fee, immediate_order_type) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, key, asset.symbol, side, units, price, total, fee, immediate_order_type),
    ).lastrowid
    post_cash(connection, user_id, cash_delta, fill_id)
    if side == "sell":
        allocate_sale(connection, fill_id, user_id, asset.symbol, units, cash_delta)
    if delayed and asset.settles_next_session:
        connection.execute("INSERT INTO spot_settlements VALUES (?, ?)", (fill_id, account["stage"] + 1))
    return fill_id


def crosses(side, quote, limit_price):
    return quote <= limit_price if side == "buy" else quote >= limit_price


def stop_reached(side, quote, stop_price):
    return quote >= stop_price if side == "buy" else quote <= stop_price


def submit_order(connection, account, user_id, key, asset, side, units, price, fee_bps, delayed,
                 *, replaces_id=None, order_type="limit", stop_price=None, immediate_only=False):
    quote = asset.price(account["stage"])
    reference_total = total_cents(price, units)
    if reference_total == 0:
        raise ValueError("The order value must be at least one cent.")
    if stop_price is not None and stop_reached(side, quote, stop_price):
        raise ValueError("Choose a stop above the current quote for a buy, or below it for a sell.")
    immediate = stop_price is None and crosses(side, quote, price)
    reserve = reference_total + execution_fee(reference_total, fee_bps) if side == "buy" else 0
    if immediate:
        fill_id = execute_fill(connection, account, user_id, key, asset, side, units, quote, fee_bps, delayed,
                               immediate_order_type="limit")
    else:
        if immediate_only:
            raise ValueError("Immediate-or-cancel: the order is not marketable at the current quote, so it was cancelled.")
        if account["stage"] == len(asset.moves) - 1:
            raise ValueError("There is no later synthetic stage to evaluate this order.")
        if connection.execute(
            "SELECT COUNT(*) FROM spot_limits WHERE user_id = ? AND status = 'open'", (user_id,),
        ).fetchone()[0] >= 100:
            raise ValueError("Cancel an open order before adding another.")
        held = held_units(connection, user_id, asset.symbol)
        check_resources(connection, account, user_id, asset.symbol, side, units, reserve, held)
        fill_id = None
    connection.execute(
        "INSERT INTO spot_limits (user_id, order_key, symbol, side, units, limit_price, fee_bps, reserved_cash, "
        "status, fill_id, replaces_id, order_type, stop_price) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, key, asset.symbol, side, units, price, fee_bps, reserve, "filled" if fill_id else "open",
         fill_id, replaces_id, order_type, stop_price),
    )
    return fill_id


def match_spot_orders(connection, user_id, stage, delayed):
    fills = 0
    pre_match(connection, user_id, stage)
    orders = connection.execute(
        "SELECT * FROM spot_limits WHERE user_id = ? AND status = 'open' ORDER BY id", (user_id,),
    ).fetchall()
    for order in orders:
        if connection.execute("SELECT status FROM spot_limits WHERE id = ?", (order["id"],)).fetchone()[0] != "open":
            continue
        asset = ASSETS[order["symbol"]]
        price = asset.price(stage)
        kind = order["order_type"]
        if order["stop_price"] is not None and order["triggered_stage"] is None:
            if not stop_reached(order["side"], price, order["stop_price"]):
                continue
            connection.execute("UPDATE spot_limits SET triggered_stage = ? WHERE id = ?", (stage, order["id"]))
        if kind != "stop_market" and not crosses(order["side"], price, order["limit_price"]):
            continue
        account = wallet(connection, user_id)
        if kind == "stop_market" and order["side"] == "buy":
            gross = total_cents(price, order["units"])
            if gross + execution_fee(gross, order["fee_bps"]) > available_cash(
                connection, user_id, account["cash"], order["id"],
            ):
                connection.execute(
                    "UPDATE spot_limits SET status = 'expired', failure_reason = ? WHERE id = ?",
                    ("Triggered, but the quote and fee exceeded available buying power.", order["id"]),
                )
                continue
        fill_id = execute_fill(connection, account, user_id, order["order_key"], asset, order["side"],
                               order["units"], price, order["fee_bps"], delayed, order["id"])
        connection.execute("UPDATE spot_limits SET status = 'filled', fill_id = ? WHERE id = ?", (fill_id, order["id"]))
        after_fill(connection, order["id"])
        fills += 1
    return fills
