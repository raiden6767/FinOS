"""FIFO cost attribution from immutable synthetic spot fills."""


def allocate_sale(connection, sell_id, user_id, symbol, units, total, *, include_fees=True):
    remaining = units
    purchase_total = "b.total + b.fee" if include_fees else "b.total"
    buys = connection.execute(
        f"SELECT b.id, b.units, {purchase_total} AS total, COALESCE(SUM(m.units), 0) AS used, "
        "COALESCE(SUM(m.cost), 0) AS charged FROM trades b "
        "LEFT JOIN spot_lot_matches m ON m.buy_id = b.id "
        "WHERE b.user_id = ? AND b.symbol = ? AND b.side = 'buy' AND b.id < ? "
        "GROUP BY b.id HAVING used < b.units ORDER BY b.id", (user_id, symbol, sell_id),
    )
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
    connection.executemany(
        "INSERT INTO spot_lot_matches (sell_id, buy_id, units, cost, proceeds) VALUES (?, ?, ?, ?, ?)",
        matches,
    )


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
