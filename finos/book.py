"""Finite per-account synthetic liquidity for immediate depth orders."""

from dataclasses import dataclass
from hashlib import sha256

from .fees import execution_fee
from .spot import available_cash, execute_fill, held_units, sellable_units, total_cents, wallet


@dataclass(frozen=True)
class Level:
    index: int
    price: int
    units: int


def book_levels(connection, user_id, asset, stage, side):
    consumed = {
        row["level"]: row["used"] for row in connection.execute(
            "SELECT f.level, SUM(t.units) AS used FROM spot_depth_orders o "
            "JOIN spot_depth_fills f ON f.order_id = o.id JOIN trades t ON t.id = f.fill_id "
            "WHERE o.user_id = ? AND o.symbol = ? AND o.stage = ? AND o.side = ? GROUP BY f.level",
            (user_id, asset.symbol, stage, side),
        )
    }
    mark = asset.price(stage)
    spread = max(1, (mark + 399) // 400)
    direction = 1 if side == "buy" else -1
    base_size = {"Stock": 4_000, "ETF": 3_000, "Crypto": 300, "Future": 800, "Fund": 2_000, "Bond": 1_500, "Forex": 2_000}[asset.kind]
    return [
        Level(index, mark + direction * spread * (index + 1), base_size * (index + 1) - consumed.get(index, 0))
        for index in range(3)
    ]


def affordable_units(price, maximum, budget, fee_bps):
    low, high = 0, maximum
    while low < high:
        midpoint = (low + high + 1) // 2
        total = total_cents(price, midpoint)
        if total + execution_fee(total, fee_bps) <= budget:
            low = midpoint
        else:
            high = midpoint - 1
    return low


def plan_order(levels, side, units, budget, sellable, fee_bps):
    plan = []
    remaining = min(units, sellable) if side == "sell" else units
    for level in levels:
        if remaining <= 0:
            break
        maximum = min(remaining, level.units)
        count = affordable_units(level.price, maximum, budget, fee_bps) if side == "buy" else maximum
        if count:
            plan.append(Level(level.index, level.price, count))
            remaining -= count
            gross = total_cents(level.price, count)
            budget -= gross + execution_fee(gross, fee_bps)
        if count < maximum:
            break
    return plan


def execute_depth_order(connection, account, user_id, asset, side, units, tif, key, fee_bps, delayed):
    levels = book_levels(connection, user_id, asset, account["stage"], side)
    budget = available_cash(connection, user_id, account["cash"])
    held = held_units(connection, user_id, asset.symbol)
    sellable = sellable_units(connection, user_id, asset.symbol, held)
    plan = plan_order(levels, side, units, budget, sellable, fee_bps)
    filled = sum(level.units for level in plan)
    if tif == "FOK" and filled < units:
        plan, filled = [], 0
    status = "filled" if filled == units else "partial" if filled else "cancelled"
    order_id = connection.execute(
        "INSERT INTO spot_depth_orders (user_id, order_key, symbol, stage, side, tif, units, filled_units, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, key, asset.symbol, account["stage"], side, tif, units, filled, status),
    ).lastrowid
    for level in plan:
        leg_key = sha256(f"depth:{key}:{level.index}".encode()).hexdigest()
        fill_id = execute_fill(connection, wallet(connection, user_id), user_id, leg_key, asset, side,
                               level.units, level.price, fee_bps, delayed)
        connection.execute("INSERT INTO spot_depth_fills VALUES (?, ?, ?)", (order_id, fill_id, level.index))
    return order_id
