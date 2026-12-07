import re
import tempfile
import unittest
from pathlib import Path

from finos import create_app
from finos.db import get_db
from finos.fees import affordable_shares
from finos.history import import_history

HEADER = b"symbol,venue,asset_class,date,open,high,low,close,volume\n"


class ReplayTest(unittest.TestCase):
    def test_fee_is_part_of_replay_buying_power(self):
        self.assertEqual(affordable_shares(10000, 10000, 10), 0)
        self.assertEqual(affordable_shares(10010, 10000, 10), 1)
        self.assertEqual(affordable_shares(20019, 10000, 10), 1)
        self.assertEqual(affordable_shares(20020, 10000, 10), 2)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app({"TESTING": True, "DATABASE": Path(temp.name) / "replay.sqlite3"})
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute(
                    "INSERT INTO import_batches (source_url, permission_note, retrieved_on, sha256, row_count) "
                    "VALUES ('https://example.com/identity', 'Test fixture', '2020-01-10', 'test', 1)"
                )
                connection.execute("INSERT INTO instruments VALUES (1, 'TEST', 'Test Asset', 'XNYS', 'USD', 'equity', 1)")
            self.import_bars(
                b"TEST,XNYS,equity,2020-01-02,100,110,90,101,300\n"
                b"TEST,XNYS,equity,2020-01-03,120,140,110,130,9900\n"
                b"TEST,XNYS,equity,2020-01-07,130,145,120,142,2000\n"
            )
        self.client = self.app.test_client()
        self.register(self.client, "replay_student")

    def import_bars(self, bars):
        import_history(get_db(), HEADER + bars, "https://example.com/history", "2020-01-10", "Test fixture", False)

    def post(self, client, path, **fields):
        with client.session_transaction() as session:
            fields["csrf"] = session["csrf"]
        return client.post(path, data=fields)

    def register(self, client, name):
        client.get("/register")
        self.assertEqual(self.post(client, "/register", username=name, password="replay-password").status_code, 303)
        client.get("/replay")

    def start(self):
        response = self.post(self.client, "/replay", instrument_id="1")
        self.assertEqual(response.status_code, 303)
        return response.location

    def queue(self, workspace, as_of, side="buy", units="8"):
        page = self.client.get(workspace).data
        key = re.search(rb'name="order_key" value="([a-f0-9]+)"', page).group(1).decode()
        payload = {"as_of": as_of, "side": side, "units": units, "order_key": key}
        self.assertEqual(self.post(self.client, workspace + "/order", **payload).status_code, 303)
        self.assertEqual(self.post(self.client, workspace + "/order", **payload).status_code, 303)

    def test_next_open_partial_fill_and_future_isolation(self):
        workspace = self.start()
        opening = self.client.get(workspace).data
        self.assertIn(b"2020-01-02", opening)
        self.assertNotIn(b"2020-01-03", opening)
        self.queue(workspace, "2020-01-02")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        page = self.client.get(workspace).data
        self.assertIn(b"$9,639.64", page)
        self.assertIn(b"Partial", page)
        self.assertNotIn(b"2020-01-07", page)
        with self.app.app_context():
            connection = get_db()
            row = connection.execute("SELECT filled_units, fill_price, fill_total, fee FROM replay_orders").fetchone()
            self.assertEqual(tuple(row), (3000, 12000, 36000, 36))
            self.assertEqual(connection.execute("SELECT cash FROM users").fetchone()[0], 1_000_000)

    def test_cancel_ownership_and_pinned_data(self):
        workspace = self.start()
        with self.app.app_context():
            self.import_bars(b"TEST,XNYS,equity,2020-01-04,100,110,90,101,300\n")
        self.queue(workspace, "2020-01-02")
        other = self.app.test_client()
        self.register(other, "another_student")
        self.assertEqual(other.get(workspace).status_code, 404)
        self.assertEqual(self.post(other, workspace + "/cancel/1").status_code, 404)
        self.assertEqual(self.post(self.client, workspace + "/cancel/1").status_code, 303)
        for day in ("2020-01-02", "2020-01-03"):
            self.post(self.client, workspace + "/step", as_of=day)
        page = self.client.get(workspace).data
        self.assertIn(b"End of imported history", page)
        self.assertIn(b"Cancelled", page)
        self.assertNotIn(b"2020-01-04", page)
        self.assertIn(b"$10,000.00", page)

    def test_replay_can_start_on_next_available_session(self):
        response = self.post(self.client, "/replay", instrument_id="1", start_date="2020-01-04")
        self.assertEqual(response.status_code, 303)
        page = self.client.get(response.location).data
        self.assertIn(b' datetime="2020-01-07"', page)
        self.assertIn(b"End of imported history", page)
        self.assertEqual(self.post(self.client, "/replay", instrument_id="1", start_date="2020-99-99").status_code, 400)
        self.assertEqual(self.post(self.client, "/replay", instrument_id="1", start_date="2020-02-01").status_code, 400)
