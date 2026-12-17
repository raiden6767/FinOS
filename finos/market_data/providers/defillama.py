"""DeFiLlama adapter for public DeFi protocol and TVL data (keyless)."""

from urllib.parse import quote

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float


class DefiLlamaProvider(Provider):
    name = "defillama"
    label = "DeFiLlama"
    homepage = "https://defillama.com"
    env_vars = ()
    requires_key = False
    capabilities = ("macro",)
    attribution = "DeFi TVL and protocol data from DeFiLlama (https://defillama.com)."
    license_note = "DeFiLlama open data; provide attribution and respect its public API limits."
    rate_limit = (60, 60.0)
    timeout = 25
    BASE = "https://api.llama.fi"
    YIELDS = "https://yields.llama.fi/pools"
    STABLECOINS = "https://stablecoins.llama.fi/stablecoins"

    def probe(self):
        payload = self._json(self.BASE + "/protocols")
        return self.result({"ok": isinstance(payload, list) and bool(payload)}, market_status="delayed", currency="USD")

    def macro(self, action="protocols", slug=None, limit=50, **kwargs):
        if action == "protocols":
            rows = self._json(self.BASE + "/protocols")
            if not isinstance(rows, list):
                self.no_data("DeFiLlama protocols")
            limit = min(max(int(limit), 1), 200)
            rows = sorted(rows, key=lambda item: -(as_float(item.get("tvl")) or 0))[:limit]
            data = [{
                "name": row.get("name"), "slug": row.get("slug"), "category": row.get("category"),
                "chains": row.get("chains"), "tvl_usd": as_float(row.get("tvl")),
                "change_1d": as_float(row.get("change_1d")), "change_7d": as_float(row.get("change_7d")),
                "url": row.get("url"),
            } for row in rows]
            return self.result({"series_id": "protocols", "protocols": data},
                               currency="USD", as_of=None, market_status="delayed")
        if action == "protocol":
            if not slug:
                raise InvalidRequest("Provide a DeFiLlama protocol slug.")
            clean_slug = str(slug).strip().lower()[:100]
            if not clean_slug or any(not (ch.isalnum() or ch in "-_") for ch in clean_slug):
                raise InvalidRequest("Use a valid DeFiLlama protocol slug.")
            payload = self._json(self.BASE + "/protocol/" + quote(clean_slug))
            tvl = payload.get("tvl") if isinstance(payload, dict) else None
            history = [{"date": str(item.get("date")), "tvl_usd": as_float(item.get("totalLiquidityUSD"))}
                       for item in (tvl or []) if isinstance(item, dict)]
            return self.result({
                "protocol": {key: payload.get(key) for key in (
                    "id", "name", "slug", "category", "chains", "url", "description", "twitter", "tvl")},
                "tvl_history": history,
            }, currency="USD", as_of=history[-1]["date"] if history else None, market_status="delayed")
        if action == "stablecoins":
            payload = self._json(self.STABLECOINS, params={"includePrices": "true"})
            rows = payload.get("peggedAssets") if isinstance(payload, dict) else []
            data = [{"name": row.get("name"), "symbol": row.get("symbol"), "peg_type": row.get("pegType"),
                     "circulating_usd": as_float((row.get("circulating") or {}).get("peggedUSD"))}
                    for row in (rows or [])[:min(max(int(limit), 1), 200)]]
            return self.result({"series_id": "stablecoins", "stablecoins": data},
                               currency="USD", as_of=None, market_status="delayed")
        if action == "yields":
            payload = self._json(self.YIELDS)
            rows = payload.get("data") if isinstance(payload, dict) else []
            rows = sorted(rows or [], key=lambda row: -(as_float(row.get("tvlUsd")) or 0))[:min(max(int(limit), 1), 100)]
            data = [{"pool": row.get("pool"), "project": row.get("project"), "symbol": row.get("symbol"),
                     "chain": row.get("chain"), "tvl_usd": as_float(row.get("tvlUsd")),
                     "apy": as_float(row.get("apy"))} for row in rows]
            return self.result({"series_id": "yields", "pools": data}, currency="USD",
                               as_of=None, market_status="delayed")
        raise InvalidRequest("Choose DeFiLlama action protocols, protocol, stablecoins or yields.")
