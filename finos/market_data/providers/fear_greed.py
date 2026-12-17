"""Alternative.me Crypto Fear & Greed Index adapter (keyless)."""

from ..base import InvalidRequest, NoDataError
from .base import Provider, as_float, iso_from_unix


class FearGreedProvider(Provider):
    name = "fear_greed"
    label = "Alternative.me Fear & Greed Index"
    homepage = "https://alternative.me/crypto/fear-and-greed-index/"
    env_vars = ()
    requires_key = False
    capabilities = ("macro",)
    attribution = "Crypto Fear & Greed Index by Alternative.me."
    license_note = "Alternative.me data is provided for informational use; provide attribution."
    rate_limit = (30, 60.0)
    timeout = 15
    BASE = "https://api.alternative.me"

    def probe(self):
        payload = self._json(self.BASE + "/fng/", params={"limit": 1})
        return self.result({"ok": bool(payload.get("data"))}, market_status="daily", currency=None)

    def macro(self, limit=30, **kwargs):
        limit = min(max(int(limit), 1), 365)
        payload = self._json(self.BASE + "/fng/", params={"limit": limit})
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not rows:
            self.no_data("Fear & Greed observations")
        observations = [{
            "date": iso_from_unix(row.get("timestamp"), milliseconds=False),
            "value": as_float(row.get("value")),
            "classification": row.get("value_classification"),
        } for row in rows]
        observations.sort(key=lambda item: item["date"] or "")
        latest = observations[-1]
        return self.result({
            "series_id": "fear_greed",
            "latest": latest,
            "observations": observations,
        }, currency=None, as_of=latest["date"], market_status="daily", adjusted=None)
