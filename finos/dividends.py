"""Import sourced cash dividends for unadjusted replay prices."""

import hashlib
from datetime import date
from pathlib import Path

import click

from .audit import import_auditor
from .catalog import validate_source
from .dataset_files import MAX_BYTES, choose_format, dataset_rows
from .db import get_db
from .history import cents

HEADER = ["symbol", "venue", "asset_class", "record_date", "pay_date", "dividend"]


def load_dividends(connection, data, source_url, retrieved_on, permission_note, dry_run, audit=None, file_format='csv'):
    validate_source(source_url, retrieved_on, permission_note)
    cutoff = date.fromisoformat(retrieved_on)
    digest = hashlib.sha256(data).hexdigest()
    rows = []
    seen = set()
    with connection:
        connection.execute("BEGIN IMMEDIATE" if not dry_run else "BEGIN")
        for location, row in dataset_rows(data, HEADER, file_format):
            symbol, venue, kind, record, pay, value = (item.strip() for item in row)
            identity = connection.execute(
                "SELECT id FROM instruments WHERE symbol = ? AND venue = ? AND asset_class = ? "
                "AND currency = 'USD' AND asset_class IN ('equity', 'etf')", (symbol.upper(), venue.upper(), kind.lower()),
            ).fetchone()
            if identity is None:
                raise ValueError(f"{location}: unknown USD equity or ETF.")
            record_day, pay_day = date.fromisoformat(record), date.fromisoformat(pay)
            amount = cents(value)
            if record != record_day.isoformat() or pay != pay_day.isoformat() or not record_day < pay_day <= cutoff or not amount:
                raise ValueError(f"{location}: use ISO dates, a positive USD dividend, and a payment after the record date.")
            key = (identity["id"], record, pay)
            if key in seen:
                raise ValueError(f"{location}: duplicate dividend.")
            seen.add(key)
            existing = connection.execute(
                "SELECT sha256, source_url, retrieved_on FROM replay_dividend_events "
                "WHERE instrument_id = ? AND record_date = ? AND pay_date = ?", key,
            ).fetchone()
            if existing and tuple(existing) != (digest, source_url, retrieved_on):
                raise ValueError(f"{location}: overlaps a previously imported dividend.")
            if not existing:
                rows.append((*key, amount, source_url, permission_note, retrieved_on, digest))
        if not seen:
            raise ValueError("No dividend rows found.")
        if dry_run:
            return f"Validated {len(seen)} dividends. SHA-256: {digest}"
        if not rows:
            return "Imported 0 new dividends."
        first_id = connection.execute(
            "SELECT COALESCE(MAX(last_event_id), 0) + 1 FROM dividend_import_batches"
        ).fetchone()[0]
        batch = connection.execute(
            "INSERT INTO dividend_import_batches (source_url, permission_note, retrieved_on, sha256, row_count, last_event_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (source_url, permission_note, retrieved_on, digest, len(rows), first_id + len(rows) - 1),
        ).lastrowid
        connection.executemany(
            "INSERT INTO replay_dividend_events (id, instrument_id, record_date, pay_date, cents_per_share, "
            "source_url, permission_note, retrieved_on, sha256, batch_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(event_id, *row, batch) for event_id, row in enumerate(rows, first_id)],
        )
        if audit:
            audit(batch, len(rows))
        return f"Imported {len(rows)} new dividends in batch {batch}."


def post_due_dividends(connection, workspace, visible_date):
    events = connection.execute(
        "SELECT d.* FROM replay_dividend_events d JOIN replay_instruments i ON i.instrument_id = d.instrument_id "
        "WHERE i.workspace_id = ? AND d.id <= ? AND d.pay_date > ? AND d.pay_date <= ? "
        "ORDER BY d.pay_date, d.id",
        (workspace["id"], workspace["dividend_ceiling"], workspace["as_of"], visible_date),
    ).fetchall()
    for event in events:
        units = connection.execute(
            "SELECT COALESCE(SUM(CASE side WHEN 'buy' THEN filled_units ELSE -filled_units END), 0) "
            "FROM replay_orders WHERE workspace_id = ? AND COALESCE(instrument_id, ?) = ? AND resolved_on <= ?",
            (workspace["id"], workspace["instrument_id"], event["instrument_id"], event["record_date"]),
        ).fetchone()[0]
        amount = units * event["cents_per_share"] // 1000
        if amount:
            payment = connection.execute(
                "INSERT INTO replay_dividend_payments (workspace_id, event_id, credited_on, units, amount) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (workspace_id, event_id) DO NOTHING",
                (workspace["id"], event["id"], visible_date, units, amount),
            )
            if payment.rowcount:
                connection.execute(
                    "INSERT INTO replay_cash_journals (workspace_id, wallet_amount, clearing_amount, dividend_id) "
                    "VALUES (?, ?, ?, ?)", (workspace["id"], amount, -amount, payment.lastrowid),
                )


def register_dividend_cli(app):
    @app.cli.command("import-dividends")
    @click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    @click.option("--source-url", required=True)
    @click.option("--retrieved-on", required=True)
    @click.option("--permission-note", required=True)
    @click.option("--unadjusted", is_flag=True, help="Confirm matching replay prices are unadjusted for dividends.")
    @click.option("--dry-run", is_flag=True)
    def import_command(file, source_url, retrieved_on, permission_note, unadjusted, dry_run):
        """Import sourced USD cash dividends for unadjusted replay data."""
        if not unadjusted:
            raise click.ClickException("Confirm that the matching historical prices are unadjusted for dividends.")
        try:
            with file.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            connection = get_db()
            audit = import_auditor(connection, 'dividends', hashlib.sha256(data).hexdigest())
            click.echo(load_dividends(connection, data, source_url, retrieved_on, permission_note, dry_run,
                                       audit=audit, file_format=choose_format(file.name)))
        except (OSError, ValueError) as error:
            raise click.ClickException(str(error)) from error
