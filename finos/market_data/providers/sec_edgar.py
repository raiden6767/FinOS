"""SEC EDGAR adapter for company identity and reported financial statement facts."""

import os

from ..base import InvalidRequest, NoDataError, ProviderError
from .base import Provider, as_float, normalize_symbol

CONCEPTS = {
    "income": (
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
        "CostOfRevenue", "GrossProfit", "OperatingIncomeLoss", "NetIncomeLoss",
        "EarningsPerShareBasic", "EarningsPerShareDiluted",
    ),
    "balance": (
        "Assets", "AssetsCurrent", "CashAndCashEquivalentsAtCarryingValue", "Liabilities",
        "LiabilitiesCurrent", "StockholdersEquity", "RetainedEarningsAccumulatedDeficit",
        "LongTermDebtNoncurrent", "InventoryNet",
    ),
    "cashflow": (
        "NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInInvestingActivities",
        "NetCashProvidedByUsedInFinancingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
        "DepreciationDepletionAndAmortization", "PaymentsOfDividends",
    ),
}


class SecEdgarProvider(Provider):
    name = "sec_edgar"
    label = "SEC EDGAR"
    homepage = "https://www.sec.gov/edgar"
    env_vars = ("FINOS_SEC_USER_AGENT", "SEC_USER_AGENT")
    requires_key = False
    capabilities = ("financials", "search")
    attribution = "Public filings and company facts from SEC EDGAR."
    license_note = "SEC EDGAR fair-access policy applies; set FINOS_SEC_USER_AGENT with a contact address and do not exceed 10 requests/second."
    rate_limit = (8, 1.0)
    timeout = 25
    max_retries = 1
    max_bytes = 16_000_000
    TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
    FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

    def _headers(self):
        agent = (os.environ.get("FINOS_SEC_USER_AGENT", "").strip()
                 or os.environ.get("SEC_USER_AGENT", "").strip()
                 or "FinOS/1.0 (educational project; contact: finos@example.invalid)")
        return {"User-Agent": agent}

    def _get(self, url, params=None):
        payload = self.http.get_json(url, params=params, headers=self._headers())
        return payload

    def tickers(self):
        cached = getattr(self, "_tickers", None)
        if cached is not None:
            return cached
        payload = self._get(self.TICKERS_URL)
        rows = payload.values() if isinstance(payload, dict) else []
        mapping = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            ticker = str(row.get("ticker") or "").upper()
            if ticker:
                mapping[ticker] = {
                    "cik": str(row.get("cik_str") or "").zfill(10),
                    "symbol": ticker,
                    "name": row.get("title") or ticker,
                    "exchange": "US",
                    "asset_class": "stock",
                    "currency": "USD",
                }
        self._tickers = mapping
        return mapping

    def probe(self):
        mapping = self.tickers()
        return self.result({"ok": "AAPL" in mapping}, market_status="reference", currency="USD")

    def search(self, query):
        text = str(query or "").strip().upper()
        if not text:
            raise InvalidRequest("Enter a company ticker or name.")
        rows = [item for ticker, item in self.tickers().items()
                if text in ticker or text in item["name"].upper()]
        return self.result(rows[:25], currency="USD", market_status="reference")

    def financials(self, symbol, statement="income", period="annual"):
        symbol = normalize_symbol(symbol)
        if statement not in CONCEPTS or period not in ("annual", "quarterly"):
            raise InvalidRequest("Choose income, balance or cashflow and annual or quarterly period.")
        company = self.tickers().get(symbol)
        if not company:
            raise NoDataError(f"sec_edgar has no CIK for {symbol}")
        payload = self._get(self.FACTS_URL.format(cik=company["cik"]))
        facts = payload.get("facts", {}).get("us-gaap", {}) if isinstance(payload, dict) else {}
        forms = {"10-K", "20-F", "40-F"} if period == "annual" else {"10-Q", "6-K"}
        by_end = {}
        for concept in CONCEPTS[statement]:
            fact = facts.get(concept)
            if not isinstance(fact, dict):
                continue
            units = fact.get("units") or {}
            for unit_name in ("USD", "USD/shares", "shares"):
                for row in units.get(unit_name, []) or []:
                    if row.get("form") not in forms or row.get("end") is None or row.get("val") is None:
                        continue
                    end = row["end"]
                    entry = by_end.setdefault(end, {"date": end, "fiscal_year": row.get("fy"),
                                                    "fiscal_period": row.get("fp"),
                                                    "form": row.get("form"), "filed": row.get("filed"),
                                                    "currency": "USD", "items": {}})
                    entry["items"][concept] = as_float(row.get("val"))
        if not by_end:
            self.no_data(f"SEC financial facts for {symbol}")
        statements = sorted(by_end.values(), key=lambda item: item["date"], reverse=True)[:10]
        return self.result({
            "symbol": symbol, "name": company["name"], "cik": company["cik"],
            "statement": statement, "period": period, "currency": "USD", "statements": statements,
        }, currency="USD", market_status="historical", as_of=statements[0]["date"],
            period=period, cik=company["cik"])
