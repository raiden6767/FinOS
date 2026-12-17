"""Kraken public market data API adapter (keyless)."""

from datetime import datetime, timezone

from ..base import InvalidRequest, NoDataError, ProviderError
from .base import Provider, as_float, bar, iso_from_unix, normalize_symbol

PAIR_ALIASES = {"BTC": "XBT", "XBT": "XBT", "DOGE": "XDG"}


def kraken_pair(symbol):
    clean = normalize_symbol(symbol)
    if "/" in clean:
        base, quote = clean.split("/", 1)
    elif "-" in clean:
        base, quote = clean.split("-", 1)
    else:
        for quote in ("USDT", "USDC", "USD", "EUR", "GBP", "BTC", "ETH"):
            if clean.endswith(quote) and len(clean) > len(quote):
                base, quote = clean[:-len(quote)], quote
                break
        else:
            base, quote = clean, "USD"
    base = PAIR_ALIASES.get(base, base)
    quote = PAIR_ALIASES.get(quote, quote)
    pair = base + quote
    if not pair.isalnum():
        raise InvalidRequest("Use a Kraken pair such as XBTUSD or BTC/USD.")
    return pair, quote


class KrakenProvider(Provider):
    name = "kraken"
    label = "Kraken Public API"
    homepage = "https://www.kraken.com"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "order_book")
    attribution = "Market data from Kraken public endpoints."
    license_note = "Public market data only; respect Kraken API terms and rate limits."
    rate_limit = (60, 60.0)
    timeout = 20
    BASE = "https://api.kraken.com/0/public"
    INTERVALS = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440, "1wk": 10080}

    def _json(self, url, **kwargs):
        payload = super()._json(url, **kwargs)
        errors = payload.get("error") if isinstance(payload, dict) else None
        if errors:
            raise ProviderError(self.name, "; ".join(str(item) for item in errors)[:200])
        return payload

    def probe(self):
        payload = self._json(self.BASE + "/Time")
        return self.result({"ok": bool(payload.get("result"))}, market_status="realtime", currency=None)

    def quote(self, symbol, asset_class=None, currency=None):
        pair, quote = kraken_pair(symbol)
        payload = self._json(self.BASE + "/Ticker", params={"pair": pair})
        result = payload.get("result") if isinstance(payload, dict) else None
        if not result:
            self.no_data(f"quote for {pair}")
        key = next(iter(result))
        row = result[key]
        price = as_float((row.get("c") or [None])[0])
        if price is None:
            self.no_data(f"quote for {pair}")
        return self.result({
            "symbol": pair, "name": None, "price": price, "currency": currency or quote,
            "open": as_float(row.get("o")),
            "high": as_float((row.get("h") or [None])[-1]),
            "low": as_float((row.get("l") or [None])[-1]),
            "previous_close": as_float(row.get("o")),
            "change": None, "change_percent": None,
            "volume": as_float((row.get("v") or [None])[-1]),
            "bid": as_float((row.get("b") or [None])[0]),
            "ask": as_float((row.get("a") or [None])[0]),
            "timestamp": iso_from_unix(row.get("t")),
        }, currency=currency or quote, as_of=iso_from_unix(row.get("t")),
            realtime=True, delayed=False, market_status="realtime", quote_asset=quote)

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        pair, quote = kraken_pair(symbol)
        start, end = self.require_range(start, end)
        minutes = self.INTERVALS.get(interval)
        if minutes is None:
            raise InvalidRequest("Unsupported interval for Kraken.")
        since = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
        rows = []
        for _page in range(5):
            payload = self._json(self.BASE + "/OHLC", params={"pair": pair, "interval": minutes, "since": since})
            result = payload.get("result") if isinstance(payload, dict) else None
            if not result:
                break
            key = next((name for name in result if name != "last"), None)
            batch = result.get(key, []) if key else []
            if not batch:
                break
            for row in batch:
                stamp = iso_from_unix(row[0])
                day = stamp[:10] if interval in ("1d", "1wk") else stamp
                if day[:10] > end:
                    continue
                rows.append(bar(day, row[1], row[2], row[3], row[4], row[6]))
            last = result.get("last")
            if not last or len(batch) < 700:
                break
            since = int(last)
        unique = {item["date"]: item for item in rows if start <= item["date"][:10] <= end}
        bars = sorted(unique.values(), key=lambda item: item["date"])
        if not bars:
            self.no_data(f"history for {pair}")
        return self.result(bars, currency=quote, as_of=bars[-1]["date"], market_status="historical",
                           adjusted=False, interval=interval,
                           adjustment_note="Kraken OHLC data is unadjusted market data.")

    def order_book(self, symbol, limit=20):
        pair, quote = kraken_pair(symbol)
        count = min(max(int(limit), 1), 100)
        payload = self._json(self.BASE + "/Depth", params={"pair": pair, "count": count})
        result = payload.get("result") if isinstance(payload, dict) else None
        if not result:
            self.no_data(f"order book for {pair}")
        key = next(iter(result))
        row = result[key]
        bids = [[as_float(price), as_float(size)] for price, size, *_rest in row.get("bids", [])]
        asks = [[as_float(price), as_float(size)] for price, size, *_rest in row.get("asks", [])]
        return self.result({"symbol": pair, "bids": bids, "asks": asks},
                           currency=quote, as_of=None, realtime=True, delayed=False, market_status="realtime")
