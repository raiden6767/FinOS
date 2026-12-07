"""Import operator-supplied identity-only CSV data without network access."""

import csv
import hashlib
import io
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import click

from .db import get_db

HEADER = ["symbol", "name", "venue", "currency", "asset_class"]
MAX_BYTES = 2_000_000
MAX_ROWS = 20_000


def parse_catalog(data):
    if len(data) > MAX_BYTES:
        raise ValueError("Catalog files must be 2 MB or smaller.")
    try:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != HEADER:
            raise ValueError("Expected CSV columns: " + ", ".join(HEADER))
        rows = []
        identities = set()
        for values in reader:
            row_number = reader.line_num
            if len(rows) >= MAX_ROWS or len(values) != len(HEADER):
                raise ValueError(f"Line {row_number}: too many rows or unexpected column count.")
            symbol, name, venue, currency, asset_class = (value.strip() for value in values)
            symbol, venue, currency, asset_class = symbol.upper(), venue.upper(), currency.upper(), asset_class.lower()
            if (not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}", symbol)
                    or not re.fullmatch(r"[A-Z0-9]{4,12}", venue)
                    or not re.fullmatch(r"[A-Z]{3}", currency)
                    or asset_class not in {"equity", "etf", "crypto"}
                    or not 1 <= len(name) <= 120 or not name.isprintable()
                    or name[0] in "=+-@"):
                raise ValueError(f"Line {row_number}: invalid symbol, name, venue, currency, or asset class.")
            identity = (symbol, venue, asset_class)
            if identity in identities:
                raise ValueError(f"Line {row_number}: duplicate instrument identity in this file.")
            identities.add(identity)
            rows.append((symbol, name, venue, currency, asset_class))
    except (csv.Error, UnicodeError) as error:
        raise ValueError("Catalog must be valid UTF-8 CSV.") from error
    if not rows:
        raise ValueError("Catalog contains no instruments.")
    return rows


def validate_source(url, retrieved_on, permission_note):
    if len(url) > 2048 or not 1 <= len(permission_note.strip()) <= 500:
        raise ValueError("Provide a source URL and a permission note of up to 500 characters.")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or any(character.isspace() for character in url)):
        raise ValueError("Provide an HTTPS source URL without credentials.")
    retrieved = date.fromisoformat(retrieved_on)
    if retrieved.isoformat() != retrieved_on or retrieved > date.today():
        raise ValueError("Use a retrieval date in YYYY-MM-DD format that is not in the future.")


def import_rows(connection, rows, source_url, retrieved_on, permission_note, checksum, audit=None):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT id FROM import_batches WHERE source_url = ? AND retrieved_on = ? AND sha256 = ?",
            (source_url, retrieved_on, checksum),
        ).fetchone()
        if existing:
            return existing["id"], False
        batch_id = connection.execute(
            "INSERT INTO import_batches (source_url, retrieved_on, permission_note, sha256, row_count) "
            "VALUES (?, ?, ?, ?, ?)", (source_url, retrieved_on, permission_note, checksum, len(rows)),
        ).lastrowid
        connection.executemany(
            "INSERT INTO instruments (symbol, name, venue, currency, asset_class, batch_id) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (venue, asset_class, symbol) DO UPDATE "
            "SET name = excluded.name, currency = excluded.currency, batch_id = excluded.batch_id",
            [(*row, batch_id) for row in rows],
        )
        if audit:
            audit(batch_id, len(rows))
        return batch_id, True


def search_catalog(connection, query, asset_class, cursor, limit=50):
    prefix = query.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
    filters = ["i.id > ?"]
    params = [cursor]
    if query:
        filters.append("(i.symbol LIKE ? ESCAPE '!' OR i.name LIKE ? ESCAPE '!')")
        params.extend((prefix, prefix))
    if asset_class:
        filters.append("i.asset_class = ?")
        params.append(asset_class)
    params.append(limit + 1)
    rows = connection.execute(
        "SELECT i.id, i.symbol, i.name, i.venue, i.currency, i.asset_class, b.source_url, b.retrieved_on "
        "FROM instruments i JOIN import_batches b ON b.id = i.batch_id WHERE "
        + " AND ".join(filters) + " ORDER BY i.id LIMIT ?", params,
    ).fetchall()
    return rows[:limit], rows[limit - 1]["id"] if len(rows) > limit else None


def register_cli(app):
    @app.cli.command("import-instruments")
    @click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    @click.option("--source-url", required=True)
    @click.option("--retrieved-on", required=True)
    @click.option("--permission-note", required=True)
    @click.option("--dry-run", is_flag=True)
    def import_instruments(file, source_url, retrieved_on, permission_note, dry_run):
        """Validate or import an instrument identity CSV."""
        try:
            validate_source(source_url, retrieved_on, permission_note)
            with file.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            rows = parse_catalog(data)
        except (OSError, ValueError) as error:
            raise click.ClickException(str(error)) from error
        checksum = hashlib.sha256(data).hexdigest()
        if dry_run:
            click.echo(f"Validated {len(rows)} identities. SHA-256: {checksum}")
            return
        connection = get_db()
        batch, added = import_rows(connection, rows, source_url, retrieved_on, permission_note, checksum)
        total = connection.execute("SELECT COUNT(*) FROM instruments").fetchone()[0]
        action = "Imported" if added else "Already imported"
        click.echo(f"{action} {len(rows)} identities in batch {batch}. Catalog total: {total}.")
