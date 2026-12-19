import sqlite3
import tempfile
import unittest
from pathlib import Path

from finos import create_app
from finos.content import ASSETS
from finos.db import get_db
from finos.market_series import daily_bars


class FoundationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "finos.sqlite3"
        self.config = {"TESTING": True, "DATABASE": self.path}

    def import_file(self, app, path, *options):
        return app.test_cli_runner().invoke(args=[
            "import-instruments", str(path), "--source-url", "https://example.com/catalog",
            "--retrieved-on", "2020-01-01", "--permission-note", "Test fixture", *options,
        ])

    def test_migration_preserves_existing_account_and_is_idempotent(self):
        with sqlite3.connect(self.path) as legacy:
            sql = Path(__file__).resolve().parents[1] / "finos" / "schema.sql"
            legacy.executescript(sql.read_text(encoding="utf-8"))
            legacy.execute("INSERT INTO users (username, password_hash, cash) VALUES ('existing', 'test', 987)")
            legacy.execute("INSERT INTO trades (user_id, order_id, symbol, side, units, price, total) "
                           "VALUES (1, 'old', 'AAPL', 'buy', 1000, 19000, 19000)")
            legacy.execute("INSERT INTO trades (user_id, order_id, symbol, side, units, price, total) "
                           "VALUES (1, 'old-sell', 'AAPL', 'sell', 500, 19000, 9500)")
        legacy.close()
        create_app(self.config)
        with create_app(self.config).app_context():
            connection = get_db()
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT cash FROM users").fetchone()[0], 987)
            self.assertEqual([row[0] for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version",
            )], list(range(1, 59)))
            baseline = connection.execute("SELECT event, cash, marked_holdings FROM spot_equity_snapshots").fetchone()
            self.assertEqual(tuple(baseline), ("baseline", 987, 0))
            self.assertEqual([row[0] for row in connection.execute(
                "SELECT amount FROM cash_entries WHERE account = 'wallet' ORDER BY journal_id",
            )], [10487, -19000, 9500])
            match = connection.execute("SELECT buy_id, sell_id, units, cost, proceeds FROM spot_lot_matches").fetchone()
            self.assertEqual(tuple(match), (1, 2, 500, 9500, 9500))
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM spot_lot_matches")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("UPDATE cash_entries SET amount = 0")

    def test_import_dry_run_validation_and_idempotence(self):
        app = create_app(self.config)
        path = self.path.with_suffix(".csv")
        header = "symbol,name,venue,currency,asset_class\n"
        sample = "ABC,ABC Corporation,XNYS,USD,equity\nABC,ABC Canada,XTSE,CAD,equity\n"
        path.write_text(header + sample, encoding="utf-8")
        self.assertIn("Validated 2", self.import_file(app, path, "--dry-run").output)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM instruments").fetchone()[0], 0)
        self.assertIn("Imported 2", self.import_file(app, path).output)
        self.assertIn("Already imported 2", self.import_file(app, path).output)
        for invalid in ("ABC,Duplicate,xnys,USD,equity\n", "XYZ,=formula,XNAS,USD,equity\n"):
            path.write_text(header + sample + invalid, encoding="utf-8")
            self.assertNotEqual(self.import_file(app, path).exit_code, 0)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM import_batches").fetchone()[0], 1)
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM instruments").fetchone()[0], 2)

    def test_catalog_endpoint_pages_without_duplicates(self):
        app = create_app(self.config)
        path = self.path.with_suffix(".csv")
        path.write_text("symbol,name,venue,currency,asset_class\n" + "".join(
            f"DEMO{index},Sample {index},XNAS,USD,equity\n" for index in range(55)
        ), encoding="utf-8")
        self.assertEqual(self.import_file(app, path).exit_code, 0)
        client = app.test_client()
        self.assertEqual(client.get("/api/instruments").status_code, 401)
        client.get("/register")
        with client.session_transaction() as session:
            csrf = session["csrf"]
        client.post("/register", data={"csrf": csrf, "username": "cataloguser", "password": "sample-password"})
        from tests.test_finos import seed_capabilities
        seed_capabilities(self.path, "cataloguser", direct_control=0)
        first = client.get("/api/instruments?q=DEMO&class=equity").get_json()
        second = client.get(f"/api/instruments?q=DEMO&class=equity&cursor={first['next_cursor']}").get_json()
        self.assertEqual(len(first["data"]), 50)
        self.assertEqual(len(second["data"]), 5)
        self.assertIsNone(second["next_cursor"])
        ids = [row["id"] for row in first["data"] + second["data"]]
        self.assertEqual(len(set(ids)), 55)
        self.assertEqual(client.get("/catalog?q=DEMO").status_code, 200)
        self.assertEqual(client.get("/api/instruments?cursor=-1").status_code, 400)

    def test_synthetic_bars_are_bounded_stable_and_match_execution_quote(self):
        for asset in ASSETS.values():
            opening = daily_bars(asset, 0)
            recovery = daily_bars(asset, 3)
            self.assertEqual(opening, recovery[:len(opening)])
            self.assertEqual(recovery[-1]["close"], asset.price(3))
            self.assertNotEqual(opening[-1]["date"], recovery[-1]["date"])
            for bar in recovery:
                self.assertLessEqual(bar["low"], min(bar["open"], bar["close"]))
                self.assertGreaterEqual(bar["high"], max(bar["open"], bar["close"]))

    def test_history_import_keeps_provenance_and_rejects_conflicting_batches(self):
        app = create_app(self.config)
        catalog = self.path.with_suffix(".csv")
        catalog.write_text("symbol,name,venue,currency,asset_class\nABC,ABC Corporation,XNYS,USD,equity\n",
                           encoding="utf-8")
        self.assertEqual(self.import_file(app, catalog).exit_code, 0)
        history = self.path.with_suffix(".bars.csv")
        header = "symbol,venue,asset_class,date,open,high,low,close,volume\n"
        first = "ABC,XNYS,equity,2019-12-30,10.01,10.56,9.50,10.34,500\n"
        second = "ABC,XNYS,equity,2019-12-31,10.34,11.00,10.10,10.92,700\n"

        def run(*extra):
            return app.test_cli_runner().invoke(args=[
                "import-history", str(history), "--source-url", "https://example.com/history",
                "--retrieved-on", "2020-01-01", "--permission-note", "Test data", *extra,
            ])

        history.write_text(header + first, encoding="utf-8")
        self.assertIn("Validated 1", run("--dry-run").output)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM historical_daily_bars").fetchone()[0], 0)
        self.assertIn("Imported 1", run().output)
        self.assertIn("Already imported 1", run().output)
        history.write_text(header + second + first, encoding="utf-8")
        self.assertNotEqual(run().exit_code, 0)
        history.write_text(header + second.replace("11.00", "10.11"), encoding="utf-8")
        self.assertNotEqual(run().exit_code, 0)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM historical_batches").fetchone()[0], 1)
            bar = get_db().execute("SELECT close_cents, volume FROM historical_daily_bars").fetchone()
            self.assertEqual(tuple(bar), (1034, 500))
