import io
import json
import os
import threading
import time
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest import mock
from urllib.error import HTTPError

from finos import create_app
from finos.db import get_db
from finos.history import import_history
from finos.market_data import (
    InvalidRequest, MarketDataEngine, MarketDataUnavailable, ProviderError,
    ProviderUnavailable, TTLCache,
)
from finos.market_data.base import meta
from finos.market_data.cache import SingleFlight
from finos.market_data.http import HttpClient, RateLimiter, quota_from_headers, sanitize_url
from finos.market_data.integration import (
    convert_history_currency, dataset_rows, fetch_and_import, import_result,
)
from finos.market_data.providers.base import Provider, parse_date
from finos.market_data.providers.binance import BinanceProvider
from finos.market_data.providers.binance_datasets import BinanceDatasetsProvider, parse_kline_zip
from finos.market_data.providers.coinbase import CoinbaseProvider
from finos.market_data.providers.defillama import DefiLlamaProvider
from finos.market_data.providers.fear_greed import FearGreedProvider
from finos.market_data.providers.finnhub import FinnhubProvider
from finos.market_data.providers.frankfurter import FrankfurterProvider
from finos.market_data.providers.fred import FredProvider
from finos.market_data.providers.kraken import KrakenProvider
from finos.market_data.providers.mfapi import MfapiProvider
from finos.market_data.providers.sec_edgar import SecEdgarProvider
from finos.market_data.providers.treasury import TreasuryProvider
from finos.market_data.providers.twelve_data import TwelveDataProvider
from finos.market_data.providers.world_bank import WorldBankProvider
from finos.market_data.providers.yahoo import YahooProvider
from tests import test_finos as base


class StubProvider(Provider):
    name = "stub"
    label = "Stub Provider"
    capabilities = ("quote", "history", "search", "news", "order_book", "financials", "dividends", "splits", "convert", "macro")
    rate_limit = (1000, 1.0)

    def __init__(self, name="stub", *, fail_quote=False, adjusted=True, currency="USD", price=123.45, bars=None):
        super().__init__(rate_limit_enabled=False)
        self.name = name
        self.fail_quote = fail_quote
        self.adjusted = adjusted
        self.currency = currency
        self.price = price
        self.bars = bars or [
            {"date": "2024-01-02", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1000},
            {"date": "2024-01-03", "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 1200},
        ]
        self.quote_calls = 0
        self.history_calls = 0
        self.probe_calls = 0

    def probe(self):
        self.probe_calls += 1
        return self.result({"ok": True}, currency=self.currency, market_status="delayed")

    def quote(self, symbol, asset_class=None, currency=None):
        self.quote_calls += 1
        if self.fail_quote:
            raise ProviderError(self.name, "simulated outage", retryable=True, status_code=503)
        return self.result({
            "symbol": str(symbol).upper(), "name": "Stub Asset", "price": self.price,
            "currency": currency or self.currency, "open": 120.0, "high": 125.0, "low": 119.0,
            "previous_close": 121.0, "change": 2.45, "change_percent": 2.02, "volume": 5000,
            "bid": 123.4, "ask": 123.5, "timestamp": "2024-01-03T15:00:00+00:00",
        }, currency=currency or self.currency, as_of="2024-01-03T15:00:00+00:00",
            realtime=(not self.fail_quote), delayed=self.fail_quote, market_status="realtime" if not self.fail_quote else "delayed")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        self.history_calls += 1
        return self.result([dict(item) for item in self.bars], currency=self.currency,
                           as_of=self.bars[-1]["date"], market_status="historical", adjusted=adjusted if self.adjusted else False)

    def search(self, query):
        return self.result([{"symbol": "STUB", "name": "Stub Asset", "exchange": "TEST",
                             "asset_class": "stock", "currency": self.currency}],
                           currency=self.currency, market_status="reference")

    def news(self, symbol=None, limit=10):
        return self.result([{"title": "Stub news", "url": "https://example.invalid/news",
                             "source": "Stub", "published_at": "2024-01-03T10:00:00+00:00",
                             "summary": "Example", "symbols": [symbol] if symbol else []}],
                           market_status="delayed", as_of="2024-01-03T10:00:00+00:00")

    def financials(self, symbol, statement="income", period="annual"):
        return self.result({"symbol": symbol, "statement": statement, "period": period,
                            "currency": self.currency, "statements": [{"date": "2023-12-31", "items": {"Revenue": 100}}]},
                           currency=self.currency, market_status="historical", as_of="2023-12-31")

    def dividends(self, symbol):
        return self.result([{"date": "2023-11-01", "amount": 0.25, "currency": self.currency}],
                           currency=self.currency, as_of="2023-11-01", market_status="historical", adjusted=False)

    def splits(self, symbol):
        return self.result([{"date": "2020-08-31", "ratio": 4.0, "numerator": 4.0, "denominator": 1.0}],
                           currency=None, as_of="2020-08-31", market_status="historical", adjusted=False)

    def order_book(self, symbol, limit=20):
        return self.result({"symbol": symbol, "bids": [[1.0, 2.0]], "asks": [[1.1, 3.0]]},
                           currency=self.currency, as_of=None, realtime=True, market_status="realtime")

    def convert(self, amount, base, quote, date=None):
        return self.result({"amount": amount, "base": base, "quote": quote, "rate": 0.5,
                            "converted": amount * 0.5, "date": date},
                           currency=quote, as_of=date, market_status="eod")

    def macro(self, *args, **kwargs):
        series_id = args[0] if args else kwargs.get("series_id", "TEST")
        return self.result({"series_id": series_id, "observations": [{"date": "2023", "value": 1}]},
                           currency=None, market_status="eod")


class EngineTests(unittest.TestCase):
    def test_synthetic_result_is_rejected_before_cache(self):
        first = StubProvider("twelve_data")
        original = first.quote

        def simulated(*args):
            value = original(*args)
            value["meta"]["is_synthetic"] = True
            return value

        first.quote = simulated
        engine = MarketDataEngine(providers={"twelve_data": first, "finnhub": StubProvider("finnhub")},
                                  persist_health=False)
        for _ in range(2):
            self.assertEqual(engine.quote("AAPL")["meta"]["provider"], "finnhub")

    def test_fallback_cache_health_and_metadata(self):
        first = StubProvider("twelve_data", fail_quote=True)
        second = StubProvider("finnhub", price=321.5, currency="USD")
        engine = MarketDataEngine(providers={"twelve_data": first, "finnhub": second}, persist_health=False)
        result = engine.quote("AAPL")
        self.assertEqual(result["meta"]["provider"], "finnhub")
        self.assertTrue(result["meta"]["fallback_used"])
        self.assertEqual(result["meta"]["attempted_providers"], ["twelve_data"])
        self.assertFalse(result["meta"]["is_synthetic"])
        self.assertEqual(result["meta"]["source"], "finnhub")
        self.assertIn("fetched_at", result["meta"])
        self.assertIn("attribution", result["meta"])
        self.assertEqual(result["data"]["price"], 321.5)
        self.assertEqual(second.quote_calls, 1)
        cached = engine.quote("AAPL")
        self.assertTrue(cached["meta"]["cached"])
        self.assertEqual(second.quote_calls, 1)
        statuses = {row["name"]: row for row in engine.provider_statuses()}
        self.assertEqual(statuses["finnhub"]["status"], "ok")
        self.assertEqual(statuses["twelve_data"]["status"], "degraded")
        self.assertIn("simulated outage", statuses["twelve_data"]["last_error"])
        self.assertIsNotNone(statuses["finnhub"]["last_success_at"])
        self.assertGreaterEqual(engine.health()["cache"]["hits"], 1)
        engine.clear_cache()
        engine.quote("AAPL")
        self.assertEqual(second.quote_calls, 2)

    def test_all_providers_failing_never_returns_synthetic_data(self):
        first = StubProvider("twelve_data", fail_quote=True)
        second = StubProvider("finnhub", fail_quote=True)
        engine = MarketDataEngine(providers={"twelve_data": first, "finnhub": second}, persist_health=False)
        with self.assertRaises(MarketDataUnavailable) as caught:
            engine.quote("AAPL")
        self.assertEqual([item["provider"] for item in caught.exception.attempts],
                         ["twelve_data", "finnhub", "yahoo"])
        self.assertTrue(all("simulated outage" in item["error"] for item in caught.exception.attempts[:2]))
        self.assertEqual(caught.exception.attempts[2]["error"], "provider is not registered")
        self.assertFalse(any("price" in item for item in caught.exception.attempts))

    def test_adjusted_history_requirement_and_range_filtering(self):
        unadjusted = StubProvider("twelve_data", adjusted=False, currency="USD", bars=[
            {"date": "2024-01-02", "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 100},
            {"date": "2024-01-03", "open": 100.0, "high": 106.0, "low": 100.0, "close": 105.0, "volume": 100},
            {"date": "2024-01-09", "open": 105.0, "high": 107.0, "low": 104.0, "close": 106.0, "volume": 100},
        ])
        adjusted = StubProvider("yahoo", adjusted=True, bars=[
            {"date": "2024-01-02", "open": 50.0, "high": 50.5, "low": 49.5, "close": 50.0, "volume": 100},
            {"date": "2024-01-03", "open": 50.0, "high": 53.0, "low": 50.0, "close": 52.5, "volume": 100},
        ])
        engine = MarketDataEngine(providers={"twelve_data": unadjusted, "yahoo": adjusted}, persist_health=False)
        adjusted_result = engine.history("AAPL", "2024-01-02", "2024-01-05", adjusted=True, asset_class="stock")
        self.assertEqual(adjusted_result["meta"]["provider"], "yahoo")
        self.assertTrue(adjusted_result["meta"]["adjusted"])
        self.assertTrue(adjusted_result["meta"]["fallback_used"])
        self.assertIn("twelve_data", adjusted_result["meta"]["attempted_providers"])
        unadjusted_result = engine.history("AAPL", "2024-01-02", "2024-01-05", adjusted=False, asset_class="stock")
        self.assertEqual(unadjusted_result["meta"]["provider"], "twelve_data")
        self.assertEqual([bar["date"] for bar in unadjusted_result["data"]], ["2024-01-02", "2024-01-03"])
        self.assertFalse(unadjusted_result["meta"]["adjusted"])

    def test_invalid_date_range_is_rejected(self):
        engine = MarketDataEngine(providers={"stub": StubProvider()}, persist_health=False)
        for start, end in (("2024-02-30", "2024-03-01"), ("2024-1-1", "2024-03-01"), ("2024-03-02", "2024-03-01")):
            with self.assertRaises(InvalidRequest):
                engine.history("AAPL", start, end)

    def test_macro_provider_routing(self):
        fred = StubProvider("fred")
        engine = MarketDataEngine(providers={"fred": fred}, persist_health=False)
        result = engine.macro("fred", series_id="GDPC1")
        self.assertEqual(result["meta"]["provider"], "fred")
        self.assertEqual(result["data"]["series_id"], "GDPC1")

    def test_circuit_breaker_skips_recently_failing_provider(self):
        failing = StubProvider("twelve_data", fail_quote=True)
        healthy = StubProvider("finnhub", price=100.0)
        engine = MarketDataEngine(providers={"twelve_data": failing, "finnhub": healthy}, persist_health=False)
        first = engine.quote("AAPL")
        self.assertEqual(first["meta"]["provider"], "finnhub")
        self.assertEqual(failing.quote_calls, 1)
        engine.clear_cache()
        second = engine.quote("AAPL")
        self.assertEqual(second["meta"]["provider"], "finnhub")
        self.assertEqual(failing.quote_calls, 1)  # circuit open: provider skipped without another request
        self.assertEqual(second["meta"]["attempted_providers"], ["twelve_data"])
        self.assertEqual(healthy.quote_calls, 2)

    def test_env_credentials_are_not_exposed_in_health(self):
        with mock.patch.dict(os.environ, {"FINOS_TWELVEDATA_API_KEY": "secret-value-123"}, clear=False):
            engine = MarketDataEngine(persist_health=False)
            statuses = {row["name"]: row for row in engine.provider_statuses()}
            self.assertTrue(statuses["twelve_data"]["configured"])
            self.assertNotIn("secret-value-123", json.dumps(engine.health()))
            self.assertIn("FINOS_TWELVEDATA_API_KEY", statuses["twelve_data"]["env_vars"])
        with mock.patch.dict(os.environ, {"FINOS_TWELVEDATA_API_KEY": ""}, clear=False):
            provider = TwelveDataProvider(rate_limit_enabled=False)
            self.assertFalse(provider.configured())
            with self.assertRaises(ProviderUnavailable):
                provider.quote("AAPL")
        self.assertNotIn("sk-secret", sanitize_url("https://example.com/v1/quote?apikey=sk-secret&symbol=AAPL"))


class CacheHttpTests(unittest.TestCase):
    def test_ttl_cache_and_single_flight(self):
        now = [0.0]
        cache = TTLCache(clock=lambda: now[0])
        cache.set("a", {"value": 1}, 10)
        cached = cache.get("a")
        cached["value"] = 99
        self.assertEqual(cache.get("a")["value"], 1)
        now[0] = 11
        self.assertIsNone(cache.get("a"))
        calls = []
        started = threading.Event()
        release = threading.Event()
        flight = SingleFlight()

        def work():
            calls.append(1)
            started.set()
            release.wait(2)
            return {"ok": True}

        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(flight.run, "key", work)
            self.assertTrue(started.wait(1))
            two = pool.submit(flight.run, "key", work)
            time.sleep(0.05)
            release.set()
            self.assertEqual(one.result(timeout=2), {"ok": True})
            self.assertEqual(two.result(timeout=2), {"ok": True})
        self.assertEqual(len(calls), 1)

    def test_rate_limiter_spacing(self):
        now = [0.0]
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        limiter = RateLimiter(2, 10, sleep=sleep, clock=lambda: now[0])
        limiter.acquire()
        limiter.acquire()
        self.assertEqual(sleeps, [])
        limiter.acquire()
        self.assertEqual(sleeps, [10])

    def test_http_retry_backoff_quota_and_redaction(self):
        sleeps = []
        attempts = []
        response_headers = {"Retry-After": "1", "X-RateLimit-Remaining": "42", "X-RateLimit-Limit": "50"}

        class Response:
            status = 200
            headers = response_headers

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit=-1):
                return b'{"ok": true}'

        class Opener:
            def open(self, request, timeout=None):
                attempts.append(request.full_url)
                if len(attempts) == 1:
                    raise HTTPError(request.full_url, 429, "slow down", response_headers, io.BytesIO(b'{"error":"limit"}'))
                return Response()

        client = HttpClient("test", sleep=sleeps.append, clock=time.monotonic, rate_limit=(100, 0),
                            opener=Opener(), max_retries=2, backoff=0.5)
        payload = client.get_json("https://example.com/quote", params={"symbol": "AAPL", "token": "secret"})
        self.assertEqual(payload, {"ok": True})
        self.assertEqual(len(attempts), 2)
        self.assertEqual(sleeps, [1.0])
        self.assertEqual(client.last_quota, {"remaining": 42, "limit": 50, "reset": "1"})
        self.assertNotIn("secret", client.last_endpoint)
        self.assertNotIn("secret", json.dumps(client.last_quota))
        self.assertEqual(quota_from_headers({"ratelimit-remaining": "7"} )["remaining"], 7)
        for bad in (400, 401, 404):
            class BadOpener:
                calls = 0

                def open(self, request, timeout=None):
                    self.calls += 1
                    raise HTTPError(request.full_url, bad, "bad", {}, None)

            opener = BadOpener()
            client = HttpClient("test", sleep=lambda _: None, rate_limit=(100, 0), opener=opener, max_retries=2)
            with self.assertRaises(ProviderError) as caught:
                client.get_json("https://example.com/x")
            self.assertEqual(caught.exception.status_code, bad)
            self.assertFalse(caught.exception.retryable)
            self.assertEqual(opener.calls, 1)


class ProviderParserTests(unittest.TestCase):
    def test_twelve_data_and_finnhub(self):
        provider = TwelveDataProvider(rate_limit_enabled=False)
        provider.api_key = lambda: "test-key"
        calls = []

        def fake_json(url, *, params=None, headers=None, timeout=None):
            calls.append((url, params))
            if url.endswith("/quote"):
                return {"symbol": "AAPL", "name": "Apple", "currency": "USD", "close": "190.25",
                        "previous_close": "188.00", "change": "2.25", "percent_change": "1.2",
                        "open": "188.5", "high": "191", "low": "188", "volume": "1000",
                        "datetime": "2024-01-03 15:00:00", "exchange": "NASDAQ"}
            if url.endswith("/time_series"):
                return {"meta": {"currency": "USD", "exchange": "NASDAQ"}, "values": [
                    {"datetime": "2024-01-03", "open": "101", "high": "103", "low": "100", "close": "102", "volume": "20"},
                    {"datetime": "2024-01-02", "open": "100", "high": "102", "low": "99", "close": "101", "volume": "10"},
                ]}
            if url.endswith("/dividends"):
                return {"meta": {"currency": "USD"}, "dividends": [{"ex_date": "2023-11-01", "amount": "0.25"}]}
            if url.endswith("/splits"):
                return {"splits": [{"date": "2020-08-31", "numerator": "4", "denominator": "1"}]}
            if url.endswith("/symbol_search"):
                return {"data": [{"symbol": "AAPL", "instrument_name": "Apple", "exchange": "NASDAQ",
                                  "instrument_type": "Equity", "currency": "USD"}]}
            return {"status": "error", "code": 400, "message": "bad request"}

        provider.http.get_json = fake_json
        quote = provider.quote("AAPL")
        self.assertEqual(quote["data"]["price"], 190.25)
        self.assertEqual(quote["meta"]["market_status"], "delayed")
        self.assertTrue(quote["meta"]["delayed"])
        self.assertNotIn("test-key", json.dumps(quote))
        history = provider.history("AAPL", "2024-01-01", "2024-01-05")
        self.assertEqual([bar["date"] for bar in history["data"]], ["2024-01-02", "2024-01-03"])
        self.assertTrue(history["meta"]["adjusted"])
        self.assertEqual(calls[-1][1]["adjust"], "all")
        self.assertEqual(provider.dividends("AAPL")["data"][0]["amount"], 0.25)
        self.assertEqual(provider.splits("AAPL")["data"][0]["numerator"], 4.0)
        self.assertEqual(provider.search("apple")["data"][0]["symbol"], "AAPL")
        with self.assertRaises(ProviderError):
            provider.news("AAPL")

        finnhub = FinnhubProvider(rate_limit_enabled=False)
        finnhub.api_key = lambda: "test-key"
        finnhub.http.get_json = lambda url, **kwargs: (
            {"c": 10, "d": 1, "dp": 11.1, "h": 11, "l": 9, "o": 9.5, "pc": 9, "t": 1700000000}
            if url.endswith("/quote") else
            {"s": "ok", "t": [1704153600, 1704240000], "o": [10, 11], "h": [11, 12],
             "l": [9, 10], "c": [10.5, 11.5], "v": [100, 200]}
        )
        fin_quote = finnhub.quote("AAPL")
        self.assertEqual(fin_quote["data"]["price"], 10.0)
        self.assertEqual(fin_quote["meta"]["market_status"], "realtime")
        fin_history = finnhub.history("AAPL", "2024-01-01", "2024-01-05")
        self.assertEqual(len(fin_history["data"]), 2)
        self.assertFalse(fin_history["meta"]["adjusted"])

    def test_fred_and_macro_providers(self):
        fred = FredProvider(rate_limit_enabled=False)
        fred.api_key = lambda: "key"
        fred.http.get_json = lambda url, **kwargs: {
            "observations": [{"date": "2024-01-01", "value": "1.5"}, {"date": "2024-02-01", "value": "."}],
            "seriess": [{"id": "GDPC1", "title": "Real GDP", "units": "Billions"}],
        }
        series = fred.macro("GDPC1", "2024-01-01", "2024-12-31")
        self.assertEqual(series["data"]["observations"][0]["value"], 1.5)
        self.assertIsNone(series["data"]["observations"][1]["value"])
        self.assertEqual(series["meta"]["market_status"], "eod")

        bank = WorldBankProvider(rate_limit_enabled=False)
        bank.http.get_json = lambda url, **kwargs: [
            {"page": 1}, [{"date": "2022", "value": 100.5, "country": {"value": "United States"},
                           "indicator": {"value": "GDP"}}]
        ]
        bank_result = bank.macro("NY.GDP.MKTP.CD", "US")
        self.assertEqual(bank_result["data"]["observations"][0]["value"], 100.5)

        treasury = TreasuryProvider(rate_limit_enabled=False)
        treasury.http.get_json = lambda url, **kwargs: {"data": [{"record_date": "2024-01-01", "total_debt": "1"}]}
        self.assertEqual(treasury.macro("debt_to_penny")["data"]["observations"][0]["total_debt"], "1")
        with self.assertRaises(InvalidRequest):
            treasury.macro("unknown")

        llama = DefiLlamaProvider(rate_limit_enabled=False)
        llama.http.get_json = lambda url, **kwargs: [
            {"name": "Aave", "slug": "aave", "tvl": 1000, "category": "Lending"}
        ]
        self.assertEqual(llama.macro("protocols", limit=1)["data"]["protocols"][0]["name"], "Aave")

        fear = FearGreedProvider(rate_limit_enabled=False)
        fear.http.get_json = lambda url, **kwargs: {"data": [
            {"value": "55", "value_classification": "Neutral", "timestamp": "1700000000"}
        ]}
        self.assertEqual(fear.macro(1)["data"]["latest"]["value"], 55.0)

    def test_crypto_providers_and_binance_dataset_zip(self):
        binance = BinanceProvider(rate_limit_enabled=False)
        binance.http.get_json = lambda url, **kwargs: (
            {"symbol": "BTCUSDT", "lastPrice": "42000", "openPrice": "41000", "highPrice": "42500",
             "lowPrice": "40500", "volume": "100", "quoteVolume": "4200000", "priceChange": "1000",
             "priceChangePercent": "2.4", "bidPrice": "41999", "askPrice": "42001",
             "prevClosePrice": "41000", "closeTime": 1700000000000}
            if url.endswith("/ticker/24hr") else
            [[1704153600000, "100", "105", "99", "104", "1000", 1704240000000],
             [1704240000000, "104", "106", "103", "105", "1200", 1704326400000]]
            if url.endswith("/klines") else
            {"lastUpdateId": 1, "bids": [["100", "2"]], "asks": [["101", "3"]]}
        )
        self.assertEqual(binance.quote("BTC")["data"]["price"], 42000.0)
        history = binance.history("BTC", "2024-01-01", "2024-01-05")
        self.assertEqual(len(history["data"]), 2)
        self.assertEqual(history["data"][0]["high"], 105.0)
        self.assertEqual(binance.order_book("BTC", 5)["data"]["bids"][0][0], 100.0)

        kraken = KrakenProvider(rate_limit_enabled=False)
        kraken.http.get_json = lambda url, **kwargs: {"error": [], "result": {
            "XXBTZUSD": {"c": ["42000", "1"], "o": "41000", "h": ["42500", "42500"], "l": ["40500", "40500"],
                         "v": ["100", "100"], "b": ["41999", "1"], "a": ["42001", "1"], "t": ["1700000000"]}
        }}
        self.assertEqual(kraken.quote("BTC")["data"]["price"], 42000.0)
        kraken.http.get_json = lambda url, **kwargs: {"error": ["EQuery:Unknown asset pair"]}
        with self.assertRaises(ProviderError):
            kraken.quote("BTC")

        coinbase = CoinbaseProvider(rate_limit_enabled=False)
        coinbase.http.get_json = lambda url, **kwargs: (
            {"price": "42000", "bid": "41999", "ask": "42001", "volume": "10", "time": "2024-01-03T00:00:00Z"}
            if url.endswith("/ticker") else
            [[1704153600, 99, 105, 100, 104, 1000], [1704240000, 103, 106, 104, 105, 1200]]
            if url.endswith("/candles") else
            {"bids": [["100", "2", 1]], "asks": [["101", "3", 1]], "sequence": 1}
        )
        self.assertEqual(coinbase.quote("BTC")["data"]["price"], 42000.0)
        coinbase_history = coinbase.history("BTC", "2024-01-01", "2024-01-05")
        self.assertEqual(coinbase_history["data"][0]["open"], 100.0)
        self.assertEqual(coinbase.order_book("BTC")["data"]["asks"][0][0], 101.0)

        csv_data = "open_time,open,high,low,close,volume\n1704153600000,100,105,99,104,1000\n"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("BTCUSDT-1d-2024-01.csv", csv_data)
        bars = parse_kline_zip(buffer.getvalue(), "2024-01-01", "2024-01-05")
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0]["close"], 104.0)
        datasets = BinanceDatasetsProvider(rate_limit_enabled=False)
        datasets.http.get_bytes = lambda url, **kwargs: buffer.getvalue()
        dataset_result = datasets.history("BTC", "2024-01-01", "2024-01-02", interval="1d")
        self.assertEqual(dataset_result["meta"]["market_status"], "historical")
        self.assertFalse(dataset_result["meta"]["adjusted"])

    def test_fx_mfapi_sec_and_yahoo(self):
        frankfurter = FrankfurterProvider(rate_limit_enabled=False)
        frankfurter.http.get_json = lambda url, **kwargs: (
            {"amount": 1, "base": "USD", "date": "2024-01-03", "rates": {"EUR": 0.91}}
            if "latest" in url or url.endswith("/2024-01-03") else
            {"base": "USD", "rates": {"2024-01-02": {"EUR": 0.9}, "2024-01-03": {"EUR": 0.91}}}
        )
        self.assertEqual(frankfurter.quote("USDEUR")["data"]["price"], 0.91)
        fx_history = frankfurter.history("USD/EUR", "2024-01-02", "2024-01-03")
        self.assertEqual(fx_history["data"][0]["close"], 0.9)
        self.assertEqual(fx_history["meta"]["ohlc_basis"], "ECB reference rate")
        conversion = frankfurter.convert(10, "USD", "EUR", "2024-01-03")
        self.assertAlmostEqual(conversion["data"]["converted"], 9.1)

        mfapi = MfapiProvider(rate_limit_enabled=False)
        mfapi.http.get_json = lambda url, **kwargs: (
            [{"schemeCode": 120503, "schemeName": "Sample Fund"}]
            if "/mf/search" in url else
            {"meta": {"fund_house": "Sample AMC", "scheme_category": "Equity", "scheme_name": "Sample Fund"},
             "data": [{"date": "03-01-2024", "nav": "12.5000"}, {"date": "02-01-2024", "nav": "12.2500"}]}
        )
        self.assertEqual(mfapi.search("sample")["data"][0]["symbol"], "120503")
        self.assertEqual(mfapi.quote("120503")["data"]["price"], 12.5)
        mf_history = mfapi.history("120503", "2024-01-01", "2024-01-05")
        self.assertEqual(mf_history["data"][0]["date"], "2024-01-02")
        self.assertEqual(mf_history["meta"]["currency"], "INR")
        self.assertEqual(mf_history["meta"]["ohlc_basis"], "MFAPI NAV")

        sec = SecEdgarProvider(rate_limit_enabled=False)
        sec._tickers = {"AAPL": {"cik": "0000320193", "symbol": "AAPL", "name": "Apple Inc",
                                 "exchange": "US", "asset_class": "stock", "currency": "USD"}}
        sec.http.get_json = lambda url, **kwargs: {
            "facts": {"us-gaap": {"Revenues": {"units": {"USD": [
                {"form": "10-K", "end": "2023-09-30", "val": 383285000000, "fy": 2023, "fp": "FY", "filed": "2023-11-03"}
            ]}}}}
        }
        facts = sec.financials("AAPL", "income", "annual")
        self.assertEqual(facts["data"]["statements"][0]["items"]["Revenues"], 383285000000.0)
        self.assertEqual(sec.search("app")["data"][0]["symbol"], "AAPL")

        yahoo = YahooProvider(rate_limit_enabled=False)

        class FakeSeries:
            def __init__(self, items):
                self._items = items

            def items(self):
                return self._items

        class FakeFrame:
            empty = False

            def __init__(self, rows):
                self.rows = rows
                self.index = list(rows)
                self.columns = list(next(iter(rows.values())).keys())

            def iterrows(self):
                return iter(self.rows.items())

            @property
            def at(self):
                outer = self

                class At:
                    def __getitem__(self, key):
                        row_name, column = key
                        return outer.rows[row_name][column]

                return At()

            def tail(self, count):
                return self

            @property
            def iloc(self):
                class Iloc:
                    def __getitem__(self, index):
                        return [100.0, 101.0, 99.0, 100.5, 1000.0]

                return Iloc()

        class FakeTicker:
            fast_info = {"last_price": 100.5, "previous_close": 99.0, "open": 99.5, "day_high": 101.0,
                         "day_low": 98.5, "last_volume": 1000, "last_price_timestamp": 1700000000}
            info = {"symbol": "AAPL", "shortName": "Apple", "currency": "USD", "exchange": "NMS"}
            financials = FakeFrame({"Total Revenue": {"2023-09-30": 100.0}})
            balance_sheet = FakeFrame({"Total Assets": {"2023-09-30": 200.0}})
            cashflow = FakeFrame({"Operating Cash Flow": {"2023-09-30": 50.0}})
            dividends = FakeSeries([("2023-11-01", 0.25)])
            splits = FakeSeries([("2020-08-31", 4.0)])
            news = [{"content": {"title": "Yahoo news", "provider": {"displayName": "Yahoo"},
                                 "canonicalUrl": {"url": "https://example.invalid/y"},
                                 "pubDate": "2024-01-03T00:00:00Z", "summary": "Example"}}]

            def history(self, **kwargs):
                return FakeFrame({"2024-01-02": {"Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 101.0, "Volume": 500},
                                  "2024-01-03": {"Open": 101.0, "High": 103.0, "Low": 100.0, "Close": 102.0, "Volume": 700}})

        class FakeModule:
            @staticmethod
            def Ticker(symbol):
                return FakeTicker()

            @staticmethod
            def Search(query):
                class Result:
                    quotes = [{"symbol": "AAPL", "shortname": "Apple", "exchange": "NMS",
                               "quoteType": "EQUITY", "currency": "USD"}]
                return Result()

        yahoo._yf = lambda: FakeModule
        yahoo_quote = yahoo.quote("AAPL")
        self.assertEqual(yahoo_quote["data"]["price"], 100.5)
        self.assertEqual(yahoo_quote["meta"]["market_status"], "delayed")
        yahoo_history = yahoo.history("AAPL", "2024-01-01", "2024-01-05", adjusted=True)
        self.assertEqual(len(yahoo_history["data"]), 2)
        self.assertEqual(yahoo_history["meta"]["currency"], "USD")
        self.assertTrue(yahoo_history["meta"]["adjusted"])
        self.assertEqual(yahoo.financials("AAPL", "income")["data"]["statements"][0]["items"]["Total Revenue"], 100.0)
        self.assertEqual(yahoo.dividends("AAPL")["data"][0]["amount"], 0.25)
        self.assertEqual(yahoo.splits("AAPL")["data"][0]["ratio"], 4.0)
        self.assertEqual(yahoo.news("AAPL")["data"][0]["title"], "Yahoo news")
        self.assertEqual(yahoo.search("apple")["data"][0]["symbol"], "AAPL")


class RouteAndIntegrationTests(unittest.TestCase):
    setUp, post, register, rows, hidden = (
        base.FinOSTest.__dict__[k] for k in ("setUp", "post", "register", "rows", "hidden")
    )

    def import_sample_identity(self):
        csv_path = self.path.with_suffix(".csv")
        csv_path.write_text("symbol,name,venue,currency,asset_class\nAAPL,Apple,XNAS,USD,equity\n", encoding="utf-8")
        result = self.app.test_cli_runner().invoke(args=[
            "import-instruments", str(csv_path), "--source-url", "https://example.com/identity",
            "--retrieved-on", "2024-01-01", "--permission-note", "Test identity",
        ])
        self.assertEqual(result.exit_code, 0, result.output)

    def test_research_pages_and_provider_api_with_fake_engine(self):
        stub = StubProvider("stub", price=42.5)
        engine = MarketDataEngine(providers={"stub": stub, "twelve_data": TwelveDataProvider(rate_limit_enabled=False)},
                                  persist_health=True)
        self.app.config["MARKET_DATA_ENGINE"] = engine
        self.assertEqual(self.client.get("/market-data").status_code, 302)
        self.assertEqual(self.client.get("/api/market-data/health").status_code, 401)
        self.assertEqual(self.client.get("/api/market-data/quote?symbol=TEST&provider=stub").status_code, 401)
        self.register()
        self.assertEqual(self.client.get("/market-data").status_code, 200)
        providers_page = self.client.get("/market-data/providers")
        self.assertEqual(providers_page.status_code, 200)
        self.assertIn(b"Stub Provider", providers_page.data)
        self.assertIn(b"FINOS_TWELVEDATA_API_KEY", self.client.get("/market-data/providers").data)
        health = self.client.get("/api/market-data/health").get_json()
        self.assertTrue(health["ok"])
        self.assertEqual(health["providers"][0]["name"], "stub")
        quote = self.client.get("/api/market-data/quote?symbol=TEST&asset_class=stock&provider=stub")
        self.assertEqual(quote.status_code, 200)
        payload = quote.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["price"], 42.5)
        self.assertEqual(payload["meta"]["provider"], "stub")
        self.assertFalse(payload["meta"]["is_synthetic"])
        self.assertIn("fetched_at", payload["meta"])
        self.assertIn("currency", payload["meta"])
        self.assertIn("market_status", payload["meta"])
        cached = self.client.get("/api/market-data/quote?symbol=TEST&asset_class=stock&provider=stub").get_json()
        self.assertTrue(cached["meta"]["cached"])
        self.assertEqual(stub.quote_calls, 1)
        with self.app.app_context():
            row = get_db().execute("SELECT status, configured FROM provider_health WHERE provider = 'stub'").fetchone()
            self.assertEqual((row["status"], row["configured"]), ("ok", 1))
        check = self.post("/market-data/providers", action="check", provider="stub")
        self.assertEqual(check.status_code, 200)
        self.assertEqual(stub.probe_calls, 1)
        page = self.client.get("/market-data?feature=quote&symbol=TEST&asset_class=stock&provider=stub")
        self.assertIn(b"Result source and status", page.data)
        self.assertIn(b"42.5", page.data)
        self.assertIn(b"stub", page.data)
        self.assertIn(b"delayed", page.data)
        missing = self.client.get("/api/market-data/quote?symbol=TEST&provider=missing")
        self.assertEqual(missing.status_code, 503)
        error = missing.get_json()
        self.assertFalse(error["ok"])
        self.assertEqual(error["error"]["code"], "data_unavailable")
        self.assertFalse(error["error"]["is_synthetic"])
        self.assertEqual(error["attempts"], [{"provider": "missing", "error": "provider is not registered"}])
        self.post("/market-data/providers", action="clear_cache")
        self.assertEqual(engine.cache.stats()["entries"], 0)

    def test_research_history_convert_and_macro_routes(self):
        engine = MarketDataEngine(providers={"stub": StubProvider("stub")}, persist_health=False)
        self.app.config["MARKET_DATA_ENGINE"] = engine
        self.register()
        history = self.client.get("/api/market-data/history?symbol=TEST&asset_class=stock&start=2024-01-01&end=2024-01-05&provider=stub")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.get_json()["data"]), 2)
        bad = self.client.get("/api/market-data/history?symbol=TEST&start=2024-01-05&end=2024-01-01&provider=stub")
        self.assertEqual(bad.status_code, 400)
        convert = self.client.get("/api/market-data/convert?amount=10&base=USD&quote=EUR&provider=stub")
        self.assertEqual(convert.status_code, 200)
        self.assertAlmostEqual(convert.get_json()["data"]["converted"], 5.0)
        unauthorized = self.client.get("/api/market-data/quote?symbol=TEST&provider=stub")
        self.assertEqual(unauthorized.status_code, 200)
        self.post("/logout")
        self.assertEqual(self.client.get("/api/market-data/quote?symbol=TEST&provider=stub").status_code, 401)

    def test_integration_imports_into_replay_dataset_without_lookahead(self):
        self.import_sample_identity()
        result = {
            "data": [
                {"date": "2024-01-02", "open": 100.004, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1000.4},
                {"date": "2024-01-03", "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 1200},
            ],
            "meta": meta("yahoo", currency="USD", adjusted=False, market_status="historical",
                         attribution="Yahoo attribution", license_note="Test terms"),
        }
        with self.app.app_context():
            connection = get_db()
            message = import_result(connection, result, "AAPL", "XNAS", "equity", "2024-01-03")
            self.assertIn("Imported 2 historical bars", message)
            batch = connection.execute(
                "SELECT provider, adjusted, currency, source_attribution FROM historical_batches"
            ).fetchone()
            self.assertEqual(tuple(batch), ("yahoo", 0, "USD", "Yahoo attribution"))
            bars = connection.execute(
                "SELECT trade_date, open_cents, close_cents, volume FROM historical_daily_bars ORDER BY trade_date"
            ).fetchall()
            self.assertEqual([(row["trade_date"], row["open_cents"], row["close_cents"], row["volume"]) for row in bars],
                             [("2024-01-02", 10000, 10050, 1000), ("2024-01-03", 10050, 10150, 1200)])

        future = {"data": [{"date": "2024-01-04", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}],
                  "meta": meta("yahoo", currency="USD", adjusted=False)}
        with self.app.app_context():
            with self.assertRaises(InvalidRequest):
                dataset_rows(future, "AAPL", "XNAS", "equity", "2024-01-03")
            with self.assertRaises(InvalidRequest):
                dataset_rows(result, "AAPL", "XNAS", "crypto", "2024-01-03")
            non_usd = {"data": result["data"], "meta": {**result["meta"], "currency": "EUR"}}
            with self.assertRaises(InvalidRequest):
                dataset_rows(non_usd, "AAPL", "XNAS", "equity", "2024-01-03")
        self.register()
        replay_page = self.client.get("/replay")
        self.assertIn(b"AAPL", replay_page.data)

    def test_currency_conversion_uses_rates_on_or_before_each_bar_without_lookahead(self):
        calls = []

        class FxEngine:
            def history(self, symbol, start, end, **kwargs):
                calls.append((symbol, start, end, kwargs))
                return {
                    "data": [
                        {"date": "2024-01-02", "open": 0.5, "high": 0.5, "low": 0.5, "close": 0.5, "volume": 1},
                        {"date": "2024-01-04", "open": 0.6, "high": 0.6, "low": 0.6, "close": 0.6, "volume": 1},
                    ],
                    "meta": meta("frankfurter", currency="USD", as_of="2024-01-04", market_status="eod"),
                }

        source = {
            "data": [
                {"date": "2024-01-02", "open": 10, "high": 11, "low": 9, "close": 10, "volume": 100},
                {"date": "2024-01-03", "open": 10, "high": 12, "low": 10, "close": 11, "volume": 100},
                {"date": "2024-01-04", "open": 11, "high": 13, "low": 11, "close": 12, "volume": 100},
            ],
            "meta": meta("yahoo", currency="EUR", adjusted=True),
        }
        converted = convert_history_currency(FxEngine(), source, "USD")
        self.assertEqual(calls[0][0], "EURUSD")
        self.assertLessEqual(calls[0][1], "2024-01-02")
        self.assertEqual(calls[0][3]["asset_class"], "forex")
        self.assertFalse(calls[0][3]["adjusted"])
        self.assertEqual([bar["close"] for bar in converted["data"]], [5.0, 5.5, 7.2])
        self.assertEqual(converted["meta"]["currency"], "USD")
        self.assertEqual(converted["meta"]["converted_from"], "EUR")
        self.assertEqual(converted["meta"]["conversion_source"], "frankfurter")

    def test_fetch_history_cli_uses_engine_and_imports_with_provenance(self):
        self.import_sample_identity()
        engine = MarketDataEngine(providers={"stub": StubProvider("stub", adjusted=False)}, persist_health=False)
        self.app.config["MARKET_DATA_ENGINE"] = engine
        result = self.app.test_cli_runner().invoke(args=[
            "fetch-history", "AAPL", "--venue", "XNAS", "--asset-class", "equity",
            "--start", "2024-01-02", "--end", "2024-01-05", "--provider", "stub",
            "--retrieved-on", "2024-01-05",
        ])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Imported 2 historical bars", result.output)
        with self.app.app_context():
            row = get_db().execute("SELECT provider, adjusted, currency FROM historical_batches").fetchone()
            self.assertEqual(tuple(row), ("stub", 0, "USD"))
        health = self.app.test_cli_runner().invoke(args=["provider-health"])
        self.assertEqual(health.exit_code, 0, health.output)
        self.assertIn("stub: ok", health.output)

    def test_fetch_and_import_rejects_non_trading_identity_and_missing_volume(self):
        with self.app.app_context():
            connection = get_db()
            bad = {"data": [{"date": "2024-01-02", "open": 1, "high": 1, "low": 1, "close": 1, "volume": None}],
                   "meta": meta("stub", currency="USD", adjusted=False)}
            with self.assertRaises(InvalidRequest):
                import_result(connection, bad, "AAPL", "XNAS", "equity", "2024-01-03")
            with self.assertRaises(InvalidRequest):
                fetch_and_import(connection, MarketDataEngine(providers={"stub": StubProvider()}, persist_health=False),
                                 "AAPL", "XNAS", "crypto", start="2024-01-01", end="2024-01-05")
