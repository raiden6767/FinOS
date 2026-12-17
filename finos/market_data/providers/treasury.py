"""US Treasury Fiscal Data API adapter (keyless)."""

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float

DATASETS = {
    "debt_to_penny": ("/v2/accounting/od/debt_to_penny", "Public debt outstanding"),
    "avg_interest_rates": ("/v2/accounting/od/avg_interest_rates", "Average interest rates"),
    "interest_expense": ("/v2/accounting/od/interest_expense", "Interest expense"),
    "government_receipts": ("/v2/receipts/receipts", "Government receipts"),
    "government_outlays": ("/v2/outlays/outlays", "Government outlays"),
    "rates_of_exchange": ("/v2/accounting/od/rates_of_exchange", "Treasury rates of exchange"),
}


class TreasuryProvider(Provider):
    name = "treasury"
    label = "US Treasury Fiscal Data API"
    homepage = "https://fiscaldata.treasury.gov"
    env_vars = ()
    requires_key = False
    capabilities = ("macro",)
    attribution = "Source: U.S. Department of the Treasury, Fiscal Data API."
    license_note = "US government public domain data; cite the Treasury Fiscal Data API."
    rate_limit = (60, 60.0)
    timeout = 20
    BASE = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"

    def probe(self):
        payload = self._json(self.BASE + DATASETS["debt_to_penny"][0],
                             params={"sort": "-record_date", "page[size]": 1})
        return self.result({"ok": bool(payload.get("data"))}, market_status="eod", currency="USD")

    def macro(self, dataset="debt_to_penny", start=None, end=None, limit=100, **kwargs):
        if dataset not in DATASETS:
            raise InvalidRequest("Choose a supported US Treasury dataset: " + ", ".join(sorted(DATASETS)))
        path, label = DATASETS[dataset]
        limit = min(max(int(limit), 1), 10000)
        params = {"sort": "-record_date", "page[size]": str(limit)}
        if start or end:
            filters = []
            if start:
                filters.append(f"record_date:gte:{start}")
            if end:
                filters.append(f"record_date:lte:{end}")
            params["filter"] = ",".join(filters)
        payload = self._json(self.BASE + path, params=params)
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not rows:
            self.no_data(f"Treasury dataset {dataset}")
        rows = sorted(rows, key=lambda row: row.get("record_date") or "")
        return self.result({
            "series_id": dataset,
            "name": label,
            "observations": rows,
        }, currency="USD", as_of=rows[-1].get("record_date"), market_status="eod",
            adjusted=None)
