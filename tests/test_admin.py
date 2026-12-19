import io
import re
import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from finos import create_app
from finos.db import get_db

IDENTITIES = b"symbol,name,venue,currency,asset_class\nTEST,Test stock,XNYS,USD,equity\n"
HISTORY = b"symbol,venue,asset_class,date,open,high,low,close,volume\nTEST,XNYS,equity,2020-01-02,100,110,90,105,400\n"
DIVIDENDS = b"symbol,venue,asset_class,record_date,pay_date,dividend\nTEST,XNYS,equity,2020-01-02,2020-01-03,1\n"


class AdminTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": Path(temp.name) / "admin.sqlite3"})
        self.client = self.app.test_client()
        self.client.get("/register")
        with self.client.session_transaction() as session:
            csrf = session["csrf"]
        response = self.client.post("/register", data=dict(username="local_operator",
                                                            password="admin-test-password", csrf=csrf))
        self.assertEqual(response.status_code, 303)
        from tests.test_finos import seed_capabilities
        seed_capabilities(self.app.config["DATABASE"], "local_operator", direct_control=0)
        self.client.get("/portfolio")

    def role(self, *options):
        result = self.app.test_cli_runner().invoke(args=["set-admin", "local_operator", *options])
        self.assertEqual(result.exit_code, 0, result.output)

    def upload(self, dataset, data, action="preview", token="", filename="dataset.csv", include_csrf=True, unadjusted="yes"):
        with self.client.session_transaction() as session:
            csrf = session["csrf"] if include_csrf else ""
        return self.client.post("/admin/import", data=dict(
            dataset=dataset, dataset_file=(io.BytesIO(data), filename), csrf=csrf, action=action, token=token,
            source_url="https://example.com/dataset", retrieved_on="2020-01-06", permission_note="Test fixture", unadjusted=unadjusted,
        ))

    @staticmethod
    def token(response):
        return re.search(rb'name="token" value="([^"]+)"', response.data).group(1).decode()

    def test_roles_csrf_preview_binding_and_duplicate_imports(self):
        self.assertEqual(self.app.test_client().get("/admin/").status_code, 302)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.upload("identities", IDENTITIES).status_code, 403)
        self.role()
        self.assertEqual(self.upload("identities", IDENTITIES, include_csrf=False).status_code, 400)
        self.assertEqual(self.upload("identities", IDENTITIES, "commit").status_code, 422)
        preview = self.upload("identities", IDENTITIES)
        self.assertEqual(preview.status_code, 200)
        token = self.token(preview)
        changed = IDENTITIES.replace(b"Test stock", b"Other stock")
        self.assertEqual(self.upload("identities", changed, "commit", token).status_code, 422)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM instruments").fetchone()[0], 0)
        self.assertEqual(self.upload("identities", IDENTITIES, "commit", token).status_code, 303)
        self.assertEqual(self.upload("identities", IDENTITIES, "commit", token).status_code, 303)
        with self.app.app_context():
            events = get_db().execute("SELECT action FROM admin_audit ORDER BY id").fetchall()
            self.assertEqual([row[0] for row in events], ["role granted", "dataset import"])
            with self.assertRaises(sqlite3.IntegrityError):
                get_db().execute("DELETE FROM admin_audit")
        self.role("--revoke")
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.upload("identities", IDENTITIES, "commit", token).status_code, 403)

    def test_import_all_csv_types_and_reject_invalid_uploads(self):
        self.role()
        self.assertEqual(self.upload("history", HISTORY, filename="dataset.exe").status_code, 422)
        with patch("finos.admin.MAX_BYTES", 16):
            self.assertEqual(self.upload("history", HISTORY).status_code, 422)
        too_large = self.client.post("/admin/import", data=b"x" * 2_020_000,
                                     content_type="application/x-www-form-urlencoded")
        self.assertEqual(too_large.status_code, 413)
        self.assertEqual(self.upload("dividends", b"\xff").status_code, 422)
        for kind, source in (("identities", IDENTITIES), ("history", HISTORY), ("dividends", DIVIDENDS)):
            with self.subTest(kind=kind):
                preview = self.upload(kind, source)
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(self.upload(kind, source, "commit", self.token(preview)).status_code, 303)
        dashboard = self.client.get("/admin/")
        self.assertIn(b"2020-01-02 to 2020-01-02", dashboard.data)
        for label in (b"identities", b"history", b"dividends"):
            self.assertIn(label, dashboard.data)

    def test_json_imports_preserve_raw_checksum_and_cli_imports_are_audited(self):
        from hashlib import sha256

        self.role()
        identities = b'[{"symbol":"TEST","name":"Example","venue":"XNYS","currency":"USD","asset_class":"equity"}]'
        preview = self.upload("identities", identities, filename="identities.json")
        self.assertEqual(preview.status_code, 200)
        self.assertIn(sha256(identities).hexdigest().encode(), preview.data)
        self.assertEqual(self.upload("identities", identities, "commit", self.token(preview),
                                     filename="identities.csv").status_code, 422)
        self.assertEqual(self.upload("identities", identities, "commit", self.token(preview),
                                     filename="identities.json").status_code, 303)
        price_data = (b'[{"symbol":"TEST","venue":"XNYS","asset_class":"equity","date":"2020-01-02",'
                      b'"open":100,"high":110,"low":90,"close":105.15,"volume":400}]')
        path = Path(self.app.config["DATABASE"]).parent / "prices.json"
        path.write_bytes(price_data)
        options = ["--source-url", "https://example.com/prices", "--retrieved-on", "2020-01-06",
                   "--permission-note", "Test fixture"]
        runner = self.app.test_cli_runner()
        self.assertEqual(runner.invoke(args=["import-history", str(path), *options, "--dry-run"]).exit_code, 0)
        report = runner.invoke(args=["import-history", str(path), *options])
        self.assertEqual(report.exit_code, 0, report.output)
        self.assertEqual(runner.invoke(args=["import-history", str(path), *options]).exit_code, 0)
        self.assertEqual(self.upload("dividends", DIVIDENDS, unadjusted="").status_code, 422)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT close_cents FROM historical_daily_bars").fetchone()[0], 10515)
            events = connection.execute("SELECT actor_id, subject, detail FROM admin_audit WHERE action = 'dataset import' "
                                        "ORDER BY id").fetchall()
            self.assertEqual([(row["actor_id"], row["subject"]) for row in events], [(1, "identities"), (None, "history")])
            self.assertIn(sha256(price_data).hexdigest(), events[-1]["detail"])

    def test_json_schema_rejects_duplicate_keys_incorrect_shapes_and_value_types(self):
        self.role()
        for invalid in (b'{"symbol":"TEST"}', b'[{"symbol":"TEST","symbol":"DUP"}]',
                        b'[{"symbol":true,"name":"Test","venue":"XNYS","currency":"USD","asset_class":"equity"}]'):
            self.assertEqual(self.upload("identities", invalid, filename="invalid.json").status_code, 422)

    def import_sample(self, kind, data):
        preview = self.upload(kind, data)
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(self.upload(kind, data, "commit", self.token(preview)).status_code, 303)

    def submit_rollback(self, batch_id, confirm="rollback", include_csrf=True):
        with self.client.session_transaction() as session:
            token = session["csrf"] if include_csrf else ""
        return self.client.post(f"/admin/history/{batch_id}/rollback", data=dict(confirm=confirm, csrf=token))

    def test_roll_back_unpinned_batch_and_reimport_with_new_identifier(self):
        self.role()
        self.import_sample("identities", IDENTITIES)
        self.import_sample("history", HISTORY)
        review = self.client.get("/admin/history/1/rollback")
        self.assertEqual(review.status_code, 200)
        self.assertIn(b"Roll back this batch", review.data)
        self.assertEqual(self.submit_rollback(1, confirm="").status_code, 400)
        self.assertEqual(self.submit_rollback(1, include_csrf=False).status_code, 400)
        self.assertEqual(self.submit_rollback(1).status_code, 303)
        self.assertEqual(self.submit_rollback(1).status_code, 404)
        self.import_sample("history", HISTORY)
        with self.app.app_context():
            connection = get_db()
            active = connection.execute("SELECT id, sha256 FROM historical_batches").fetchone()
            archived = connection.execute("SELECT id, sha256 FROM historical_batch_archive").fetchone()
            self.assertEqual((active["id"], archived["id"]), (2, 1))
            self.assertEqual(active["sha256"], archived["sha256"])
            self.assertEqual(connection.execute("SELECT batch_id FROM historical_daily_bars").fetchone()[0], 2)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM admin_audit WHERE action = 'dataset rollback'",
            ).fetchone()[0], 1)
        self.assertIn(b"Rolled-back batch metadata", self.client.get("/admin/").data)

    def test_older_history_pinned_by_workspace_cannot_be_removed(self):
        self.role()
        self.import_sample("identities", IDENTITIES)
        self.import_sample("history", HISTORY)
        self.import_sample("history", HISTORY.replace(b"2020-01-02", b"2020-01-03"))
        with self.client.session_transaction() as session:
            csrf = session["csrf"]
        response = self.client.post("/replay", data=dict(instrument_id="1", csrf=csrf))
        self.assertEqual(response.status_code, 303)
        for batch in (1, 2):
            review = self.client.get(f"/admin/history/{batch}/rollback")
            self.assertIn(b"rollback is unavailable", review.data)
            self.assertEqual(self.submit_rollback(batch).status_code, 409)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM historical_daily_bars").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM historical_batch_archive").fetchone()[0], 0)
        self.role("--revoke")
        self.assertEqual(self.submit_rollback(1).status_code, 403)

    def dividend_rollback(self, batch_id):
        with self.client.session_transaction() as session:
            csrf = session["csrf"]
        return self.client.post(f"/admin/dividends/{batch_id}/rollback", data=dict(confirm="rollback", csrf=csrf))

    def test_dividend_rollback_and_reimport_keep_increasing_event_ids(self):
        self.role()
        self.import_sample("identities", IDENTITIES)
        self.import_sample("dividends", DIVIDENDS)
        review = self.client.get("/admin/dividends/1/rollback")
        self.assertIn(b"Dividend events", review.data)
        self.assertEqual(self.dividend_rollback(1).status_code, 303)
        self.assertEqual(self.dividend_rollback(1).status_code, 404)
        self.import_sample("dividends", DIVIDENDS)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(tuple(connection.execute("SELECT id, batch_id FROM replay_dividend_events").fetchone()), (2, 2))
            self.assertIsNotNone(connection.execute("SELECT archived_at FROM dividend_import_batches WHERE id = 1").fetchone()[0])
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM admin_audit WHERE subject = 'dividends' AND action = 'dataset rollback'",
            ).fetchone()[0], 1)

    def test_dividend_rollback_refuses_events_pinned_by_replay(self):
        self.role()
        self.import_sample("identities", IDENTITIES)
        self.import_sample("history", HISTORY)
        self.import_sample("dividends", DIVIDENDS)
        with self.client.session_transaction() as session:
            csrf = session["csrf"]
        self.assertEqual(self.client.post("/replay", data=dict(instrument_id="1", csrf=csrf)).status_code, 303)
        self.assertEqual(self.dividend_rollback(1).status_code, 409)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM replay_dividend_events").fetchone()[0], 1)
            self.assertIsNone(connection.execute("SELECT archived_at FROM dividend_import_batches").fetchone()[0])
