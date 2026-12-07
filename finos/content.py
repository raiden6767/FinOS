"""Offline instruments for the practice market."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Asset:
    symbol: str
    name: str
    kind: str
    start: int
    moves: tuple[int, ...]

    def price(self, step):
        # Ten-dollar quote increments make every 0.001 unit worth whole cents.
        return ((self.start * self.moves[step] + 50_000) // 100_000) * 1000


MARKET_STAGES = ("Opening", "Rally", "Pullback", "Recovery")
ASSETS = {asset.symbol: asset for asset in (
    Asset("AAPL", "Apple", "Stock", 18500, (100, 106, 94, 103)),
    Asset("MSFT", "Microsoft", "Stock", 42000, (100, 104, 96, 108)),
    Asset("NVDA", "NVIDIA", "Stock", 12000, (100, 112, 84, 110)),
    Asset("VOO", "Vanguard S&P 500 ETF", "ETF", 50000, (100, 103, 97, 105)),
    Asset("GLD", "SPDR Gold Shares", "ETF", 22000, (100, 99, 106, 104)),
    Asset("BTC", "Bitcoin", "Crypto", 6800000, (100, 116, 80, 108)),
    Asset("ETH", "Ethereum", "Crypto", 350000, (100, 114, 76, 105)),
)}
