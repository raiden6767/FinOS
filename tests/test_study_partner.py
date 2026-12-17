import os
import secrets
import sqlite3
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from finos.db import get_db
from finos.lessons import BY_SLUG
from finos.real_trading import _try_fill_order, quote_freshness, session_status
from tests import test_finos as base
from tests.test_real_world import make_engine


class StudyTests(unittest.TestCase):
    setUp, hidden, post, register, rows, order = (
        getattr(base.FinOSTest, method) for method in ("setUp", "hidden", "post", "register", "rows", "order")
    )

    def test_study_feedback_and_admin_permissions(self):
        self.register()
        page = self.client.get("/learn/study?q=limit+order")
        self.assertIn(b'Market, limit', page.data)
        quiz = BY_SLUG["orders"][8][0]
        result = self.post("/learn/study", topic="orders", answer=str((quiz[2]+1) % len(quiz[1])))
        self.assertIn(b"Review this answer", result.data)
        self.assertEqual(self.rows("SELECT question FROM review_cards"), [("lesson/orders/0",)])
        self.assertFalse(self.rows("SELECT * FROM lesson_progress"))
        self.assertEqual(self.client.get("/admin/lesson/orders").status_code, 403)
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute("UPDATE users SET is_admin=1")
        saved = self.post("/admin/lesson/orders", body="<script>alert(0)</script>", question="Why?", explanation="Fees")
        self.assertIn(b"&lt;script&gt;", saved.data)

    def test_undo_and_stale_undo(self):
        self.register()
        page = self.post("/portfolio/advance", stage="0")
        token = self.hidden(page, "snapshot")
        self.post("/portfolio/undo", snapshot=token)
        self.assertEqual(self.rows("SELECT stage FROM users"), [(0,)])
        self.post("/portfolio/advance", stage="0")
        self.post("/portfolio/undo", snapshot=token)
        self.assertEqual(self.rows("SELECT stage FROM users"), [(1,)])
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        self.assertFalse(self.rows("SELECT * FROM market_undo"))

    def test_delivery_only_when_requested_and_no_undo_after_alert(self):
        self.register()
        with patch.dict(os.environ, FINOS_SMTP_HOST="example.org", FINOS_SMTP_FROM="a@example.org",
                        FINOS_SMTP_TO="b@example.org"), patch("smtplib.SMTP") as smtp:
            self.post("/alerts/delivery", desktop="on", email="on")
            self.post("/alerts", symbol="AAPL", direction="above", price="200.00")
            result = self.post("/portfolio/advance", stage="0")
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()
            self.assertIn(b'data-notice="AAPL above', result.data)
            self.assertFalse(self.rows("SELECT * FROM market_undo"))

    def test_intraday_and_partial_sell(self):
        self.register()
        for tf in ("1m", "5m", "15m"):
            bars = self.client.get("/api/market/AAPL/candles?tf="+tf).get_json()["data"]
            self.assertEqual(len(bars), 60)
            for bar in bars:
                self.assertLessEqual(bar["low"], min(bar["open"], bar["close"]))
                self.assertGreaterEqual(bar["high"], max(bar["open"], bar["close"]))
        self.post("/markets/AAPL", side="buy", units="1", **self.order("AAPL"))
        sold = self.post("/markets/AAPL", side="sell", units="5", partial="yes", **self.order("AAPL"))
        self.assertIn(b"Partial fill", sold.data)
        self.assertEqual(self.rows("SELECT units FROM trades WHERE side='sell'"), [(1000,)])

    def test_scenario_import_and_start(self):
        self.register()
        runner = self.app.test_cli_runner()
        args = ["import-apple-practice", "--permission-note", "Local fixture verification"]
        self.assertIn("147 historical bars", runner.invoke(args=args).output)
        self.assertIn("already loaded", runner.invoke(args=args).output)
        cards = self.client.get("/real-labs/scenarios")
        for start in ("2015-06-01", "2016-04-01"):
            self.assertIn(b"Start replay workspace at "+start.encode(), cards.data)
            page = self.post("/replay", instrument_id="1", start_date=start)
            self.assertIn(b"Buy-and-hold benchmark", page.data)

    def test_calendar_and_freshness(self):
        self.assertTrue(quote_freshness({})["stale"])
        self.assertTrue(quote_freshness({"as_of":"2099-01-01"})["stale"])
        for day, status in ((3, "open"), (4, "closed")):
            now = datetime(2025, 7, day, 15, tzinfo=timezone.utc)
            self.assertIn(status, session_status({"exchange":"NYQ"}, {}, now))

    def test_duplicate_fill_and_unowned_sell(self):
        self.register()
        engine = make_engine()
        self.app.config["MARKET_DATA_ENGINE"] = engine
        for side in ("sell", "buy"):
            self.post("/real-trading/order", symbol="AAPL", asset_class="stock", side=side,
                      order_type="market", units="1", order_key=secrets.token_hex(16))
        self.assertEqual(self.rows("SELECT side FROM real_orders"), [("buy",)])
        with self.app.app_context():
            connection = get_db()
            order = connection.execute("SELECT * FROM real_orders").fetchone()
            quote = engine.quote("AAPL", "stock")
            with self.assertRaisesRegex(ValueError, "no longer open"):
                _try_fill_order(connection, order["user_id"], engine, order, quote)
            quote["data"]["currency"] = "EUR"
            with self.assertRaisesRegex(ValueError, "currency changed"):
                _try_fill_order(connection, order["user_id"], engine, order, quote)
        self.assertEqual(self.rows("SELECT count(*) FROM real_fills"), [(1,)])
