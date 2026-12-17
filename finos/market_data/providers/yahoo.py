"""Yahoo Finance adapter through the optional yfinance library."""

import math
from datetime import date, timedelta

from ..base import InvalidRequest, NoDataError, ProviderError, ProviderUnavailable, UnsupportedFeature
from .base import Provider, as_float, iso_from_unix, normalize_symbol


def _ticker_currency(ticker):
    try:
        return ticker.fast_info.get("currency") or ticker.info.get("currency")
    except Exception:  # Missing metadata must never silently imply USD.
        return None


def _scalar(value):
    if value is None:
        return None
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:  # noqa: BLE001
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _series_items(series):
    if series is None:
        return []
    items = []
    try:
        for key, value in series.items():
            number = as_float(_scalar(value))
            if number is not None:
                items.append((str(key)[:10], number))
    except Exception:  # noqa: BLE001
        return []
    return items


def _frame_rows(frame):
    if frame is None or getattr(frame, "empty", True):
        return []
    try:
        records = []
        for column in frame.columns:
            items = {}
            for index in frame.index:
                value = as_float(_scalar(frame.at[index, column]))
                if value is not None:
                    items[str(index)] = value
            if items:
                records.append({"date": str(column)[:10], "items": items})
        records.sort(key=lambda row: row["date"])
        return records
    except Exception:  # noqa: BLE001
        return []


class YahooProvider(Provider):
    name = "yahoo"
    label = "Yahoo Finance (yfinance)"
    homepage = "https://finance.yahoo.com"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "financials", "news", "dividends", "splits", "search")
    attribution = "Data via Yahoo Finance using the open-source yfinance library (unofficial)."
    license_note = "Yahoo Finance data is for personal/research use; respect Yahoo terms and do not redistribute."
    rate_limit = (30, 60.0)
    timeout = 25

    def _yf(self):
        try:
            import yfinance  # noqa: PLC0415
        except ImportError as error:
            raise ProviderUnavailable(self.name, "yfinance is not installed") from error
        return yfinance

    def probe(self):
        # fast_info is lazy and can exist even with no connectivity.
        return self.quote("AAPL")

    def quote(self, symbol, asset_class=None, currency=None):
        symbol = normalize_symbol(symbol)
        ticker = self._yf().Ticker(symbol)
        fast = {}
        try:
            fast = dict(ticker.fast_info or {})
        except Exception:  # noqa: BLE001
            fast = {}
        info = {}
        if not fast.get("last_price_timestamp") or not fast.get("currency"):
            try:
                info = dict(ticker.info or {})
            except Exception:  # noqa: BLE001
                info = {}
        price = as_float(_scalar(info.get("regularMarketPrice") or info.get("currentPrice")
                                 or fast.get("last_price") or fast.get("lastPrice")))
        if price is None:
            try:
                history = ticker.history(period="5d", interval="1d", auto_adjust=False)
                rows = history.tail(1) if history is not None else None
                if rows is not None and not getattr(rows, "empty", True):
                    row = rows.iloc[-1]
                    price = as_float(_scalar(row["Close"]))
                    fast.setdefault("previous_close", as_float(_scalar(row["Close"])))
            except Exception:  # noqa: BLE001
                price = None
        if price is None:
            self.no_data(f"quote for {symbol}")
        previous = as_float(_scalar(fast.get("previous_close") or info.get("previousClose")))
        change = price - previous if previous is not None else None
        percent = (change / previous * 100) if previous else None
        stamp = iso_from_unix(_scalar(info.get("regularMarketTime") or fast.get("last_price_timestamp")))
        market_cap = as_float(_scalar(fast.get("market_cap") or info.get("marketCap")))
        shares_outstanding = as_float(_scalar(fast.get("shares") or info.get("sharesOutstanding")))
        return self.result({
            "symbol": info.get("symbol") or symbol,
            "name": info.get("shortName") or info.get("longName"),
            "price": price,
            "currency": info.get("currency") or fast.get("currency") or currency,
            "market_cap": market_cap,
            "shares_outstanding": shares_outstanding,
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "country": info.get("country"),
            "open": as_float(_scalar(fast.get("open") or info.get("regularMarketOpen"))),
            "high": as_float(_scalar(fast.get("day_high") or info.get("regularMarketDayHigh"))),
            "low": as_float(_scalar(fast.get("day_low") or info.get("regularMarketDayLow"))),
            "previous_close": previous,
            "change": change,
            "change_percent": percent,
            "volume": as_float(_scalar(fast.get("last_volume") or info.get("regularMarketVolume"))),
            "bid": as_float(_scalar(info.get("bid"))),
            "ask": as_float(_scalar(info.get("ask"))),
            "timestamp": stamp,
        }, currency=info.get("currency") or fast.get("currency") or currency, as_of=stamp,
            realtime=False, delayed=True, market_status="delayed",
            exchange=info.get("exchange") or fast.get("exchange"), adjustment_note="Quotes may be delayed by the exchange or Yahoo.")

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        symbol = normalize_symbol(symbol)
        start, end = self.require_range(start, end)
        yf_interval = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m",
                       "1d": "1d", "1wk": "1wk", "1mo": "1mo"}.get(interval)
        if yf_interval is None:
            raise InvalidRequest("Unsupported interval for Yahoo Finance.")
        ticker = self._yf().Ticker(symbol)
        end_exclusive = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
        frame = ticker.history(start=start, end=end_exclusive, interval=yf_interval,
                               auto_adjust=bool(adjusted), actions=False)
        if frame is None or getattr(frame, "empty", True):
            self.no_data(f"history for {symbol}")
        bars = []
        for index, row in frame.iterrows():
            stamp = str(index)[:19].replace(" ", "T")
            if len(stamp) == 10:
                stamp = stamp
            elif "T" not in stamp:
                stamp = stamp[:10]
            bars.append({
                "date": stamp,
                "open": as_float(_scalar(row.get("Open"))),
                "high": as_float(_scalar(row.get("High"))),
                "low": as_float(_scalar(row.get("Low"))),
                "close": as_float(_scalar(row.get("Close"))),
                "volume": as_float(_scalar(row.get("Volume"))),
            })
        bars = [item for item in bars if item["close"] is not None and item["open"] is not None]
        if not bars:
            self.no_data(f"history for {symbol}")
        bars.sort(key=lambda item: item["date"])
        return self.result(bars, currency=_ticker_currency(ticker), as_of=bars[-1]["date"], market_status="historical",
                           adjusted=bool(adjusted), interval=interval,
                           adjustment_note=("Adjusted for splits and dividends by yfinance." if adjusted
                                            else "Unadjusted OHLCV from Yahoo Finance."))

    def financials(self, symbol, statement="income", period="annual"):
        symbol = normalize_symbol(symbol)
        if statement not in ("income", "balance", "cashflow") or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        ticker = self._yf().Ticker(symbol)
        if period == "quarterly":
            frame = {"income": getattr(ticker, "quarterly_financials", None),
                     "balance": getattr(ticker, "quarterly_balance_sheet", None),
                     "cashflow": getattr(ticker, "quarterly_cashflow", None)}[statement]
        else:
            frame = {"income": getattr(ticker, "financials", None),
                     "balance": getattr(ticker, "balance_sheet", None),
                     "cashflow": getattr(ticker, "cashflow", None)}[statement]
        statements = _frame_rows(frame)
        if not statements:
            self.no_data(f"financial statements for {symbol}")
        return self.result({
            "symbol": symbol, "statement": statement, "period": period,
            "currency": None, "statements": statements,
        }, currency=None, market_status="historical", as_of=statements[-1]["date"], period=period)

    def news(self, symbol=None, limit=10):
        ticker = self._yf().Ticker(normalize_symbol(symbol)) if symbol else self._yf().Ticker("SPY")
        rows = getattr(ticker, "news", None) or []
        items = []
        for row in rows[:limit]:
            content = row.get("content") if isinstance(row, dict) and isinstance(row.get("content"), dict) else row
            if not isinstance(content, dict):
                continue
            provider = content.get("provider") or {}
            canonical = content.get("canonicalUrl") or {}
            items.append({
                "title": str(content.get("title") or "")[:300],
                "url": canonical.get("url") if isinstance(canonical, dict) else content.get("link"),
                "source": provider.get("displayName") if isinstance(provider, dict) else content.get("publisher"),
                "published_at": content.get("pubDate") or iso_from_unix(content.get("providerPublishTime")),
                "summary": str(content.get("summary") or content.get("description") or "")[:1000],
                "symbols": [symbol] if symbol else [],
            })
        if not items:
            self.no_data("news")
        return self.result(items, market_status="delayed", as_of=items[0].get("published_at"), currency=None)

    def dividends(self, symbol):
        symbol = normalize_symbol(symbol)
        ticker = self._yf().Ticker(symbol)
        series = ticker.dividends
        currency = _ticker_currency(ticker)
        items = [{"date": day, "amount": amount, "currency": currency} for day, amount in _series_items(series)]
        if not items:
            self.no_data(f"dividends for {symbol}")
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=currency, as_of=items[-1]["date"],
                           market_status="historical", adjusted=False)

    def splits(self, symbol):
        symbol = normalize_symbol(symbol)
        series = self._yf().Ticker(symbol).splits
        items = []
        for day, ratio in _series_items(series):
            numerator = denominator = None
            if isinstance(ratio, float) and ratio > 0:
                numerator, denominator = ratio, 1.0
            items.append({"date": day, "ratio": ratio, "numerator": numerator, "denominator": denominator})
        if not items:
            self.no_data(f"splits for {symbol}")
        items.sort(key=lambda item: item["date"])
        return self.result(items, currency=None, as_of=items[-1]["date"],
                           market_status="historical", adjusted=False)

    def search(self, query):
        text = str(query or "").strip()[:80]
        if not text:
            raise InvalidRequest("Enter a search query.")
        yf_module = self._yf()
        try:
            search = yf_module.Search(text)
            quotes = search.quotes or []
        except Exception as error:  # noqa: BLE001
            raise ProviderError(self.name, "search failed", retryable=False) from error
        items = [{
            "symbol": row.get("symbol"), "name": row.get("shortname") or row.get("longname") or row.get("symbol"),
            "exchange": row.get("exchange"), "asset_class": str(row.get("quoteType") or "").lower() or None,
            "currency": row.get("currency"),
        } for row in quotes[:25] if isinstance(row, dict) and row.get("symbol")]
        return self.result(items, currency=None, market_status="reference")
