"""Binance public market data API adapter (keyless)."""

from datetime import datetime, timezone

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, bar, iso_from_unix, normalize_symbol


def binance_symbol(symbol):
    clean = normalize_symbol(symbol).replace("/", "").replace("-", "")
    if not clean.isalnum():
        raise InvalidRequest("Use a Binance symbol such as BTCUSDT or BTC/USDT.")
    for quote in ("USDT", "USDC", "BUSD", "BTC", "ETH", "EUR", "USD"):
        if clean.endswith(quote) and len(clean) > len(quote):
            return clean
    return clean + "USDT"


class BinanceProvider(Provider):
    name = "binance"
    label = "Binance Public API"
    homepage = "https://www.binance.com"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "order_book")
    attribution = "Market data from Binance public endpoints."
    license_note = "Public market data only; no account or trading access. Respect Binance API limits."
    rate_limit = (1200, 60.0)
    timeout = 15
    BASE = "https://api.binance.com"
    INTERVALS = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1h",
                 "4h": "4h", "1d": "1d", "1wk": "1w", "1mo": "1M"}

    def probe(self):
        payload = self._json(self.BASE + "/api/v3/ping")
        return self.result({"ok": payload == {}}, market_status="realtime", currency=None)

    def _base_quote(self, symbol):
        clean = binance_symbol(symbol)
        for quote in ("USDT", "USDC", "BUSD", "BTC", "ETH", "EUR", "USD"):
            if clean.endswith(quote) and len(clean) > len(quote):
                return clean, quote
        return clean, "USDT"

    def quote(self, symbol, asset_class=None, currency=None):
        pair, quote_asset = self._base_quote(symbol)
        payload = self._json(self.BASE + "/api/v3/ticker/24hr", params={"symbol": pair})
        price = as_float(payload.get("lastPrice"))
        if price is None:
            self.no_data(f"quote for {pair}")
        return self.result({
            "symbol": pair,
            "base_asset": payload.get("symbol", pair)[:-len(quote_asset)] if payload.get("symbol") else None,
            "name": None,
            "price": price,
            "currency": currency or quote_asset,
            "open": as_float(payload.get("openPrice")),
            "high": as_float(payload.get("highPrice")),
            "low": as_float(payload.get("lowPrice")),
            "previous_close": as_float(payload.get("prevClosePrice")),
            "change": as_float(payload.get("priceChange")),
            "change_percent": as_float(payload.get("priceChangePercent")),
            "volume": as_float(payload.get("volume")),
            "quote_volume": as_float(payload.get("quoteVolume")),
            "bid": as_float(payload.get("bidPrice")),
            "ask": as_float(payload.get("askPrice")),
            "timestamp": iso_from_unix(payload.get("closeTime"), milliseconds=True),
        }, currency=currency or quote_asset, as_of=iso_from_unix(payload.get("closeTime"), milliseconds=True),
            realtime=True, delayed=False, market_status="realtime", quote_asset=quote_asset)

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        pair, quote_asset = self._base_quote(symbol)
        start, end = self.require_range(start, end)
        mapped = self.INTERVALS.get(interval)
        if mapped is None:
            raise InvalidRequest("Unsupported interval for Binance.")
        start_ms = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp() * 1000)
        end_ms = int((datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp() + 86400) * 1000)
        rows = self._json(self.BASE + "/api/v3/klines", params={
            "symbol": pair, "interval": mapped, "startTime": start_ms, "endTime": end_ms, "limit": 1000,
        })
        if not isinstance(rows, list) or not rows:
            self.no_data(f"history for {pair}")
        bars = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            stamp = iso_from_unix(row[0], milliseconds=True)
            bars.append(bar(stamp[:10] if interval in ("1d", "1wk", "1mo") else stamp,
                            row[1], row[2], row[3], row[4], row[5]))
        if not bars:
            self.no_data(f"history for {pair}")
        bars.sort(key=lambda item: item["date"])
        return self.result(bars, currency=quote_asset, as_of=bars[-1]["date"],
                           market_status="historical" if interval in ("1d", "1wk", "1mo") else "delayed",
                           adjusted=bool(adjusted), interval=interval,
                           adjustment_note="Binance spot klines are not dividend or split adjusted.")

    def order_book(self, symbol, limit=20):
        pair, quote_asset = self._base_quote(symbol)
        limit = min(max(int(limit), 5), 100)
        payload = self._json(self.BASE + "/api/v3/depth", params={"symbol": pair, "limit": limit})
        bids = [[as_float(price), as_float(size)] for price, size in payload.get("bids", [])]
        asks = [[as_float(price), as_float(size)] for price, size in payload.get("asks", [])]
        if not bids and not asks:
            self.no_data(f"order book for {pair}")
        return self.result({"symbol": pair, "bids": bids, "asks": asks, "last_update_id": payload.get("lastUpdateId")},
                           currency=quote_asset, as_of=None,
                           realtime=True, delayed=False, market_status="realtime")
