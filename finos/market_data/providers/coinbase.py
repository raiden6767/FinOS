"""Coinbase Exchange public market data API adapter (keyless)."""

from datetime import datetime, timezone

from ..base import InvalidRequest, NoDataError, ProviderError
from .base import Provider, as_float, bar, iso_from_unix, normalize_symbol


def coinbase_product(symbol):
    import re  # noqa: PLC0415

    clean = normalize_symbol(symbol).replace("/", "-")
    if "-" in clean:
        product = clean
    else:
        for quote in ("USDT", "USDC", "USD", "EUR", "GBP"):
            if clean.endswith(quote) and len(clean) > len(quote):
                product = clean[:-len(quote)] + "-" + quote
                break
        else:
            product = clean + "-USD"
    if not re.fullmatch(r"[A-Z0-9]{1,15}-[A-Z0-9]{2,10}", product):
        raise InvalidRequest("Use a Coinbase product such as BTC-USD.")
    return product, product.split("-", 1)[1]


class CoinbaseProvider(Provider):
    name = "coinbase"
    label = "Coinbase Exchange Public API"
    homepage = "https://www.coinbase.com/developer-platform/products/exchange"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "order_book")
    attribution = "Market data from Coinbase Exchange public endpoints."
    license_note = "Public market data only; respect Coinbase Exchange API terms."
    rate_limit = (30, 60.0)
    timeout = 20
    BASE = "https://api.exchange.coinbase.com"
    GRANULARITY = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400}

    def _get(self, path, params=None):
        payload = self.http.get_json(self.BASE + path, params=params)
        if isinstance(payload, dict) and payload.get("message"):
            raise ProviderError(self.name, str(payload["message"])[:200])
        return payload

    def probe(self):
        payload = self._get("/products/BTC-USD/ticker")
        return self.result({"ok": as_float(payload.get("price")) is not None}, market_status="realtime", currency="USD")

    def quote(self, symbol, asset_class=None, currency=None):
        product, quote = coinbase_product(symbol)
        payload = self._get(f"/products/{product}/ticker")
        price = as_float(payload.get("price"))
        if price is None:
            self.no_data(f"quote for {product}")
        bid = as_float(payload.get("bid"))
        ask = as_float(payload.get("ask"))
        return self.result({
            "symbol": product, "name": None, "price": price, "currency": currency or quote,
            "open": None, "high": None, "low": None, "previous_close": None,
            "change": None, "change_percent": None,
            "volume": as_float(payload.get("volume")),
            "bid": bid, "ask": ask,
            "timestamp": payload.get("time") or iso_from_unix(payload.get("time")),
        }, currency=currency or quote, as_of=payload.get("time"),
            realtime=True, delayed=False, market_status="realtime", quote_asset=quote)

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        product, quote = coinbase_product(symbol)
        start, end = self.require_range(start, end)
        granularity = self.GRANULARITY.get(interval)
        if granularity is None:
            raise InvalidRequest("Unsupported interval for Coinbase Exchange.")
        start_iso = datetime.fromisoformat(start).replace(tzinfo=timezone.utc).isoformat()
        end_dt = datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp() + 86400
        end_iso = datetime.fromtimestamp(end_dt, tz=timezone.utc).isoformat()
        rows = self._get(f"/products/{product}/candles", params={
            "granularity": granularity, "start": start_iso, "end": end_iso,
        })
        if not isinstance(rows, list) or not rows:
            self.no_data(f"history for {product}")
        bars = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            stamp = iso_from_unix(row[0])
            day = stamp[:10] if interval == "1d" else stamp
            # Coinbase candles are [time, low, high, open, close, volume].
            bars.append(bar(day, row[3], row[2], row[1], row[4], row[5]))
        unique = {item["date"]: item for item in bars if start <= item["date"][:10] <= end}
        bars = sorted(unique.values(), key=lambda item: item["date"])
        if not bars:
            self.no_data(f"history for {product}")
        return self.result(bars, currency=quote, as_of=bars[-1]["date"], market_status="historical",
                           adjusted=False, interval=interval,
                           adjustment_note="Coinbase Exchange candles are unadjusted.")

    def order_book(self, symbol, limit=20):
        product, quote = coinbase_product(symbol)
        level = 2 if int(limit) <= 50 else 3
        payload = self._get(f"/products/{product}/book", params={"level": level})
        bids = [[as_float(price), as_float(size)] for price, size, *_rest in payload.get("bids", [])[:int(limit)]]
        asks = [[as_float(price), as_float(size)] for price, size, *_rest in payload.get("asks", [])[:int(limit)]]
        if not bids and not asks:
            self.no_data(f"order book for {product}")
        return self.result({"symbol": product, "bids": bids, "asks": asks, "sequence": payload.get("sequence")},
                           currency=quote, as_of=None, realtime=True, delayed=False, market_status="realtime")
