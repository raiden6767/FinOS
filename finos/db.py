"""SQLite connections and forward-only transactional migrations."""

import sqlite3
from pathlib import Path

from flask import current_app, g

from .equity import backfill_equity_baselines
from .inventory import backfill_replay_lots, backfill_spot_lots

ROOT = Path(__file__).parent
MIGRATIONS = (
    (1, ROOT / "schema.sql"),
    (2, ROOT / "migrations" / "002_catalog.sql"),
    (3, ROOT / "migrations" / "003_cash_journal.sql"),
    (4, ROOT / "migrations" / "004_historical_bars.sql"),
    (5, ROOT / "migrations" / "005_replay.sql"),
    (6, ROOT / "migrations" / "006_spot_lots.sql"),
    (7, ROOT / "migrations" / "007_fill_fees.sql"),
    (8, ROOT / "migrations" / "008_spot_settlement.sql"),
    (9, ROOT / "migrations" / "009_replay_fees.sql"),
    (10, ROOT / "migrations" / "010_replay_instruments.sql"),
    (11, ROOT / "migrations" / "011_replay_cash_journal.sql"),
    (12, ROOT / "migrations" / "012_replay_fifo.sql"),
    (13, ROOT / "migrations" / "013_replay_settlement.sql"),
    (14, ROOT / "migrations" / "014_replay_origin.sql"),
    (15, ROOT / "migrations" / "015_replay_dividends.sql"),
    (16, ROOT / "migrations" / "016_replay_checkpoints.sql"),
    (17, ROOT / "migrations" / "017_watchlist.sql"),
    (18, ROOT / "migrations" / "018_spot_limits.sql"),
    (19, ROOT / "migrations" / "019_spot_amendments.sql"),
    (20, ROOT / "migrations" / "020_spot_stops.sql"),
    (21, ROOT / "migrations" / "021_spot_depth.sql"),
    (22, ROOT / "migrations" / "022_spot_equity.sql"),
    (23, ROOT / "migrations" / "023_backtests.sql"),
    (24, ROOT / "migrations" / "024_monte_carlo.sql"),
    (25, ROOT / "migrations" / "025_trading_journal.sql"),
    (26, ROOT / "migrations" / "026_sign_in_throttle.sql"),
    (27, ROOT / "migrations" / "027_admin_audit.sql"),
    (28, ROOT / "migrations" / "028_history_archive.sql"),
    (29, ROOT / "migrations" / "029_dividend_archive.sql"),
    (30, ROOT / "migrations" / "030_ipo.sql"),
    (31, ROOT / "migrations" / "031_alerts.sql"),
    (32, ROOT / "migrations" / "032_order_extras.sql"),
    (33, ROOT / "migrations" / "033_cash_kinds.sql"),
    (34, ROOT / "migrations" / "034_derivatives.sql"),
    (35, ROOT / "migrations" / "035_brackets.sql"),
    (36, ROOT / "migrations" / "036_option_spreads.sql"),
    (37, ROOT / "migrations" / "037_credit_spreads.sql"),
    (38, ROOT / "migrations" / "038_option_writes.sql"),
    (39, ROOT / "migrations" / "039_shorts_toggle.sql"),
    (40, ROOT / "migrations" / "040_lesson_progress.sql"),
    (41, ROOT / "migrations" / "041_archived_users.sql"),
    (42, ROOT / "migrations" / "042_recovery_code.sql"),
    (43, ROOT / "migrations" / "043_skill_progress.sql"),
    (44, ROOT / "migrations" / "044_classroom.sql"),
    (45, ROOT / "migrations" / "045_market_day.sql"),
    (46, ROOT / "migrations" / "046_tutor_key.sql"),
    (47, ROOT / "migrations" / "047_tutor_coach.sql"),
    (48, ROOT / "migrations" / "048_academy.sql"),
    (49, ROOT / "migrations" / "049_market_data.sql"),
    (50, ROOT / "migrations" / "050_real_world.sql"),
    (51, ROOT / "migrations" / "051_learning.sql"),
    (52, ROOT / "migrations" / "052_activity.sql"),
    (53, ROOT / "migrations" / "053_agent.sql"),
    (54, ROOT / "migrations/054_practice.sql"),
    (55, ROOT / "migrations/055_tutor.sql"),
    (56, ROOT / "migrations/056_lab.sql"),
    (57, ROOT / "migrations/057_journal_image.sql"),
    (58, ROOT / "migrations/058_progression.sql"),
)


def get_db():
    if "db" not in g:
        connection = sqlite3.connect(current_app.config["DATABASE"], timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        g.db = connection
    return g.db


def close_db(_error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def migrate(connection):
    """Apply pending migrations with foreign keys off (table rebuilds), then verify them."""
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        _migrate(connection)
        connection.execute("PRAGMA optimize")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Migration left foreign key violations.")
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def _migrate(connection):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
            "applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        applied = {row[0] for row in connection.execute("SELECT version FROM schema_migrations")}
        if applied - {version for version, _ in MIGRATIONS}:
            raise RuntimeError("This database requires a newer version of FinOS.")
        for version, path in MIGRATIONS:
            if version in applied:
                continue
            statement = ""
            for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    connection.execute(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError(f"Migration {version} contains an incomplete statement.")
            if version == 6:
                backfill_spot_lots(connection)
            if version == 12:
                backfill_replay_lots(connection)
            if version == 22:
                backfill_equity_baselines(connection)
            connection.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
