"""Base class and shared helpers for provider adapters."""

import os
from datetime import date, datetime, timezone

from ..base import (
    InvalidRequest, NoDataError, ProviderError, ProviderUnavailable, UnsupportedFeature,
    meta,
)
from ..http import MAX_BYTES, HttpClient


def as_float(value):
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # reject NaN


def as_int(value):
    number = as_float(value)
    return int(number) if number is not None else None


def iso_from_unix(value, milliseconds=False):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if milliseconds:
        number /= 1000.0
    return datetime.fromtimestamp(number, tz=timezone.utc).replace(microsecond=0).isoformat()


def date_from_iso(value):
    return date.fromisoformat(str(value)[:10]).isoformat()


def parse_date(value, field="date"):
    try:
        parsed = date.fromisoformat(str(value))
    except (TypeError, ValueError) as error:
        raise InvalidRequest(f"{field} must use YYYY-MM-DD format.") from error
    if parsed.isoformat() != str(value):
        raise InvalidRequest(f"{field} must use YYYY-MM-DD format.")
    return parsed.isoformat()


def normalize_symbol(symbol):
    import re  # noqa: PLC0415

    clean = str(symbol or "").strip().upper()
    if not clean or len(clean) > 40 or not re.fullmatch(r"[A-Z0-9][A-Z0-9.^=/_:-]{0,39}", clean):
        raise InvalidRequest("Enter a valid market symbol.")
    return clean


def bar(date_value, opening, high, low, close, volume=None):
    values = {
        "date": str(date_value)[:10] if len(str(date_value)) == 10 else str(date_value),
        "open": as_float(opening),
        "high": as_float(high),
        "low": as_float(low),
        "close": as_float(close),
        "volume": as_float(volume) if volume is not None else None,
    }
    if values["close"] is None or values["open"] is None:
        raise ProviderError("provider", "provider returned an incomplete OHLC bar")
    if values["high"] is None:
        values["high"] = max(values["open"], values["close"])
    if values["low"] is None:
        values["low"] = min(values["open"], values["close"])
    if values["low"] > min(values["open"], values["close"]) or values["high"] < max(values["open"], values["close"]):
        raise ProviderError("provider", "provider returned inconsistent OHLC values")
    return values


class Provider:
    """Interface implemented by every market data adapter."""

    name = "base"
    label = "Base"
    homepage = ""
    env_vars = ()
    requires_key = False
    capabilities = ()
    attribution = ""
    license_note = ""
    cache_ttl = {"quote": 15, "history": 900, "financials": 21600, "news": 300,
                 "dividends": 86400, "splits": 86400, "order_book": 5, "search": 3600,
                 "convert": 3600, "macro": 21600}
    rate_limit = (120, 60.0)
    timeout = 15
    max_retries = 2
    backoff = 0.25
    max_bytes = MAX_BYTES

    def __init__(self, *, sleep=None, clock=None, opener=None, rate_limit_enabled=True):
        import time  # noqa: PLC0415

        sleep = time.sleep if sleep is None else sleep
        clock = time.monotonic if clock is None else clock
        rate_limit = self.rate_limit if rate_limit_enabled else (1, 0)
        self.http = HttpClient(
            self.name, timeout=self.timeout, max_retries=self.max_retries, backoff=self.backoff,
            sleep=sleep, clock=clock, rate_limit=rate_limit, opener=opener, max_bytes=self.max_bytes,
        )

    def api_key(self):
        for variable in self.env_vars:
            value = os.environ.get(variable, "").strip()
            if value:
                return value
        return ""

    def configured(self):
        return True if not self.requires_key else bool(self.api_key())

    def unavailable_reason(self):
        if not self.configured():
            return "Set " + " or ".join(self.env_vars)
        return ""

    def require_configured(self):
        if not self.configured():
            raise ProviderUnavailable(self.name, "missing credentials; set " + " or ".join(self.env_vars))
        return True

    def result(self, data, **fields):
        fields.setdefault("attribution", self.attribution)
        fields.setdefault("license_note", self.license_note)
        return {"data": data, "meta": meta(self.name, **fields)}

    def quota(self):
        quota = self.http.last_quota or {}
        return {
            "remaining": quota.get("remaining"),
            "limit": quota.get("limit"),
            "reset": quota.get("reset"),
        }

    def last_endpoint(self):
        return self.http.last_endpoint

    def _json(self, url, *, params=None, headers=None, timeout=None):
        self.require_configured()
        payload = self.http.get_json(url, params=params, headers=headers, timeout=timeout)
        self._raise_payload_error(payload)
        return payload

    def _bytes(self, url, *, params=None, headers=None, timeout=None):
        self.require_configured()
        return self.http.get_bytes(url, params=params, headers=headers, timeout=timeout)

    def _raise_payload_error(self, payload):
        if isinstance(payload, dict):
            status = payload.get("status") or payload.get("s")
            code = payload.get("code")
            if status in ("error", "fail") or (code is not None and isinstance(payload.get("message"), str)
                                                and "error" in str(code).lower()):
                message = payload.get("message") or payload.get("error") or "provider error"
                if isinstance(message, dict):
                    message = message.get("message") or "provider error"
                raise ProviderError(self.name, str(message)[:200])

    # Capability methods. Adapters override the ones they support.
    def probe(self):
        raise UnsupportedFeature(self.name, "does not implement a health probe")

    def quote(self, symbol, asset_class=None, currency=None):
        raise UnsupportedFeature(self.name, "does not support quotes")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        raise UnsupportedFeature(self.name, "does not support historical OHLCV")

    def financials(self, symbol, statement="income", period="annual"):
        raise UnsupportedFeature(self.name, "does not support financial statements")

    def news(self, symbol=None, limit=10):
        raise UnsupportedFeature(self.name, "does not support news")

    def dividends(self, symbol):
        raise UnsupportedFeature(self.name, "does not support dividends")

    def splits(self, symbol):
        raise UnsupportedFeature(self.name, "does not support splits")

    def order_book(self, symbol, limit=20):
        raise UnsupportedFeature(self.name, "does not support order books")

    def search(self, query):
        raise UnsupportedFeature(self.name, "does not support symbol search")

    def convert(self, amount, base, quote, date=None):
        raise UnsupportedFeature(self.name, "does not support currency conversion")

    def macro(self, **kwargs):
        raise UnsupportedFeature(self.name, "does not support macroeconomic data")

    def no_data(self, what):
        raise NoDataError(f"{self.name} returned no {what}")

    @staticmethod
    def require_range(start, end):
        start = parse_date(start, "start")
        end = parse_date(end, "end")
        if end < start:
            raise InvalidRequest("The end date must be on or after the start date.")
        return start, end
