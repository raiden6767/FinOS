"""FIFO cost attribution from immutable spot and replay fills."""


def allocate_sale(connection, sell_id, user_id, symbol, units, total, *, include_fees=True):
    purchase_total = "b.total + b.fee" if include_fees else "b.total"
    buys = connection.execute(
        f"SELECT b.id, b.units, {purchase_total} AS total, COALESCE(SUM(m.units), 0) AS used, "
        "COALESCE(SUM(m.cost), 0) AS charged FROM trades b "
        "LEFT JOIN spot_lot_matches m ON m.buy_id = b.id "
        "WHERE b.user_id = ? AND b.symbol = ? AND b.side = 'buy' AND b.id < ? "
        "GROUP BY b.id HAVING used < b.units ORDER BY b.id", (user_id, symbol, sell_id),
    )
    connection.executemany(
        "INSERT INTO spot_lot_matches (sell_id, buy_id, units, cost, proceeds) VALUES (?, ?, ?, ?, ?)",
        fifo_matches(buys, sell_id, units, total),
    )


def fifo_matches(buys, sell_id, units, total):
    remaining = units
    matches = []
    for buy in buys:
        count = min(remaining, buy["units"] - buy["used"])
        cost = buy["total"] * (buy["used"] + count) // buy["units"] - buy["charged"]
        proceeds = total * (units - remaining + count) // units - total * (units - remaining) // units
        matches.append((sell_id, buy["id"], count, cost, proceeds))
        remaining -= count
        if remaining == 0:
            break
    if remaining:
        raise RuntimeError(f"Sale {sell_id} has fewer prior purchase units than it sold.")
    return matches


def backfill_spot_lots(connection):
    for sale in connection.execute("SELECT id, user_id, symbol, units, total FROM trades WHERE side = 'sell' ORDER BY id"):
        allocate_sale(connection, *sale, include_fees=False)


def spot_costs(connection, user_id):
    rows = connection.execute(
        "WITH allocated AS (SELECT buy_id, SUM(cost) AS cost FROM spot_lot_matches "
        "GROUP BY buy_id) SELECT t.symbol, SUM(t.total + t.fee - COALESCE(a.cost, 0)) AS basis "
        "FROM trades t LEFT JOIN allocated a ON a.buy_id = t.id "
        "WHERE t.user_id = ? AND t.side = 'buy' GROUP BY t.symbol", (user_id,),
    )
    return {row["symbol"]: row["basis"] for row in rows}


def allocate_replay_sale(connection, sell_id, workspace_id, instrument_id, units, net_proceeds):
    buys = connection.execute(
        "SELECT b.id, b.filled_units AS units, b.fill_total + b.fee AS total, "
        "COALESCE(SUM(m.units), 0) AS used, COALESCE(SUM(m.cost), 0) AS charged FROM replay_orders b "
        "JOIN replay_workspaces w ON w.id = b.workspace_id LEFT JOIN replay_lot_matches m ON m.buy_id = b.id "
        "WHERE b.workspace_id = ? AND COALESCE(b.instrument_id, w.instrument_id) = ? "
        "AND b.side = 'buy' AND b.id < ? GROUP BY b.id HAVING used < b.filled_units ORDER BY b.id",
        (workspace_id, instrument_id, sell_id),
    )
    connection.executemany(
        "INSERT INTO replay_lot_matches (sell_id, buy_id, units, cost, proceeds) VALUES (?, ?, ?, ?, ?)",
        fifo_matches(buys, sell_id, units, net_proceeds),
    )


def backfill_replay_lots(connection):
    for sale in connection.execute(
        "SELECT o.id, o.workspace_id, COALESCE(o.instrument_id, w.instrument_id), "
        "o.filled_units, o.fill_total - o.fee FROM replay_orders o JOIN replay_workspaces w ON w.id = o.workspace_id "
        "WHERE o.side = 'sell' AND o.filled_units > 0 ORDER BY o.id",
    ):
        allocate_replay_sale(connection, *sale)
