import io
import json
import math
import secrets
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from finos import tutor
from finos.ai_market_tools import TOOL_SPECS, execute_tool
from finos.backtest import segment
from finos.db import get_db
from finos.market_data import MarketDataEngine
from finos.market_data.providers.base import Provider
from finos.real_core import amount_minor, fee_minor, legacy_bars, price_micro
from finos.real_labs import strategy_signals
from finos.scenarios import SCENARIOS, events_visible, scenario_cards
from tests import test_finos as base


class UniversalProvider(Provider):
    label = "Universal test provider"
    capabilities = ("quote", "history", "financials", "news", "dividends", "splits",
                    "order_book", "search", "convert", "macro")
    attribution = "Test provider attribution"
    license_note = "Test provider terms"
    rate_limit = (10000, 1.0)

    def __init__(self, name="yahoo", *, stale=False, fail=False):
        super().__init__(rate_limit_enabled=False)
        self.name = name
        self.stale = stale
        self.fail = fail
        self.prices = {}
        self.as_of_override = None

    def result(self, data, **fields):
        return super().result(data, **fields)

    def probe(self):
        return self.result({"ok": True}, market_status="realtime", currency="USD")

    def quote(self, symbol, asset_class=None, currency=None):
        if self.fail:
            raise ValueError("provider unavailable")
        symbol = str(symbol).upper()
        price = self.prices.get(symbol)
        if price is None:
            if symbol.startswith("BTC"):
                price = 40000.0
            elif symbol.startswith("^"):
                price = 24000.0
            elif symbol.endswith(".PA"):
                price = 50.0
            else:
                price = 100.0
        quote_currency = "EUR" if symbol.endswith(".PA") else "INR" if symbol.endswith(".NS") else "USD"
        stamp = "2020-01-01T00:00:00+00:00" if self.stale else (self.as_of_override or datetime.now(timezone.utc).replace(microsecond=0).isoformat())
        return self.result({
            "symbol": symbol, "name": "Sample Indian Fund" if symbol.isdigit() else f"Test {symbol}",
            "price": price, "currency": currency or quote_currency,
            "open": price, "high": price * 1.01, "low": price * 0.99, "previous_close": price,
            "change": 0.0, "change_percent": 0.0, "volume": 1000000, "bid": price * 0.999, "ask": price * 1.001,
            "timestamp": stamp, "market_cap": price * 10_000_000, "shares_outstanding": 10_000_000,
            "sector": "Technology", "industry": "Software", "country": "US",
        }, currency=currency or quote_currency, as_of=stamp, realtime=not self.stale, delayed=self.stale,
            market_status="realtime" if not self.stale else "delayed")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        if self.fail:
            raise ValueError("provider unavailable")
        start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
        if end_day < start_day:
            raise ValueError("bad range")
        base_price = 40000.0 if infer_crypto(symbol, asset_class) else 100.0
        if str(symbol).upper() == "SPY" or str(symbol).upper() == "TLT":
            base_price = 100.0
        bars = []
        day = start_day
        index = 0
        while day <= end_day:
            if day.weekday() < 5:
                wave = 1 + 0.0015 * index + 0.03 * math.sin(index / 7)
                close = round(base_price * wave, 4)
                opening = round(close * 0.998, 4)
                bars.append({"date": day.isoformat(), "open": opening, "high": round(close * 1.01, 4),
                             "low": round(close * 0.99, 4), "close": close, "volume": 1_000_000})
                index += 1
            day += timedelta(days=1)
        if not bars:
            bars.append({"date": start, "open": base_price, "high": base_price, "low": base_price,
                         "close": base_price, "volume": 1_000_000})
        return self.result(bars, currency="INR" if str(symbol).endswith(".NS") else "USD",
                           as_of=bars[-1]["date"], market_status="historical", adjusted=adjusted)

    def financials(self, symbol, statement="income", period="annual"):
        if statement == "income":
            items = {"Total Revenue": 1000.0, "Net Income": 100.0, "Gross Profit": 400.0,
                     "OperatingIncomeLoss": 150.0, "EarningsPerShareDiluted": 2.0}
        elif statement == "balance":
            items = {"Total Assets": 5000.0, "Total Liabilities Net Minority Interest": 2000.0,
                     "Stockholders Equity": 3000.0, "AssetsCurrent": 2000.0, "LiabilitiesCurrent": 1000.0,
                     "LongTermDebtNoncurrent": 1000.0}
        else:
            items = {"Operating Cash Flow": 180.0, "Capital Expenditure": -30.0,
                     "PaymentsToAcquirePropertyPlantAndEquipment": 30.0}
        return self.result({"symbol": symbol, "name": f"Test {symbol}", "statement": statement, "period": period,
                            "currency": "USD", "statements": [{"date": "2023-12-31", "items": items}]},
                           currency="USD", market_status="historical", as_of="2023-12-31")

    def dividends(self, symbol):
        return self.result([{"date": "2023-11-01", "amount": 0.5, "currency": "USD"},
                            {"date": "2024-02-01", "amount": 0.55, "currency": "USD"}],
                           currency="USD", as_of="2024-02-01", market_status="historical", adjusted=False)

    def splits(self, symbol):
        return self.result([{"date": "2020-08-31", "ratio": 4.0, "numerator": 4.0, "denominator": 1.0}],
                           currency=None, as_of="2020-08-31", market_status="historical", adjusted=False)

    def news(self, symbol=None, limit=10):
        return self.result([
            {"title": "Company reports quarterly earnings", "url": "https://example.invalid/a", "source": "Test Wire",
             "published_at": "2024-01-03T10:00:00+00:00", "summary": "Results released.", "symbols": [symbol] if symbol else []},
            {"title": "Central bank discusses rates and inflation", "url": "https://example.invalid/b", "source": "Test Wire",
             "published_at": "2024-01-02T10:00:00+00:00", "summary": "Policy meeting.", "symbols": []},
        ][:limit], market_status="delayed", as_of="2024-01-03T10:00:00+00:00", currency=None)

    def order_book(self, symbol, limit=20):
        price = 40000.0
        return self.result({"symbol": "BTCUSDT", "bids": [[price - 10, 5.0], [price - 20, 10.0]],
                            "asks": [[price + 10, 5.0], [price + 20, 10.0]]},
                           currency="USD", as_of=datetime.now(timezone.utc).isoformat(),
                           realtime=True, market_status="realtime")

    def search(self, query):
        return self.result([{"symbol": "120503", "name": "Sample Indian Fund", "exchange": "AMFI",
                             "asset_class": "mutual_fund", "currency": "INR"}],
                           currency="INR", market_status="reference")

    def convert(self, amount, base, quote, date=None):
        base, quote = str(base).upper(), str(quote).upper()
        rate = 1.0
        if base == "USD" and quote == "EUR":
            rate = 0.9
        elif base == "EUR" and quote == "USD":
            rate = 1 / 0.9
        elif base == "USD" and quote == "INR":
            rate = 83.0
        elif base == "INR" and quote == "USD":
            rate = 1 / 83.0
        return self.result({"amount": float(amount), "base": base, "quote": quote, "rate": rate,
                            "converted": float(amount) * rate, "date": date or "2024-06-01"},
                           currency=quote, as_of=date or "2024-06-01", market_status="eod")

    def macro(self, *args, **kwargs):
        kind = self.name
        if kind == "fred":
            series_id = args[0] if args else kwargs.get("series_id", "CPIAUCSL")
            values = [("2020-01-01", 258.0), ("2021-01-01", 264.0), ("2022-01-01", 281.0), ("2023-01-01", 304.0)]
            return self.result({"series_id": series_id, "observations": [
                {"date": day, "value": value, "status": day} for day, value in values
            ]}, currency="USD", as_of="2023-01-01", market_status="eod")
        if kind == "world_bank":
            indicator = args[0] if args else kwargs.get("indicator")
            return self.result({"series_id": indicator, "observations": [
                {"date": "2022", "value": 8.0, "country": "United States"}]},
                currency=None, as_of="2022", market_status="eod")
        if kind == "treasury":
            dataset = args[0] if args else kwargs.get("dataset", "debt_to_penny")
            return self.result({"series_id": dataset, "observations": [
                {"record_date": "2024-02-29", "total_debt": "34000000000000", "avg_interest_rate_amt": "3.2"}]},
                currency="USD", as_of="2024-02-29", market_status="eod")
        if kind == "defillama":
            return self.result({"protocols": [{"name": "Aave", "tvl_usd": 1000}]}, currency="USD", market_status="delayed")
        return self.result({"series_id": "fear_greed", "latest": {"date": "2024-01-01", "value": 55.0},
                            "observations": [{"date": "2024-01-01", "value": 55.0}]}, currency=None, market_status="daily")


def infer_crypto(symbol, asset_class):
    return str(symbol).upper().startswith("BTC") or (asset_class == "crypto")


def make_engine(yahoo=None, binance=None, **overrides):
    yahoo = yahoo or UniversalProvider("yahoo")
    binance = binance or UniversalProvider("binance")
    providers = {
        "yahoo": yahoo, "binance": binance, "frankfurter": UniversalProvider("frankfurter"),
        "fred": UniversalProvider("fred"), "world_bank": UniversalProvider("world_bank"),
        "treasury": UniversalProvider("treasury"), "mfapi": UniversalProvider("mfapi"),
    }
    providers.update(overrides)
    return MarketDataEngine(providers=providers, persist_health=False)


class RealWorldTests(base.FinOSTest):
    def setUp(self):
        super().setUp()
        self.yahoo = UniversalProvider("yahoo")
        self.binance = UniversalProvider("binance")
        self.engine = make_engine(self.yahoo, self.binance)
        self.app.config["MARKET_DATA_ENGINE"] = self.engine

    def test_real_trading_market_limit_orderbook_currency_and_isolation(self):
        self.register()
        page = self.client.get("/real-trading")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Real-market paper trading", page.data)
        self.assertIn(b"Simulated fills", page.data)
        self.assertEqual(self.rows("SELECT currency, cash_minor FROM real_wallets"), [("USD", 1_000_000)])
        quote_page = self.client.get("/real-trading?fetch=quote&symbol=AAPL&asset_class=stock")
        self.assertIn(b"yahoo", quote_page.data)
        self.assertIn(b"Test AAPL", quote_page.data)
        self.assertIn(b"real-time", quote_page.data)
        key = secrets.token_hex(16)
        response = self.post("/real-trading/order", symbol="AAPL", asset_class="stock", side="buy",
                             order_type="market", units="1", order_key=key)
        self.assertIn("Paper buy filled", response.get_data(as_text=True))
        fill = self.rows("SELECT units_milliunits, price_micro, fee_minor, currency FROM real_fills")[0]
        self.assertEqual(fill[0], 1000)
        self.assertEqual(fill[3], "USD")
        meta = json.loads(self.rows("SELECT meta_json FROM real_fills")[0][0])
        self.assertEqual(meta["fill_model"], "sourced_quote")
        self.assertEqual(meta["quote"]["provider"], "yahoo")
        self.assertIn("not an actual exchange execution", meta["assumptions"]["disclaimer"])
        self.assertEqual(self.rows("SELECT cash_minor FROM real_wallets WHERE currency='USD'")[0][0],
                         1_000_000 - amount_minor(fill[1], 1000) - fill[2])
        # sell half; realized P&L is recorded
        self.post("/real-trading/order", symbol="AAPL", asset_class="stock", side="sell",
                  order_type="market", units="0.5", order_key=secrets.token_hex(16))
        self.assertEqual(self.rows("SELECT units_milliunits FROM real_positions WHERE symbol='AAPL'")[0][0], 500)
        self.assertIsNotNone(self.rows("SELECT realized_pnl_minor FROM real_fills ORDER BY id DESC LIMIT 1")[0][0])
        # open limit order, then price falls and check fills at capped limit/slippage
        self.yahoo.prices["AAPL"] = 100.0
        self.post("/real-trading/order", symbol="AAPL", asset_class="stock", side="buy",
                  order_type="limit", units="1", limit_price="50", order_key=secrets.token_hex(16))
        status = self.rows("SELECT status FROM real_orders ORDER BY id DESC LIMIT 1")[0][0]
        self.assertEqual(status, "open")
        self.yahoo.prices["AAPL"] = 45.0
        self.engine.clear_cache()
        check = self.post("/real-trading/orders/check")
        self.assertIn("filled", check.get_data(as_text=True).lower())
        limit_fill = self.rows("SELECT o.status, f.price_micro FROM real_orders o JOIN real_fills f ON f.order_id=o.id ORDER BY f.id DESC LIMIT 1")[0]
        self.assertEqual(limit_fill[0], "filled")
        self.assertLessEqual(limit_fill[1], 50_000_000)
        # crypto market order uses sourced order book when available
        self.post("/real-trading/order", symbol="BTC", asset_class="crypto", side="buy", order_type="market",
                  units="0.1", order_key=secrets.token_hex(16))
        crypto_meta = json.loads(self.rows("SELECT meta_json FROM real_fills ORDER BY id DESC LIMIT 1")[0][0])
        self.assertEqual(crypto_meta["fill_model"], "sourced_order_book")
        self.assertEqual(crypto_meta["assumptions"]["order_book_source"]["provider"], "binance")
        # multi-currency purchase auto-converts virtual USD to EUR
        self.post("/real-trading/order", symbol="AIR.PA", asset_class="stock", side="buy", order_type="market",
                  units="1", order_key=secrets.token_hex(16))
        position = self.rows("SELECT symbol, currency, units_milliunits FROM real_positions WHERE symbol='AIR.PA'")[0]
        self.assertEqual(position, ("AIR.PA", "EUR", 1000))
        fx_meta = json.loads(self.rows("SELECT meta_json FROM real_fills ORDER BY id DESC LIMIT 1")[0][0])
        self.assertEqual(fx_meta["assumptions"]["currency_conversion"]["source"]["provider"], "frankfurter")
        # convert wallet currency through route
        self.post("/real-trading/convert", from_currency="USD", to_currency="EUR", amount="100")
        self.assertEqual(self.rows("SELECT currency FROM real_wallets ORDER BY currency"), [("EUR",), ("USD",)])
        # account isolation
        self.post("/logout")
        self.register("other")
        self.assertEqual(self.client.get("/real-trading").status_code, 200)
        self.assertEqual(self.rows("SELECT user_id, COUNT(*) FROM real_positions GROUP BY user_id ORDER BY user_id"),
                         [(1, 3)])
        # stale quote rejection
        orders_before = self.rows("SELECT COUNT(*) FROM real_orders")[0][0]
        self.post("/logout")
        self.register("thirdeye")
        stale_engine = make_engine(UniversalProvider("yahoo", stale=True), UniversalProvider("binance"))
        self.app.config["MARKET_DATA_ENGINE"] = stale_engine
        result = self.post("/real-trading/order", symbol="AAPL", asset_class="stock", side="buy",
                           order_type="market", units="1", order_key=secrets.token_hex(16))
        self.assertIn("stale", result.get_data(as_text=True).lower())
        self.assertEqual(self.rows("SELECT COUNT(*) FROM real_orders")[0][0], orders_before)

    def test_real_lessons_labs_macro_fundamentals_portfolio_india(self):
        self.register()
        args = "start=2024-01-01&end=2024-06-30"
        for path in ["/real-labs/lessons", "/real-labs/strategies", "/real-labs/macro",
                     "/real-labs/fundamentals", "/real-labs/portfolio", "/real-labs/exercises",
                     "/real-labs/india", "/real-labs/scenarios"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        for slug in ["market-cap", "volatility", "inflation", "compound-interest", "valuation",
                     "dividends", "fx", "corrections", "diversification", "bonds", "mutual-funds", "news-events"]:
            self.assertEqual(self.client.get(f"/real-labs/lessons/{slug}").status_code, 200, slug)
        checks = {
            "market-cap": f"run=1&symbol=AAPL&compare=MSFT",
            "volatility": f"run=1&symbol=AAPL&compare=BTC-USD&{args}",
            "inflation": "run=1&macro_kind=fred&series=CPIAUCSL&amount=100&start=2020-01-01&end=2023-12-31",
            "compound-interest": f"run=1&symbol=SPY&initial=1000&{args}",
            "valuation": "run=1&symbol=AAPL&growth=5&discount=10",
            "dividends": "run=1&symbol=KO",
            "fx": f"run=1&pair=USD/EUR&amount=100&run_convert=1&{args}",
            "corrections": f"run=1&symbol=SPY&{args}",
            "diversification": f"run=1&first=SPY&second=TLT&weight=60&{args}",
            "bonds": "run=1&source=treasury&rate_change=100&duration=5&face=1000",
            "mutual-funds": f"run=1&scheme=120503&sip=5000&{args}",
            "news-events": "run=1&symbol=AAPL&limit=2",
        }
        for slug, query in checks.items():
            response = self.client.get(f"/real-labs/lessons/{slug}?{query}")
            self.assertEqual(response.status_code, 200, slug)
            self.assertIn(b"Primary source", response.data, slug)
            self.assertNotIn(b"Traceback", response.data, slug)
        macro = self.client.get("/real-labs/macro?run=1&rate_change=100&inflation_change=1&growth_change=0.5")
        self.assertEqual(macro.status_code, 200)
        self.assertIn(b"Measured historical observations", macro.data)
        self.assertIn(b"Hypothetical modeled scenario", macro.data)
        fundamentals = self.client.get("/real-labs/fundamentals?run=1&symbol=AAPL&compare=MSFT")
        self.assertEqual(fundamentals.status_code, 200)
        self.assertIn(b"Company fundamental analysis", fundamentals.data)
        self.assertIn(b"DCF sensitivity", fundamentals.data)
        portfolio = self.client.get(
            "/real-labs/portfolio?run=1&symbol1=SPY&weight1=60&symbol2=TLT&weight2=40"
            f"&benchmark=SPY&rebalance_every=21&{args}")
        self.assertEqual(portfolio.status_code, 200)
        self.assertIn(b"Risk contribution", portfolio.data)
        self.assertIn(b"Seeded Monte Carlo", portfolio.data)
        india = self.client.get(
            "/real-labs/india?run=1&symbols=^NSEI,RELIANCE.NS&scheme=120503&sip=5000"
            f"&{args}&amount=100&base=USD&quote=INR&session_date=2024-06-05&session_time=10:00")
        self.assertEqual(india.status_code, 200)
        self.assertIn(b"Indian financial markets laboratory", india.data)
        self.assertIn(b"Scheduled open session", india.data)
        self.assertIn(b"Sample Indian Fund", india.data)
        closed = self.client.get("/real-labs/india?run=1&scheme=120503&session_date=2024-06-01&session_time=10:00&start=2024-01-01&end=2024-06-30")
        self.assertIn(b"Scheduled closed session", closed.data)

    def test_real_strategies_metrics_and_lookahead_safety(self):
        self.register()
        base = "run=1&symbol=AAPL&start=2024-01-01&end=2024-06-30&asset_class=stock"
        for strategy in ("buy_hold", "sma_crossover", "rsi", "macd", "bollinger", "momentum",
                         "mean_reversion", "dca", "grid", "rebalance", "rules"):
            extra = ("&second=SPY&weight=60&cadence=21&installment=100&budget=10&rungs=4"
                     "&entry_indicator=sma_gap&entry_operator=gte&entry_threshold=0"
                     "&exit_indicator=sma_gap&exit_operator=lte&exit_threshold=-1&allocation=60&stop=5")
            response = self.client.get(f"/real-labs/strategies?{base}&strategy={strategy}{extra}")
            self.assertEqual(response.status_code, 200, strategy)
            self.assertIn(b"Training period", response.data, strategy)
            self.assertIn(b"Holdout period", response.data, strategy)
            self.assertIn(b"CAGR", response.data, strategy)
            self.assertNotIn(b"Traceback", response.data, strategy)
        bars = legacy_bars(self.engine.history("AAPL", "2024-01-01", "2024-06-30"))
        signals = strategy_signals(bars, "sma_crossover", {"fast": 5, "slow": 20})
        self.assertIsNone(signals[0])
        self.assertIsNone(signals[18])
        self.assertIsNotNone(signals[19])
        # A signal computed from bar i must execute at bar i+1 open via segment().
        result = segment(bars, signals, 20, len(bars), 252)
        for trade in result["trades"]:
            index = next(i for i, bar in enumerate(bars) if bar["trade_date"] == trade["date"])
            self.assertGreater(index, 0)
            self.assertIsNotNone(signals[index - 1])
        short = self.client.get("/real-labs/strategies?run=1&symbol=AAPL&start=2024-01-01&end=2024-01-10&strategy=rsi")
        self.assertIn(b"At least 40 daily bars", short.data)

    def test_dynamic_exercises_freeze_sources_and_isolate_users(self):
        self.register()
        response = self.post("/real-labs/exercises/generate", kind="percent_change", symbol="AAPL",
                             start="2024-01-01", end="2024-02-29")
        row = get_db_row(self.path, "SELECT id, answer, payload_json, source_json FROM market_exercises")
        self.assertIsNotNone(row)
        exercise_id = row[0]
        self.assertIn(f"/real-labs/exercises/{exercise_id}", response.request.path)
        expected = (legacy_bars(self.engine.history("AAPL", "2024-01-01", "2024-02-29"))[-1]["close_cents"] /
                    legacy_bars(self.engine.history("AAPL", "2024-01-01", "2024-02-29"))[0]["close_cents"] - 1) * 100
        self.assertAlmostEqual(float(row[1]), expected, places=3)
        self.assertIn("provider", json.loads(row[3]))
        correct = self.post(f"/real-labs/exercises/{exercise_id}", answer=f"{expected:.2f}")
        self.assertIn(b"Correct", correct.data)
        wrong = self.post(f"/real-labs/exercises/{exercise_id}", answer="999")
        self.assertIn(b"Not quite", wrong.data)
        # Change market data after freezing: stored exercise and answer remain reproducible.
        self.yahoo.prices["AAPL"] = 999.0
        page_again = self.client.get(f"/real-labs/exercises/{exercise_id}")
        self.assertIn(str(row[1])[:6].encode() if False else b"Frozen source observations", page_again.data)
        check = self.post(f"/real-labs/exercises/{exercise_id}", answer=f"{float(row[1]):.2f}")
        self.assertIn(b"Correct", check.data)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM market_exercise_attempts")[0][0], 3)
        # Another account cannot see or submit this exercise.
        self.post("/logout")
        self.register("second")
        self.assertEqual(self.client.get(f"/real-labs/exercises/{exercise_id}").status_code, 404)
        # Order book generated exercise uses frozen levels and choices-free numeric answer.
        self.post("/real-labs/exercises/generate", kind="orderbook", symbol="BTC")
        row2 = get_db_row(self.path, "SELECT kind, answer, payload_json FROM market_exercises ORDER BY id DESC LIMIT 1")
        self.assertEqual(row2[0], "orderbook")
        self.assertIn("best_ask", row2[2])
        self.assertGreater(float(row2[1]), 0)

    def test_scenarios_replay_benchmark_events_and_no_lookahead(self):
        self.register()
        page = self.client.get("/real-labs/scenarios")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"2008 global financial crisis", page.data)
        self.assertIn(b"Locked", page.data)
        # Seed the AAPL earnings scenario data directly with proper identity/batches/bars.
        with self.app.app_context():
            connection = get_db()
            with connection:
                batch = connection.execute(
                    "INSERT INTO import_batches (source_url, retrieved_on, permission_note, sha256, row_count) "
                    "VALUES ('https://example.invalid/id', '2020-08-15', 'test', 'idhash', 1)").lastrowid
                instrument = connection.execute(
                    "INSERT INTO instruments (symbol, name, venue, currency, asset_class, batch_id) "
                    "VALUES ('AAPL', 'Apple Inc.', 'XNAS', 'USD', 'equity', ?)", (batch,)).lastrowid
                historical_batch = connection.execute(
                    "INSERT INTO historical_batches (source_url, permission_note, retrieved_on, sha256, row_count, "
                    "provider, adjusted, currency, source_attribution) VALUES "
                    "('https://example.invalid/h', 'test history', '2020-08-15', 'histhash', 12, 'yahoo', 0, 'USD', 'test attribution')"
                ).lastrowid
                day = date(2020, 7, 20)
                count = 0
                while day <= date(2020, 8, 10):
                    if day.weekday() < 5:
                        price = 9500 + count * 100
                        connection.execute(
                            "INSERT INTO historical_daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (instrument, day.isoformat(), price, price + 100, price - 100, price + 50, 1_000_000, historical_batch))
                        count += 1
                    day += timedelta(days=1)
            cards = scenario_cards(connection)
            aapl = next(card for card in cards if card["slug"] == "aapl-earnings-announcement-2020")
            self.assertTrue(aapl["enabled"])
            self.assertEqual(aapl["primary_instrument_id"], instrument)
            before = events_visible("2020-07-29", "2020-07-20")
            after = events_visible("2020-07-30", "2020-07-20")
            self.assertFalse(any("4-for-1 split" in event["title"] for event in before))
            self.assertTrue(any("4-for-1 split" in event["title"] for event in after))
        enabled_page = self.client.get("/real-labs/scenarios")
        self.assertIn(b"Start replay workspace at 2020-07-20", enabled_page.data)
        # Create the workspace through the existing replay route with scenario start date.
        created = self.post("/replay", instrument_id=str(instrument), start_date="2020-07-20")
        self.assertIn(b"Buy-and-hold benchmark", created.data)
        self.assertNotIn(b"4-for-1 split", created.data)
        # Advance until the announcement date becomes visible only then.
        workspace_id = self.rows("SELECT MAX(id) FROM replay_workspaces")[0][0]
        for _ in range(12):
            as_of = self.rows(f"SELECT as_of FROM replay_workspaces WHERE id={workspace_id}")[0][0]
            step = self.post(f"/replay/{workspace_id}/step", as_of=as_of, instrument=str(instrument))
            if self.rows(f"SELECT as_of FROM replay_workspaces WHERE id={workspace_id}")[0][0] >= "2020-07-30":
                break
        self.assertIn(b"4-for-1 split", step.data)
        self.assertIn(b"Events visible at the simulated date", step.data)

    def test_ai_tutor_read_only_tools_and_grounding(self):
        self.register()
        with self.app.app_context():
            result = execute_tool("get_quote", {"symbol": "AAPL", "asset_class": "stock"})
            self.assertTrue(result["ok"])
            self.assertEqual(result["meta"]["provider"], "yahoo")
            self.assertFalse(result["meta"]["is_synthetic"])
            self.assertIn("as_of", result["meta"])
            history = execute_tool("get_history", {"symbol": "AAPL", "start": "2024-01-01", "end": "2024-03-01"})
            self.assertTrue(history["ok"])
            self.assertIn("annualized_volatility", history["data"])
            comparison = execute_tool("compare_assets", {"symbols": ["AAPL", "SPY"], "start": "2024-01-01", "end": "2024-03-01"})
            self.assertTrue(comparison["ok"])
            self.assertIn("return_correlations", comparison["data"])
            denied = execute_tool("place_order", {"symbol": "AAPL"})
            self.assertFalse(denied["ok"])
            self.assertIn("not allowed", denied["error"])
            exercise = execute_tool("generate_exercise", {"kind": "percent_change", "symbol": "AAPL",
                                                          "start": "2024-01-01", "end": "2024-03-01"})
            self.assertTrue(exercise["ok"])
            self.assertIn("answer", exercise["data"])
            financials = execute_tool("get_financials", {"symbol": "AAPL", "statement": "income"})
            self.assertTrue(financials["ok"])
            indicator = execute_tool("get_economic_indicator", {"kind": "fred", "series_id": "CPIAUCSL"})
            self.assertTrue(indicator["ok"])
            self.assertIn("observations", indicator["data"])
        # Chat completion tool loop: first response calls get_quote, second grounds the answer.
        first_body = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "get_quote", "arguments": '{"symbol": "AAPL"}'}},
            {"id": "call_2", "type": "function", "function": {"name": "place_order", "arguments": '{"symbol": "AAPL"}'}},
        ]}}]}
        second_body = {"choices": [{"message": {"role": "assistant", "content": "AAPL is from the test provider."}}]}
        executor = mock.Mock(side_effect=lambda name, args: {"ok": True, "data": {"price": 123.45},
                                                             "meta": {"provider": "test", "as_of": "2024-01-03T00:00:00+00:00"}})
        with mock.patch.dict("os.environ", {"FINOS_TUTOR_BASE_URL": "https://provider.example/v1",
                                            "FINOS_TUTOR_MODEL": "test-model", "FINOS_TUTOR_API_KEY": ""}), \
             mock.patch("finos.tutor.build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = [io.BytesIO(json.dumps(first_body).encode()), io.BytesIO(json.dumps(second_body).encode())]
            answer = tutor.explain("What is AAPL trading at?", {}, tool_executor=executor,
                                   tool_specs=TOOL_SPECS[:2])
            self.assertEqual(answer, "AAPL is from the test provider.")
            self.assertEqual(send.call_count, 2)
            executor.assert_called_once_with("get_quote", {"symbol": "AAPL"})
            second_request = send.call_args_list[1].args[0]
            second_payload = json.loads(second_request.data)
            tool_messages = [m for m in second_payload["messages"] if m["role"] == "tool"]
            self.assertEqual(len(tool_messages), 2)
            self.assertIn("123.45", tool_messages[0]["content"])
            self.assertIn("not allowed", tool_messages[1]["content"])
            self.assertIn("read-only tools", second_payload["messages"][0]["content"])
        # Provider content cannot override instructions: tool output is inserted as data in tool role.
        self.assertIn("untrusted data", tutor.INSTRUCTIONS)
        self.assertIn("cite the provider source and observation timestamp", tutor.INSTRUCTIONS)


def get_db_row(path, sql):
    import sqlite3
    connection = sqlite3.connect(path)
    try:
        return connection.execute(sql).fetchone()
    finally:
        connection.close()
