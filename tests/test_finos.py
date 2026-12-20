import csv
import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

from finos import create_app
from finos.content import ASSETS


def seed_capabilities(path, username="learner", direct_control=1):
    """Test fixture: mark an established learner as having all capabilities."""
    from finos.progression import CAPABILITIES

    connection = sqlite3.connect(path)
    try:
        with connection:
            row = connection.execute(
                "SELECT id FROM users WHERE username=? COLLATE NOCASE", (username,)
            ).fetchone()
            if not row:
                return
            uid = row[0]
            connection.executemany(
                "INSERT OR IGNORE INTO capability_grants(user_id,capability,source) VALUES(?,?,?)",
                [(uid, key, "migration") for key in CAPABILITIES],
            )
            connection.execute("UPDATE agent_preferences SET direct_control=? WHERE user_id=?", (direct_control, uid))
    finally:
        connection.close()


class FinOSTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.sqlite3"
        self.app = create_app({"TESTING": True, "DATABASE": self.path, "SPOT_FEE_BPS": 0,
                               "SPOT_SCHEDULED_SETTLEMENT": False})
        self.client = self.app.test_client()

    def hidden(self, response, name):
        match = re.search(rf'name="{name}" value="([^"]+)"', response.get_data(as_text=True))
        self.assertIsNotNone(match, name)
        return match.group(1)

    def post(self, path, **fields):
        with self.client.session_transaction() as session:
            fields["csrf"] = session["csrf"]
        return self.client.post(path, data=fields, follow_redirects=True)

    def register(self, username="learner", unlocked=True):
        self.assertEqual(self.client.get("/register").status_code, 200)
        response = self.post("/register", username=username, password="secure-dummy-pass")
        self.assertIn(b"simulated prices", response.data)
        if unlocked:
            # Existing regression tests exercise established features. Seed an
            # experienced learner fixture; progression tests use unlocked=False.
            seed_capabilities(self.path, username, direct_control=1)
        return response

    def order(self, symbol):
        page = self.client.get(f"/markets/{symbol}")
        self.assertEqual(page.status_code, 200)
        return {**{name: self.hidden(page, name) for name in ("order_id", "stage")}, "confirm": "1"}

    def rows(self, sql):
        connection = sqlite3.connect(self.path)
        try:
            return connection.execute(sql).fetchall()
        finally:
            connection.close()

    def test_account_auth_and_persistence(self):
        self.assertTrue(self.client.get("/portfolio").location.endswith("/login"))
        self.register()
        self.assertEqual(self.rows("SELECT username, cash FROM users"), [("learner", 1_000_000)])
        self.assertNotEqual(self.rows("SELECT password_hash FROM users")[0][0], "secure-dummy-pass")
        self.assertEqual(self.post("/register", username="LEARNER", password="secure-dummy-pass").status_code, 409)
        self.post("/logout")
        self.client.get("/login")
        self.assertEqual(self.post("/login", username="learner", password="wrong").status_code, 401)
        self.assertIn(b"$10,000.00", self.post("/login", username="learner", password="secure-dummy-pass").data)
        new_app = create_app({"TESTING": True, "DATABASE": self.path})
        self.assertEqual(new_app.test_client().get("/").status_code, 200)
        self.assertEqual(len(self.rows("SELECT id FROM users")), 1)

    def test_asset_filters_and_quote_labels(self):
        self.register()
        page = self.client.get("/markets?kind=Crypto&q=bitcoin")
        self.assertIn(b"Synthetic price", page.data)
        self.assertIn(b"Bitcoin", page.data)
        self.assertNotIn(b"Ethereum", page.data)
        self.assertNotIn(b"Apple", page.data)
        self.assertEqual(self.client.get("/markets/UNKNOWN").status_code, 404)

    def test_fractional_buy_duplicate_and_sell(self):
        self.register()
        fields = self.order("AAPL")
        buy = self.post("/markets/AAPL", side="buy", units="1.001", **fields)
        self.assertIn(b"Buy filled", buy.data)
        self.assertIn(b"already filled", self.post("/markets/AAPL", side="buy", units="1.001", **fields).data)
        self.assertEqual(self.rows("SELECT units FROM positions"), [(1001,)])
        self.assertEqual(self.rows("SELECT price, total FROM trades"), [(19000, 19019)])
        self.assertEqual(self.rows("SELECT cash FROM users"), [(980981,)])
        sell = self.post("/markets/AAPL", side="sell", units="1.001", **self.order("AAPL"))
        self.assertIn(b"Sell filled", sell.data)
        self.assertEqual(self.rows("SELECT units FROM positions"), [])
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1_000_000,)])
        self.assertEqual(self.rows("SELECT SUM(amount) FROM cash_entries GROUP BY journal_id"), [(0,), (0,), (0,)])
        self.assertEqual(self.rows("SELECT SUM(amount) FROM cash_entries WHERE account = 'wallet'"), [(1_000_000,)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_invalid_orders_leave_wallet_and_ledger_unchanged(self):
        self.register()
        self.assertIn(b"cannot cover", self.post("/markets/BTC", side="buy", units="1", **self.order("BTC")).data)
        self.assertIn(b"only sell units", self.post("/markets/BTC", side="sell", units="1", **self.order("BTC")).data)
        for invalid in ("0", "-1", "1e1", "0.0001", "99999", "NaN"):
            page = self.post("/markets/AAPL", side="buy", units=invalid, **self.order("AAPL"))
            self.assertIn(b"Enter a", page.data)
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1_000_000,)])
        self.assertEqual(self.rows("SELECT id FROM trades"), [])

    def test_price_advance_revalues_holdings_and_rejects_stale_quote(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="2", **self.order("AAPL"))
        stale = self.order("AAPL")
        self.assertIn(b"Rally", self.post("/portfolio/advance", stage="0").data)
        ticket = self.client.get("/markets/AAPL")
        self.assertIn(b"Synthetic price history", ticket.data)
        self.assertIn(b"2025-01-01", ticket.data)
        self.assertIn(b"Rally", ticket.data)
        self.assertIn(b"<canvas", ticket.data)
        self.assertIn(b"Indicator values and warm-up", ticket.data)
        self.assertNotIn(b"2025-01-03", ticket.data)
        candle_api = self.client.get("/api/market/AAPL/candles").get_json()
        self.assertEqual(candle_api["mode"], "synthetic")
        self.assertEqual(candle_api["as_of"], "2025-01-02")
        self.assertEqual(candle_api["data"][-1]["close"], ASSETS["AAPL"].price(1))
        self.assertEqual(self.client.get("/api/market/AAPL/candles?tf=2m").status_code, 400)
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.rows("SELECT stage FROM users"), [(1,)])
        value = 1_000_000 + 2 * (ASSETS["AAPL"].price(1) - ASSETS["AAPL"].price(0))
        self.assertIn(f"${value / 100:,.2f}".encode(), self.client.get("/portfolio").data)
        self.assertIn(b"Review the new quote", self.post("/markets/AAPL", side="buy", units="2", **stale).data)
        self.assertEqual(self.rows("SELECT units FROM positions"), [(2000,)])
        self.post("/portfolio/advance", stage="1")
        self.post("/portfolio/advance", stage="2")
        results = self.client.get("/portfolio")
        self.assertIn(b"Practice results", results.data)
        self.assertIn(b"You filled <strong>1 order</strong>", results.data)
        self.assertIn(b"largest holding, <strong>AAPL", results.data)
        self.assertEqual(self.post("/portfolio/advance", stage="3").status_code, 400)
        self.assertEqual(self.rows("SELECT stage FROM users"), [(3,)])

    def test_account_isolation(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.post("/portfolio/advance", stage="0")
        self.client = self.app.test_client()
        self.register("another")
        page = self.client.get("/portfolio")
        self.assertIn(b"Opening", page.data)
        self.assertIn(b"$10,000.00", page.data)
        self.assertNotIn(b"/markets/AAPL", page.data)

    def test_csrf_and_security_headers(self):
        self.register()
        for invalid in ({}, {"csrf": "wrong"}, {"csrf": "é"}):
            self.assertEqual(self.client.post("/logout", data=invalid).status_code, 400)
        page = self.client.get("/portfolio")
        self.assertEqual(page.status_code, 200)
        self.assertIn("frame-ancestors 'none'", page.headers["Content-Security-Policy"])
        self.assertEqual(page.headers["Cache-Control"], "no-store")

    def test_concurrent_orders_cannot_double_spend(self):
        self.register()
        barrier = Barrier(2, timeout=10)

        def submit():
            client = self.app.test_client()
            login = client.get("/login")
            client.post("/login", data={"csrf": self.hidden(login, "csrf"),
                                       "username": "learner", "password": "secure-dummy-pass"})
            ticket = client.get("/markets/AAPL")
            data = {key: self.hidden(ticket, key) for key in ("csrf", "stage", "order_id")}
            barrier.wait()
            return client.post("/markets/AAPL", data={**data, "side": "buy", "units": "40", "confirm": "1"},
                               follow_redirects=True).data

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: submit(), range(2)))
        self.assertEqual(sum(b"Buy filled" in response for response in results), 1)
        self.assertEqual(sum(b"cannot cover" in response for response in results), 1)
        self.assertEqual(self.rows("SELECT cash FROM users"), [(240000,)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_fifo_sale_spans_lots_and_keeps_remaining_basis(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.post("/portfolio/advance", stage="0")
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.post("/portfolio/advance", stage="1")
        sale = self.post("/markets/AAPL", side="sell", units="1.5", **self.order("AAPL"))
        self.assertIn(b"Sell filled", sale.data)
        self.assertIn("−$35.00".encode(), sale.data)
        self.assertIn("−$15.00".encode(), sale.data)
        self.assertIn(b"$9,950.00", sale.data)
        self.assertEqual(self.rows("SELECT units, cost, proceeds FROM spot_lot_matches ORDER BY buy_id"),
                         [(1000, 19000, 17000), (500, 10000, 8500)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)
        self.post("/markets/AAPL", side="sell", units="0.5", **self.order("AAPL"))
        self.assertEqual(self.rows("SELECT SUM(cost), SUM(proceeds) FROM spot_lot_matches"), [(39000, 34000)])
        self.assertEqual(self.rows("SELECT units FROM positions"), [])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_fee_aware_fill_receipt_and_reconciliation(self):
        self.app = create_app({"TESTING": True, "DATABASE": self.path, "SPOT_SCHEDULED_SETTLEMENT": False})
        self.client = self.app.test_client()
        self.register()
        self.assertIn(b"cannot cover", self.post("/markets/VOO", side="buy", units="20", **self.order("VOO")).data)
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        sale_fields = self.order("AAPL")
        self.post("/markets/AAPL", side="sell", units="1", **sale_fields)
        self.post("/markets/AAPL", side="sell", units="1", **sale_fields)
        self.assertEqual(self.rows("SELECT total, fee FROM trades ORDER BY id"), [(19000, 19), (19000, 19)])
        self.assertEqual(self.rows("SELECT cost, proceeds FROM spot_lot_matches"), [(19019, 18981)])
        self.assertEqual(self.rows("SELECT cash FROM users"), [(999962,)])
        receipt = self.client.get("/fills/2")
        self.assertIn(b"Cash journal", receipt.data)
        self.assertIn(b"+$189.81", receipt.data)
        self.assertIn("−$0.38".encode(), receipt.data)
        report = self.client.get("/reports/")
        self.assertIn("−$0.38".encode(), report.data)
        self.assertIn(b"$9,999.62", report.data)
        self.assertIn(b"Practice session summary", report.data)
        fills = self.client.get("/reports/fills.csv")
        self.assertEqual(fills.headers["Content-Disposition"], 'attachment; filename="finos-fills.csv"')
        self.assertEqual(fills.headers["Cache-Control"], "no-store")
        fills_rows = list(csv.DictReader(fills.get_data(as_text=True).splitlines()))
        self.assertEqual([row["fee_usd_cents"] for row in fills_rows], ["19", "19"])
        self.assertEqual([row["quantity_milliunits"] for row in fills_rows], ["1000", "1000"])
        gains_rows = list(csv.DictReader(self.client.get("/reports/realized-gains.csv").get_data(as_text=True).splitlines()))
        self.assertEqual([(row["cost_basis_usd_cents"], row["net_proceeds_usd_cents"], row["realized_pnl_usd_cents"])
                          for row in gains_rows], [("19019", "18981", "-38")])
        ledger_rows = list(csv.DictReader(self.client.get("/reports/cash-ledger.csv").get_data(as_text=True).splitlines()))
        self.assertEqual(sum(int(row["amount_cents"]) for row in ledger_rows), 0)
        self.assertEqual(sum(int(row["amount_cents"]) for row in ledger_rows if row["account"] == "wallet"), 999962)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)
        self.client = self.app.test_client()
        self.register("another")
        self.assertEqual(self.client.get("/fills/2").status_code, 404)
        for key in ("fills", "realized-gains"):
            payload = self.client.get(f"/reports/{key}.csv").get_data(as_text=True)
            self.assertEqual(len(payload.splitlines()), 1)
        other_ledger = self.client.get("/reports/cash-ledger.csv").get_data(as_text=True)
        self.assertNotIn(",fill,", other_ledger)
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get("/reports/fills.csv").status_code, 302)

    def test_scheduled_settlement_releases_once_and_excludes_unsettled_proceeds(self):
        self.app = create_app({"TESTING": True, "DATABASE": self.path, "SPOT_FEE_BPS": 0})
        self.client = self.app.test_client()
        self.register()
        self.post("/markets/VOO", side="buy", units="20", **self.order("VOO"))
        blocked = self.post("/markets/VOO", side="sell", units="20", **self.order("VOO"))
        self.assertIn(b"have not settled", blocked.data)
        self.assertIn(b"Pending", self.client.get("/fills/1").data)
        self.post("/portfolio/advance", stage="0")
        sale = self.post("/markets/VOO", side="sell", units="20", **self.order("VOO"))
        self.assertIn(b"unsettled proceeds", sale.data)
        self.assertIn(b"cannot cover", self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL")).data)
        self.post("/portfolio/advance", stage="1")
        self.post("/portfolio/advance", stage="1")
        self.assertEqual(self.rows("SELECT trade_id, released_session FROM spot_settlement_releases ORDER BY trade_id"),
                         [(1, 1), (2, 2)])
        self.assertIn(b"Buy filled", self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL")).data)
        self.post("/portfolio/advance", stage="2")
        self.post("/markets/AAPL", side="sell", units="1", **self.order("AAPL"))
        saved_ticket = self.order("AAPL")
        self.post("/portfolio/close-session")
        self.post("/portfolio/close-session")
        self.assertEqual(self.rows("SELECT released_session FROM spot_settlement_releases WHERE trade_id = 4"), [(4,)])
        self.assertIn(b"Trading has closed", self.post("/markets/AAPL", side="buy", units="1", **saved_ticket).data)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_watchlist_order_and_movers_are_account_scoped(self):
        self.register()
        self.post("/watchlist/AAPL", action="add", source="ticket")
        self.post("/watchlist/BTC", action="add")
        self.post("/watchlist/AAPL", action="add")
        url = "/markets?view=watchlist"
        initial = self.client.get(url).get_data(as_text=True)
        self.assertEqual(re.findall(r'class="ticker">([^<]+)', initial), ["AAPL", "BTC"])
        self.post("/watchlist/BTC", action="up", view="watchlist")
        ordered = self.client.get(url).get_data(as_text=True)
        self.assertEqual(re.findall(r'class="ticker">([^<]+)', ordered), ["BTC", "AAPL"])
        self.post("/watchlist/AAPL", action="remove", view="watchlist")
        self.assertNotIn(b"Apple", self.client.get(url).data)
        self.post("/portfolio/advance", stage="0")
        sorted_page = self.client.get("/markets?sort=gainers&kind=Crypto").get_data(as_text=True)
        self.assertEqual(re.findall(r'class="ticker">([^<]+)', sorted_page)[0], "INJ")
        self.client = self.app.test_client()
        self.register("other")
        self.assertIn(b"Your watchlist is empty", self.client.get(url).data)

    def test_limit_buy_reserves_and_fills_at_better_stage_quote(self):
        self.register()
        order = self.order("AAPL")
        fields = {"side": "buy", "units": "50", "order_type": "limit", "limit_price": "185", **order}
        self.assertIn(b"Limit order accepted", self.post("/markets/AAPL", **fields).data)
        self.assertIn(b"already submitted", self.post("/markets/AAPL", **fields).data)
        self.assertIn(b"$9,250.00 reserved", self.client.get("/portfolio").data)
        self.assertIn(b"cannot cover", self.post("/markets/AAPL", side="buy", units="4", **self.order("AAPL")).data)
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.rows("SELECT status FROM spot_limits"), [("open",)])
        self.post("/portfolio/advance", stage="1")
        self.post("/portfolio/advance", stage="1")
        self.assertEqual(self.rows("SELECT status, fill_id FROM spot_limits"), [("filled", 1)])
        self.assertEqual(self.rows("SELECT price, total FROM trades"), [(17000, 850000)])
        self.assertIn(b"$1,500.00", self.client.get("/portfolio").data)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_limit_sell_reserves_units_and_cancel_is_owner_scoped(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="2", **self.order("AAPL"))
        fields = {"side": "sell", "units": "2", "order_type": "limit", "limit_price": "999", **self.order("AAPL")}
        self.post("/markets/AAPL", **fields)
        self.assertIn(b"reserved for another order",
                      self.post("/markets/AAPL", side="sell", units="1", **self.order("AAPL")).data)
        owner = self.client
        self.client = self.app.test_client()
        self.register("other")
        self.assertEqual(self.post("/orders/1/cancel").status_code, 404)
        self.client = owner
        self.assertIn(b"reservation was released", self.post("/orders/1/cancel").data)
        self.assertIn(b"Sell filled", self.post("/markets/AAPL", side="sell", units="1", **self.order("AAPL")).data)
        self.post("/markets/AAPL", side="sell", units="1", order_type="limit",
                  limit_price="999", **self.order("AAPL"))
        for stage in ("0", "1", "2"):
            self.post("/portfolio/advance", stage=stage)
        self.post("/portfolio/close-session")
        self.assertEqual(self.rows("SELECT status FROM spot_limits ORDER BY id"), [("cancelled",), ("expired",)])

    def test_amendment_replaces_atomically_and_moves_behind_existing_orders(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", order_type="limit",
                  limit_price="150", **self.order("AAPL"))
        self.post("/markets/BTC", side="buy", units="0.05", order_type="limit",
                  limit_price="60000", **self.order("BTC"))
        failure = self.post("/orders/1/amend", units="1000", limit_price="180")
        self.assertIn(b"cannot cover", failure.data)
        self.assertEqual(self.rows("SELECT status FROM spot_limits WHERE id = 1"), [("open",)])
        done = self.post("/orders/1/amend", units="2", limit_price="180")
        self.assertIn(b"new priority", done.data)
        self.assertIn(b"already has a replacement", self.post("/orders/1/amend", units="2", limit_price="180").data)
        self.assertEqual(self.rows("SELECT status, replaces_id FROM spot_limits ORDER BY id"),
                         [("cancelled", None), ("open", None), ("open", 1)])
        self.post("/portfolio/advance", stage="0")
        self.post("/portfolio/advance", stage="1")
        self.assertEqual(self.rows("SELECT symbol FROM trades ORDER BY id"), [("BTC",), ("AAPL",)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_stop_limit_activates_then_waits_for_a_compatible_quote(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        result = self.post("/markets/AAPL", side="sell", units="1", order_type="stop_limit",
                           stop_price="180", limit_price="180", **self.order("AAPL"))
        self.assertIn(b"Stop order accepted", result.data)
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.rows("SELECT status, triggered_stage FROM spot_limits"), [("open", None)])
        self.post("/portfolio/advance", stage="1")
        self.assertEqual(self.rows("SELECT status, triggered_stage FROM spot_limits"), [("open", 2)])
        self.assertEqual(self.rows("SELECT side FROM trades"), [("buy",)])
        open_orders = self.client.get("/orders?status=open").data
        self.assertIn(b"Stop-limit", open_orders)
        self.assertNotIn(b"Receipt", open_orders)
        self.post("/portfolio/advance", stage="2")
        self.assertEqual(self.rows("SELECT status, triggered_stage FROM spot_limits"), [("filled", 2)])
        self.assertEqual(self.rows("SELECT price FROM trades WHERE side = 'sell'"), [(19000,)])
        filled = self.client.get("/orders?status=filled").data
        self.assertEqual(filled.count(b'href="/fills/'), 2)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_stop_market_handles_gap_prices_and_unaffordable_trigger(self):
        self.register()
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.post("/markets/AAPL", side="sell", units="1", order_type="stop_market",
                  stop_price="180", **self.order("AAPL"))
        self.post("/markets/NVDA", side="buy", units="78", order_type="stop_market",
                  stop_price="125", **self.order("NVDA"))
        self.post("/portfolio/advance", stage="0")
        status = self.client.get("/orders").data
        self.assertIn(b"exceeded available buying power", status)
        self.assertEqual(self.rows("SELECT status FROM spot_limits WHERE symbol = 'NVDA'"), [("expired",)])
        self.post("/portfolio/advance", stage="1")
        self.assertEqual(self.rows("SELECT price FROM trades WHERE side = 'sell'"), [(17000,)])
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)

    def test_depth_ioc_and_fok_consume_only_committed_liquidity(self):
        self.register()
        path = "/markets/AAPL/depth"

        def depth_payload(tif, units):
            page = self.client.get(path)
            return {"tif": tif, "units": units, "side": "buy",
                    **{key: self.hidden(page, key) for key in ("order_key", "stage")}}

        failed = self.post(path, **depth_payload("FOK", "25"))
        self.assertIn(b"No liquidity was consumed", failed.data)
        self.assertEqual(self.rows("SELECT id FROM trades"), [])
        self.assertEqual(self.rows("SELECT cash FROM users"), [(1000000,)])
        self.assertIn(b"Synthetic order book", self.client.get(path).data)

        payload = depth_payload("IOC", "30")
        partial = self.post(path, **payload)
        self.assertIn(b"IOC", partial.data)
        self.assertIn(b"Partial", partial.data)
        self.assertIn(b"Executed levels", partial.data)
        self.post(path, **payload)
        self.assertEqual(self.rows("SELECT status, filled_units FROM spot_depth_orders ORDER BY id"),
                         [("cancelled", 0), ("partial", 24000)])
        self.assertEqual(self.rows("SELECT units, price FROM trades ORDER BY id"),
                         [(4000, 19048), (8000, 19096), (12000, 19144)])
        self.assertIn(b"No liquidity was consumed", self.post(path, **depth_payload("IOC", "1")).data)
        self.assertIn(b"/orders/depth/2", self.client.get("/orders?status=partial").data)
        self.assertEqual(self.app.test_cli_runner().invoke(args=["reconcile"]).exit_code, 0)
        self.post("/portfolio/advance", stage="0")
        self.assertIn(b"Executed levels", self.post(path, **depth_payload("FOK", "1")).data)
        self.client = self.app.test_client()
        self.register("other")
        self.assertEqual(self.client.get("/orders/depth/2").status_code, 404)

    def test_equity_snapshots_record_committed_events_without_duplicate_or_cross_account_data(self):
        self.register()
        payload = {"side": "buy", "units": "1", **self.order("AAPL")}
        self.post("/markets/AAPL", **payload)
        self.post("/markets/AAPL", **payload)
        self.post("/portfolio/advance", stage="0")
        self.post("/portfolio/advance", stage="0")
        self.assertEqual(self.rows(
            "SELECT event, stage, cash, marked_holdings FROM spot_equity_snapshots ORDER BY id",
        ), [("opening", 0, 1000000, 0), ("fill", 0, 981000, 19000), ("advance", 1, 981000, 20000)])
        page = self.client.get("/portfolio").data
        self.assertIn(b"Equity snapshot data", page)
        self.assertIn(b"$10,010.00", page)
        self.client = self.app.test_client()
        self.register("other")
        self.assertNotIn(b"$10,010.00", self.client.get("/portfolio").data)


    def test_tax_exercise_groups_matched_lots_by_holding_period_and_sale_date(self):
        self.register()
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = ON")
            owner = connection.execute("SELECT id FROM users WHERE username = 'learner'").fetchone()[0]
            for key, side, amount, day in (
                ("short-buy", "buy", 1000, "2022-01-10"),
                ("short-sale", "sell", 900, "2022-01-20"),
                ("long-buy", "buy", 1000, "2021-01-01"),
                ("long-sale", "sell", 1500, "2022-02-20"),
            ):
                connection.execute(
                    "INSERT INTO trades (user_id, order_id, symbol, side, units, price, total, executed_at) "
                    "VALUES (?, ?, 'AAPL', ?, 1000, ?, ?, ?)", (owner, key, side, amount, amount, day),
                )
            connection.executemany(
                "INSERT INTO spot_lot_matches (sell_id, buy_id, units, cost, proceeds) VALUES (?, ?, 1000, 1000, ?)",
                [(2, 1, 900), (4, 3, 1500)],
            )
        url = "/reports/tax-exercise"
        rates = dict(short_rate="20", long_rate="10", long_days="365")
        report = self.post(url, **rates)
        self.assertIn(b"Estimated tax $0.50", report.data)
        self.assertIn("−$1.00".encode(), report.data)
        self.assertIn(b"$5.00", report.data)
        self.assertIn(b"Estimated tax $0.00", self.post(url, **rates, end="2022-01-31").data)
        self.assertEqual(self.post(url, **rates, start="2022-03-01", end="2022-01-01").status_code, 422)
        self.assertEqual(self.post(url, **dict(rates, long_rate="101")).status_code, 422)
        self.client = self.app.test_client()
        self.register("other_tax_user")
        self.assertIn(b"Estimated tax $0.00", self.post(url, **rates).data)

if __name__ == "__main__":
    unittest.main()
