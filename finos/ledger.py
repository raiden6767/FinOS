"""Immutable USD cash journals and spot reconciliation."""

import click

from .db import get_db


def post_cash(connection, user_id, amount, trade_id=None):
    kind = "opening" if trade_id is None else "fill"
    journal_id = connection.execute(
        "INSERT INTO cash_journals (user_id, trade_id, kind) VALUES (?, ?, ?)",
        (user_id, trade_id, kind),
    ).lastrowid
    connection.executemany(
        "INSERT INTO cash_entries (journal_id, account, currency, amount) VALUES (?, ?, 'USD', ?)",
        [(journal_id, "wallet", amount), (journal_id, "clearing", -amount)],
    )
    connection.execute("UPDATE cash_journals SET posted = 1 WHERE id = ?", (journal_id,))


def journal_cash(connection, user_id):
    return connection.execute(
        "SELECT COALESCE(SUM(e.amount), 0) FROM cash_entries e "
        "JOIN cash_journals j ON j.id = e.journal_id "
        "WHERE j.posted = 1 AND j.user_id = ? AND e.account = 'wallet'", (user_id,),
    ).fetchone()[0]


def post_replay_cash(connection, workspace_id, amount, order_id=None):
    connection.execute(
        "INSERT INTO replay_cash_journals (workspace_id, order_id, wallet_amount, clearing_amount) "
        "VALUES (?, ?, ?, ?)", (workspace_id, order_id, amount, -amount),
    )


def replay_journal_cash(connection, workspace_id):
    return connection.execute(
        "SELECT COALESCE(SUM(wallet_amount), 0) FROM replay_cash_journals WHERE workspace_id = ?", (workspace_id,),
    ).fetchone()[0]


def reconcile(connection):
    """Compare posted cash and net filled quantities with current account state."""
    with connection:
        connection.execute("BEGIN")
        cash_errors = connection.execute(
            "SELECT u.id FROM users u LEFT JOIN ("
            "SELECT j.user_id, SUM(e.amount) AS amount FROM cash_journals j "
            "JOIN cash_entries e ON e.journal_id = j.id WHERE j.posted = 1 AND e.account = 'wallet' "
            "GROUP BY j.user_id) posted ON posted.user_id = u.id WHERE posted.amount IS NULL OR u.cash != posted.amount"
        ).fetchall()
        position_errors = connection.execute(
            "WITH net AS (SELECT user_id, symbol, SUM(CASE side WHEN 'buy' THEN units ELSE -units END) AS qty "
            "FROM trades GROUP BY user_id, symbol), keys AS (SELECT user_id, symbol FROM net "
            "UNION SELECT user_id, symbol FROM positions) "
            "SELECT k.user_id, k.symbol FROM keys k LEFT JOIN net n USING (user_id, symbol) "
            "LEFT JOIN positions p ON p.user_id = k.user_id AND p.symbol = k.symbol "
            "WHERE COALESCE(n.qty, 0) != COALESCE(p.units, 0)"
        ).fetchall()
        lot_errors = connection.execute(
            "WITH sales AS (SELECT sell_id, SUM(units) AS units, SUM(proceeds) AS proceeds "
            "FROM spot_lot_matches GROUP BY sell_id), purchases AS (SELECT buy_id, SUM(units) AS units, "
            "SUM(cost) AS cost FROM spot_lot_matches GROUP BY buy_id) "
            "SELECT t.id FROM trades t LEFT JOIN sales s ON s.sell_id = t.id "
            "LEFT JOIN purchases p ON p.buy_id = t.id "
            "WHERE (t.side = 'sell' AND (COALESCE(s.units, 0) != t.units OR COALESCE(s.proceeds, 0) != t.total - t.fee)) "
            "OR (t.side = 'buy' AND p.buy_id IS NOT NULL "
            "AND (p.units > t.units OR p.cost != (t.total + t.fee) * p.units / t.units))"
        ).fetchall()
        fill_errors = connection.execute(
            "SELECT t.id FROM trades t LEFT JOIN cash_journals j ON j.trade_id = t.id AND j.posted = 1 "
            "LEFT JOIN cash_entries e ON e.journal_id = j.id AND e.account = 'wallet' "
            "WHERE e.amount IS NULL OR e.amount != (CASE t.side WHEN 'buy' THEN -t.total ELSE t.total END) - t.fee"
        ).fetchall()
        settlement_errors = connection.execute(
            "SELECT t.id FROM spot_settlements s JOIN trades t ON t.id = s.trade_id "
            "JOIN users u ON u.id = t.user_id LEFT JOIN spot_settlement_releases r USING (trade_id) "
            "WHERE r.trade_id IS NULL AND s.due_session <= u.stage + u.session_closed"
        ).fetchall()
        replay_errors = connection.execute(
            "WITH balances AS (SELECT workspace_id, SUM(wallet_amount) AS cash FROM replay_cash_journals "
            "GROUP BY workspace_id), fills AS (SELECT workspace_id, "
            "SUM((CASE side WHEN 'buy' THEN -fill_total ELSE fill_total END) - fee) AS cash "
            "FROM replay_orders GROUP BY workspace_id), dividends AS (SELECT workspace_id, SUM(amount) AS cash "
            "FROM replay_dividend_payments GROUP BY workspace_id) "
            "SELECT w.id FROM replay_workspaces w LEFT JOIN balances b ON b.workspace_id = w.id "
            "LEFT JOIN fills f ON f.workspace_id = w.id LEFT JOIN dividends d ON d.workspace_id = w.id "
            "WHERE b.cash IS NULL OR b.cash < 0 "
            "OR b.cash != w.starting_cash + COALESCE(f.cash, 0) + COALESCE(d.cash, 0) "
            "OR EXISTS (SELECT 1 FROM replay_orders o LEFT JOIN replay_cash_journals j ON j.order_id = o.id "
            "WHERE o.workspace_id = w.id AND o.filled_units > 0 AND j.id IS NULL) "
            "OR EXISTS (SELECT 1 FROM replay_orders o LEFT JOIN replay_lot_matches m ON m.sell_id = o.id "
            "WHERE o.workspace_id = w.id AND o.side = 'sell' AND o.filled_units > 0 GROUP BY o.id "
            "HAVING COALESCE(SUM(m.units), 0) != o.filled_units "
            "OR COALESCE(SUM(m.proceeds), 0) != o.fill_total - o.fee) "
            "OR b.cash < (SELECT COALESCE(SUM(o.fill_total - o.fee), 0) FROM replay_settlements s "
            "JOIN replay_orders o ON o.id = s.order_id WHERE o.workspace_id = w.id AND s.released_on IS NULL) "
            "OR EXISTS (SELECT 1 FROM replay_dividend_payments p LEFT JOIN replay_cash_journals j "
            "ON j.dividend_id = p.id WHERE p.workspace_id = w.id AND j.id IS NULL)"
        ).fetchall()
        limit_errors = connection.execute(
            "SELECT o.id FROM spot_limits o LEFT JOIN trades t ON t.id = o.fill_id "
            "WHERE o.status = 'filled' AND (t.id IS NULL OR t.user_id != o.user_id OR t.order_id != o.order_key "
            "OR t.symbol != o.symbol OR t.side != o.side OR t.units != o.units "
            "OR (o.order_type != 'limit' AND o.triggered_stage IS NULL) "
            "OR (o.order_type != 'stop_market' AND ((o.side = 'buy' AND t.price > o.limit_price) "
            "OR (o.side = 'sell' AND t.price < o.limit_price))))"
        ).fetchall()
        depth_errors = connection.execute(
            "SELECT o.id FROM spot_depth_orders o LEFT JOIN spot_depth_fills f ON f.order_id = o.id "
            "LEFT JOIN trades t ON t.id = f.fill_id GROUP BY o.id "
            "HAVING COALESCE(SUM(t.units), 0) != o.filled_units"
        ).fetchall()
    return cash_errors, position_errors, lot_errors, fill_errors, settlement_errors, replay_errors, limit_errors, depth_errors


def register_ledger_cli(app):
    @app.cli.command("reconcile")
    def reconcile_command():
        """Check persisted cash and net filled units."""
        cash, positions, lots, fills, settlements, replay, limits, depth = reconcile(get_db())
        if cash or positions or lots or fills or settlements or replay or limits or depth:
            for row in cash:
                click.echo(f"Cash mismatch for account {row['id']}.", err=True)
            for row in positions:
                click.echo(f"Position mismatch for account {row['user_id']} ({row['symbol']}).", err=True)
            for row in lots:
                click.echo(f"Lot allocation mismatch for fill {row['id']}.", err=True)
            for row in fills:
                click.echo(f"Cash journal mismatch for fill {row['id']}.", err=True)
            for row in settlements:
                click.echo(f"Overdue settlement for fill {row['id']}.", err=True)
            for row in replay:
                click.echo(f"Cash journal or lot mismatch for replay workspace {row['id']}.", err=True)
            for row in limits:
                click.echo(f"Fill mismatch for synthetic limit order {row['id']}.", err=True)
            for row in depth:
                click.echo(f"Fill mismatch for synthetic depth order {row['id']}.", err=True)
            raise click.ClickException("Reconciliation failed.")
        click.echo("Synthetic cash, positions, FIFO lots, settlement and replay cash reconcile.")


def post_entry(connection, user_id, amount, kind, memo=None):
    """Post a balanced non-fill cash movement (transfer, option or short) and move the wallet."""
    journal_id = connection.execute(
        "INSERT INTO cash_journals (user_id, kind, memo) VALUES (?, ?, ?)", (user_id, kind, memo),
    ).lastrowid
    connection.executemany(
        "INSERT INTO cash_entries (journal_id, account, currency, amount) VALUES (?, ?, 'USD', ?)",
        [(journal_id, "wallet", amount), (journal_id, "clearing", -amount)],
    )
    connection.execute("UPDATE cash_journals SET posted = 1 WHERE id = ?", (journal_id,))
    connection.execute("UPDATE users SET cash = cash + ? WHERE id = ?", (amount, user_id))


def net_funding(connection, user_id):
    return connection.execute(
        "SELECT COALESCE(SUM(e.amount), 0) FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "WHERE j.user_id = ? AND j.kind = 'transfer' AND j.posted = 1 AND e.account = 'wallet'", (user_id,),
    ).fetchone()[0]
