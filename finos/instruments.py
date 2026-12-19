"""Canonical instrument identity registry and provider symbol mappings.

Ticker symbols are not globally unique. Every instrument carries a stable internal
identifier, exchange, currency, country, asset class and explicit provider
mappings. Symbols without a verified identity are marked unverified instead of
guessing a company name or a provider suffix.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

VERIFIED_AT = "2026-12-19T00:00:00Z"
PROVENANCE = "Built-in curated instrument registry (public listing facts; verify provider mapping before live use)."

# Official display names for real companies used in the practice market. These
# replace abbreviated practice labels without changing prices or accounting.
TRADE_ALIASES = {
    "apple": "AAPL", "microsoft": "MSFT", "nvidia": "NVDA", "tesla": "TSLA",
    "amazon": "AMZN", "alphabet": "GOOGL", "google": "GOOGL", "meta": "META",
    "facebook": "META", "jpmorgan": "JPM", "visa": "V", "netflix": "NFLX",
    "amd": "AMD", "disney": "DIS", "coca cola": "KO", "cocacola": "KO",
    "exxon": "XOM", "bitcoin": "BTC", "ethereum": "ETH", "reliance": "RELIANCE",
    "tata consultancy": "TCS", "tcs": "TCS", "infosys": "INFY", "hdfc": "HDFCBANK",
    "hdfc bank": "HDFCBANK",
}

PRACTICE_NAME_OVERRIDES = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
    "TSLA": "Tesla, Inc.",
    "AMZN": "Amazon.com, Inc.",
    "GOOGL": "Alphabet Inc.",
    "META": "Meta Platforms, Inc.",
    "JPM": "JPMorgan Chase & Co.",
    "V": "Visa Inc.",
    "NFLX": "Netflix, Inc.",
    "AMD": "Advanced Micro Devices, Inc.",
    "DIS": "The Walt Disney Company",
    "KO": "The Coca-Cola Company",
    "XOM": "Exxon Mobil Corporation",
    "VOO": "Vanguard S&P 500 ETF",
    "SPY": "SPDR S&P 500 ETF Trust",
    "QQQ": "Invesco QQQ Trust",
    "IWM": "iShares Russell 2000 ETF",
    "TLT": "iShares 20+ Year Treasury Bond ETF",
    "SLV": "iShares Silver Trust",
    "XLE": "Energy Select Sector SPDR Fund",
    "ARKK": "ARK Innovation ETF",
    "VTI": "Vanguard Total Stock Market ETF",
    "EFA": "iShares MSCI EAFE ETF",
    "EEM": "iShares MSCI Emerging Markets ETF",
    "GDX": "VanEck Gold Miners ETF",
    "USO": "United States Oil Fund LP",
    "UNG": "United States Natural Gas Fund LP",
    "DIA": "SPDR Dow Jones Industrial Average ETF Trust",
    "XLK": "Technology Select Sector SPDR Fund",
    "XLF": "Financial Select Sector SPDR Fund",
    "VNQ": "Vanguard Real Estate ETF",
    "BND": "Vanguard Total Bond Market ETF",
    "HYG": "iShares iBoxx $ High Yield Corporate Bond ETF",
    "IBIT": "iShares Bitcoin Trust ETF",
    "RELIANCE": "Reliance Industries Limited",
    "TCS": "Tata Consultancy Services Limited",
    "INFY": "Infosys Limited",
    "HDFCBANK": "HDFC Bank Limited",
    "ICICIBANK": "ICICI Bank Limited",
    "SBIN": "State Bank of India",
    "HCLTECH": "HCL Technologies Limited",
    "WIPRO": "Wipro Limited",
    "TECHM": "Tech Mahindra Limited",
    "LTIM": "LTIMindtree Limited",
    "LT": "Larsen & Toubro Limited",
    "ITC": "ITC Limited",
    "HINDUNILVR": "Hindustan Unilever Limited",
    "NESTLEIND": "Nestle India Limited",
    "SUNPHARMA": "Sun Pharmaceutical Industries Limited",
    "BHARTIARTL": "Bharti Airtel Limited",
    "MARUTI": "Maruti Suzuki India Limited",
    "BAJAJ-AUTO": "Bajaj Auto Limited",
    "AVGO": "Broadcom Inc.",
    "ORCL": "Oracle Corporation",
    "CRM": "Salesforce, Inc.",
    "CSCO": "Cisco Systems, Inc.",
    "ADBE": "Adobe Inc.",
    "INTC": "Intel Corporation",
    "QCOM": "Qualcomm Incorporated",
    "IBM": "International Business Machines Corporation",
    "MU": "Micron Technology, Inc.",
    "TXN": "Texas Instruments Incorporated",
    "PLTR": "Palantir Technologies Inc.",
    "NOW": "ServiceNow, Inc.",
    "PANW": "Palo Alto Networks, Inc.",
    "CRWD": "CrowdStrike Holdings, Inc.",
    "DELL": "Dell Technologies Inc.",
    "HPQ": "HP Inc.",
    "AMAT": "Applied Materials, Inc.",
    "APP": "AppLovin Corporation",
    "SNOW": "Snowflake Inc.",
    "UBER": "Uber Technologies, Inc.",
    "BAC": "Bank of America Corporation",
    "WFC": "Wells Fargo & Company",
    "C": "Citigroup Inc.",
    "GS": "The Goldman Sachs Group, Inc.",
    "MS": "Morgan Stanley",
    "BLK": "BlackRock, Inc.",
    "AXP": "American Express Company",
    "MA": "Mastercard Incorporated",
    "SCHW": "The Charles Schwab Corporation",
    "PYPL": "PayPal Holdings, Inc.",
    "COIN": "Coinbase Global, Inc.",
    "HOOD": "Robinhood Markets, Inc.",
    "WMT": "Walmart Inc.",
    "COST": "Costco Wholesale Corporation",
    "HD": "The Home Depot, Inc.",
    "LOW": "Lowe's Companies, Inc.",
    "TGT": "Target Corporation",
    "MCD": "McDonald's Corporation",
    "SBUX": "Starbucks Corporation",
    "NKE": "NIKE, Inc.",
    "PEP": "PepsiCo, Inc.",
    "PG": "The Procter & Gamble Company",
    "MDLZ": "Mondelez International, Inc.",
    "CLX": "The Clorox Company",
    "ABNB": "Airbnb, Inc.",
    "BKNG": "Booking Holdings Inc.",
    "LLY": "Eli Lilly and Company",
    "JNJ": "Johnson & Johnson",
    "UNH": "UnitedHealth Group Incorporated",
    "MRK": "Merck & Co., Inc.",
    "PFE": "Pfizer Inc.",
    "ABBV": "AbbVie Inc.",
    "ABT": "Abbott Laboratories",
    "TMO": "Thermo Fisher Scientific Inc.",
    "AMGN": "Amgen Inc.",
    "GILD": "Gilead Sciences, Inc.",
    "CAT": "Caterpillar Inc.",
    "DE": "Deere & Company",
    "GE": "GE Aerospace",
    "BA": "The Boeing Company",
    "RTX": "RTX Corporation",
    "LMT": "Lockheed Martin Corporation",
    "UPS": "United Parcel Service, Inc.",
    "FDX": "FedEx Corporation",
    "F": "Ford Motor Company",
    "GM": "General Motors Company",
    "HON": "Honeywell International Inc.",
    "UNP": "Union Pacific Corporation",
    "CVX": "Chevron Corporation",
    "COP": "ConocoPhillips",
    "NEE": "NextEra Energy, Inc.",
    "OXY": "Occidental Petroleum Corporation",
    "T": "AT&T Inc.",
    "VZ": "Verizon Communications Inc.",
    "TMUS": "T-Mobile US, Inc.",
    "CMCSA": "Comcast Corporation",
}

US_EXCHANGE = {
    "AAPL": "NASDAQ", "MSFT": "NASDAQ", "NVDA": "NASDAQ", "TSLA": "NASDAQ", "AMZN": "NASDAQ",
    "GOOGL": "NASDAQ", "META": "NASDAQ", "JPM": "NYSE", "V": "NYSE", "NFLX": "NASDAQ",
    "AMD": "NASDAQ", "DIS": "NYSE", "KO": "NYSE", "XOM": "NYSE",
    "AVGO": "NASDAQ", "ORCL": "NYSE", "CRM": "NYSE", "CSCO": "NASDAQ", "ADBE": "NASDAQ",
    "INTC": "NASDAQ", "QCOM": "NASDAQ", "IBM": "NYSE", "MU": "NASDAQ", "TXN": "NASDAQ",
    "PLTR": "NASDAQ", "NOW": "NYSE", "PANW": "NASDAQ", "CRWD": "NASDAQ", "DELL": "NYSE",
    "HPQ": "NYSE", "AMAT": "NASDAQ", "APP": "NASDAQ", "SNOW": "NYSE", "UBER": "NYSE",
    "BAC": "NYSE", "WFC": "NYSE", "C": "NYSE", "GS": "NYSE", "MS": "NYSE", "BLK": "NYSE",
    "AXP": "NYSE", "MA": "NYSE", "SCHW": "NYSE", "PYPL": "NASDAQ", "COIN": "NASDAQ", "HOOD": "NASDAQ",
    "WMT": "NYSE", "COST": "NASDAQ", "HD": "NYSE", "LOW": "NYSE", "TGT": "NYSE", "MCD": "NYSE",
    "SBUX": "NASDAQ", "NKE": "NYSE", "PEP": "NASDAQ", "PG": "NYSE", "MDLZ": "NASDAQ", "CLX": "NYSE",
    "ABNB": "NASDAQ", "BKNG": "NASDAQ", "LLY": "NYSE", "JNJ": "NYSE", "UNH": "NYSE", "MRK": "NYSE",
    "PFE": "NYSE", "ABBV": "NYSE", "ABT": "NYSE", "TMO": "NYSE", "AMGN": "NASDAQ", "GILD": "NASDAQ",
    "CAT": "NYSE", "DE": "NYSE", "GE": "NYSE", "BA": "NYSE", "RTX": "NYSE", "LMT": "NYSE",
    "UPS": "NYSE", "FDX": "NYSE", "F": "NYSE", "GM": "NYSE", "HON": "NASDAQ", "UNP": "NYSE",
    "CVX": "NYSE", "COP": "NYSE", "NEE": "NYSE", "OXY": "NYSE", "T": "NYSE", "VZ": "NYSE",
    "TMUS": "NASDAQ", "CMCSA": "NASDAQ",
}
US_ETFS = {
    "VOO": "NYSE ARCA", "SPY": "NYSE ARCA", "QQQ": "NASDAQ", "IWM": "NYSE ARCA", "TLT": "NASDAQ",
    "SLV": "NYSE ARCA", "XLE": "NYSE ARCA", "ARKK": "NYSE ARCA", "VTI": "NYSE ARCA",
    "EFA": "NYSE ARCA", "EEM": "NYSE ARCA", "GDX": "NYSE ARCA", "USO": "NYSE ARCA",
    "UNG": "NYSE ARCA", "DIA": "NYSE ARCA", "XLK": "NYSE ARCA", "XLF": "NYSE ARCA",
    "VNQ": "NYSE ARCA", "BND": "NASDAQ", "HYG": "NYSE ARCA", "IBIT": "NASDAQ",
}
US_FUNDS = {
    "FXAIX": "Fidelity 500 Index Fund", "VFIAX": "Vanguard 500 Index Fund Admiral Shares",
    "VTSAX": "Vanguard Total Stock Market Index Fund Admiral Shares",
    "FSKAX": "Fidelity Total Market Index Fund", "FCNTX": "Fidelity Contrafund",
    "AGTHX": "American Funds The Growth Funds of America", "TRBCX": "T. Rowe Price Blue Chip Growth Fund",
    "FBALX": "Fidelity Balanced Fund", "VWELX": "Vanguard Wellington Fund",
    "VBTLX": "Vanguard Total Bond Market Index Fund Admiral Shares",
    "DODGX": "Dodge & Cox Stock Fund", "SWPPX": "Schwab S&P 500 Index Fund",
}
INDIA_STOCKS = {
    "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK", "SBIN", "HCLTECH", "WIPRO",
    "TECHM", "LTIM", "PERSISTENT", "COFORGE", "KOTAKBANK", "AXISBANK", "BAJFINANCE",
    "BAJAJFINSV", "INDUSINDBK", "BANKBARODA", "PNB", "HDFCLIFE", "SBILIFE", "LICI",
    "BSE", "CDSL", "ONGC", "NTPC", "POWERGRID", "BPCL", "IOC", "TATAPOWER", "ADANIGREEN",
    "COALINDIA", "GAIL", "ITC", "HINDUNILVR", "NESTLEIND", "BRITANNIA", "TITAN", "TRENT",
    "ASIANPAINT", "DABUR", "MARICO", "VBL", "DMART", "ETERNAL", "SWIGGY", "SUNPHARMA",
    "CIPLA", "DRREDDY", "DIVISLAB", "APOLLOHOSP", "LUPIN", "BIOCON", "LT", "BEL", "HAL",
    "ADANIPORTS", "INDIGO", "ULTRACEMCO", "TATASTEEL", "JSWSTEEL", "HINDALCO", "GRASIM",
    "BHEL", "IRCTC", "ADANIENT", "MARUTI", "EICHERMOT", "HEROMOTOCO", "BAJAJ-AUTO",
    "TVSMOTOR", "ASHOKLEY", "BHARTIARTL", "IDEA",
}
CRYPTO = {
    "BTC": ("Bitcoin", "BTC-USD", {"binance": "BTCUSDT", "kraken": "XBTUSD", "coinbase": "BTC-USD", "yahoo": "BTC-USD", "twelve_data": "BTC/USD"}),
    "ETH": ("Ethereum", "ETH-USD", {"binance": "ETHUSDT", "kraken": "ETHUSD", "coinbase": "ETH-USD", "yahoo": "ETH-USD", "twelve_data": "ETH/USD"}),
    "SOL": ("Solana", "SOL-USD", {"binance": "SOLUSDT", "kraken": "SOLUSD", "coinbase": "SOL-USD", "yahoo": "SOL-USD"}),
    "BNB": ("BNB", "BNB-USD", {"binance": "BNBUSDT", "yahoo": "BNB-USD"}),
    "XRP": ("XRP", "XRP-USD", {"binance": "XRPUSDT", "kraken": "XRPUSD", "coinbase": "XRP-USD", "yahoo": "XRP-USD"}),
    "ADA": ("Cardano", "ADA-USD", {"binance": "ADAUSDT", "kraken": "ADAUSD", "coinbase": "ADA-USD", "yahoo": "ADA-USD"}),
    "DOGE": ("Dogecoin", "DOGE-USD", {"binance": "DOGEUSDT", "kraken": "XDGUSD", "coinbase": "DOGE-USD", "yahoo": "DOGE-USD"}),
    "LTC": ("Litecoin", "LTC-USD", {"binance": "LTCUSDT", "kraken": "LTCUSD", "coinbase": "LTC-USD", "yahoo": "LTC-USD"}),
    "LINK": ("Chainlink", "LINK-USD", {"binance": "LINKUSDT", "kraken": "LINKUSD", "coinbase": "LINK-USD", "yahoo": "LINK-USD"}),
    "AVAX": ("Avalanche", "AVAX-USD", {"binance": "AVAXUSDT", "kraken": "AVAXUSD", "coinbase": "AVAX-USD", "yahoo": "AVAX-USD"}),
    "DOT": ("Polkadot", "DOT-USD", {"binance": "DOTUSDT", "kraken": "DOTUSD", "coinbase": "DOT-USD", "yahoo": "DOT-USD"}),
    "UNI": ("Uniswap", "UNI-USD", {"binance": "UNIUSDT", "kraken": "UNIUSD", "coinbase": "UNI-USD", "yahoo": "UNI-USD"}),
    "ATOM": ("Cosmos", "ATOM-USD", {"binance": "ATOMUSDT", "kraken": "ATOMUSD", "coinbase": "ATOM-USD", "yahoo": "ATOM-USD"}),
    "BCH": ("Bitcoin Cash", "BCH-USD", {"binance": "BCHUSDT", "kraken": "BCHUSD", "coinbase": "BCH-USD", "yahoo": "BCH-USD"}),
    "ETC": ("Ethereum Classic", "ETC-USD", {"binance": "ETCUSDT", "kraken": "ETCUSD", "coinbase": "ETC-USD", "yahoo": "ETC-USD"}),
}

FOREX = {
    "EURUSD": ("EUR/USD", "EUR", "USD", {"frankfurter": "EUR/USD", "yahoo": "EURUSD=X"}),
    "GBPUSD": ("GBP/USD", "GBP", "USD", {"frankfurter": "GBP/USD", "yahoo": "GBPUSD=X"}),
    "AUDUSD": ("AUD/USD", "AUD", "USD", {"frankfurter": "AUD/USD", "yahoo": "AUDUSD=X"}),
    "NZDUSD": ("NZD/USD", "NZD", "USD", {"frankfurter": "NZD/USD", "yahoo": "NZDUSD=X"}),
    "CADUSD": ("CAD/USD", "CAD", "USD", {"frankfurter": "CAD/USD", "yahoo": "CADUSD=X"}),
    "CHFUSD": ("CHF/USD", "CHF", "USD", {"frankfurter": "CHF/USD", "yahoo": "CHFUSD=X"}),
    "JPYUSD": ("JPY/USD", "JPY", "USD", {"frankfurter": "JPY/USD", "yahoo": "JPYUSD=X"}),
    "MXNUSD": ("MXN/USD", "MXN", "USD", {"frankfurter": "MXN/USD", "yahoo": "MXNUSD=X"}),
    "CNHUSD": ("CNH/USD", "CNH", "USD", {"frankfurter": "CNY/USD", "yahoo": "CNHUSD=X"}),
}

FUTURES = {
    "CL": "WTI Crude Oil (front-month continuous, synthetic)", "BZ": "Brent Crude Oil (front-month continuous, synthetic)",
    "NG": "Henry Hub Natural Gas (front-month continuous, synthetic)", "GC": "Gold (front-month continuous, synthetic)",
    "SI": "Silver (front-month continuous, synthetic)", "HG": "Copper (front-month continuous, synthetic)",
    "ZC": "Corn (front-month continuous, synthetic)", "ZW": "Wheat (front-month continuous, synthetic)",
    "ES": "E-mini S&P 500 (front-month continuous, synthetic)", "NQ": "E-mini Nasdaq-100 (front-month continuous, synthetic)",
    "PL": "Platinum (front-month continuous, synthetic)", "PA": "Palladium (front-month continuous, synthetic)",
    "HO": "Heating Oil (front-month continuous, synthetic)", "KC": "Coffee (front-month continuous, synthetic)",
    "CT": "Cotton (front-month continuous, synthetic)", "ZS": "Soybeans (front-month continuous, synthetic)",
    "CC": "Cocoa (front-month continuous, synthetic)", "YM": "E-mini Dow (front-month continuous, synthetic)",
}
SYNTHETIC_BONDS = {
    "UST2Y": "U.S. Treasury 2-Year Note (synthetic index, not a specific CUSIP)",
    "UST10Y": "U.S. Treasury 10-Year Note (synthetic index, not a specific CUSIP)",
    "UST30Y": "U.S. Treasury 30-Year Bond (synthetic index, not a specific CUSIP)",
    "IGCORP": "Investment-Grade Corporate Bond (synthetic aggregate)",
    "HYCORP": "High-Yield Corporate Bond (synthetic aggregate)",
    "MUNI": "Municipal Bond Index (synthetic aggregate)",
}


def _build_registry():
    registry = {}

    def add(internal_id, symbol, name, exchange, currency, country, asset_class, provider_symbols, provenance=PROVENANCE, verified=VERIFIED_AT, active=True):
        registry[internal_id] = {
            "internal_id": internal_id,
            "symbol": symbol,
            "name": name,
            "exchange": exchange,
            "currency": currency,
            "country": country,
            "asset_class": asset_class,
            "provider_symbols": provider_symbols,
            "provenance": provenance,
            "verified_at": verified,
            "active": active,
        }

    for symbol, exchange in US_EXCHANGE.items():
        name = PRACTICE_NAME_OVERRIDES.get(symbol, symbol)
        add(f"US:{exchange}:{symbol}", symbol, name, exchange, "USD", "United States", "stock",
            {"yahoo": symbol, "twelve_data": symbol, "finnhub": symbol, "sec_edgar": symbol})
    for symbol, exchange in US_ETFS.items():
        name = PRACTICE_NAME_OVERRIDES.get(symbol, symbol)
        add(f"US:{exchange}:{symbol}", symbol, name, exchange, "USD", "United States", "etf",
            {"yahoo": symbol, "twelve_data": symbol, "finnhub": symbol})
    for symbol, name in US_FUNDS.items():
        add(f"US:MUTUAL:{symbol}", symbol, name, "US-MUTUAL", "USD", "United States", "mutual_fund",
            {"yahoo": symbol}, provenance="Curated US mutual fund identity; daily NAV publication.", verified=VERIFIED_AT)
    for symbol in sorted(INDIA_STOCKS):
        name = PRACTICE_NAME_OVERRIDES.get(symbol, symbol)
        mappings = {"yahoo": f"{symbol}.NS"}
        add(f"IN:NSE:{symbol}", symbol, name, "NSE", "INR", "India", "stock", mappings,
            provenance="Curated NSE listing identity; Yahoo mapping uses the .NS suffix (not a US ADR).")
    for symbol, (name, pair, mappings) in CRYPTO.items():
        add(f"CRYPTO:{pair}", pair, name, "CRYPTO", "USD", "Global", "crypto", mappings,
            provenance="Canonical crypto pair identity; provider symbols vary by exchange.")
    for symbol, (pair, base, quote, mappings) in FOREX.items():
        add(f"FX:{pair}", pair, f"{pair} spot reference rate", "OTC-FX", quote, "Global", "forex", mappings,
            provenance="Currency-pair identity; quote currency shown.")
    for symbol, name in FUTURES.items():
        add(f"SYNTH:FUTURE:{symbol}", symbol, name, "SYNTHETIC", "USD", "Global", "commodity", {},
            provenance="Authored synthetic continuous futures instrument. Not a specific listed contract.",
            verified=None)
    for symbol, name in SYNTHETIC_BONDS.items():
        add(f"SYNTH:BOND:{symbol}", symbol, name, "SYNTHETIC", "USD", "United States", "bond", {},
            provenance="Authored synthetic bond aggregate. Not a specific security.", verified=None)
    return registry


REGISTRY = _build_registry()
BY_SYMBOL = {}
for _identity in REGISTRY.values():
    BY_SYMBOL.setdefault(_identity["symbol"], []).append(_identity)


def apply_practice_names(assets):
    """Update practice display names to canonical official company names in place."""
    from dataclasses import replace

    for symbol, name in PRACTICE_NAME_OVERRIDES.items():
        if symbol in assets and assets[symbol].name != name:
            assets[symbol] = replace(assets[symbol], name=name)


def resolve(symbol, exchange=None):
    """Return a canonical identity for a symbol, never guessing an unverified one."""
    text = str(symbol or "").strip().upper()
    if not text:
        return None
    # Accept provider-specific Yahoo suffixes for curated Indian identifiers.
    if text.endswith(".NS") or text.endswith(".BO"):
        base = text.rsplit(".", 1)[0]
        for identity in BY_SYMBOL.get(base, []):
            if identity["country"] == "India":
                return identity
    if text.endswith("=X"):
        base = text[:-2]
        for identity in BY_SYMBOL.get(base, []):
            if identity["asset_class"] == "forex":
                return identity
    if text in CRYPTO:
        return REGISTRY.get(f"CRYPTO:{CRYPTO[text][1]}")
    if text in FOREX:
        return REGISTRY.get(f"FX:{FOREX[text][0]}")
    if text in FUTURES:
        return REGISTRY.get(f"SYNTH:FUTURE:{text}")
    if text in SYNTHETIC_BONDS:
        return REGISTRY.get(f"SYNTH:BOND:{text}")
    candidates = BY_SYMBOL.get(text, [])
    if exchange:
        exchange_up = str(exchange).upper()
        for identity in candidates:
            if identity["exchange"].upper() == exchange_up:
                return identity
    if candidates:
        return candidates[0]
    # Internal pair like BTC-USD maps back to canonical crypto identity.
    if text.endswith("-USD") and text[:-4] in CRYPTO:
        return REGISTRY.get(f"CRYPTO:{text}")
    # Indian exchange-qualified forms such as NSE:RELIANCE.
    if ":" in text:
        suffix, base = text.split(":", 1)
        if suffix in ("NSE", "BSE"):
            for identity in BY_SYMBOL.get(base, []):
                if identity["country"] == "India":
                    return identity
    return _practice_identity(text)


def _practice_identity(symbol):
    """Every authored practice instrument has an explicit unverified identity.

    It never guesses an exchange or provider symbol. Fictional/synthetic
    instruments are marked as practice-only with no provider mapping.
    """
    try:
        from .content import ASSETS, REGIONS
    except Exception:  # noqa: BLE001 - avoid import cycles during module load
        return None
    asset = ASSETS.get(symbol)
    if asset is None:
        return None
    asset_class = {
        "Stock": "stock", "ETF": "etf", "Fund": "mutual_fund", "Bond": "bond",
        "Forex": "forex", "Crypto": "crypto", "Future": "commodity",
    }.get(asset.kind, "stock")
    return {
        "internal_id": f"PRACTICE:{symbol}",
        "symbol": symbol,
        "name": asset.name,
        "exchange": "PRACTICE",
        "currency": "USD",
        "country": REGIONS.get(symbol, "Practice market"),
        "asset_class": asset_class,
        "provider_symbols": {},
        "provenance": "Authored practice identity; not a verified live security or provider mapping.",
        "verified_at": None,
        "active": bool(asset.listed(3)),
    }


def provider_symbol(symbol, provider, asset_class=None):
    """Resolve the provider-specific symbol.

    Returns (mapped_symbol, identity). For a known identity with no verified
    mapping for that provider, mapped_symbol is None so the provider is skipped
    rather than asked for a different company or instrument.
    """
    text = str(symbol or "").strip().upper()
    provider = str(provider or "").lower()
    identity = resolve(text)
    known_providers = {
        "yahoo", "twelve_data", "finnhub", "sec_edgar", "binance", "binance_datasets",
        "kraken", "coinbase", "frankfurter", "mfapi", "fred", "world_bank", "treasury",
        "defillama", "fear_greed",
    }
    if identity is not None and provider in known_providers:
        mappings = identity["provider_symbols"]
        if provider in mappings:
            # If the caller already supplied a provider-specific form, keep it.
            if text in mappings.values() or any(text == value for value in mappings.values()):
                return text, identity
            return mappings[provider], identity
        # US Yahoo/Twelve/Finnhub symbols already equal the canonical ticker.
        if provider in ("yahoo", "twelve_data", "finnhub") and identity["exchange"] in (
            "NASDAQ", "NYSE", "NYSE ARCA", "US-MUTUAL"
        ):
            return identity["symbol"], identity
        return None, identity
    return text, None


def identity_metadata(symbol, provider=None):
    identity = resolve(symbol)
    if not identity:
        return {
            "status": "unverified",
            "symbol": str(symbol or "").strip().upper(),
            "note": "No verified canonical identity or provider mapping is stored for this symbol.",
        }
    mapped = identity["provider_symbols"].get(provider) if provider else None
    return {
        "status": "verified" if identity.get("verified_at") else "curated_unverified",
        "internal_id": identity["internal_id"],
        "symbol": identity["symbol"],
        "official_name": identity["name"],
        "exchange": identity["exchange"],
        "currency": identity["currency"],
        "country": identity["country"],
        "asset_class": identity["asset_class"],
        "provider_symbol": mapped,
        "provenance": identity["provenance"],
        "verified_at": identity["verified_at"],
        "active": identity["active"],
    }


def sync_registry(connection):
    """Persist the canonical registry into instrument_identities idempotently."""
    now = VERIFIED_AT
    with connection:
        for identity in REGISTRY.values():
            connection.execute(
                "INSERT INTO instrument_identities(internal_id,symbol,name,exchange,currency,country,asset_class,"
                "provider_symbols,provenance,verified_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(internal_id) DO UPDATE SET symbol=excluded.symbol,name=excluded.name,"
                "exchange=excluded.exchange,currency=excluded.currency,country=excluded.country,"
                "asset_class=excluded.asset_class,provider_symbols=excluded.provider_symbols,"
                "provenance=excluded.provenance,verified_at=excluded.verified_at,active=excluded.active",
                (
                    identity["internal_id"], identity["symbol"], identity["name"], identity["exchange"],
                    identity["currency"], identity["country"], identity["asset_class"],
                    json.dumps(identity["provider_symbols"], sort_keys=True),
                    identity["provenance"], identity["verified_at"], 1 if identity["active"] else 0,
                ),
            )
    # Persist explicit practice identities for any remaining authored instruments.
    try:
        from .content import ASSETS

        for symbol in ASSETS:
            if resolve(symbol) is not None and symbol in BY_SYMBOL:
                continue
            identity = _practice_identity(symbol)
            if identity is None:
                continue
            connection.execute(
                "INSERT INTO instrument_identities(internal_id,symbol,name,exchange,currency,country,asset_class,"
                "provider_symbols,provenance,verified_at,active) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(internal_id) DO UPDATE SET name=excluded.name,provider_symbols=excluded.provider_symbols,"
                "provenance=excluded.provenance,verified_at=excluded.verified_at,active=excluded.active",
                (
                    identity["internal_id"], identity["symbol"], identity["name"], identity["exchange"],
                    identity["currency"], identity["country"], identity["asset_class"], "{}",
                    identity["provenance"], None, 1 if identity["active"] else 0,
                ),
            )
    except Exception:  # noqa: BLE001
        pass
    return len(REGISTRY)
