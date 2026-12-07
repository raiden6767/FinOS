import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from finos import create_app


class BackupTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "source.sqlite3"
        self.app = create_app({"TESTING": True, "DATABASE": self.source})
        self.runner = self.app.test_cli_runner()

    def test_live_wal_backup_and_recovery_reconcile(self):
        with closing(sqlite3.connect(self.source)) as live:
            self.assertEqual(live.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            client = self.app.test_client()
            client.get("/register")
            with client.session_transaction() as session:
                token = session["csrf"]
            response = client.post("/register", data=dict(username="recovered", password="recovery-test-pass",
                                                         csrf=token))
            self.assertEqual(response.status_code, 303)
            self.assertTrue(Path(str(self.source) + "-wal").exists())
            backup = self.folder / "copy with spaces.sqlite3"
            result = self.runner.invoke(args=["backup-db", str(backup)])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertTrue(backup.is_file())
            self.assertFalse(Path(str(backup) + "-wal").exists())
            restore = self.folder / "restored.sqlite3"
            recovered = self.runner.invoke(args=["restore-db", str(backup), str(restore)])
            self.assertEqual(recovered.exit_code, 0, recovered.output)

            restored_app = create_app({"TESTING": True, "DATABASE": restore})
            client = restored_app.test_client()
            client.get("/login")
            with client.session_transaction() as session:
                token = session["csrf"]
            response = client.post("/login", data=dict(username="recovered", password="recovery-test-pass", csrf=token))
            self.assertEqual(response.status_code, 303)
            self.assertIn(b"$10,000.00", client.get("/portfolio").data)
            self.assertEqual(restored_app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_preserves_destinations_and_rejects_unverified_sources(self):
        existing = self.folder / "existing.sqlite3"
        existing.write_bytes(b"preserve this")
        result = self.runner.invoke(args=["backup-db", str(existing)])
        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(existing.read_bytes(), b"preserve this")

        wrong = self.folder / "wrong.sqlite3"
        with closing(sqlite3.connect(wrong)) as connection:
            connection.execute("CREATE TABLE example (id INTEGER)")
        destination = self.folder / "new.sqlite3"
        self.assertNotEqual(self.runner.invoke(args=["restore-db", str(wrong), str(destination)]).exit_code, 0)
        self.assertFalse(destination.exists())
        self.assertEqual(list(self.folder.glob(".finos-backup-*")), [])

    def test_rejects_sqlite_copy_with_invalid_financial_state(self):
        with closing(sqlite3.connect(self.source)) as connection, connection:
            connection.execute(
                "INSERT INTO users (username, password_hash, cash) VALUES ('unbalanced', 'fixture', 100)"
            )
        destination = self.folder / "unbalanced.sqlite3"
        result = self.runner.invoke(args=["backup-db", str(destination)])
        self.assertIn("Financial ledger verification failed", result.output)
        self.assertFalse(destination.exists())
