"""Acceptance tests for instrument identity, provider routing, budgets and data integrity."""

import json
import os
import unittest
from unittest.mock import patch

from finos import instruments
from finos.market_data.engine import MarketDataEngine
from finos.market_data.base import MarketDataUnavailable
from tests import test_finos as base
from tests.test_market_data import StubProvider


class RecordingProvider(StubProvider):
    def __init__(self, name, **kwargs):
        super().__init__(name, **kwargs)
        self.symbols = []

    def quote(self, symbol, asset_class=None, currency=None):
        self.symbols.append(symbol)
        return super().quote(symbol, asset_class, currency)


class MalformedProvider(StubProvider):
    def quote(self, symbol, asset_class=None, currency=None):
        self.quote_calls += 1
        return self.result({"symbol": symbol, "price": "not-a-number", "currency": "USD"},
                           currency="USD", market_status="delayed", delayed=True)


class MarketAccuracyTests(unittest.TestCase):
    setUp, hidden, post, register, rows = (
        base.FinOSTest.__dict__[name]
        for name in ("setUp", "hidden", "post", "register", "rows")
    )

    def test_ac20_canonical_instrument_identity_and_provider_mappings(self):
        apple = instruments.resolve("AAPL")
        self.assertEqual(apple["name"], "Apple Inc.")
        self.assertEqual(apple["exchange"], "NASDAQ")
        self.assertEqual(apple["currency"], "USD")
        self.assertEqual(apple["country"], "United States")
        for symbol, name in (
            ("RELIANCE", "Reliance Industries Limited"),
            ("TCS", "Tata Consultancy Services Limited"),
            ("INFY", "Infosys Limited"),
            ("HDFCBANK", "HDFC Bank Limited"),
        ):
            identity = instruments.resolve(symbol)
            self.assertEqual(identity["name"], name)
            self.assertEqual(identity["exchange"], "NSE")
            self.assertEqual(identity["currency"], "INR")
            self.assertEqual(identity["country"], "India")
            self.assertEqual(instruments.provider_symbol(symbol, "yahoo")[0], f"{symbol}.NS")
            # US ticker without exchange suffix is not silently treated as an ADR.
            self.assertNotEqual(instruments.provider_symbol(symbol, "twelve_data")[0], symbol)
        self.assertEqual(instruments.provider_symbol("RELIANCE.NS", "yahoo")[0], "RELIANCE.NS")
        self.assertEqual(instruments.provider_symbol("AAPL", "yahoo")[0], "AAPL")
        unknown = instruments.identity_metadata("ZZZZ")
        self.assertEqual(unknown["status"], "unverified")
        self.assertEqual(instruments.resolve("RELIANCE")["symbol"], "RELIANCE")
        # Registry is persisted by app startup.
        connection = self.rows("SELECT internal_id,name,exchange,currency,provider_symbols FROM instrument_identities WHERE symbol='RELIANCE'")
        self.assertEqual(connection[0][0], "IN:NSE:RELIANCE")
        self.assertEqual(connection[0][1], "Reliance Industries Limited")
        self.assertEqual(connection[0][2], "NSE")
        self.assertEqual(connection[0][3], "INR")
        self.assertEqual(json.loads(connection[0][4])["yahoo"], "RELIANCE.NS")

    def test_engine_uses_provider_symbol_and_attaches_identity(self):
        yahoo = RecordingProvider("yahoo", price=2500.0, currency="INR")
        engine = MarketDataEngine(providers={"yahoo": yahoo}, persist_health=False)
        result = engine.quote("RELIANCE")
        self.assertEqual(yahoo.symbols, ["RELIANCE.NS"])
        self.assertEqual(result["meta"]["provider_symbol"], "RELIANCE.NS")
        self.assertEqual(result["meta"]["identity"]["official_name"], "Reliance Industries Limited")
        self.assertEqual(result["meta"]["identity"]["exchange"], "NSE")
        self.assertEqual(result["meta"]["identity"]["currency"], "INR")
        self.assertEqual(result["meta"]["data_mode"], "recent_external_realtime")
        self.assertEqual(result["meta"]["requested_symbol"], "RELIANCE")

    def test_ac21_provider_quota_and_budget_degrades_gracefully(self):
        first = StubProvider("twelve_data", price=100.0)
        second = StubProvider("finnhub", price=101.0)
        env = {"FINOS_PROVIDER_TWELVE_DATA_DAILY_BUDGET": "1"}
        with patch.dict(os.environ, env):
            engine = MarketDataEngine(providers={"twelve_data": first, "finnhub": second}, persist_health=False)
            self.assertEqual(engine.quote("AAPL")["meta"]["provider"], "twelve_data")
            engine.clear_cache()
            second_result = engine.quote("AAPL")
            self.assertEqual(second_result["meta"]["provider"], "finnhub")
            self.assertIn("twelve_data", second_result["meta"]["attempted_providers"])
            self.assertIn("budget", json.dumps(engine.health()).lower())
            self.assertEqual(first.quote_calls, 1)
            statuses = {row["name"]: row for row in engine.provider_statuses()}
            self.assertEqual(statuses["twelve_data"]["usage"]["daily_budget"], 1)
            self.assertEqual(statuses["twelve_data"]["usage"]["budget_denied_today"], 1)
            engine.clear_cache()
            with self.assertRaises(MarketDataUnavailable) as caught:
                engine.quote("AAPL", provider="twelve_data")
            self.assertIn("budget", caught.exception.attempts[0]["error"])

    def test_ac22_malformed_provider_data_is_rejected(self):
        bad = MalformedProvider("twelve_data")
        good = StubProvider("finnhub", price=222.0)
        engine = MarketDataEngine(providers={"twelve_data": bad, "finnhub": good}, persist_health=False)
        result = engine.quote("AAPL")
        self.assertEqual(result["meta"]["provider"], "finnhub")
        self.assertEqual(result["data"]["price"], 222.0)
        self.assertIn("twelve_data", result["meta"]["attempted_providers"])
        # Malformed OHLC bars are also rejected and never returned as valid history.
        broken = StubProvider("twelve_data", bars=[
            {"date": "2024-01-02", "open": 100.0, "high": 90.0, "low": 80.0, "close": 95.0, "volume": 1}
        ])
        engine2 = MarketDataEngine(providers={"twelve_data": broken}, persist_health=False)
        with self.assertRaises(MarketDataUnavailable):
            engine2.history("AAPL", "2024-01-01", "2024-01-05", asset_class="stock")

    def test_ac23_unavailable_external_data_never_fabricated(self):
        failing = MarketDataEngine(providers={"twelve_data": StubProvider("twelve_data", fail_quote=True)},
                                   persist_health=False)
        with self.assertRaises(MarketDataUnavailable):
            failing.quote("AAPL")
        self.register()
        self.app.config["MARKET_DATA_ENGINE"] = failing
        from flask import g
        from finos import ai_market_tools

        with self.app.test_request_context("/"):
            from finos.db import get_db

            g.user = get_db().execute("SELECT * FROM users WHERE username='learner'").fetchone()
            tool = ai_market_tools.execute_tool("get_quote", {"symbol": "AAPL", "asset_class": "stock"})
        self.assertFalse(tool["ok"])
        self.assertFalse(tool["is_synthetic"])
        self.assertNotIn("price", json.dumps(tool))
        api = self.client.get("/api/market-data/quote?symbol=AAPL&asset_class=stock")
        self.assertEqual(api.status_code, 503)
        self.assertFalse(api.get_json()["error"].get("is_synthetic", False))

    def test_ac24_identical_requests_reuse_cache_and_record_usage(self):
        provider = StubProvider("finnhub", price=150.0)
        engine = MarketDataEngine(providers={"finnhub": provider}, persist_health=False)
        first = engine.quote("AAPL")
        second = engine.quote("AAPL")
        self.assertFalse(first["meta"]["cached"])
        self.assertTrue(second["meta"]["cached"])
        self.assertEqual(provider.quote_calls, 1)
        health = engine.health()
        self.assertGreaterEqual(health["cache"]["hits"], 1)
        self.assertGreater(health["cache"]["hit_rate"], 0)
        statuses = {row["name"]: row for row in health["providers"]}
        self.assertEqual(statuses["finnhub"]["usage"]["requests_today"], 1)
        self.assertEqual(statuses["finnhub"]["usage"]["cache_hits_today"], 1)
        self.assertGreaterEqual(statuses["finnhub"]["usage"]["cache_hit_rate"], 0.5)

    def test_real_provider_health_snapshot_is_redacted(self):
        self.register()
        self.post("/settings", action="ai", tutor_key="sk-not-a-market-key")
        page = self.client.get("/market-data/providers")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Cache and budget summary", page.data)
        self.assertIn(b"Usage / cache", page.data)
        self.assertNotIn(b"sk-not-a-market-key", page.data)
        health = self.client.get("/api/market-data/health").get_json()
        self.assertIn("budgets", health)
        self.assertIn("fallback", health)
        self.assertNotIn("sk-", json.dumps(health))

    def test_identity_corrections_visible_in_market_pages(self):
        self.register()
        page = self.client.get("/markets/AAPL").get_data(as_text=True)
        self.assertIn("Apple Inc.", page)
        india = self.client.get("/markets/RELIANCE").get_data(as_text=True)
        self.assertIn("Reliance Industries Limited", india)


if __name__ == "__main__":
    unittest.main()
