"""Offline instruments and lessons for the practice market."""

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


@dataclass(frozen=True)
class Lesson:
    title: str
    concept: str
    task: str
    destination: str
    question: str
    choices: tuple[str, ...]
    correct: int
    explanation: str


LESSONS = {
    "first-trade": Lesson(
        "Place your first trade",
        "A market order in FinOS fills immediately at the simulated quote shown. "
        "Buying transfers virtual cash into a holding. Selling converts a holding back to cash.",
        "Open Markets and preview buying one share of AAPL. Compare the order cost "
        "with your wallet balance, then place the trade and check your portfolio.",
        "markets", "What should happen to your cash immediately after a buy?",
        ("It rises by the order total.", "It falls by the order total.", "It stays the same."),
        1, "A buy spends cash and adds units to your holdings.",
    ),
    "position-size": Lesson(
        "Size a position",
        "Position size is the value of a holding relative to your whole portfolio. "
        "The larger the position, the more its price moves affect your total balance.",
        "Preview a trade of 1 ETH, then 0.100 ETH. Compare what each order would "
        "cost and how much cash you would have left.",
        "markets", "If a position is 20% of your portfolio and its price drops 10%, "
        "how much does your total portfolio fall if everything else holds steady?",
        ("2%", "10%", "20%"),
        0, "Multiply the position weight by its price change. 20% of 10% is 2%.",
    ),
    "price-moves": Lesson(
        "Read a portfolio after prices move",
        "Portfolio value combines cash and the current value of your holdings. "
        "Price changes affect holdings even when you place no new trade.",
        "Buy a small amount in Markets, record your portfolio value, then advance "
        "the simulation and compare your cash and portfolio values.",
        "portfolio", "What changes when a holding's price moves and you make no trades?",
        ("Your cash balance.", "The number of units you own.", "The current value of the holding."),
        2, "A price move changes what your units are worth. Cash and units stay the same.",
    ),
}
