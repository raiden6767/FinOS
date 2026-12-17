"""Centralized multi-provider market data engine with fallback, cache and health."""

import json
import threading
import time

from .base import (
    ASSET_CLASSES, InvalidRequest, MarketDataError, MarketDataUnavailable, NoDataError,
    ProviderError, ProviderUnavailable, UnsupportedFeature, public_failure, utc_now_iso,
)
from .cache import SingleFlight, TTLCache
from .providers.binance import BinanceProvider
from .providers.binance_datasets import BinanceDatasetsProvider
from .providers.coinbase import CoinbaseProvider
from .providers.defillama import DefiLlamaProvider
from .providers.fear_greed import FearGreedProvider
from .providers.finnhub import FinnhubProvider
from .providers.frankfurter import FrankfurterProvider
from .providers.fred import FredProvider
from .providers.kraken import KrakenProvider
from .providers.mfapi import MfapiProvider
from .providers.sec_edgar import SecEdgarProvider
from .providers.treasury import TreasuryProvider
from .providers.twelve_data import TwelveDataProvider
from .providers.world_bank import WorldBankProvider
from .providers.yahoo import YahooProvider

PROVIDER_CLASSES = (
    TwelveDataProvider, FinnhubProvider, FredProvider, YahooProvider, BinanceProvider,
    BinanceDatasetsProvider, KrakenProvider, CoinbaseProvider, FrankfurterProvider,
    SecEdgarProvider, WorldBankProvider, TreasuryProvider, DefiLlamaProvider,
    FearGreedProvider, MfapiProvider,
)
CRYPTO_BASES = {
    "BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "BNB", "DOT", "AVAX", "MATIC", "LTC",
    "LINK", "UNI", "USDT", "USDC", "BCH", "ATOM", "XLM", "TRX", "ETC",
}
FIAT = {
    "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY", "INR", "BRL", "MXN",
    "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "ZAR", "SGD", "HKD", "KRW", "TRY", "ILS",
}
CHAINS = {
    "quote": {
        "stock": ("twelve_data", "finnhub", "yahoo"),
        "etf": ("twelve_data", "finnhub", "yahoo"),
        "index": ("twelve_data", "finnhub", "yahoo"),
        "commodity": ("twelve_data", "finnhub", "yahoo"),
        "bond": ("twelve_data", "finnhub", "yahoo"),
        "crypto": ("binance", "kraken", "coinbase", "yahoo", "twelve_data", "finnhub"),
        "forex": ("frankfurter", "twelve_data", "finnhub", "yahoo"),
        "mutual_fund": ("mfapi", "yahoo", "twelve_data"),
    },
    "history": {
        "stock": ("twelve_data", "yahoo", "finnhub"),
        "etf": ("twelve_data", "yahoo", "finnhub"),
        "index": ("twelve_data", "yahoo", "finnhub"),
        "commodity": ("twelve_data", "yahoo", "finnhub"),
        "bond": ("twelve_data", "yahoo", "finnhub"),
        "crypto": ("binance", "binance_datasets", "kraken", "coinbase", "yahoo", "twelve_data"),
        "forex": ("frankfurter", "yahoo", "twelve_data"),
        "mutual_fund": ("mfapi",),
    },
    "financials": ("twelve_data", "finnhub", "yahoo", "sec_edgar"),
    "news": ("finnhub", "twelve_data", "yahoo"),
    "dividends": ("twelve_data", "finnhub", "yahoo"),
    "splits": ("twelve_data", "finnhub", "yahoo"),
    "order_book": ("binance", "kraken", "coinbase"),
    "search": ("finnhub", "yahoo", "sec_edgar"),
    "convert": ("frankfurter",),
    "macro": ("fred", "world_bank", "treasury", "defillama", "fear_greed"),
}
ADJUSTMENT_SENSITIVE = {"stock", "etf", "bond", "index"}


def normalize_asset_class(value):
    if value is None or str(value).strip() == "":
        return None
    key = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "equity": "stock", "stocks": "stock", "equities": "stock", "share": "stock",
        "etfs": "etf", "crypto": "crypto", "cryptocurrency": "crypto", "digital_asset": "crypto",
        "fx": "forex", "currency": "forex", "currencies": "forex",
        "commodities": "commodity", "future": "commodity", "futures": "commodity",
        "indices": "index", "fund": "mutual_fund", "mutual": "mutual_fund", "mf": "mutual_fund",
        "mutual_funds": "mutual_fund", "bonds": "bond", "fixed_income": "bond",
        "macro": "macro", "economic": "macro", "economics": "macro", "indicator": "macro",
    }
    key = aliases.get(key, key)
    if key not in ASSET_CLASSES:
        raise InvalidRequest("Choose a supported asset class: " + ", ".join(ASSET_CLASSES))
    return key


def infer_asset_class(symbol, asset_class=None):
    normalized = normalize_asset_class(asset_class)
    if normalized:
        return normalized
    text = str(symbol or "").strip().upper()
    base = text.split("/")[0].split("-")[0]
    if base in CRYPTO_BASES or any(text.endswith(pair) and text[:-len(pair)] in CRYPTO_BASES
                                   for pair in ("USDT", "USDC", "BUSD", "USD", "EUR")):
        return "crypto"
    if "/" in text or "-" in text:
        left, right = (text.replace("-", "/").split("/", 1) + [""])[:2]
        if left in FIAT and right in FIAT:
            return "forex"
    if text.isdigit():
        return "mutual_fund"
    if len(text) == 6 and text[:3] in FIAT and text[3:] in FIAT:
        return "forex"
    return "stock"


class MarketDataEngine:
    def __init__(self, *, providers=None, cache=None, sleep=None, clock=None,
                 rate_limit_enabled=True, opener=None, persist_health=True):
        self.sleep = time.sleep if sleep is None else sleep
        self.clock = time.monotonic if clock is None else clock
        self.cache = cache or TTLCache(clock=self.clock)
        self.single_flight = SingleFlight()
        self.persist_health = persist_health
        self._lock = threading.RLock()
        if providers is None:
            self.providers = {}
            for provider_class in PROVIDER_CLASSES:
                provider = provider_class(sleep=self.sleep, clock=self.clock, opener=opener,
                                          rate_limit_enabled=rate_limit_enabled)
                self.providers[provider.name] = provider
        elif isinstance(providers, dict):
            self.providers = dict(providers)
        else:
            self.providers = {provider.name: provider for provider in providers}
        self.order = list(self.providers)
        self._circuits = {}          # provider name -> monotonic time until retry after repeated quota/server failures
        self._health = {}
        for name, provider in self.providers.items():
            configured = False
            try:
                configured = bool(provider.configured())
            except Exception:  # noqa: BLE001
                configured = False
            self._health[name] = {
                "provider": name, "configured": configured,
                "status": "unknown" if configured else "unconfigured",
                "last_success_at": None, "last_error_at": None, "last_error": "",
                "last_latency_ms": None, "last_endpoint": "",
                "quota_remaining": None, "quota_limit": None, "quota_reset_at": None,
            }
        self._load_health()

    # ---- health persistence -------------------------------------------------
    def _db(self):
        try:
            from flask import has_app_context  # noqa: PLC0415
            if has_app_context():
                from ..db import get_db  # noqa: PLC0415
                return get_db()
        except Exception:  # noqa: BLE001
            return None
        return None

    def _load_health(self):
        if not self.persist_health:
            return
        connection = self._db()
        if connection is None:
            return
        try:
            rows = connection.execute("SELECT * FROM provider_health").fetchall()
        except Exception:  # noqa: BLE001 - table may not exist outside the app
            return
        for row in rows:
            name = row["provider"] if isinstance(row, dict) or hasattr(row, "keys") else row[0]
            if name not in self._health:
                continue
            record = self._health[name]
            record["last_success_at"] = row["last_success_at"]
            record["last_error_at"] = row["last_error_at"]
            record["last_error"] = row["last_error"] or ""
            record["last_latency_ms"] = row["last_latency_ms"]
            record["last_endpoint"] = row["last_endpoint"] or ""
            record["quota_remaining"] = row["quota_remaining"]
            record["quota_limit"] = row["quota_limit"]
            record["quota_reset_at"] = row["quota_reset_at"]
            if not record["configured"]:
                record["status"] = "unconfigured"
            elif row["status"] in ("ok", "degraded", "error"):
                record["status"] = row["status"]

    def _persist_health(self, name):
        if not self.persist_health:
            return
        connection = self._db()
        if connection is None:
            return
        record = self._health.get(name)
        if not record:
            return
        try:
            with connection:
                connection.execute(
                    "INSERT INTO provider_health (provider, status, configured, last_success_at, last_error_at, "
                    "last_error, last_latency_ms, last_endpoint, quota_remaining, quota_limit, quota_reset_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP) "
                    "ON CONFLICT(provider) DO UPDATE SET status=excluded.status, configured=excluded.configured, "
                    "last_success_at=excluded.last_success_at, last_error_at=excluded.last_error_at, "
                    "last_error=excluded.last_error, last_latency_ms=excluded.last_latency_ms, "
                    "last_endpoint=excluded.last_endpoint, quota_remaining=excluded.quota_remaining, "
                    "quota_limit=excluded.quota_limit, quota_reset_at=excluded.quota_reset_at, updated_at=CURRENT_TIMESTAMP",
                    (name, record["status"], 1 if record["configured"] else 0, record["last_success_at"],
                     record["last_error_at"], record["last_error"], record["last_latency_ms"],
                     record["last_endpoint"], record["quota_remaining"], record["quota_limit"],
                     record["quota_reset_at"]),
                )
        except Exception:  # noqa: BLE001 - monitoring must never break a data request
            pass

    def _record_success(self, provider, latency_ms, endpoint):
        quota = provider.quota() if hasattr(provider, "quota") else {}
        with self._lock:
            record = self._health.setdefault(provider.name, {})
            record.update({
                "provider": provider.name, "configured": True, "status": "ok",
                "last_success_at": utc_now_iso(), "last_latency_ms": int(latency_ms),
                "last_endpoint": endpoint or "", "last_error": record.get("last_error", ""),
                "quota_remaining": quota.get("remaining"), "quota_limit": quota.get("limit"),
                "quota_reset_at": quota.get("reset"),
            })
            record.setdefault("last_error_at", None)
        self._persist_health(provider.name)

    def _record_failure(self, provider, error, latency_ms, endpoint):
        quota = provider.quota() if hasattr(provider, "quota") else {}
        status = "error"
        if isinstance(error, ProviderUnavailable):
            status = "unconfigured"
        elif isinstance(error, ProviderError) and (error.status_code == 429 or (error.status_code or 0) >= 500):
            status = "degraded"
        reason = getattr(error, "reason", str(error))[:300]
        with self._lock:
            record = self._health.setdefault(provider.name, {})
            record.update({
                "provider": provider.name, "configured": bool(provider.configured()),
                "status": status, "last_error_at": utc_now_iso(), "last_error": reason,
                "last_latency_ms": int(latency_ms), "last_endpoint": endpoint or "",
                "quota_remaining": quota.get("remaining"), "quota_limit": quota.get("limit"),
                "quota_reset_at": quota.get("reset"),
            })
            record.setdefault("last_success_at", None)
        self._persist_health(provider.name)

    # ---- provider status ----------------------------------------------------
    def provider_statuses(self):
        statuses = []
        for name in self.order:
            provider = self.providers[name]
            record = dict(self._health.get(name, {}))
            try:
                configured = bool(provider.configured())
            except Exception:  # noqa: BLE001
                configured = False
            if not configured:
                record["status"] = "unconfigured"
            record["configured"] = configured
            record.update({
                "name": name,
                "label": getattr(provider, "label", name),
                "homepage": getattr(provider, "homepage", ""),
                "env_vars": list(getattr(provider, "env_vars", ())),
                "requires_key": bool(getattr(provider, "requires_key", False)),
                "capabilities": list(getattr(provider, "capabilities", ())),
                "attribution": getattr(provider, "attribution", ""),
                "license": getattr(provider, "license_note", ""),
                "cache_ttl_seconds": dict(getattr(provider, "cache_ttl", {})),
                "rate_limit": {"calls": getattr(provider, "rate_limit", (0, 0))[0],
                               "period_seconds": getattr(provider, "rate_limit", (0, 0))[1]},
            })
            statuses.append(record)
        return statuses

    def health(self):
        return {
            "checked_at": utc_now_iso(),
            "providers": self.provider_statuses(),
            "cache": self.cache.stats(),
            "mode_note": "Live/delayed provider data is never replaced with synthetic simulator prices.",
        }

    def check_providers(self, names=None):
        targets = [name for name in self.order if names is None or name in names]
        results = []
        for name in targets:
            provider = self.providers[name]
            record = self._health.get(name, {})
            if not provider.configured():
                record["status"] = "unconfigured"
                results.append({"provider": name, "status": "unconfigured", "error": provider.unavailable_reason()})
                continue
            started = self.clock()
            try:
                provider.probe()
                self._record_success(provider, (self.clock() - started) * 1000, provider.last_endpoint())
                results.append({"provider": name, "status": "ok", "error": ""})
            except Exception as error:  # noqa: BLE001
                self._record_failure(provider, error, (self.clock() - started) * 1000, provider.last_endpoint())
                results.append({"provider": name, "status": self._health[name]["status"],
                                "error": getattr(error, "reason", str(error))[:200]})
        return results

    # ---- call orchestration -------------------------------------------------
    def _fail(self, provider, error, started):
        if isinstance(error, ProviderError):
            failure = error
        elif isinstance(error, MarketDataError):
            failure = ProviderError(provider.name, str(error))
        else:
            failure = ProviderError(provider.name, f"unexpected error: {type(error).__name__}")
        self._record_failure(provider, failure, (self.clock() - started) * 1000,
                             provider.last_endpoint() if hasattr(provider, "last_endpoint") else "")
        if failure.retryable or failure.status_code == 429 or (failure.status_code or 0) >= 500:
            with self._lock:
                self._circuits[provider.name] = self.clock() + 60.0
        return failure

    def _call(self, feature, arguments, action, *, providers=None, provider=None, cache_ttl=None,
              validate=None):
        key = json.dumps({"feature": feature, "arguments": arguments, "provider": provider},
                         sort_keys=True, default=str)
        cached = self.cache.get(key)
        if cached is not None:
            cached["meta"]["cached"] = True
            return cached

        def compute():
            names = list(providers or CHAINS.get(feature, ()))
            if provider:
                names = [provider]
            if not names:
                raise MarketDataUnavailable(feature, [])
            attempts = []
            for name in names:
                adapter = self.providers.get(name)
                if adapter is None:
                    attempts.append({"provider": name, "error": "provider is not registered"})
                    continue
                try:
                    configured = bool(adapter.configured())
                except Exception:  # noqa: BLE001
                    configured = False
                if not configured:
                    reason = adapter.unavailable_reason() if hasattr(adapter, "unavailable_reason") else "not configured"
                    attempts.append({"provider": name, "error": reason})
                    continue
                if feature not in getattr(adapter, "capabilities", ()):
                    attempts.append({"provider": name, "error": f"does not support {feature}"})
                    continue
                with self._lock:
                    circuit_until = self._circuits.get(name, 0)
                if self.clock() < circuit_until:
                    attempts.append({"provider": name, "error": "circuit open after a recent quota or server failure"})
                    continue
                started = self.clock()
                try:
                    from ..agent_runtime import market_request
                    market_request()
                    result = action(adapter)
                    if not isinstance(result, dict) or "data" not in result or "meta" not in result:
                        raise ProviderError(name, "provider returned an invalid result envelope")
                    if result["meta"].get("is_synthetic"):
                        raise ProviderError(name, "simulated data cannot be used as a sourced result")
                    if validate is not None:
                        result = validate(result)
                    result["meta"].setdefault("provider", name)
                    result["meta"]["is_synthetic"] = False
                    result["meta"]["attempted_providers"] = [item["provider"] for item in attempts]
                    result["meta"]["fallback_used"] = bool(attempts)
                    latency = (self.clock() - started) * 1000
                    with self._lock:
                        self._circuits.pop(name, None)
                    self._record_success(adapter, latency, adapter.last_endpoint() if hasattr(adapter, "last_endpoint") else "")
                    ttl = cache_ttl if cache_ttl is not None else getattr(adapter, "cache_ttl", {}).get(feature, 60)
                    self.cache.set(key, result, ttl)
                    return result
                except Exception as error:  # noqa: BLE001 - record and fall back to the next provider
                    failure = self._fail(adapter, error, started)
                    attempts.append(public_failure(failure))
                    continue
            raise MarketDataUnavailable(feature, attempts)

        return self.single_flight.run(key, compute)

    def _clean_quote(self, result):
        data = result.get("data") or {}
        if data.get("price") is None:
            raise NoDataError("provider returned no quote price")
        return result

    def _clean_history(self, start, end, adjusted, asset_class):
        def validate(result):
            meta_value = result["meta"]
            if (adjusted and normalize_asset_class(asset_class) in ADJUSTMENT_SENSITIVE
                    and meta_value.get("adjusted") is False):
                raise ProviderError(meta_value.get("provider", "provider"),
                                    "returned unadjusted history when adjusted history was requested")
            bars = []
            seen = set()
            for item in result.get("data") or []:
                if not isinstance(item, dict) or not item.get("date"):
                    continue
                day = str(item["date"])
                if start and day[:10] < start:
                    continue
                if end and day[:10] > end:
                    continue
                if day in seen:
                    continue
                seen.add(day)
                bars.append(item)
            bars.sort(key=lambda item: str(item["date"]))
            if not bars:
                raise NoDataError("provider returned no bars in the requested range")
            result["data"] = bars
            meta_value["as_of"] = bars[-1]["date"]
            return result
        return validate

    # ---- public API ---------------------------------------------------------
    @staticmethod
    def _require_symbol(symbol):
        text = str(symbol or "").strip()
        if not text:
            raise InvalidRequest("Enter a market symbol.")
        return text

    def quote(self, symbol, asset_class=None, currency=None, provider=None):
        symbol = self._require_symbol(symbol)
        kind = infer_asset_class(symbol, asset_class)
        if kind == "macro":
            raise UnsupportedFeature("Use the macroeconomic series methods for macro indicators.")
        return self._call(
            "quote", {"symbol": symbol, "asset_class": kind, "currency": currency},
            lambda adapter: adapter.quote(symbol, kind, currency),
            providers=CHAINS["quote"][kind], provider=provider, validate=self._clean_quote,
        )

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None, provider=None):
        symbol = self._require_symbol(symbol)
        if interval not in ("1m", "5m", "15m", "30m", "1h", "4h", "6h", "1d", "1wk", "1mo"):
            raise InvalidRequest("Unsupported OHLCV interval.")
        try:
            parsed_start = time.strptime(str(start), "%Y-%m-%d")
            parsed_end = time.strptime(str(end), "%Y-%m-%d")
        except ValueError as error:
            raise InvalidRequest("Use YYYY-MM-DD dates for start and end.") from error
        if str(start) != time.strftime("%Y-%m-%d", parsed_start) or str(end) != time.strftime("%Y-%m-%d", parsed_end):
            raise InvalidRequest("Use YYYY-MM-DD dates for start and end.")
        if end < start:
            raise InvalidRequest("The end date must be on or after the start date.")
        kind = infer_asset_class(symbol, asset_class)
        start_clean = start
        end_clean = end
        return self._call(
            "history",
            {"symbol": symbol, "start": start, "end": end, "interval": interval,
             "adjusted": bool(adjusted), "asset_class": kind},
            lambda adapter: adapter.history(symbol, start, end, interval, bool(adjusted), kind),
            providers=CHAINS["history"][kind], provider=provider,
            validate=self._clean_history(start_clean, end_clean, bool(adjusted), kind),
        )

    def financials(self, symbol, statement="income", period="annual", provider=None):
        symbol = self._require_symbol(symbol)
        if statement not in ("income", "balance", "cashflow") or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        return self._call(
            "financials", {"symbol": symbol, "statement": statement, "period": period},
            lambda adapter: adapter.financials(symbol, statement, period), provider=provider,
        )

    fundamentals = financials

    def news(self, symbol=None, limit=10, provider=None):
        limit = min(max(int(limit), 1), 50)
        return self._call(
            "news", {"symbol": symbol, "limit": limit},
            lambda adapter: adapter.news(symbol, limit), provider=provider,
        )

    def dividends(self, symbol, provider=None):
        symbol = self._require_symbol(symbol)
        return self._call("dividends", {"symbol": symbol},
                          lambda adapter: adapter.dividends(symbol), provider=provider)

    def splits(self, symbol, provider=None):
        symbol = self._require_symbol(symbol)
        return self._call("splits", {"symbol": symbol},
                          lambda adapter: adapter.splits(symbol), provider=provider)

    def order_book(self, symbol, limit=20, provider=None):
        symbol = self._require_symbol(symbol)
        limit = min(max(int(limit), 1), 100)
        return self._call(
            "order_book", {"symbol": symbol, "limit": limit},
            lambda adapter: adapter.order_book(symbol, limit), provider=provider,
        )

    def search(self, query, asset_class=None, provider=None):
        query = str(query or "").strip()
        if not query:
            raise InvalidRequest("Enter a search query.")
        kind = normalize_asset_class(asset_class)
        if kind == "mutual_fund":
            names = ("mfapi",)
        elif kind == "macro":
            names = ("fred",)
        else:
            names = CHAINS["search"]
        return self._call(
            "search", {"query": query, "asset_class": kind},
            lambda adapter: adapter.search(query), provider=provider, providers=names,
        )

    def convert(self, amount, base, quote, date=None, provider=None):
        try:
            amount = float(amount)
        except (TypeError, ValueError) as error:
            raise InvalidRequest("Enter a numeric amount.") from error
        if amount != amount or amount in (float("inf"), float("-inf")):
            raise InvalidRequest("Enter a finite amount.")
        base = str(base or "").strip().upper()
        quote = str(quote or "").strip().upper()
        if len(base) != 3 or len(quote) != 3 or not base.isalpha() or not quote.isalpha():
            raise InvalidRequest("Use three-letter currency codes for base and quote.")
        return self._call(
            "convert", {"amount": amount, "base": base, "quote": quote, "date": date},
            lambda adapter: adapter.convert(amount, base, quote, date), provider=provider,
        )

    def macro(self, kind, provider=None, **kwargs):
        kind = str(kind or "").strip().lower()
        mapping = {
            "fred": ("fred", lambda adapter: adapter.macro(
                kwargs.get("series_id"), kwargs.get("start"), kwargs.get("end"),
                kwargs.get("frequency"), kwargs.get("units"))),
            "world_bank": ("world_bank", lambda adapter: adapter.macro(
                kwargs.get("indicator"), kwargs.get("country", "US"), kwargs.get("start"), kwargs.get("end"),
                currency=kwargs.get("currency"))),
            "treasury": ("treasury", lambda adapter: adapter.macro(
                kwargs.get("dataset", "debt_to_penny"), kwargs.get("start"), kwargs.get("end"),
                kwargs.get("limit", 100))),
            "defillama": ("defillama", lambda adapter: adapter.macro(
                kwargs.get("action", "protocols"), kwargs.get("slug"), kwargs.get("limit", 50))),
            "fear_greed": ("fear_greed", lambda adapter: adapter.macro(kwargs.get("limit", 30))),
        }
        if kind not in mapping:
            raise InvalidRequest("Choose macro provider kind: " + ", ".join(sorted(mapping)))
        name, action = mapping[kind]
        providers = (name,)
        args = {**kwargs, "kind": kind}
        return self._call(
            "macro", args, action, providers=providers, provider=provider or name,
            cache_ttl=self.providers[name].cache_ttl.get("macro", 21600) if name in self.providers else 21600,
        )

    def clear_cache(self):
        self.cache.clear()
