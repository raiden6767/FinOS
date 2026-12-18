"""Local backup and recovery commands using SQLite's online backup API."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

import click

from .db import MIGRATIONS
from .ledger import reconcile


def verify(connection):
    integrity = [row[0] for row in connection.execute("PRAGMA integrity_check")]
    if integrity != ["ok"]:
        raise ValueError("SQLite integrity verification failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Database contains invalid foreign-key references.")
    applied = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
    if applied != {version for version, _ in MIGRATIONS}:
        raise ValueError("Database schema version differs from this FinOS version.")
    if any(reconcile(connection)):
        raise ValueError("Financial ledger verification failed.")


def copy_verified(source, destination):
    """Verify an online snapshot before publishing it without overwriting."""
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Destination already exists.")
    with NamedTemporaryFile(prefix=".finos-backup-", suffix=".sqlite3", dir=destination.parent,
                            delete=False) as scratch:
        staged = Path(scratch.name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(staged)) as snapshot:
                snapshot.row_factory = sqlite3.Row
                original.backup(snapshot, pages=128)
                if snapshot.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                    raise ValueError("Could not finalize a standalone database file.")
                verify(snapshot)
        # A same-directory hard link publishes the verified file and fails if the name exists.
        os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def register_backup_cli(app):
    @app.cli.command("verify-recovery")
    def recovery_command():
        verify_recovery(Path(app.config["DATABASE"]))
        click.echo("Disposable restore verified.")

    def run_copy(source, destination):
        try:
            copy_verified(source, destination)
        except FileExistsError:
            raise click.ClickException("Choose a new destination. Existing files are preserved.") from None
        except (sqlite3.Error, OSError, ValueError) as error:
            raise click.ClickException(f"Database copy failed. {error}") from None
        click.echo(f"Verified database written to {destination}")

    @app.cli.command("backup-db")
    @click.argument("destination", type=click.Path(path_type=Path, dir_okay=False))
    def backup_command(destination):
        """Back up the configured database to a new file."""
        run_copy(Path(app.config["DATABASE"]), destination)

    @app.cli.command("restore-db")
    @click.argument("backup", type=click.Path(path_type=Path, exists=True, dir_okay=False))
    @click.argument("destination", type=click.Path(path_type=Path, dir_okay=False))
    def restore_command(backup, destination):
        """Verify BACKUP and recover it into a new database file."""
        run_copy(backup, destination)


def verify_recovery(source):
    """Rehearse backup and restore into disposable copies, never replace the live wallet."""
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as root:
        snapshot=Path(root)/"snapshot.sqlite3"
        restored=Path(root)/"restored.sqlite3"
        copy_verified(source,snapshot)
        copy_verified(snapshot,restored)
        with closing(sqlite3.connect(restored.as_uri()+"?mode=ro",uri=True)) as connection:
            connection.row_factory=sqlite3.Row
            verify(connection)


def daily_snapshot(source):
    """Retain seven distinct startup days for each local database."""
    from datetime import date

    source = Path(source).resolve()
    folder = source.parent / (source.name + ".snapshots")
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink():
        raise ValueError("Invalid snapshot directory")
    target = folder / (date.today().isoformat() + ".sqlite3")
    if not target.exists():
        copy_verified(source, target)
    for old in sorted(folder.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].sqlite3"))[:-7]:
        old.unlink()
    return target
