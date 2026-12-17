"""Frankfurter keyless ECB exchange-rate adapter."""

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, bar, normalize_symbol, parse_date


def parse_pair(symbol):
    clean = normalize_symbol(symbol)
    if "/" in clean:
        base, quote = clean.split("/", 1)
    elif "-" in clean:
        base, quote = clean.split("-", 1)
    elif len(clean) == 6:
        base, quote = clean[:3], clean[3:]
    else:
        raise InvalidRequest("Use a currency pair such as EURUSD or EUR/USD.")
    if len(base) != 3 or len(quote) != 3 or base == quote:
        raise InvalidRequest("Use a currency pair such as EURUSD or EUR/USD.")
    return base, quote


class FrankfurterProvider(Provider):
    name = "frankfurter"
    label = "Frankfurter (ECB reference rates)"
    homepage = "https://www.frankfurter.app"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "convert")
    attribution = "Exchange rates from the European Central Bank via Frankfurter."
    license_note = "ECB reference rates are published for reference; they are not transaction rates."
    rate_limit = (30, 60.0)
    timeout = 15
    BASE = "https://api.frankfurter.app"

    def _rate(self, base, quote, date_value=None):
        base, quote = normalize_symbol(base), normalize_symbol(quote)
        if base == quote:
            return 1.0, date_value or None
        path = "/latest" if not date_value else "/" + parse_date(date_value, "date")
        payload = self._json(self.BASE + path, params={"from": base, "to": quote})
        rate = as_float((payload.get("rates") or {}).get(quote)) if isinstance(payload, dict) else None
        if rate is None:
            raise NoDataError(f"frankfurter returned no {base}/{quote} rate")
        return rate, payload.get("date")

    def probe(self):
        rate, day = self._rate("USD", "EUR")
        return self.result({"ok": rate > 0}, market_status="eod", currency="EUR", as_of=day)

    def quote(self, symbol, asset_class=None, currency=None):
        base, quote = parse_pair(symbol)
        rate, day = self._rate(base, quote)
        return self.result({
            "symbol": f"{base}{quote}", "name": f"{base}/{quote} ECB reference rate",
            "price": rate, "currency": quote, "open": rate, "high": rate, "low": rate,
            "previous_close": None, "change": None, "change_percent": None,
            "volume": None, "bid": None, "ask": None, "timestamp": day,
        }, currency=quote, as_of=day, realtime=False, delayed=True, market_status="eod",
            base_currency=base, quote_currency=quote)

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        base, quote = parse_pair(symbol)
        start, end = self.require_range(start, end)
        if interval not in ("1d", "1wk"):
            raise InvalidRequest("Frankfurter provides daily ECB reference rates.")
        payload = self._json(f"{self.BASE}/{start}..{end}", params={"from": base, "to": quote})
        rates = payload.get("rates") if isinstance(payload, dict) else None
        if not rates:
            self.no_data(f"exchange-rate history for {base}/{quote}")
        bars = []
        for day in sorted(rates):
            value = as_float((rates[day] or {}).get(quote))
            if value is not None:
                bars.append(bar(day, value, value, value, value, None))
        if not bars:
            self.no_data(f"exchange-rate history for {base}/{quote}")
        return self.result(bars, currency=quote, as_of=bars[-1]["date"], market_status="eod",
                           adjusted=False, interval=interval, ohlc_basis="ECB reference rate",
                           adjustment_note="Only one daily reference rate is published; OHLC fields carry that rate.")

    def convert(self, amount, base, quote, date=None):
        base, quote = normalize_symbol(base), normalize_symbol(quote)
        amount = as_float(amount)
        if amount is None:
            raise InvalidRequest("Enter a numeric amount.")
        rate, day = self._rate(base, quote, date)
        return self.result({
            "amount": amount, "base": base, "quote": quote, "rate": rate,
            "converted": amount * rate, "date": day,
        }, currency=quote, as_of=day, market_status="eod", realtime=False, delayed=True)
