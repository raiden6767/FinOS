"""Offline instruments for the practice market."""

from dataclasses import dataclass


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

    def price(self, step):
        if step < self.listing_stage:
            return self.offer
        base = self.start * self.moves[step]
        return ((base + 50 * self.tick) // (100 * self.tick)) * self.tick

    @property
    def is_ipo(self):
        return self.offer > 0

    @property
    def settles_next_session(self):
        return self.kind in ("Stock", "ETF")

    def listed(self, stage):
        return stage >= self.listing_stage


MARKET_STAGES = ("Opening", "Rally", "Pullback", "Recovery")
KINDS = ("Stock", "ETF", "Crypto", "Future")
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
    # IPOs: fictional issuers. Subscribe before the listing stage; shares list at their stage.
    _A("NVRA", "Novara Robotics", "Stock", 2400, (100, 131, 112, 126), 1, "Robotics", "Warehouse and surgical automation.", 1, 2400),
    _A("ORBT", "Orbit Freight", "Stock", 1800, (100, 118, 96, 121), 1, "Space", "Reusable orbital cargo launch.", 1, 1800),
    _A("LUMA", "Lumina Therapeutics", "Stock", 3200, (100, 100, 142, 135), 1, "Biotech", "Gene therapy for rare disease.", 2, 3200),
    _A("QBIT", "Quantabit Systems", "Stock", 4500, (100, 100, 100, 158), 1, "Computing", "Error-corrected quantum hardware.", 3, 4500),
)}
IPO_ALLOCATION = {"NVRA": 22, "ORBT": 35, "LUMA": 28, "QBIT": 15}  # percent of requested shares allocated
