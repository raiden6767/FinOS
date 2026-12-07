"""Import operator-supplied 1D USD equity/ETF bars. No network or resampling."""

import csv
import hashlib
import io
import re
from datetime import date
from pathlib import Path

import click

from .catalog import MAX_BYTES, MAX_ROWS, validate_source
from .db import get_db

FIELDS = ["symbol", "venue", "asset_class", "date", "open", "high", "low", "close", "volume"]


def cents(value):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Prices must have at most two fractional digits.")
    whole, _, fraction = value.partition(".")
    return 100 * int(whole) + int(fraction.ljust(2, "0"))


def parse_history(connection, data, cutoff):
    if len(data) > MAX_BYTES:
        raise ValueError("History files must be 2 MB or smaller.")
    identities = {
        (row["symbol"], row["venue"], row["asset_class"]): row["id"]
        for row in connection.execute("SELECT id, symbol, venue, asset_class FROM instruments "
                                      "WHERE currency = 'USD' AND asset_class IN ('equity', 'etf')")
    }
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != FIELDS:
            raise ValueError("Expected CSV columns: " + ", ".join(FIELDS))
        bars = []
        keys = set()
        for row in reader:
            line = reader.line_num
            if len(bars) >= MAX_ROWS or len(row) != len(FIELDS):
                raise ValueError(f"Line {line}: too many rows or unexpected column count.")
            symbol, venue, kind, day, opening, high, low, close, volume = (field.strip() for field in row)
            instrument = identities.get((symbol.upper(), venue.upper(), kind.lower()))
            if instrument is None:
                raise ValueError(f"Line {line}: import the USD equity or ETF identity first.")
            try:
                parsed_day = date.fromisoformat(day)
                opening, high, low, close = map(cents, (opening, high, low, close))
            except ValueError as error:
                raise ValueError(f"Line {line}: invalid date or price.") from error
            if (day != parsed_day.isoformat() or parsed_day > cutoff or not re.fullmatch("[0-9]{1,14}", volume)
                    or not 0 < low <= min(opening, close) <= max(opening, close) <= high):
                raise ValueError(f"Line {line}: inconsistent OHLC, invalid volume, or date after retrieval.")
            key = (instrument, day)
            if key in keys:
                raise ValueError(f"Line {line}: duplicate instrument and date.")
            keys.add(key)
            bars.append((instrument, day, opening, high, low, close, int(volume)))
    except (csv.Error, UnicodeError) as error:
        raise ValueError("History must be valid UTF-8 CSV.") from error
    if not bars:
        raise ValueError("History file contains no bars.")
    return bars


def import_history(connection, data, source_url, retrieved_on, permission_note, dry_run, audit=None):
    validate_source(source_url, retrieved_on, permission_note)
    checksum = hashlib.sha256(data).hexdigest()
    with connection:
        connection.execute("BEGIN IMMEDIATE" if not dry_run else "BEGIN")
        bars = parse_history(connection, data, date.fromisoformat(retrieved_on))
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
            "INSERT INTO historical_batches (source_url, permission_note, retrieved_on, sha256, row_count) "
            "VALUES (?, ?, ?, ?, ?)", (source_url, permission_note, retrieved_on, checksum, len(bars)),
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
        """Validate or import provider-sourced daily USD equity/ETF bars."""
        try:
            with file.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            click.echo(import_history(get_db(), data, source_url, retrieved_on, permission_note, dry_run))
        except (OSError, ValueError) as error:
            raise click.ClickException(str(error)) from error
