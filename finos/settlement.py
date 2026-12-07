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
