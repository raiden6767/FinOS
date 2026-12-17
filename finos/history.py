"""Import operator-supplied 1D USD equity/ETF/crypto bars. No network or resampling."""

import hashlib
import re
from datetime import date
from pathlib import Path

import click

from .audit import import_auditor
from .catalog import validate_source
from .dataset_files import MAX_BYTES, choose_format, dataset_rows
from .db import get_db

FIELDS = ["symbol", "venue", "asset_class", "date", "open", "high", "low", "close", "volume"]


def cents(value):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Prices must have at most two fractional digits.")
    whole, _, fraction = value.partition(".")
    return 100 * int(whole) + int(fraction.ljust(2, "0"))


def parse_history(connection, data, cutoff, file_format='csv'):
    identities = {
        (row["symbol"], row["venue"], row["asset_class"]): row["id"]
        for row in connection.execute("SELECT id, symbol, venue, asset_class FROM instruments "
                                      "WHERE currency = 'USD' AND asset_class IN ('equity', 'etf', 'crypto')")
    }
    bars = []
    keys = set()
    for location, row in dataset_rows(data, FIELDS, file_format):
        symbol, venue, kind, day, opening, high, low, close, volume = (field.strip() for field in row)
        instrument = identities.get((symbol.upper(), venue.upper(), kind.lower()))
        if instrument is None:
            raise ValueError(f"{location}: import the USD equity, ETF or crypto identity first.")
        try:
            parsed_day = date.fromisoformat(day)
            opening, high, low, close = map(cents, (opening, high, low, close))
        except ValueError as error:
            raise ValueError(f"{location}: invalid date or price.") from error
        if (day != parsed_day.isoformat() or parsed_day > cutoff or not re.fullmatch("[0-9]{1,14}", volume)
                or not 0 < low <= min(opening, close) <= max(opening, close) <= high):
            raise ValueError(f"{location}: inconsistent OHLC, invalid volume, or date after retrieval.")
        key = (instrument, day)
        if key in keys:
            raise ValueError(f"{location}: duplicate instrument and date.")
        keys.add(key)
        bars.append((instrument, day, opening, high, low, close, int(volume)))
    if not bars:
        raise ValueError("History file contains no bars.")
    return bars


def import_history(connection, data, source_url, retrieved_on, permission_note, dry_run, audit=None,
                   file_format='csv', provider="file", adjusted=False, currency="USD",
                   source_attribution=""):
    validate_source(source_url, retrieved_on, permission_note)
    checksum = hashlib.sha256(data).hexdigest()
    with connection:
        connection.execute("BEGIN IMMEDIATE" if not dry_run else "BEGIN")
        bars = parse_history(connection, data, date.fromisoformat(retrieved_on), file_format)
        existing = connection.execute(
            "SELECT id FROM historical_batches WHERE source_url = ? AND retrieved_on = ? AND sha256 = ?",
            (source_url, retrieved_on, checksum),
        ).fetchone()
        if existing:
            return f"Already imported {len(bars)} bars in batch {existing['id']}."
        for instrument, day, *_ in bars:
            if connection.execute("SELECT 1 FROM historical_daily_bars WHERE instrument_id = ? AND trade_date = ?",
                                  (instrument, day)).fetchone():
                raise ValueError(f"A historical bar already exists for instrument {instrument} on {day}.")
        if dry_run:
            return f"Validated {len(bars)} historical bars. SHA-256: {checksum}"
        batch_id = connection.execute(
            "INSERT INTO historical_batches (id, source_url, permission_note, retrieved_on, sha256, row_count, "
            "provider, adjusted, currency, source_attribution) "
            "SELECT MAX(COALESCE((SELECT MAX(id) FROM historical_batches), 0), "
            "COALESCE((SELECT MAX(id) FROM historical_batch_archive), 0)) + 1, ?, ?, ?, ?, ?, ?, ?, ?, ?",
            (source_url, permission_note, retrieved_on, checksum, len(bars),
             str(provider)[:60], 1 if adjusted else 0, str(currency or "USD").upper()[:3],
             str(source_attribution)[:500]),
        ).lastrowid
        connection.executemany(
            "INSERT INTO historical_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(*bar, batch_id) for bar in bars],
        )
        if audit:
            audit(batch_id, len(bars))
    return f"Imported {len(bars)} historical bars in batch {batch_id}."


def register_history_cli(app):
    @app.cli.command("import-history")
    @click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    @click.option("--source-url", required=True)
    @click.option("--retrieved-on", required=True)
    @click.option("--permission-note", required=True)
    @click.option("--dry-run", is_flag=True)
    def import_command(file, source_url, retrieved_on, permission_note, dry_run):
        """Validate or import provider-sourced daily USD equity/ETF/crypto bars."""
        try:
            with file.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            connection = get_db()
            audit = import_auditor(connection, 'history', hashlib.sha256(data).hexdigest())
            click.echo(import_history(connection, data, source_url, retrieved_on, permission_note, dry_run,
                                      audit=audit, file_format=choose_format(file.name)))
        except (OSError, ValueError) as error:
            raise click.ClickException(str(error)) from error

    @app.cli.command("import-apple-practice")
    @click.option("--permission-note", required=True, help="Your basis for using the bundled Plotly data.")
    def import_apple_practice(permission_note):
        """Load the two unadjusted Apple campaign windows into local replay."""
        import csv
        from .catalog import import_rows

        source = "https://github.com/plotly/datasets/blob/master/finance-charts-apple.csv"
        retrieved = date.today().isoformat()
        connection = get_db()
        try:
            validate_source(source, retrieved, permission_note)
            identity = connection.execute(
                "SELECT currency FROM instruments WHERE symbol='AAPL' AND venue='XNAS' AND asset_class='equity'"
            ).fetchone()
            if identity and identity["currency"] != "USD":
                raise ValueError("Existing AAPL identity is not in USD.")
            if not identity:
                row = ("AAPL", "Apple Inc.", "XNAS", "USD", "equity")
                digest = hashlib.sha256(",".join(row).encode()).hexdigest()
                import_rows(connection, [row], source, retrieved, permission_note, digest,
                            audit=import_auditor(connection, "identities", digest))
            lines = [",".join(FIELDS)]
            with Path(__file__).with_name("apple_events.csv").open(encoding="utf-8") as stream:
                for row in csv.DictReader(stream):
                    prices = [f"{int(row[key + '_cents']) / 100:.2f}" for key in ("open", "high", "low", "close")]
                    lines.append(",".join(["AAPL", "XNAS", "equity", row["trade_date"], *prices, row["volume"]]))
            data = ("\n".join(lines) + "\n").encode()
            digest = hashlib.sha256(data).hexdigest()
            if connection.execute("SELECT 1 FROM historical_batches WHERE sha256=? AND source_url=?", (digest, source)).fetchone():
                click.echo("Apple practice history already loaded.")
                return
            click.echo(import_history(connection, data, source, retrieved, permission_note, False,
                                      audit=import_auditor(connection, "history", digest),
                                      source_attribution="Plotly datasets · bundled Apple campaign windows"))
        except (OSError, ValueError) as error:
            raise click.ClickException(str(error)) from error
