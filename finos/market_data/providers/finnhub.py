"""Finnhub adapter: quotes, candles, financials, news, dividends, splits and search."""

from datetime import date, datetime, timedelta, timezone

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, bar, iso_from_unix, normalize_symbol


class FinnhubProvider(Provider):
    name = "finnhub"
    label = "Finnhub"
    homepage = "https://finnhub.io"
    env_vars = ("FINOS_FINNHUB_API_KEY", "FINNHUB_API_KEY")
    requires_key = True
    capabilities = ("quote", "history", "financials", "news", "dividends", "splits", "search")
    attribution = "Market data provided by Finnhub."
    license_note = "Subject to the Finnhub terms of service and free-tier storage restrictions."
    rate_limit = (60, 60.0)
    timeout = 20
    BASE = "https://finnhub.io/api/v1"
    RESOLUTION = {"1m": "1", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "1d": "D", "1wk": "W", "1mo": "M"}

    def _params(self, **params):
        return {**params, "token": self.api_key()}

    def probe(self):
        payload = self._json(self.BASE + "/quote", params=self._params(symbol="AAPL"))
        return self.result({"ok": as_float(payload.get("c")) is not None}, market_status="realtime", currency="USD")

    def quote(self, symbol, asset_class=None, currency=None):
        symbol = normalize_symbol(symbol)
        payload = self._json(self.BASE + "/quote", params=self._params(symbol=symbol))
        price = as_float(payload.get("c"))
        if price is None or price <= 0:
            self.no_data(f"quote for {symbol}")
        return self.result({
            "symbol": symbol,
            "name": None,
            "price": price,
            "currency": currency or "USD",
            "open": as_float(payload.get("o")),
            "high": as_float(payload.get("h")),
            "low": as_float(payload.get("l")),
            "previous_close": as_float(payload.get("pc")),
            "change": as_float(payload.get("d")),
            "change_percent": as_float(payload.get("dp")),
            "volume": None,
            "bid": None,
            "ask": None,
            "timestamp": iso_from_unix(payload.get("t")),
        }, currency=currency or "USD", as_of=iso_from_unix(payload.get("t")),
            realtime=True, delayed=False, market_status="realtime")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        symbol = normalize_symbol(symbol)
        start, end = self.require_range(start, end)
        resolution = self.RESOLUTION.get(interval)
        if resolution is None:
            raise InvalidRequest("Unsupported interval for Finnhub.")
        start_ts = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
        end_ts = int((datetime.fromisoformat(end) + timedelta(days=1)).replace(tzinfo=timezone.utc).timestamp())
        payload = self._json(self.BASE + "/stock/candle", params=self._params(
            symbol=symbol, resolution=resolution, **{"from": start_ts, "to": end_ts}))
        if not isinstance(payload, dict) or payload.get("s") != "ok" or not payload.get("t"):
            self.no_data(f"history for {symbol}")
        bars = []
        for index, stamp in enumerate(payload["t"]):
            bars.append(bar(iso_from_unix(stamp, milliseconds=False),
                            payload["o"][index], payload["h"][index], payload["l"][index],
                            payload["c"][index], payload["v"][index] if payload.get("v") else None))
        bars.sort(key=lambda item: item["date"])
        return self.result(bars, currency="USD", as_of=bars[-1]["date"], market_status="historical",
                           adjusted=False, interval=interval,
                           adjustment_note="Finnhub stock candles are unadjusted.")

    def financials(self, symbol, statement="income", period="annual"):
        symbol = normalize_symbol(symbol)
        if statement not in ("income", "balance", "cashflow") or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        freq = "annual" if period == "annual" else "quarterly"
        payload = self._json(self.BASE + "/stock/financials-reported", params=self._params(
            symbol=symbol, freq=freq))
        reports = payload.get("data") if isinstance(payload, dict) else None
        if not reports:
            self.no_data(f"financial statements for {symbol}")
        return self.result({
            "symbol": symbol, "statement": statement, "period": period, "currency": "USD",
            "statements": [{k: item.get(k) for k in ("year", "quarter", "form", "startDate", "endDate", "report")}
                           for item in reports[:10]],
        }, currency="USD", market_status="historical",
            as_of=(reports[0].get("endDate") if reports else None), period=period)

    def news(self, symbol=None, limit=10):
        limit = min(max(int(limit), 1), 50)
        if symbol:
            symbol = normalize_symbol(symbol)
            today = date.today()
            payload = self._json(self.BASE + "/company-news", params=self._params(
                symbol=symbol, **{"from": (today - timedelta(days=14)).isoformat(), "to": today.isoformat()}))
            rows = payload if isinstance(payload, list) else []
        else:
            payload = self._json(self.BASE + "/news", params=self._params(category="general"))
            rows = payload if isinstance(payload, list) else []
        items = [{
            "title": str(row.get("headline") or "")[:300],
            "url": row.get("url"),
            "source": row.get("source") or "Finnhub",
            "published_at": iso_from_unix(row.get("datetime")),
            "summary": str(row.get("summary") or "")[:1000],
            "symbols": [symbol] if symbol else [],
        } for row in rows[:limit]]
        if not items:
            self.no_data("news")
        return self.result(items, market_status="delayed", as_of=items[0].get("published_at"), currency=None)

    def dividends(self, symbol):
        symbol = normalize_symbol(symbol)
        today = date.today()
        payload = self._json(self.BASE + "/stock/dividend", params=self._params(
            symbol=symbol, **{"from": "1970-01-01", "to": today.isoformat()}))
        rows = payload if isinstance(payload, list) else []
        items = [{"date": row.get("exDate") or row.get("date"), "amount": as_float(row.get("amount")),
                  "currency": row.get("currency") or "USD"} for row in rows]
        items = [item for item in items if item["date"] and item["amount"] is not None]
        if not items:
            self.no_data(f"dividends for {symbol}")
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=items[-1].get("currency"), as_of=items[-1]["date"],
                           market_status="historical", adjusted=False)

    def splits(self, symbol):
        symbol = normalize_symbol(symbol)
        today = date.today()
        payload = self._json(self.BASE + "/stock/split", params=self._params(
            symbol=symbol, **{"from": "1970-01-01", "to": today.isoformat()}))
        rows = payload if isinstance(payload, list) else []
        items = [{
            "date": row.get("date"),
            "numerator": as_float(row.get("numerator")),
            "denominator": as_float(row.get("denominator")),
            "ratio": row.get("splitRatio"),
        } for row in rows]
        items = [item for item in items if item["date"]]
        if not items:
            self.no_data(f"splits for {symbol}")
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=None, as_of=items[-1]["date"],
                           market_status="historical", adjusted=False)

    def search(self, query):
        text = str(query or "").strip()[:80]
        if not text:
            raise InvalidRequest("Enter a search query.")
        payload = self._json(self.BASE + "/search", params=self._params(q=text, exchange="US"))
        rows = payload.get("result", []) if isinstance(payload, dict) else []
        items = [{
            "symbol": row.get("symbol"),
            "name": row.get("description") or row.get("symbol"),
            "exchange": "US",
            "asset_class": "stock",
            "currency": "USD",
        } for row in rows[:25] if row.get("symbol")]
        return self.result(items, currency="USD", market_status="reference")
