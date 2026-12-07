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
        self.client.get("/portfolio")

    def role(self, *options):
        result = self.app.test_cli_runner().invoke(args=["set-admin", "local_operator", *options])
        self.assertEqual(result.exit_code, 0, result.output)

    def upload(self, dataset, data, action="preview", token="", filename="dataset.csv", include_csrf=True):
        with self.client.session_transaction() as session:
            csrf = session["csrf"] if include_csrf else ""
        return self.client.post("/admin/import", data=dict(
            dataset=dataset, dataset_file=(io.BytesIO(data), filename), csrf=csrf, action=action, token=token,
            source_url="https://example.com/dataset", retrieved_on="2020-01-06", permission_note="Test fixture",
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
