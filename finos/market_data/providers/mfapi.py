"""MFAPI adapter for Indian mutual fund NAV data (keyless)."""

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, bar, normalize_symbol


def mf_date(value):
    try:
        day, month, year = str(value).split("-")
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    except (TypeError, ValueError):
        return None


class MfapiProvider(Provider):
    name = "mfapi"
    label = "MFAPI.in (Indian mutual funds)"
    homepage = "https://www.mfapi.in"
    env_vars = ()
    requires_key = False
    capabilities = ("quote", "history", "search")
    attribution = "Indian mutual fund NAV data from MFAPI.in (AMFI sourced)."
    license_note = "Mutual fund NAV data is for informational purposes; confirm with the AMC or AMFI before acting."
    rate_limit = (60, 60.0)
    timeout = 20
    BASE = "https://api.mfapi.in"

    def probe(self):
        payload = self._json(self.BASE + "/mf/search", params={"q": "HDFC"})
        return self.result({"ok": bool(payload)}, market_status="eod", currency="INR")

    def search(self, query):
        text = str(query or "").strip()[:80]
        if not text:
            raise InvalidRequest("Enter a mutual fund name or scheme code.")
        payload = self._json(self.BASE + "/mf/search", params={"q": text})
        items = [{
            "symbol": str(row.get("schemeCode")),
            "name": row.get("schemeName"),
            "exchange": "AMFI",
            "asset_class": "mutual_fund",
            "currency": "INR",
        } for row in (payload or [])[:25] if isinstance(row, dict) and row.get("schemeCode")]
        return self.result(items, currency="INR", market_status="reference")

    def _resolve_code(self, symbol):
        clean = str(symbol or "").strip()
        if clean.isdigit() and len(clean) <= 12:
            return clean
        if not clean:
            raise InvalidRequest("Enter a mutual fund scheme code or name.")
        rows = self.search(clean)["data"]
        if not rows:
            raise NoDataError(f"mfapi found no scheme matching {symbol}")
        return rows[0]["symbol"]

    def _scheme(self, symbol):
        code = self._resolve_code(symbol)
        payload = self._json(self.BASE + f"/mf/{code}")
        meta_row = payload.get("meta") if isinstance(payload, dict) else None
        data = payload.get("data") if isinstance(payload, dict) else None
        if not meta_row or not data:
            self.no_data(f"NAV history for scheme {code}")
        return code, meta_row, data

    def quote(self, symbol, asset_class=None, currency=None):
        code, meta_row, rows = self._scheme(symbol)
        latest = rows[0]
        nav = as_float(latest.get("nav"))
        if nav is None:
            self.no_data(f"NAV for scheme {code}")
        day = mf_date(latest.get("date"))
        return self.result({
            "symbol": code, "name": meta_row.get("scheme_name"), "price": nav,
            "currency": "INR", "open": nav, "high": nav, "low": nav,
            "previous_close": as_float(rows[1].get("nav")) if len(rows) > 1 else None,
            "change": None, "change_percent": None, "volume": None, "bid": None, "ask": None,
            "timestamp": day, "scheme_category": meta_row.get("scheme_category"),
            "fund_house": meta_row.get("fund_house"),
        }, currency="INR", as_of=day, realtime=False, delayed=True, market_status="eod",
            quote_basis="latest published NAV", scheme_code=code)

    def history(self, symbol, start, end, interval="1d", adjusted=True, asset_class=None):
        code, meta_row, rows = self._scheme(symbol)
        start, end = self.require_range(start, end)
        bars = []
        for row in rows:
            day = mf_date(row.get("date"))
            nav = as_float(row.get("nav"))
            if not day or nav is None or not start <= day <= end:
                continue
            bars.append(bar(day, nav, nav, nav, nav, None))
        bars.sort(key=lambda item: item["date"])
        if not bars:
            self.no_data(f"NAV history for scheme {code} in the requested range")
        return self.result(bars, currency="INR", as_of=bars[-1]["date"], market_status="eod",
                           adjusted=False, interval=interval, ohlc_basis="MFAPI NAV",
                           scheme_code=code, scheme_name=meta_row.get("scheme_name"),
                           adjustment_note="Mutual fund NAV has one value per day; OHLC fields carry that NAV.")
