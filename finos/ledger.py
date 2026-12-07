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
    return cash_errors, position_errors


def register_ledger_cli(app):
    @app.cli.command("reconcile")
    def reconcile_command():
        """Check persisted cash and net filled units."""
        cash, positions = reconcile(get_db())
        if cash or positions:
            for row in cash:
                click.echo(f"Cash mismatch for account {row['id']}.", err=True)
            for row in positions:
                click.echo(f"Position mismatch for account {row['user_id']} ({row['symbol']}).", err=True)
            raise click.ClickException("Reconciliation failed.")
        click.echo("Cash and positions reconcile.")
