"""Multi-provider financial market data engine for FinOS."""

from .base import (
    ASSET_CLASSES, CAPABILITIES, InvalidRequest, MarketDataError, MarketDataUnavailable,
    NoDataError, ProviderError, ProviderUnavailable, UnsupportedFeature,
)
from .cache import SingleFlight, TTLCache
from .engine import MarketDataEngine, infer_asset_class, normalize_asset_class

__all__ = [
    "ASSET_CLASSES", "CAPABILITIES", "InvalidRequest", "MarketDataEngine",
    "MarketDataError", "MarketDataUnavailable", "NoDataError", "ProviderError",
    "ProviderUnavailable", "SingleFlight", "TTLCache", "UnsupportedFeature",
    "infer_asset_class", "normalize_asset_class",
]


def create_engine(**kwargs):
    return MarketDataEngine(**kwargs)
