import csv
import re
import sqlite3
import tempfile
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from finos import create_app
from finos.db import get_db
from finos.dividends import load_dividends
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
        import_history(get_db(), HEADER + bars, "https://example.com/history", "2020-01-31", "Test fixture", False)

    def post(self, client, path, **fields):
        with client.session_transaction() as session:
            fields["csrf"] = session["csrf"]
        return client.post(path, data=fields)

    def register(self, client, name):
        client.get("/register")
        self.assertEqual(self.post(client, "/register", username=name, password="replay-password").status_code, 303)
        from tests.test_finos import seed_capabilities
        seed_capabilities(self.app.config["DATABASE"], name, direct_control=0)
        client.get("/replay")

    def report_rows(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        return list(csv.DictReader(response.get_data(as_text=True).splitlines()))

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


    def test_backtest_report_is_saved_and_owner_scoped(self):
        with self.app.app_context():
            self.import_bars("".join(
                f"TEST,XNYS,equity,2020-01-{day:02},100,140,90,{100 + day},10000\n"
                for day in range(8, 27)
            ).encode())
        self.assertIn(b"Run backtest", self.client.get("/labs/").data)
        response = self.post(self.client, "/labs/backtests", instrument="1", start="2020-01-02",
                             end="2020-01-17", fast="2", slow="3", search="nearby")
        self.assertEqual(response.status_code, 303)
        report = self.client.get(response.location)
        self.assertIn(b"Holdout period", report.data)
        self.assertIn(b"Training parameter search", report.data)
        self.assertIn(b"Source import batches 1, 2", report.data)
        rule_run = self.post(self.client, "/labs/backtests", instrument="1", start="2020-01-02",
                             end="2020-01-26", strategy="rules",
                             entry_indicator="roc", entry_operator="gte", entry_threshold="1",
                             exit_indicator="sma_gap", exit_operator="lte", exit_threshold="-1",
                             allocation="25", stop="5")
        self.assertEqual(rule_run.status_code, 303)
        self.assertIn(b"Cash allocation per entry", self.client.get(rule_run.location).data)
        dca_run = self.post(self.client, "/labs/backtests", instrument="1", start="2020-01-02",
                            end="2020-01-26", strategy="dca", installment="1000.25", cadence="3")
        self.assertEqual(dca_run.status_code, 303)
        dca_report = self.client.get(dca_run.location).data
        self.assertIn(b"Scheduled purchases", dca_report)
        self.assertIn(b"$1,000.25", dca_report)
        grid_run = self.post(self.client, "/labs/backtests", instrument="1", start="2020-01-02",
                             end="2020-01-26", strategy="grid", lower="90", upper="140", rungs="5", budget="2000")
        self.assertEqual(grid_run.status_code, 303)
        grid_report = self.client.get(grid_run.location)
        self.assertEqual(grid_report.status_code, 200)
        self.assertIn(b"Long-only grid", grid_report.data)
        with self.app.app_context():
            with get_db() as connection:
                connection.execute("INSERT INTO instruments VALUES (2, 'OTHER', 'Other Asset', 'XNYS', 'USD', 'equity', 1)")
            self.import_bars("".join(
                f"OTHER,XNYS,equity,2020-01-{day:02},100,140,90,{100 + day},10000\n"
                for day in range(8, 27)
            ).encode())
        self.assertIn(b"Backtest portfolio rebalancing", self.client.get("/labs/").data)
        rebalanced = self.post(self.client, "/labs/backtests", instrument="1", second_instrument="2",
                               start="2020-01-02", end="2020-01-26", strategy="rebalance", weight="60", cadence="2")
        self.assertEqual(rebalanced.status_code, 303)
        page = self.client.get(rebalanced.location)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Portfolio rebalancing", page.data)
        self.assertIn(b"Instrument</th>", page.data)
        copied = self.post(self.client, "/labs/backtests", instrument="1", start="2020-01-02",
                           end="2020-01-26", strategy="copy", profile="short-trend", allocation="25")
        self.assertEqual(copied.status_code, 303)
        self.assertIn(b"Leader return", self.client.get(copied.location).data)
        other = self.app.test_client()
        self.register(other, "other_lab_user")
        self.assertEqual(other.get(response.location).status_code, 404)
        with self.app.app_context():
            connection = get_db()
            self.assertEqual(connection.execute("SELECT cash FROM users ORDER BY id").fetchall()[0][0], 1_000_000)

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
        receipt = self.client.get(workspace + "/fills/1")
        self.assertEqual(receipt.status_code, 200)
        self.assertIn(b"Cash journal", receipt.data)
        self.assertIn("−$360.36".encode(), receipt.data)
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
        self.assertEqual(other.get(workspace + "/fills/1").status_code, 404)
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

    def test_multiple_instruments_share_cash_and_match_only_on_their_own_session(self):
        with self.app.app_context():
            connection = get_db()
            with connection:
                connection.execute("INSERT INTO instruments VALUES (2, 'OTHER', 'Other Asset', 'XNAS', 'USD', 'equity', 1)")
            self.import_bars(
                b"OTHER,XNAS,equity,2020-01-04,50,55,49,52,1000\n"
                b"OTHER,XNAS,equity,2020-01-08,60,65,57,62,1000\n"
            )
        response = self.post(self.client, "/replay", instrument_id=["1", "2"])
        self.assertEqual(response.status_code, 303)
        workspace = response.location
        other = self.client.get(workspace + "?instrument=2")
        self.assertIn(b"no visible bar yet", other.data)
        self.assertNotIn(b"2020-01-04", other.data)
        self.assertEqual(self.client.get(workspace + "?instrument=3").status_code, 404)
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.queue(workspace, "2020-01-03", units="2")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        waiting = self.client.get(workspace + "?instrument=2")
        self.assertIn(b"2020-01-04", waiting.data)
        self.assertIn(b"$10,000.00", waiting.data)
        self.assertNotIn(b"2020-01-07", waiting.data)
        self.post(self.client, workspace + "/step", as_of="2020-01-04", instrument="2")
        other_page = self.client.get(workspace + "?instrument=2").data
        key = re.search(rb'name="order_key" value="([a-f0-9]+)"', other_page).group(1).decode()
        self.assertEqual(self.post(self.client, workspace + "/order", as_of="2020-01-07", instrument="2",
                                   side="buy", units="1", order_key=key).status_code, 303)
        self.post(self.client, workspace + "/step", as_of="2020-01-07", instrument="2")
        final = self.client.get(workspace + "?instrument=2").data
        self.assertIn(b"$9,679.68", final)
        self.assertIn(b"$10,025.68", final)
        with self.app.app_context():
            orders = get_db().execute(
                "SELECT instrument_id, resolved_on, fill_price FROM replay_orders ORDER BY id",
            ).fetchall()
        self.assertEqual([tuple(row) for row in orders], [(1, "2020-01-07", 13000), (2, "2020-01-08", 6000)])

    def test_fork_preserves_wallet_and_leaves_source_unchanged(self):
        workspace = self.start()
        self.queue(workspace, "2020-01-02")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        response = self.post(self.client, workspace + "/fork", as_of="2020-01-03")
        self.assertEqual(response.status_code, 303)
        copied = response.location
        self.assertNotEqual(workspace, copied)
        self.assertIn(b"$9,639.64", self.client.get(copied).data)
        self.post(self.client, copied + "/step", as_of="2020-01-03")
        self.assertNotIn(b"2020-01-07", self.client.get(workspace).data)
        self.assertIn(b"2020-01-07", self.client.get(copied).data)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_replay_journal_backfill_and_immutable_cash_book(self):
        with tempfile.TemporaryDirectory() as temp:
            config = {"TESTING": True, "DATABASE": Path(temp) / "upgrade.sqlite3"}
            database = import_module("finos.db")
            with patch.object(database, "MIGRATIONS", tuple(item for item in database.MIGRATIONS if item[0] <= 10)):
                old = create_app(config)
            with old.app_context():
                connection = get_db()
                with connection:
                    connection.execute("INSERT INTO users (id, username, password_hash, cash) VALUES (1, 'legacy', 'hash', 1000000)")
                    connection.execute("INSERT INTO import_batches VALUES (1, 'https://example.com/catalog', 'fixture', '2020-01-10', 'a', 1, CURRENT_TIMESTAMP)")
                    connection.execute("INSERT INTO instruments VALUES (1, 'TEST', 'Test Asset', 'XNYS', 'USD', 'equity', 1)")
                    connection.execute("INSERT INTO historical_batches VALUES (1, 'https://example.com/bars', 'fixture', '2020-01-10', 'a', 1, CURRENT_TIMESTAMP)")
                    connection.execute("INSERT INTO replay_workspaces (id, user_id, instrument_id, as_of, batch_ceiling, starting_cash) VALUES (1, 1, 1, '2020-01-03', 1, 1000000)")
                    connection.execute("INSERT INTO replay_instruments VALUES (1, 1)")
                    connection.execute(
                        "INSERT INTO replay_orders (workspace_id, order_key, side, units, submitted_on, status, "
                        "filled_units, fill_price, fill_total, fee, instrument_id) "
                        "VALUES (1, 'old-order', 'buy', 1000, '2020-01-02', 'filled', 1000, 12000, 12000, 12, 1)"
                    )
            updated = create_app(config)
            with updated.app_context():
                connection = get_db()
                entries = connection.execute(
                    "SELECT account, amount FROM cash_book WHERE mode = 'replay' AND fill_reference = 1 "
                    "ORDER BY account",
                ).fetchall()
                self.assertEqual([tuple(entry) for entry in entries], [("clearing", 12012), ("wallet", -12012)])
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("DELETE FROM replay_cash_journals")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM replay_cash_journals").fetchone()[0], 2)

    def test_replay_fifo_sale_and_fork_keep_profit_attribution(self):
        workspace = self.start()
        self.queue(workspace, "2020-01-02", units="3")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.queue(workspace, "2020-01-03", side="sell", units="2")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        self.assertIn(b"+$19.50", self.client.get(workspace + "/fills/2").data)
        self.assertIn(b"+$21.88", self.client.get(workspace).data)
        copied = self.post(self.client, workspace + "/fork", as_of="2020-01-07").location
        self.assertIn(b"+$19.50", self.client.get(copied).data)
        report_path = "/reports" + workspace
        report = self.client.get(report_path)
        self.assertEqual(report.status_code, 200)
        self.assertIn(b"$10,041.38", report.data)
        self.assertIn(b"$259.74", report.data)
        self.assertIn(b"2020-01-02 to 2020-01-07", report.data)
        gains = self.report_rows(report_path + "/realized-gains.csv")
        self.assertEqual([(row["symbol"], row["realized_pnl_usd_cents"]) for row in gains], [("TEST", "1950")])
        orders = self.report_rows(report_path + "/orders.csv")
        self.assertEqual([(row["resolved_session"], row["filled_milliunits"]) for row in orders],
                         [("2020-01-03", "3000"), ("2020-01-07", "2000")])
        self.assertEqual(orders[-1]["sale_settlement"], "pending")
        self.post(self.client, workspace + "/settle")
        self.assertEqual(self.report_rows(report_path + "/orders.csv")[-1]["sale_settlement"], "settled")
        other = self.app.test_client()
        self.register(other, "replay_report_other")
        for suffix in ("", "/orders.csv", "/cash-ledger.csv", "/realized-gains.csv"):
            self.assertEqual(other.get(report_path + suffix).status_code, 404)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_final_replay_proceeds_settle_once_without_changing_equity(self):
        workspace = self.start()
        self.assertEqual(self.post(self.client, workspace + "/settle").status_code, 409)
        self.queue(workspace, "2020-01-02", units="3")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.queue(workspace, "2020-01-03", side="sell", units="2")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        page = self.client.get(workspace).data
        self.assertIn(b"$9,639.64", page)
        self.assertIn(b"$259.74 unsettled", page)
        self.assertIn(b"$10,041.38", page)
        self.assertIn(b"Pending", self.client.get(workspace + "/fills/2").data)
        self.post(self.client, workspace + "/settle")
        self.post(self.client, workspace + "/settle")
        page = self.client.get(workspace).data
        self.assertIn(b"$9,899.38", page)
        self.assertIn(b"$10,041.38", page)
        self.assertNotIn(b"$259.74 unsettled", page)
        with self.app.app_context():
            releases = get_db().execute("SELECT order_id, released_on FROM replay_settlements").fetchall()
        self.assertEqual([tuple(row) for row in releases], [(2, "2020-01-07")])

    def test_restart_uses_saved_start_date_and_a_fresh_wallet(self):
        workspace = self.post(self.client, "/replay", instrument_id="1", start_date="2020-01-03").location
        self.queue(workspace, "2020-01-03", units="1")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        self.assertEqual(self.post(self.client, workspace + "/restart").status_code, 400)
        restarted = self.post(self.client, workspace + "/restart", confirm="restart").location
        self.assertNotEqual(restarted, workspace)
        page = self.client.get(restarted).data
        self.assertIn(b' datetime="2020-01-03"', page)
        self.assertNotIn(b"2020-01-07", page)
        self.assertIn(b"No replay orders yet", page)
        self.assertIn(b"$10,000.00", page)
        self.assertIn(b"Buy TEST", self.client.get(workspace).data)

    def test_cash_dividend_uses_record_date_and_posts_once_after_the_open(self):
        headers = b"symbol,venue,asset_class,record_date,pay_date,dividend\n"
        event = b"TEST,XNYS,equity,2020-01-03,2020-01-06,2.00\n"
        original = self.start()
        with self.app.app_context():
            connection = get_db()
            args = (connection, headers + event, "https://example.com/dividends", "2020-01-10", "Unadjusted fixture")
            self.assertIn("Validated 1", load_dividends(*args, True))
            self.assertIn("Imported 1", load_dividends(*args, False))
            self.assertIn("Imported 0", load_dividends(*args, False))
        workspace = self.start()
        self.queue(workspace, "2020-01-02", units="3")
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.assertNotIn(b"2020-01-06", self.client.get(workspace).data)
        self.queue(workspace, "2020-01-03", side="sell", units="2")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        self.post(self.client, workspace + "/step", as_of="2020-01-03")
        page = self.client.get(workspace).data
        self.assertIn(b"2020-01-06", page)
        self.assertIn(b"$6.00", page)
        self.assertIn(b"$10,047.38", page)
        self.assertNotIn(b"Cash dividends", self.client.get(original).data)
        copied = self.post(self.client, workspace + "/fork", as_of="2020-01-07").location
        self.assertIn(b"$6.00", self.client.get(copied).data)
        with self.app.app_context():
            payments = get_db().execute(
                "SELECT workspace_id, units, amount FROM replay_dividend_payments ORDER BY workspace_id",
            ).fetchall()
        self.assertEqual([tuple(row) for row in payments], [(2, 3000, 600), (3, 3000, 600)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["set-admin", "replay_student"]).exit_code, 0)
        refused = self.post(self.client, "/admin/dividends/1/rollback", confirm="rollback")
        self.assertEqual(refused.status_code, 409)
        source_cash = self.report_rows("/reports" + workspace + "/cash-ledger.csv")
        self.assertEqual([int(row["wallet_cents"]) for row in source_cash if row["kind"] == "dividend"], [600])
        self.assertTrue(all(int(row["wallet_cents"]) + int(row["clearing_cents"]) == 0 for row in source_cash))
        original_cash = self.report_rows("/reports" + original + "/cash-ledger.csv")
        self.assertEqual([row["kind"] for row in original_cash], ["opening"])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_named_checkpoint_is_readonly_and_restores_pending_orders(self):
        workspace = self.start()
        self.queue(workspace, "2020-01-02", units="3")
        checkpoint = self.post(self.client, workspace + "/fork", as_of="2020-01-02",
                               mode="checkpoint", checkpoint_name="Before the open").location
        self.assertIn(b"Before the open", self.client.get("/replay").data)
        page = self.client.get(checkpoint).data
        self.assertIn(b"Read-only checkpoint", page)
        self.assertNotIn(b"Advance one session", page)
        self.assertEqual(self.post(self.client, checkpoint + "/step", as_of="2020-01-02").status_code, 409)
        self.assertEqual(self.post(self.client, checkpoint + "/cancel/2").status_code, 409)
        self.post(self.client, workspace + "/step", as_of="2020-01-02")
        self.assertNotIn(b"2020-01-03", self.client.get(checkpoint).data)
        restored = self.post(self.client, checkpoint + "/fork", as_of="2020-01-02", mode="restore").location
        self.assertNotEqual(restored, workspace)
        self.assertNotEqual(restored, checkpoint)
        self.post(self.client, restored + "/step", as_of="2020-01-02")
        self.assertIn(b"$9,639.64", self.client.get(restored).data)
        self.assertNotIn(b"$9,639.64", self.client.get(checkpoint).data)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)
