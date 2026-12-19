"""Centralized multi-provider market data engine with fallback, cache and health."""

import json
import math
import os
import threading
import time
from datetime import datetime, timezone

from .. import instruments as identities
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
        self._failure_counts = {}
        self._usage = {}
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
        self._load_usage()

    def _load_usage(self):
        if not self.persist_health:
            return
        connection = self._db()
        if connection is None:
            return
        try:
            day, month = self._period_keys()
            for name in self.order:
                today = connection.execute(
                    "SELECT COALESCE(SUM(CASE WHEN cache_hit=0 THEN 1 ELSE 0 END),0),"
                    "COALESCE(SUM(cache_hit),0),COALESCE(SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END),0) "
                    "FROM provider_requests WHERE provider=? AND day=?", (name, day)
                ).fetchone()
                monthly = connection.execute(
                    "SELECT COUNT(*) FROM provider_requests WHERE provider=? AND month=? AND cache_hit=0",
                    (name, month),
                ).fetchone()[0]
                record = self._usage_record(name)
                record["requests_today"] = int(today[0] or 0)
                record["cache_hits_today"] = int(today[1] or 0)
                record["errors_today"] = int(today[2] or 0)
                record["requests_month"] = int(monthly or 0)
        except Exception:  # noqa: BLE001 - usage persistence is optional
            pass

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

    # ---- usage budgets and free-tier accounting ----------------------------
    def _period_keys(self):
        now = datetime.now(timezone.utc)
        return now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")

    def _usage_record(self, name):
        day, month = self._period_keys()
        record = self._usage.get(name)
        if record is None or record.get("day") != day or record.get("month") != month:
            record = {
                "day": day, "month": month, "requests_today": 0, "requests_month": 0,
                "cache_hits_today": 0, "budget_denied_today": 0, "errors_today": 0,
                "last_request_at": None, "last_error": "",
            }
            self._usage[name] = record
        return record

    def _budget_limit(self, name, period):
        """Configurable provider budgets. 0 (default) means no configured cap."""
        key_name = name.upper().replace("-", "_")
        suffix = "DAILY" if period == "daily" else "MONTHLY"
        for variable in (
            f"FINOS_PROVIDER_{key_name}_{suffix}_BUDGET",
            f"FINOS_PROVIDER_{suffix}_BUDGET",
        ):
            raw = os.environ.get(variable)
            if raw not in (None, ""):
                try:
                    return max(0, int(raw))
                except ValueError:
                    pass
        try:
            from flask import current_app, has_app_context  # noqa: PLC0415
            if has_app_context():
                value = current_app.config.get(f"MARKET_DATA_{suffix}_BUDGET")
                if value is not None:
                    return max(0, int(value))
        except Exception:  # noqa: BLE001
            pass
        return 0

    def _record_usage(self, name, capability, *, cache_hit=False, latency_ms=None, ok=True, error=""):
        with self._lock:
            record = self._usage_record(name)
            if cache_hit:
                record["cache_hits_today"] += 1
            else:
                record["requests_today"] += 1
                record["requests_month"] += 1
                record["last_request_at"] = utc_now_iso()
            if not ok:
                record["errors_today"] += 1
                record["last_error"] = str(error)[:160]
                if error == "budget":
                    record["budget_denied_today"] += 1
                    record["requests_today"] -= 1
                    record["requests_month"] -= 1
        connection = self._db()
        if connection is None:
            return
        day, month = self._period_keys()
        try:
            with connection:
                connection.execute(
                    "INSERT INTO provider_requests(provider,capability,day,month,cache_hit,latency_ms,ok,error) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (name, capability, day, month, 1 if cache_hit else 0,
                     int(latency_ms) if latency_ms is not None else None, 1 if ok else 0, str(error)[:160]),
                )
        except Exception:  # noqa: BLE001 - usage logging must never break a data request
            pass

    def _budget_exhausted(self, name):
        record = self._usage_record(name)
        daily = self._budget_limit(name, "daily")
        monthly = self._budget_limit(name, "monthly")
        if daily and record["requests_today"] >= daily:
            return f"daily request budget ({daily}) reached"
        if monthly and record["requests_month"] >= monthly:
            return f"monthly request budget ({monthly}) reached"
        return ""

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
            usage = dict(self._usage_record(name))
            daily = self._budget_limit(name, "daily")
            monthly = self._budget_limit(name, "monthly")
            total = usage["requests_today"] + usage["cache_hits_today"]
            usage.update({
                "daily_budget": daily or None,
                "monthly_budget": monthly or None,
                "daily_budget_remaining": max(0, daily - usage["requests_today"]) if daily else None,
                "monthly_budget_remaining": max(0, monthly - usage["requests_month"]) if monthly else None,
                "cache_hit_rate": round(usage["cache_hits_today"] / total, 3) if total else 0.0,
            })
            age = None
            if record.get("last_success_at"):
                try:
                    stamp = datetime.fromisoformat(str(record["last_success_at"]).replace("Z", "+00:00"))
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=timezone.utc)
                    age = max(0, int((datetime.now(timezone.utc) - stamp).total_seconds()))
                except ValueError:
                    age = None
            record["last_success_age_seconds"] = age
            record["usage"] = usage
            record["fallback_status"] = "available" if provider in CHAINS.get("quote", {}).get("stock", ()) else "not primary for stock quotes"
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
        cache_stats = self.cache.stats()
        total_cache = cache_stats["hits"] + cache_stats["misses"]
        return {
            "checked_at": utc_now_iso(),
            "providers": self.provider_statuses(),
            "cache": {**cache_stats, "hit_rate": round(cache_stats["hits"] / total_cache, 3) if total_cache else 0.0},
            "budgets": {
                "daily_default": self._budget_limit("default", "daily") or None,
                "monthly_default": self._budget_limit("default", "monthly") or None,
                "note": "Missing budgets mean no configured cap. Never upgrade plans or incur charges automatically.",
            },
            "fallback": {feature: list(chain) if isinstance(chain, dict) else list(chain)
                         for feature, chain in CHAINS.items()},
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
                count = self._failure_counts.get(provider.name, 0) + 1
                self._failure_counts[provider.name] = count
                backoff = min(600.0, 60.0 * (2 ** min(count - 1, 4)))
                self._circuits[provider.name] = self.clock() + backoff
        return failure

    def _call(self, feature, arguments, action, *, providers=None, provider=None, cache_ttl=None,
              validate=None, symbol=None, asset_class=None):
        key = json.dumps({"feature": feature, "arguments": arguments, "provider": provider},
                         sort_keys=True, default=str)
        cached = self.cache.get(key)
        if cached is not None:
            cached["meta"]["cached"] = True
            cached["meta"]["data_mode"] = _data_mode(cached["meta"])
            provider_name = cached["meta"].get("provider")
            if provider_name and provider_name in self.providers:
                self._record_usage(provider_name, feature, cache_hit=True)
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
                budget_error = self._budget_exhausted(name)
                if budget_error:
                    self._record_usage(name, feature, cache_hit=False, ok=False, error="budget")
                    attempts.append({"provider": name, "error": budget_error})
                    continue
                mapped = symbol
                identity = None
                if symbol is not None and symbol != "":
                    mapped, identity = identities.provider_symbol(symbol, name, asset_class)
                    if mapped is None:
                        attempts.append({"provider": name, "error": "no verified provider symbol mapping for this instrument"})
                        continue
                started = self.clock()
                try:
                    from ..agent_runtime import market_request
                    market_request()
                    result = action(adapter, mapped)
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
                    if symbol:
                        result["meta"]["requested_symbol"] = symbol
                        result["meta"]["provider_symbol"] = mapped
                        result["meta"]["identity"] = identities.identity_metadata(
                            identity["symbol"] if identity else symbol, name
                        )
                    result["meta"]["data_mode"] = _data_mode(result["meta"])
                    latency = (self.clock() - started) * 1000
                    with self._lock:
                        self._circuits.pop(name, None)
                        self._failure_counts.pop(name, None)
                    self._record_success(adapter, latency, adapter.last_endpoint() if hasattr(adapter, "last_endpoint") else "")
                    self._record_usage(name, feature, cache_hit=False, latency_ms=latency, ok=True)
                    ttl = cache_ttl if cache_ttl is not None else getattr(adapter, "cache_ttl", {}).get(feature, 60)
                    self.cache.set(key, result, ttl)
                    return result
                except Exception as error:  # noqa: BLE001 - record and fall back to the next provider
                    failure = self._fail(adapter, error, started)
                    self._record_usage(name, feature, cache_hit=False,
                                       latency_ms=(self.clock() - started) * 1000,
                                       ok=False, error=getattr(error, "reason", str(error)))
                    attempts.append(public_failure(failure))
                    continue
            raise MarketDataUnavailable(feature, attempts)

        return self.single_flight.run(key, compute)

    def _clean_quote(self, result):
        data = result.get("data") or {}
        price = data.get("price")
        if (
            isinstance(price, bool)
            or not isinstance(price, (int, float))
            or not math.isfinite(price)
            or price <= 0
        ):
            raise NoDataError("provider returned no usable quote price")
        currency = data.get("currency")
        if currency is not None:
            code = str(currency).strip().upper()
            # ISO fiat codes are three letters; stablecoin quote assets such as
            # USDT/USDC are explicit 4-letter codes and are never relabelled USD.
            if not (3 <= len(code) <= 5 and code.isascii() and code.isalpha()):
                raise ProviderError("provider", "provider returned an invalid quote currency")
            data["currency"] = code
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
                numeric = {}
                for field in ("open", "high", "low", "close"):
                    raw = item.get(field)
                    if isinstance(raw, bool):
                        raise ProviderError(meta_value.get("provider", "provider"), "provider returned malformed OHLC data")
                    try:
                        number = float(raw)
                    except (TypeError, ValueError):
                        raise ProviderError(meta_value.get("provider", "provider"), "provider returned malformed OHLC data") from None
                    if not math.isfinite(number) or number <= 0:
                        raise ProviderError(meta_value.get("provider", "provider"), "provider returned malformed OHLC data")
                    numeric[field] = number
                if numeric["high"] < max(numeric["open"], numeric["close"]) or numeric["low"] > min(numeric["open"], numeric["close"]):
                    raise ProviderError(meta_value.get("provider", "provider"), "provider returned inconsistent OHLC values")
                item.update(numeric)
                volume = item.get("volume")
                if volume is not None:
                    try:
                        volume = float(volume)
                    except (TypeError, ValueError):
                        raise ProviderError(meta_value.get("provider", "provider"), "provider returned malformed volume") from None
                    if not math.isfinite(volume) or volume < 0:
                        raise ProviderError(meta_value.get("provider", "provider"), "provider returned malformed volume")
                    item["volume"] = volume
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
            lambda adapter, mapped: adapter.quote(mapped, kind, currency),
            providers=CHAINS["quote"][kind], provider=provider, validate=self._clean_quote,
            symbol=symbol, asset_class=kind,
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
            lambda adapter, mapped: adapter.history(mapped, start, end, interval, bool(adjusted), kind),
            providers=CHAINS["history"][kind], provider=provider,
            validate=self._clean_history(start_clean, end_clean, bool(adjusted), kind),
            symbol=symbol, asset_class=kind,
        )

    def financials(self, symbol, statement="income", period="annual", provider=None):
        symbol = self._require_symbol(symbol)
        if statement not in ("income", "balance", "cashflow") or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        return self._call(
            "financials", {"symbol": symbol, "statement": statement, "period": period},
            lambda adapter, mapped: adapter.financials(mapped, statement, period), provider=provider,
            symbol=symbol, asset_class="stock",
        )

    fundamentals = financials

    def news(self, symbol=None, limit=10, provider=None):
        limit = min(max(int(limit), 1), 50)
        symbol = str(symbol).strip() if symbol is not None else None
        return self._call(
            "news", {"symbol": symbol, "limit": limit},
            lambda adapter, mapped: adapter.news(mapped, limit), provider=provider,
            symbol=symbol or None, asset_class="stock" if symbol else None,
        )

    def dividends(self, symbol, provider=None):
        symbol = self._require_symbol(symbol)
        return self._call("dividends", {"symbol": symbol},
                          lambda adapter, mapped: adapter.dividends(mapped), provider=provider,
                          symbol=symbol, asset_class="stock")

    def splits(self, symbol, provider=None):
        symbol = self._require_symbol(symbol)
        return self._call("splits", {"symbol": symbol},
                          lambda adapter, mapped: adapter.splits(mapped), provider=provider,
                          symbol=symbol, asset_class="stock")

    def order_book(self, symbol, limit=20, provider=None):
        symbol = self._require_symbol(symbol)
        limit = min(max(int(limit), 1), 100)
        kind = infer_asset_class(symbol)
        return self._call(
            "order_book", {"symbol": symbol, "limit": limit},
            lambda adapter, mapped: adapter.order_book(mapped, limit), provider=provider,
            symbol=symbol, asset_class=kind,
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
            lambda adapter, _mapped: adapter.search(query), provider=provider, providers=names,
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
            lambda adapter, _mapped: adapter.convert(amount, base, quote, date), provider=provider,
        )

    def macro(self, kind, provider=None, **kwargs):
        kind = str(kind or "").strip().lower()
        mapping = {
            "fred": ("fred", lambda adapter, _mapped: adapter.macro(
                kwargs.get("series_id"), kwargs.get("start"), kwargs.get("end"),
                kwargs.get("frequency"), kwargs.get("units"))),
            "world_bank": ("world_bank", lambda adapter, _mapped: adapter.macro(
                kwargs.get("indicator"), kwargs.get("country", "US"), kwargs.get("start"), kwargs.get("end"),
                currency=kwargs.get("currency"))),
            "treasury": ("treasury", lambda adapter, _mapped: adapter.macro(
                kwargs.get("dataset", "debt_to_penny"), kwargs.get("start"), kwargs.get("end"),
                kwargs.get("limit", 100))),
            "defillama": ("defillama", lambda adapter, _mapped: adapter.macro(
                kwargs.get("action", "protocols"), kwargs.get("slug"), kwargs.get("limit", 50))),
            "fear_greed": ("fear_greed", lambda adapter, _mapped: adapter.macro(kwargs.get("limit", 30))),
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


def _data_mode(meta):
    """Distinct label: historical, delayed external, recent external, cached or synthetic."""
    if meta.get("is_synthetic"):
        return "synthetic_simulation"
    status = str(meta.get("market_status") or "").lower()
    if status == "historical":
        mode = "historical_data"
    elif meta.get("realtime"):
        mode = "recent_external_realtime"
    elif meta.get("delayed") or status in ("delayed", "eod", "closed"):
        mode = "delayed_external_data"
    else:
        mode = "recent_external_data"
    if meta.get("cached"):
        mode = "stale_cached_" + mode if meta.get("stale") else "cached_" + mode
    return mode
