"""World Bank Indicators API adapter (keyless)."""

from urllib.parse import quote

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float


class WorldBankProvider(Provider):
    name = "world_bank"
    label = "World Bank Indicators API"
    homepage = "https://data.worldbank.org"
    env_vars = ()
    requires_key = False
    capabilities = ("macro",)
    attribution = "World Bank Indicators data (https://data.worldbank.org)."
    license_note = "World Bank open data terms apply; attribute the World Bank and indicator source."
    rate_limit = (30, 60.0)
    timeout = 20
    BASE = "https://api.worldbank.org/v2"

    def probe(self):
        payload = self._json(self.BASE + "/country/US/indicator/NY.GDP.MKTP.CD",
                             params={"format": "json", "per_page": 1})
        return self.result({"ok": isinstance(payload, list) and len(payload) >= 2}, market_status="eod", currency=None)

    def macro(self, indicator, country="US", start=None, end=None, **kwargs):
        indicator = str(indicator or "").strip().upper()[:60]
        country = str(country or "US").strip().upper()[:12]
        if not indicator:
            raise InvalidRequest("Enter a World Bank indicator code.")
        params = {"format": "json", "per_page": "20000"}
        if start or end:
            params["date"] = f"{start or '1960'}:{end or '2100'}"
        if not indicator.replace(".", "").isalnum() or not country.replace(";", "").isalnum():
            raise InvalidRequest("Use valid World Bank country and indicator codes.")
        payload = self._json(
            f"{self.BASE}/country/{quote(country)}/indicator/{quote(indicator)}", params=params,
        )
        if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
            self.no_data(f"World Bank indicator {indicator} for {country}")
        meta_rows, rows = payload[0], payload[1]
        observations = [{
            "date": row.get("date"),
            "value": as_float(row.get("value")),
            "country": (row.get("country") or {}).get("value"),
            "indicator": (row.get("indicator") or {}).get("value"),
        } for row in rows]
        observations.sort(key=lambda item: item["date"] or "")
        if not any(item["value"] is not None for item in observations):
            self.no_data(f"World Bank values for {indicator}")
        first = meta_rows[0] if isinstance(meta_rows, list) and meta_rows else (meta_rows if isinstance(meta_rows, dict) else {})
        return self.result({
            "series_id": indicator,
            "indicator_name": indicator,
            "country": country,
            "observations": observations,
        }, currency=kwargs.get("currency"), as_of=observations[-1]["date"], market_status="eod",
            adjusted=None, source_updated=first.get("lastupdated") if isinstance(first, dict) else None)
