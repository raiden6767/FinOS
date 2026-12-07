import sqlite3
import tempfile
import unittest
from pathlib import Path

from finos import create_app
from finos.db import get_db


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
        legacy.close()
        create_app(self.config)
        with create_app(self.config).app_context():
            connection = get_db()
            self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT cash FROM users").fetchone()[0], 987)
            self.assertEqual([row[0] for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version",
            )], [1, 2])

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
