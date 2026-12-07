"""Session-based synthetic delivery settlement."""


def pending_cash(connection, user_id):
    return connection.execute(
        "SELECT COALESCE(SUM(t.total - t.fee), 0) FROM spot_settlements s "
        "JOIN trades t ON t.id = s.trade_id LEFT JOIN spot_settlement_releases r USING (trade_id) "
        "WHERE t.user_id = ? AND t.side = 'sell' AND r.trade_id IS NULL", (user_id,),
    ).fetchone()[0]


def pending_units(connection, user_id, symbol):
    return connection.execute(
        "SELECT COALESCE(SUM(t.units), 0) FROM spot_settlements s "
        "JOIN trades t ON t.id = s.trade_id LEFT JOIN spot_settlement_releases r USING (trade_id) "
        "WHERE t.user_id = ? AND t.symbol = ? AND t.side = 'buy' AND r.trade_id IS NULL", (user_id, symbol),
    ).fetchone()[0]


def release_due(connection, user_id, session_number):
    return connection.execute(
        "INSERT INTO spot_settlement_releases (trade_id, released_session) "
        "SELECT s.trade_id, ? FROM spot_settlements s JOIN trades t ON t.id = s.trade_id "
        "WHERE t.user_id = ? AND s.due_session <= ? "
        "ON CONFLICT (trade_id) DO NOTHING", (session_number, user_id, session_number),
    ).rowcount


def replay_pending_cash(connection, workspace_id):
    return connection.execute(
        "SELECT COALESCE(SUM(o.fill_total - o.fee), 0) FROM replay_settlements s "
        "JOIN replay_orders o ON o.id = s.order_id WHERE o.workspace_id = ? AND s.released_on IS NULL",
        (workspace_id,),
    ).fetchone()[0]


def release_replay_sales(connection, workspace, session_date, *, final=False):
    return connection.execute(
        "UPDATE replay_settlements SET released_on = ? WHERE released_on IS NULL AND order_id IN ("
        "SELECT o.id FROM replay_orders o WHERE o.workspace_id = ? AND (? OR EXISTS ("
        "SELECT 1 FROM historical_daily_bars b "
        "WHERE b.instrument_id = COALESCE(o.instrument_id, ?) AND b.trade_date > o.resolved_on "
        "AND b.trade_date <= ? AND b.batch_id <= ?)))",
        (session_date, workspace["id"], final, workspace["instrument_id"], session_date, workspace["batch_ceiling"]),
    ).rowcount
