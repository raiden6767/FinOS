import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from finos import create_app
from finos.db import get_db


class JournalTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": Path(temp.name) / "journal.sqlite3"})
        self.owner = self.register("journal_owner")
        self.other = self.register("journal_other")

    def register(self, username):
        client = self.app.test_client()
        client.get("/register")
        response = self.submit(client, "/register", username=username, password="journal-password")
        self.assertEqual(response.status_code, 303)
        self.assertEqual(client.get("/journal/").status_code, 200)
        return client

    def submit(self, client, route, **fields):
        with client.session_transaction() as session:
            fields["csrf"] = session["csrf"]
        return client.post(route, data=fields)

    def test_create_filter_edit_and_delete_without_cross_account_access(self):
        submitted = self.submit(self.owner, "/journal/new", title="Trade plan <script>", thesis="Test thesis",
                                intended_risk="5 USD", exit_plan="At target", notes="note",
                                tags="Trend, tech, Trend", review="Revisit sizing")
        self.assertEqual(submitted.status_code, 303)
        path = submitted.location
        page = self.owner.get(path)
        self.assertIn(b"Trade plan &lt;script&gt;", page.data)
        self.assertIn(b"Revisit sizing", page.data)
        self.assertIn(b"Trade plan", self.owner.get("/journal/?tag=tech").data)
        self.assertNotIn(b"Trade plan", self.owner.get("/journal/?tag=te").data)
        self.assertNotIn(b"Trade plan", self.other.get("/journal/").data)
        self.assertEqual(self.other.get(path).status_code, 404)
        self.assertEqual(self.submit(self.other, path, title="tamper", version="1").status_code, 404)
        self.assertEqual(self.submit(self.owner, path, title="Updated", version="1").status_code, 303)
        self.assertEqual(self.submit(self.owner, path, title="Stale", version="1").status_code, 409)
        self.assertEqual(self.submit(self.owner, path + "/delete", version="2").status_code, 400)
        self.assertEqual(self.submit(self.other, path + "/delete", confirm="yes", version="2").status_code, 404)
        self.assertEqual(self.submit(self.owner, path + "/delete", confirm="yes", version="1").status_code, 409)
        self.assertEqual(self.submit(self.owner, path + "/delete", confirm="yes", version="2").status_code, 303)
        self.assertEqual(self.owner.get(path).status_code, 404)

    def test_linked_fill_owner_checks_and_validation(self):
        with self.app.app_context():
            connection = get_db()
            with connection:
                owner_id = connection.execute("SELECT id FROM users WHERE username = 'journal_owner'").fetchone()[0]
                fill = connection.execute(
                    "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total) "
                    "VALUES (?, 'fixture', 'AAPL', 'buy', 1000, 10000, 10000)", (owner_id,),
                ).lastrowid
        route = f"/journal/new?fill={fill}"
        self.assertIn(b"Buy AAPL", self.owner.get(route).data)
        self.assertEqual(self.other.get(route).status_code, 404)
        self.assertEqual(self.submit(self.other, route, title="Attempt").status_code, 404)
        self.assertEqual(self.submit(self.owner, route, title="", tags="tech").status_code, 422)
        self.assertEqual(self.submit(self.owner, route, title="Fill", tags="<invalid>").status_code, 422)
        created = self.submit(self.owner, route, title="Fill review")
        self.assertIn(b"Buy AAPL", self.owner.get(created.location).data)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT trade_id FROM trading_journal").fetchone()[0], fill)
            self.assertEqual(connection.execute("SELECT cash FROM users WHERE id = ?", (owner_id,)).fetchone()[0], 1_000_000)

    def test_pagination_preserves_exact_tag_filter(self):
        with self.app.app_context():
            connection = get_db()
            with connection:
                owner_id = connection.execute("SELECT id FROM users WHERE username = 'journal_owner'").fetchone()[0]
                connection.executemany(
                    "INSERT INTO trading_journal (user_id, title, thesis, intended_risk, exit_plan, notes, tags, review) "
                    "VALUES (?, ?, '', '', '', '', 'trend', '')",
                    ((owner_id, f"Entry {index:02}") for index in range(26)),
                )
        first = self.owner.get("/journal/?tag=trend")
        self.assertIn(b"Entry 25", first.data)
        self.assertNotIn(b"Entry 00", first.data)
        self.assertIn(b"Older entries", first.data)
        older = self.owner.get("/journal/?tag=trend&before=2")
        self.assertIn(b"Entry 00", older.data)
        self.assertNotIn(b"Entry 25", older.data)
