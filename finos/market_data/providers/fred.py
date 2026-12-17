"""FRED adapter for US macroeconomic time series."""

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, parse_date


class FredProvider(Provider):
    name = "fred"
    label = "Federal Reserve Economic Data (FRED)"
    homepage = "https://fred.stlouisfed.org"
    env_vars = ("FINOS_FRED_API_KEY", "FRED_API_KEY")
    requires_key = True
    capabilities = ("macro", "search")
    attribution = "This product uses the FRED service but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
    license_note = "FRED data terms apply; cite the series and source when displaying or exporting."
    rate_limit = (90, 60.0)
    timeout = 20
    BASE = "https://api.stlouisfed.org/fred"

    def _params(self, **params):
        return {**params, "api_key": self.api_key(), "file_type": "json"}

    def probe(self):
        payload = self._json(self.BASE + "/series", params=self._params(series_id="GDPC1"))
        return self.result({"ok": bool(payload.get("seriess"))}, market_status="eod", currency=None)

    def macro(self, series_id, start=None, end=None, frequency=None, units=None):
        series_id = str(series_id or "").strip().upper()[:40]
        if not series_id:
            raise InvalidRequest("Enter a FRED series ID.")
        params = {"series_id": series_id, "sort_order": "asc", "limit": "100000"}
        if start:
            params["observation_start"] = parse_date(start, "start")
        if end:
            params["observation_end"] = parse_date(end, "end")
        if frequency:
            params["frequency"] = str(frequency)[:12]
        if units:
            params["units"] = str(units)[:12]
        payload = self._json(self.BASE + "/series/observations", params=self._params(**params))
        observations = []
        for row in payload.get("observations", []) if isinstance(payload, dict) else []:
            value = as_float(row.get("value"))
            observations.append({"date": row.get("date"), "value": value,
                                 "status": row.get("realtime_start")})
        if not observations:
            self.no_data(f"observations for {series_id}")
        return self.result({
            "series_id": series_id,
            "observations": observations,
        }, currency="USD" if series_id in {"DGS10", "DGS2", "FEDFUNDS", "CPIAUCSL"} else None,
            as_of=observations[-1]["date"], market_status="eod", adjusted=None, units=units,
            frequency=frequency, provider_series=series_id)

    def search(self, query):
        text = str(query or "").strip()[:100]
        if not text:
            raise InvalidRequest("Enter a FRED series search.")
        payload = self._json(self.BASE + "/series/search", params=self._params(search_text=text, limit="25"))
        rows = payload.get("seriess", []) if isinstance(payload, dict) else []
        items = [{
            "symbol": row.get("id"), "name": row.get("title"), "exchange": "FRED",
            "asset_class": "macro", "currency": row.get("units"),
            "frequency": row.get("frequency"), "units": row.get("units"),
        } for row in rows]
        return self.result(items, currency=None, market_status="reference")
