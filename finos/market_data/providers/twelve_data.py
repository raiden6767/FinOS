"""Twelve Data adapter: quotes, OHLCV, fundamentals, news, dividends and splits."""

from datetime import date

from ..base import InvalidRequest, NoDataError, ProviderError
from .base import Provider, as_float, bar, date_from_iso, iso_from_unix, normalize_symbol


class TwelveDataProvider(Provider):
    name = "twelve_data"
    label = "Twelve Data"
    homepage = "https://twelvedata.com"
    env_vars = ("FINOS_TWELVEDATA_API_KEY", "FINOS_TWELVE_DATA_API_KEY", "TWELVEDATA_API_KEY")
    requires_key = True
    capabilities = ("quote", "history", "financials", "news", "dividends", "splits", "search")
    attribution = "Market data by Twelve Data."
    license_note = "Subject to the Twelve Data terms of service; do not redistribute beyond your plan."
    rate_limit = (7, 60.0)
    timeout = 20
    BASE = "https://api.twelvedata.com"
    INTERVALS = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h",
                 "1d": "1day", "1wk": "1week", "1mo": "1month"}

    def _params(self, **params):
        return {**params, "apikey": self.api_key()}

    def probe(self):
        payload = self._json(self.BASE + "/quote", params=self._params(symbol="AAPL"))
        return self.result({"ok": bool(payload)}, market_status="delayed", currency=payload.get("currency"))

    def quote(self, symbol, asset_class=None, currency=None):
        symbol = normalize_symbol(symbol)
        payload = self._json(self.BASE + "/quote", params=self._params(symbol=symbol))
        if not isinstance(payload, dict) or as_float(payload.get("close")) is None:
            raise NoDataError(f"twelve_data returned no quote for {symbol}")
        price = as_float(payload.get("close"))
        previous = as_float(payload.get("previous_close"))
        change = as_float(payload.get("change"))
        if change is None and previous is not None:
            change = price - previous
        percent = as_float(payload.get("percent_change"))
        if percent is None and previous:
            percent = (price - previous) / previous * 100
        return self.result({
            "symbol": payload.get("symbol") or symbol,
            "name": payload.get("name"),
            "price": price,
            "currency": payload.get("currency") or currency,
            "open": as_float(payload.get("open")),
            "high": as_float(payload.get("high")),
            "low": as_float(payload.get("low")),
            "previous_close": previous,
            "change": change,
            "change_percent": percent,
            "volume": as_float(payload.get("volume")),
            "bid": as_float(payload.get("bid")),
            "ask": as_float(payload.get("ask")),
            "timestamp": payload.get("datetime") or payload.get("timestamp"),
        }, currency=payload.get("currency") or currency,
            as_of=payload.get("datetime") or iso_from_unix(payload.get("timestamp")),
            realtime=False, delayed=True, market_status="delayed",
            exchange=payload.get("exchange"), timezone=payload.get("timezone"))

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        symbol = normalize_symbol(symbol)
        start, end = self.require_range(start, end)
        mapped = self.INTERVALS.get(interval)
        if mapped is None:
            raise InvalidRequest("Unsupported interval for Twelve Data.")
        params = self._params(symbol=symbol, interval=mapped, start_date=start, end_date=end,
                              outputsize="5000", order="ASC", timezone="UTC")
        if adjusted:
            params["adjust"] = "all"
        payload = self._json(self.BASE + "/time_series", params=params)
        values = payload.get("values") if isinstance(payload, dict) else None
        if not values:
            self.no_data(f"history for {symbol}")
        bars = []
        for row in values:
            stamp = row.get("datetime", "")
            bars.append(bar(stamp[:10] if mapped.endswith(("day", "week", "month")) else stamp,
                            row.get("open"), row.get("high"), row.get("low"), row.get("close"), row.get("volume")))
        bars.sort(key=lambda item: item["date"])
        bars = [item for item in bars if start <= item["date"][:10] <= end]
        if not bars:
            self.no_data(f"history for {symbol} in the requested range")
        return self.result(bars, currency=payload.get("meta", {}).get("currency"),
                           as_of=bars[-1]["date"], market_status="historical", adjusted=bool(adjusted),
                           interval=interval, exchange=payload.get("meta", {}).get("exchange"))

    def financials(self, symbol, statement="income", period="annual"):
        symbol = normalize_symbol(symbol)
        mapping = {"income": "income_statement", "balance": "balance_sheet", "cashflow": "cash_flow"}
        if statement not in mapping or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        payload = self._json(self.BASE + "/financials", params=self._params(
            symbol=symbol, statement=mapping[statement], period=period))
        financials = payload.get("financials") if isinstance(payload, dict) else None
        if not financials:
            self.no_data(f"financial statements for {symbol}")
        return self.result({
            "symbol": symbol,
            "statement": statement,
            "period": period,
            "currency": payload.get("meta", {}).get("currency"),
            "statements": financials,
        }, currency=payload.get("meta", {}).get("currency"), market_status="historical",
            as_of=(financials[0].get("fiscal_date") if financials else None), period=period)

    def news(self, symbol=None, limit=10):
        params = self._params(outputsize=str(min(max(int(limit), 1), 50)))
        if symbol:
            params["symbol"] = normalize_symbol(symbol)
        payload = self._json(self.BASE + "/news", params=params)
        rows = payload if isinstance(payload, list) else payload.get("news", [])
        items = [{
            "title": str(row.get("title") or "")[:300],
            "url": row.get("url") or row.get("link"),
            "source": row.get("source") or "Twelve Data",
            "published_at": row.get("datetime") or iso_from_unix(row.get("published_at")),
            "summary": str(row.get("summary") or row.get("description") or "")[:1000],
            "symbols": row.get("symbols") or ([symbol] if symbol else []),
        } for row in rows[:limit]]
        if not items:
            self.no_data("news")
        return self.result(items, market_status="delayed", as_of=items[0].get("published_at"), currency=None)

    def dividends(self, symbol):
        symbol = normalize_symbol(symbol)
        payload = self._json(self.BASE + "/dividends", params=self._params(symbol=symbol))
        rows = payload.get("dividends") if isinstance(payload, dict) else []
        if not rows:
            self.no_data(f"dividends for {symbol}")
        items = [{"date": row.get("ex_date") or row.get("date"), "amount": as_float(row.get("amount")),
                  "currency": payload.get("meta", {}).get("currency")} for row in rows]
        items = [item for item in items if item["date"] and item["amount"] is not None]
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=payload.get("meta", {}).get("currency"),
                           as_of=items[-1]["date"], market_status="historical", adjusted=False)

    def splits(self, symbol):
        symbol = normalize_symbol(symbol)
        payload = self._json(self.BASE + "/splits", params=self._params(symbol=symbol))
        rows = payload.get("splits") if isinstance(payload, dict) else []
        if not rows:
            self.no_data(f"splits for {symbol}")
        items = [{
            "date": row.get("date") or row.get("effective_date"),
            "numerator": as_float(row.get("numerator") or row.get("numerator_factor")),
            "denominator": as_float(row.get("denominator") or row.get("denominator_factor")),
            "ratio": row.get("split") or row.get("ratio"),
        } for row in rows]
        items = [item for item in items if item["date"]]
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=None, as_of=items[-1]["date"],
                           market_status="historical", adjusted=False)

    def search(self, query):
        text = str(query or "").strip()[:80]
        if not text:
            raise InvalidRequest("Enter a search query.")
        payload = self._json(self.BASE + "/symbol_search", params=self._params(symbol=text, outputsize=25))
        rows = payload.get("data", []) if isinstance(payload, dict) else []
        kinds = {"Equity": "stock", "ETF": "etf", "Mutual Fund": "mutual_fund", "Digital Currency": "crypto"}
        items = [{
            "symbol": row.get("symbol"),
            "name": row.get("instrument_name") or row.get("symbol"),
            "exchange": row.get("exchange"),
            "asset_class": kinds.get(row.get("instrument_type"), "stock"),
            "currency": row.get("currency"),
        } for row in rows if row.get("symbol")]
        return self.result(items[:25], currency=None, market_status="reference")
