"""Shared types, metadata and errors for the multi-provider market data engine."""

from datetime import datetime, timezone

ASSET_CLASSES = (
    "stock", "etf", "crypto", "forex", "commodity", "index",
    "mutual_fund", "bond", "macro",
)
CAPABILITIES = (
    "quote", "history", "financials", "news", "dividends", "splits",
    "order_book", "search", "convert", "macro",
)


class MarketDataError(Exception):
    """Base class for market data failures."""


class InvalidRequest(MarketDataError):
    """The caller supplied an invalid symbol, date range or option."""


class UnsupportedFeature(MarketDataError):
    """The requested capability is not supported by a provider or engine."""


class ProviderError(MarketDataError):
    """A provider failed or returned unusable data. ``reason`` contains no secrets."""

    def __init__(self, provider, reason="provider request failed", *, retryable=False,
                 status_code=None, endpoint=""):
        super().__init__(f"{provider}: {reason}")
        self.provider = provider
        self.reason = reason
        self.retryable = retryable
        self.status_code = status_code
        self.endpoint = endpoint


class ProviderUnavailable(ProviderError):
    """The provider is not configured or its optional dependency is missing."""


class MarketDataUnavailable(MarketDataError):
    """Every compatible provider failed. Synthetic data is never substituted."""

    def __init__(self, feature, attempts):
        self.feature = feature
        self.attempts = attempts
        summary = "; ".join(f"{item['provider']}: {item['error']}" for item in attempts) or "no compatible provider"
        super().__init__(f"No live provider could satisfy {feature}. {summary}")


class NoDataError(MarketDataError):
    """A provider answered successfully but had no records for the request."""


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc_now_iso():
    return utc_now().isoformat()


def meta(provider, *, source=None, as_of=None, currency=None, realtime=False, delayed=False,
         market_status="unknown", adjusted=None, attribution="", license_note="",
         cached=False, extra=None, **fields):
    """Build the standard source metadata attached to every result."""
    value = {
        "provider": provider,
        "source": source or provider,
        "fetched_at": utc_now_iso(),
        "as_of": as_of,
        "currency": currency,
        "realtime": bool(realtime),
        "delayed": bool(delayed),
        "market_status": market_status,
        "adjusted": adjusted,
        "attribution": attribution,
        "license": license_note,
        "cached": bool(cached),
        "is_synthetic": False,
    }
    if extra:
        value.update(extra)
    value.update(fields)
    return value


def envelope(data, meta_value):
    return {"data": data, "meta": meta_value}


def public_failure(error):
    """Convert an exception into a safe API error object without request URLs or keys."""
    if isinstance(error, ProviderError):
        return {"provider": error.provider, "error": error.reason, "retryable": bool(error.retryable)}
    return {"provider": "engine", "error": str(error), "retryable": False}
