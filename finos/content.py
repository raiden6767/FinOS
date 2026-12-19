"""Offline instruments for the practice market."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from random import Random
from threading import Lock

# The trading day of the account being served. Day 0 is the original scripted scenario; later days continue
# from the previous close with a deterministic walk, so every account sees the same prices on the same day.
_day = ContextVar("market_day", default=0)


def set_market_day(day):
    _day.set(day or 0)


@contextmanager
def market_day(day):
    """Price instruments as of another trading day (used when valuing other accounts)."""
    token = _day.set(day or 0)
    try:
        yield
    finally:
        _day.reset(token)


def current_day():
    return _day.get()


@lru_cache(maxsize=512)
def _checkpoints(symbol, moves, unit):
    # Independent streams share no user data. Keep only every 32nd close plus the latest.
    return Lock(), {0: moves[-1] / unit}, [0, moves[-1] / unit]


@lru_cache(maxsize=8192)
def _day_path(symbol, moves, unit, day):
    """Reconstruct from the nearest saved close without recursive calls."""
    if day <= 0:
        return tuple(m / unit for m in moves)
    lock, checkpoints, latest = _checkpoints(symbol, moves, unit)
    with lock:
        start = min((day - 1) // 32, len(checkpoints) - 1) * 32
        cur = checkpoints[start]
        if start < latest[0] < day:
            start, cur = latest
        for index in range(start + 1, day + 1):
            path = _session_path(symbol, moves, unit, index, cur)
            cur = path[-1]
            if index % 32 == 0:
                checkpoints[index] = cur
        latest[:] = day, cur
        return path


def _session_path(symbol, moves, unit, day, cur):
    rnd = Random(f"{symbol}:{day}")
    vol = max(0.0004, max(abs(m / unit - 1) for m in moves) / 2.2)
    path = [cur]
    for _ in moves[1:]:
        cur = max(0.05, cur * (1 + (1 - cur) * 0.12 + rnd.uniform(-1, 1) * vol))   # gentle pull back to the start
        path.append(cur)
    return tuple(path)


@dataclass(frozen=True)
class Asset:
    symbol: str
    name: str
    kind: str                      # Stock, ETF, Crypto, Future
    start: int                     # opening price in cents
    moves: tuple[int, ...]         # percent of the opening price at each market stage
    tick: int = 1                  # quote increment in cents (legacy instruments quote in $10 steps)
    sector: str = ""
    about: str = ""
    listing_stage: int = 0         # first stage at which the instrument trades (IPOs list later)
    offer: int = 0                 # IPO offer price in cents
    scale: int = 1                 # moves are in 1/scale percent (forex moves less than 1% a session)

    def price(self, step):
        day = _day.get()
        if day and step >= 0:
            factor = _day_path(self.symbol, self.moves, 100 * self.scale, day)[step]
            return max(self.tick, round(self.start * factor / self.tick) * self.tick)
        if step < self.listing_stage:
            return self.offer
        base = self.start * self.moves[step]
        unit = 100 * self.scale * self.tick
        return ((base + unit // 2) // unit) * self.tick

    @property
    def is_ipo(self):
        return self.offer > 0

    @property
    def settles_next_session(self):
        return self.kind in ("Stock", "ETF", "Fund", "Bond")

    def listed(self, stage):
        return _day.get() > 0 or stage >= self.listing_stage


MARKET_STAGES = ("Opening", "Rally", "Pullback", "Recovery")
KINDS = ("Stock", "ETF", "Fund", "Bond", "Forex", "Crypto", "Future")
_A = Asset
ASSETS = {asset.symbol: asset for asset in (
    # Legacy instruments (quoted in $10 steps, kept stable for existing accounts).
    _A("AAPL", "Apple", "Stock", 18500, (100, 106, 94, 103), 1000, "Technology", "Consumer devices, services and wearables."),
    _A("MSFT", "Microsoft", "Stock", 42000, (100, 104, 96, 108), 1000, "Technology", "Cloud, productivity software and gaming."),
    _A("NVDA", "NVIDIA", "Stock", 12000, (100, 112, 84, 110), 1000, "Semiconductors", "Accelerated computing and AI chips."),
    _A("VOO", "Vanguard S&P 500 ETF", "ETF", 50000, (100, 103, 97, 105), 1000, "Broad market", "Tracks the 500 largest U.S. companies."),
    _A("GLD", "SPDR Gold Shares", "ETF", 22000, (100, 99, 106, 104), 1000, "Commodities", "Physically backed gold exposure."),
    _A("BTC", "Bitcoin", "Crypto", 6800000, (100, 116, 80, 108), 1000, "Layer 1", "The original proof-of-work digital asset."),
    _A("ETH", "Ethereum", "Crypto", 350000, (100, 114, 76, 105), 1000, "Layer 1", "Smart-contract platform and settlement layer."),
    # Stocks
    _A("TSLA", "Tesla", "Stock", 24800, (100, 109, 88, 107), 1, "Autos", "Electric vehicles, storage and autonomy."),
    _A("AMZN", "Amazon", "Stock", 18600, (100, 105, 95, 104), 1, "Consumer", "E-commerce, logistics and cloud infrastructure."),
    _A("GOOGL", "Alphabet", "Stock", 17200, (100, 103, 97, 106), 1, "Technology", "Search, advertising, cloud and video."),
    _A("META", "Meta Platforms", "Stock", 51000, (100, 107, 92, 105), 1, "Technology", "Social platforms and immersive hardware."),
    _A("JPM", "JPMorgan Chase", "Stock", 19800, (100, 102, 96, 103), 1, "Financials", "Global banking and investment services."),
    _A("V", "Visa", "Stock", 27500, (100, 102, 98, 104), 1, "Financials", "Payments network."),
    _A("NFLX", "Netflix", "Stock", 62000, (100, 108, 93, 106), 1, "Media", "Streaming entertainment."),
    _A("AMD", "Advanced Micro Devices", "Stock", 16400, (100, 111, 86, 109), 1, "Semiconductors", "CPUs, GPUs and adaptive computing."),
    _A("DIS", "Walt Disney", "Stock", 11200, (100, 101, 95, 102), 1, "Media", "Studios, parks and streaming."),
    _A("KO", "Coca-Cola", "Stock", 6300, (100, 101, 99, 102), 1, "Staples", "Global beverage brands."),
    _A("XOM", "Exxon Mobil", "Stock", 11800, (100, 104, 93, 103), 1, "Energy", "Integrated oil and gas."),
    # ETFs
    _A("SPY", "SPDR S&P 500 ETF", "ETF", 52000, (100, 103, 97, 105), 1, "Broad market", "Large-cap U.S. equities."),
    _A("QQQ", "Invesco QQQ", "ETF", 44500, (100, 105, 94, 107), 1, "Growth", "Nasdaq-100 growth companies."),
    _A("IWM", "iShares Russell 2000", "ETF", 20500, (100, 104, 92, 103), 1, "Small cap", "U.S. small-cap equities."),
    _A("TLT", "iShares 20+ Year Treasury", "ETF", 9400, (100, 98, 103, 101), 1, "Bonds", "Long-dated U.S. Treasuries."),
    _A("SLV", "iShares Silver Trust", "ETF", 2700, (100, 98, 108, 103), 1, "Commodities", "Physically backed silver."),
    _A("XLE", "Energy Select Sector", "ETF", 9100, (100, 104, 93, 103), 1, "Energy", "U.S. energy producers."),
    _A("ARKK", "ARK Innovation", "ETF", 5200, (100, 112, 81, 108), 1, "Thematic", "Disruptive innovation."),
    # Crypto
    _A("SOL", "Solana", "Crypto", 15800, (100, 118, 78, 112), 1, "Layer 1", "High-throughput smart-contract chain."),
    _A("BNB", "BNB", "Crypto", 59000, (100, 108, 90, 106), 1, "Exchange", "Exchange and chain utility token."),
    _A("LINK", "Chainlink", "Crypto", 1650, (100, 113, 79, 107), 1, "Oracle", "Decentralized data feeds."),
    _A("AVAX", "Avalanche", "Crypto", 3600, (100, 116, 76, 110), 1, "Layer 1", "Fast-finality application chain."),
    _A("LTC", "Litecoin", "Crypto", 8400, (100, 107, 88, 104), 1, "Payments", "Peer-to-peer digital cash."),
    _A("DOT", "Polkadot", "Crypto", 720, (100, 114, 77, 106), 1, "Interoperability", "Multi-chain network."),
    _A("UNI", "Uniswap", "Crypto", 1100, (100, 115, 74, 109), 1, "DeFi", "Decentralized exchange protocol."),
    _A("AAVE", "Aave", "Crypto", 11000, (100, 117, 75, 111), 1, "DeFi", "Lending and borrowing protocol."),
    # Futures (front-month, cash-settled, 1x: one unit is one barrel, ounce, bushel and so on)
    _A("CL", "WTI Crude Oil", "Future", 7840, (100, 106, 89, 103), 1, "Energy", "Front-month crude oil. One unit is one barrel."),
    _A("BZ", "Brent Crude Oil", "Future", 8240, (100, 105, 90, 103), 1, "Energy", "Front-month Brent crude. One unit is one barrel."),
    _A("NG", "Natural Gas", "Future", 285, (100, 112, 84, 108), 1, "Energy", "Front-month Henry Hub gas. One unit is one MMBtu."),
    _A("GC", "Gold", "Future", 231000, (100, 99, 106, 104), 1, "Metals", "Front-month gold. One unit is one troy ounce."),
    _A("SI", "Silver", "Future", 2850, (100, 98, 108, 104), 1, "Metals", "Front-month silver. One unit is one troy ounce."),
    _A("HG", "Copper", "Future", 420, (100, 103, 94, 105), 1, "Metals", "Front-month copper. One unit is one pound."),
    _A("ZC", "Corn", "Future", 450, (100, 102, 96, 103), 1, "Agriculture", "Front-month corn. One unit is one bushel."),
    _A("ZW", "Wheat", "Future", 590, (100, 104, 93, 102), 1, "Agriculture", "Front-month wheat. One unit is one bushel."),
    _A("ES", "E-mini S&P 500", "Future", 520000, (100, 103, 97, 105), 1, "Index", "S&P 500 index future. One unit is one index point."),
    _A("NQ", "E-mini Nasdaq-100", "Future", 1840000, (100, 105, 94, 107), 1, "Index", "Nasdaq-100 index future. One unit is one index point."),
    _A("VTI", "Vanguard Total Stock Market", "ETF", 26500, (100, 103, 97, 105), 1, "Broad market", "The entire U.S. equity market."),
    _A("EFA", "iShares MSCI EAFE", "ETF", 7900, (100, 102, 97, 103), 1, "International", "Developed markets outside North America."),
    _A("EEM", "iShares MSCI Emerging Markets", "ETF", 4200, (100, 104, 93, 104), 1, "Emerging", "Emerging-market equities."),
    _A("GDX", "VanEck Gold Miners", "ETF", 3500, (100, 97, 111, 104), 1, "Commodities", "Gold mining companies."),
    _A("USO", "United States Oil Fund", "ETF", 7600, (100, 105, 90, 103), 1, "Energy", "Tracks front-month crude oil."),
    _A("UNG", "United States Natural Gas Fund", "ETF", 1400, (100, 110, 85, 107), 1, "Energy", "Tracks front-month natural gas."),
    _A("DIA", "SPDR Dow Jones Industrial", "ETF", 39000, (100, 102, 97, 104), 1, "Blue chips", "30 large U.S. industrial leaders."),
    _A("XLK", "Technology Select Sector", "ETF", 21000, (100, 106, 93, 107), 1, "Technology", "Large U.S. technology companies."),
    _A("XLF", "Financial Select Sector", "ETF", 4300, (100, 102, 96, 103), 1, "Financials", "Large U.S. banks and insurers."),
    _A("VNQ", "Vanguard Real Estate", "ETF", 8800, (100, 101, 95, 102), 1, "Real estate", "U.S. real estate investment trusts."),
    _A("BND", "Vanguard Total Bond Market", "ETF", 7300, (100, 99, 102, 101), 1, "Bonds", "Broad U.S. investment-grade bonds."),
    _A("HYG", "iShares High Yield Corporate", "ETF", 7700, (100, 101, 97, 102), 1, "Bonds", "High-yield corporate bonds."),
    _A("IBIT", "Spot Bitcoin ETF", "ETF", 4000, (100, 115, 80, 108), 1, "Crypto", "Exchange-traded exposure to bitcoin."),
    _A("BCH", "Bitcoin Cash", "Crypto", 48000, (100, 109, 86, 106), 1, "Payments", "Bitcoin fork focused on payments."),
    _A("XMR", "Monero", "Crypto", 16000, (100, 106, 89, 104), 1, "Privacy", "Privacy-focused digital cash."),
    _A("MKR", "Maker", "Crypto", 280000, (100, 114, 78, 109), 1, "DeFi", "Governance token of a decentralized stablecoin."),
    _A("ATOM", "Cosmos", "Crypto", 900, (100, 113, 79, 108), 1, "Interoperability", "Network of connected blockchains."),
    _A("TON", "Toncoin", "Crypto", 700, (100, 112, 82, 107), 1, "Layer 1", "Messaging-linked smart-contract chain."),
    _A("NEAR", "NEAR Protocol", "Crypto", 700, (100, 117, 74, 111), 1, "Layer 1", "Sharded smart-contract platform."),
    _A("INJ", "Injective", "Crypto", 2500, (100, 119, 72, 113), 1, "DeFi", "Chain built for on-chain trading."),
    _A("DOGE", "Dogecoin (per 1,000 coins)", "Crypto", 16000, (100, 112, 84, 109), 1, "Meme", "Payments meme coin. One unit is a lot of 1,000 coins, so sub-dollar prices stay exact."),
    _A("XRP", "XRP (per 1,000 coins)", "Crypto", 55000, (100, 108, 90, 106), 1, "Payments", "Cross-border settlement token. One unit is a lot of 1,000 coins."),
    _A("ADA", "Cardano (per 1,000 coins)", "Crypto", 45000, (100, 115, 82, 108), 1, "Layer 1", "Proof-of-stake smart-contract chain. One unit is a lot of 1,000 coins."),
    _A("SHIB", "Shiba Inu (per 1,000,000 coins)", "Crypto", 2400, (100, 117, 76, 111), 1, "Meme", "Dog-themed token. One unit is a lot of 1,000,000 coins."),
    _A("ETC", "Ethereum Classic", "Crypto", 2800, (100, 107, 88, 105), 1, "Layer 1", "The original Ethereum chain."),
    _A("PL", "Platinum", "Future", 98000, (100, 101, 106, 103), 1, "Metals", "Front-month platinum. One unit is one troy ounce."),
    _A("PA", "Palladium", "Future", 96000, (100, 98, 108, 102), 1, "Metals", "Front-month palladium. One unit is one troy ounce."),
    _A("HO", "Heating Oil", "Future", 270, (100, 104, 92, 104), 1, "Energy", "Front-month heating oil. One unit is one gallon."),
    _A("KC", "Coffee", "Future", 195, (100, 106, 90, 105), 1, "Agriculture", "Front-month arabica coffee. One unit is one pound."),
    _A("CT", "Cotton", "Future", 82, (100, 102, 96, 103), 1, "Agriculture", "Front-month cotton. One unit is one pound."),
    _A("ZS", "Soybeans", "Future", 1180, (100, 103, 95, 102), 1, "Agriculture", "Front-month soybeans. One unit is one bushel."),
    _A("CC", "Cocoa", "Future", 840000, (100, 108, 88, 107), 1, "Agriculture", "Front-month cocoa. One unit is one tonne."),
    _A("YM", "E-mini Dow", "Future", 3900000, (100, 102, 97, 104), 1, "Index", "Dow Jones index future. One unit is one index point."),
    _A("EURUSD", "Euro / US Dollar (per €1,000)", "Forex", 108500, (1000, 1006, 994, 1004), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("GBPUSD", "British Pound / US Dollar (per £1,000)", "Forex", 127000, (1000, 1008, 991, 1005), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("AUDUSD", "Australian Dollar / US Dollar (per A$1,000)", "Forex", 66000, (1000, 1007, 989, 1003), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("NZDUSD", "New Zealand Dollar / US Dollar (per NZ$1,000)", "Forex", 61000, (1000, 1006, 990, 1004), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("CADUSD", "Canadian Dollar / US Dollar (per C$1,000)", "Forex", 73500, (1000, 1004, 993, 1003), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("CHFUSD", "Swiss Franc / US Dollar (per CHF 1,000)", "Forex", 113000, (1000, 1005, 996, 1006), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("JPYUSD", "Japanese Yen / US Dollar (per ¥100,000)", "Forex", 67000, (1000, 994, 1009, 1003), 10, "Majors", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("MXNUSD", "Mexican Peso / US Dollar (per MX$10,000)", "Forex", 58500, (1000, 1005, 985, 1004), 10, "Emerging", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("CNHUSD", "Chinese Yuan / US Dollar (per ¥10,000)", "Forex", 138000, (1000, 1002, 997, 1002), 10, "Emerging", "Spot currency pair. One unit is one lot, quoted in US dollars.", scale=10),
    _A("FXAIX", "Fidelity 500 Index Fund", "Fund", 19200, (100, 103, 97, 105), 1, "Large blend", "Tracks the S&P 500."),
    _A("VFIAX", "Vanguard 500 Index Admiral", "Fund", 50500, (100, 103, 97, 105), 1, "Large blend", "Tracks the S&P 500 at low cost."),
    _A("VTSAX", "Vanguard Total Stock Market Admiral", "Fund", 14500, (100, 103, 97, 105), 1, "Total market", "The whole U.S. stock market."),
    _A("FSKAX", "Fidelity Total Market Index", "Fund", 17500, (100, 103, 97, 105), 1, "Total market", "Broad U.S. equity exposure."),
    _A("FCNTX", "Fidelity Contrafund", "Fund", 2200, (100, 104, 95, 106), 1, "Growth", "Actively managed large-cap growth."),
    _A("AGTHX", "American Funds Growth Fund", "Fund", 7500, (100, 104, 94, 106), 1, "Growth", "Actively managed growth equities."),
    _A("TRBCX", "T. Rowe Price Blue Chip Growth", "Fund", 18000, (100, 105, 93, 107), 1, "Growth", "Large, established growth companies."),
    _A("FBALX", "Fidelity Balanced Fund", "Fund", 3600, (100, 102, 98, 103), 1, "Balanced", "A mix of stocks and bonds."),
    _A("VWELX", "Vanguard Wellington Fund", "Fund", 4200, (100, 101, 98, 103), 1, "Balanced", "Balanced income and growth."),
    _A("VBTLX", "Vanguard Total Bond Admiral", "Fund", 1000, (100, 99, 102, 101), 1, "Bond fund", "Broad U.S. investment-grade bonds."),
    _A("DODGX", "Dodge & Cox Stock Fund", "Fund", 25000, (100, 102, 96, 104), 1, "Value", "Large-cap value stocks."),
    _A("SWPPX", "Schwab S&P 500 Index", "Fund", 8700, (100, 103, 97, 105), 1, "Large blend", "Low-cost S&P 500 tracker."),
    _A("UST2Y", "U.S. Treasury 2-Year Note", "Bond", 9850, (100, 101, 99, 100), 1, "Treasuries", "Short-dated U.S. government debt, quoted per $100 face."),
    _A("UST10Y", "U.S. Treasury 10-Year Note", "Bond", 9420, (100, 98, 103, 101), 1, "Treasuries", "Benchmark U.S. government debt, quoted per $100 face."),
    _A("UST30Y", "U.S. Treasury 30-Year Bond", "Bond", 8650, (100, 96, 106, 102), 1, "Treasuries", "Long-dated U.S. government debt, quoted per $100 face."),
    _A("IGCORP", "Investment-Grade Corporate Bond", "Bond", 10120, (100, 99, 102, 101), 1, "Corporate", "Diversified high-quality corporate debt, per $100 face."),
    _A("HYCORP", "High-Yield Corporate Bond", "Bond", 9380, (100, 101, 96, 102), 1, "Corporate", "Higher-risk corporate debt, per $100 face."),
    _A("MUNI", "Municipal Bond Index", "Bond", 10010, (100, 100, 99, 101), 1, "Municipal", "Tax-advantaged state and local debt, per $100 face."),
    # IPOs: fictional issuers. Subscribe before the listing stage; shares list at their stage.
    _A("NVRA", "Novara Robotics", "Stock", 2400, (100, 131, 112, 126), 1, "Robotics", "Warehouse and surgical automation.", 1, 2400),
    _A("ORBT", "Orbit Freight", "Stock", 1800, (100, 118, 96, 121), 1, "Space", "Reusable orbital cargo launch.", 1, 1800),
    _A("LUMA", "Lumina Therapeutics", "Stock", 3200, (100, 100, 142, 135), 1, "Biotech", "Gene therapy for rare disease.", 2, 3200),
    _A("QBIT", "Quantabit Systems", "Stock", 4500, (100, 100, 100, 158), 1, "Computing", "Error-corrected quantum hardware.", 3, 4500),
)}
IPO_ALLOCATION = {"NVRA": 22, "ORBT": 35, "LUMA": 28, "QBIT": 15}  # percent of requested shares allocated


def _add_companies():
    from .companies import COMPANIES

    regions = {a.symbol: "United States" for a in ASSETS.values() if a.kind == "Stock" and not a.is_ipo}
    for region, sectors in COMPANIES.items():
        for sector, names in sectors.items():
            for row in names.split("|"):
                symbol, name = row.split(" ", 1)
                if symbol in ASSETS:
                    raise ValueError(f"Duplicate practice ticker {symbol}")
                rng = Random(symbol)
                moves = (100, rng.randint(96, 112), rng.randint(85, 105), rng.randint(91, 115))
                ASSETS[symbol] = Asset(symbol, name, "Stock", rng.randint(350, 32000), moves,
                                       sector=sector, about=f"{region} · {sector}. Fictional USD prices for practice.")
                regions[symbol] = region
    return regions


REGIONS = _add_companies()
try:
    from .instruments import apply_practice_names
    apply_practice_names(ASSETS)
except Exception:  # noqa: BLE001 - identity metadata must never prevent startup
    pass
