"""Curated historical replay scenarios with point-in-time event notes and availability checks."""

SCENARIOS = (
    {
        "slug": "apple-summer-2015", "title": "Apple · Summer 2015",
        "start": "2015-06-01", "end": "2015-09-11", "min_bars": 73,
        "description": "Before advancing, write down your loss limit. Compare peak drawdown with your estimate.",
        "instruments": [{"symbol": "AAPL", "venue": "XNAS", "asset_class": "equity", "label": "Apple"}],
        "benchmark": "Buy and hold Apple", "events": [
            {"date": "2015-07-22", "title": "Apple reports fiscal third quarter results",
             "category": "earnings", "description": "Results released July 21 are public. Compare the next open with the previous close.",
             "source": "Apple Newsroom, July 21, 2015", "certainty": "verified fact"}],
    },
    {
        "slug": "apple-spring-2016", "title": "Apple · Spring 2016",
        "start": "2016-04-01", "end": "2016-07-15", "min_bars": 74,
        "description": "Estimate how much cash to keep in reserve. Track the cost of staying out during a recovery.",
        "instruments": [{"symbol": "AAPL", "venue": "XNAS", "asset_class": "equity", "label": "Apple"}],
        "benchmark": "Buy and hold Apple", "events": [
            {"date": "2016-06-24", "title": "UK referendum result announced",
             "category": "macro", "description": "The UK voted to leave the EU. A price move alone cannot prove causation.",
             "source": "UK Electoral Commission, EU referendum results", "certainty": "verified fact"}],
    },
    {
        "slug": "2008-global-financial-crisis",
        "title": "2008 global financial crisis",
        "start": "2008-09-02",
        "end": "2009-03-09",
        "description": "Replay the Lehman collapse, bank rescues and market bottom through a US large-cap ETF.",
        "instruments": [{"symbol": "SPY", "venue": "XNYS", "asset_class": "etf", "label": "SPDR S&P 500 ETF"}],
        "benchmark": "Buy and hold the same instrument from the first visible session",
        "min_bars": 60,
        "events": [
            {"date": "2008-09-15", "title": "Lehman Brothers files for bankruptcy",
             "category": "financial crisis", "description": "Lehman Brothers Holdings filed for Chapter 11 protection, a major event of the global financial crisis.",
             "source": "Federal Reserve History / public bankruptcy filing record", "certainty": "verified fact"},
            {"date": "2008-10-03", "title": "US TARP legislation signed",
             "category": "policy response", "description": "The Emergency Economic Stabilization Act of 2008 established the Troubled Asset Relief Program.",
             "source": "US Congress / Treasury records", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "2020-covid-crash",
        "title": "2020 COVID-19 market crash",
        "start": "2020-02-19",
        "end": "2020-06-08",
        "description": "Replay the rapid COVID-19 sell-off, emergency policy response and partial recovery using a US large-cap ETF.",
        "instruments": [{"symbol": "SPY", "venue": "XNYS", "asset_class": "etf", "label": "SPDR S&P 500 ETF"}],
        "benchmark": "Buy and hold the same instrument from the first visible session",
        "min_bars": 40,
        "events": [
            {"date": "2020-03-11", "title": "WHO characterises COVID-19 as a pandemic",
             "category": "public health", "description": "The World Health Organization described COVID-19 as a pandemic, a global public-health marker.",
             "source": "World Health Organization", "certainty": "verified fact"},
            {"date": "2020-03-15", "title": "US Federal Reserve cuts target range to 0–0.25%",
             "category": "monetary policy", "description": "The Federal Reserve lowered its target range for the federal funds rate to 0 to 1/4 percent.",
             "source": "Federal Reserve press release", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "2021-crypto-bull-market",
        "title": "2021 cryptocurrency bull market",
        "start": "2021-01-01",
        "end": "2021-11-10",
        "description": "Study the 2021 crypto expansion through a USD-denominated Bitcoin pair. Replay requires imported USD daily crypto bars.",
        "instruments": [{"symbol": "BTC", "venue": "CRYPTO", "asset_class": "crypto", "label": "Bitcoin (USD)"}],
        "benchmark": "Buy and hold Bitcoin over the same window",
        "min_bars": 60,
        "replay_note": "The legacy replay ticket currently uses whole-unit orders; crypto datasets remain disabled unless suitable whole-unit USD bars are imported. Use the market data research page to inspect BTC history.",
        "events": [
            {"date": "2021-04-14", "title": "Coinbase direct listing",
             "category": "crypto market structure", "description": "Coinbase shares began trading on Nasdaq, a notable public-market event for the digital-asset sector.",
             "source": "SEC filings / Nasdaq public record", "certainty": "verified fact"},
            {"date": "2021-11-10", "title": "Bitcoin reached a widely reported all-time high period",
             "category": "crypto market", "description": "Bitcoin traded near record highs in November 2021; verify exact prices against the imported provider series.",
             "source": "Market data provider series", "certainty": "market observation"},
        ],
    },
    {
        "slug": "2022-crypto-downturn",
        "title": "2022 cryptocurrency downturn",
        "start": "2022-01-01",
        "end": "2022-11-21",
        "description": "Examine the 2022 crypto drawdown and risk events. Requires imported USD daily crypto bars.",
        "instruments": [{"symbol": "BTC", "venue": "CRYPTO", "asset_class": "crypto", "label": "Bitcoin (USD)"}],
        "benchmark": "Buy and hold Bitcoin over the same window",
        "min_bars": 60,
        "replay_note": "Crypto replay is disabled unless suitable whole-unit USD daily bars are imported through the operator workflow.",
        "events": [
            {"date": "2022-05-09", "title": "TerraUSD / Luna crisis escalates",
             "category": "crypto credit event", "description": "The collapse of the TerraUSD stablecoin peg and Luna token became a major 2022 crypto-sector event.",
             "source": "Public filings and regulatory reports", "certainty": "verified fact"},
            {"date": "2022-11-11", "title": "FTX files for Chapter 11 bankruptcy",
             "category": "crypto credit event", "description": "FTX and affiliated entities filed for bankruptcy protection in the United States.",
             "source": "US bankruptcy court record", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "2022-interest-rate-tightening",
        "title": "2022 interest-rate tightening cycle",
        "start": "2022-01-03",
        "end": "2022-10-14",
        "description": "Replay rising-rate pressure using a long-duration US Treasury ETF and compare with a policy-rate event timeline.",
        "instruments": [{"symbol": "TLT", "venue": "XNAS", "asset_class": "etf", "label": "iShares 20+ Year Treasury Bond ETF"}],
        "benchmark": "Buy and hold the same Treasury ETF",
        "min_bars": 60,
        "events": [
            {"date": "2022-03-16", "title": "Federal Reserve raises target range by 25 bps",
             "category": "monetary policy", "description": "The FOMC raised the federal funds target range to 0.25–0.50%, beginning the 2022 tightening cycle.",
             "source": "Federal Reserve press release", "certainty": "verified fact"},
            {"date": "2022-06-15", "title": "Federal Reserve raises target range by 75 bps",
             "category": "monetary policy", "description": "The FOMC raised the target range by 75 basis points to 1.50–1.75%.",
             "source": "Federal Reserve press release", "certainty": "verified fact"},
            {"date": "2022-09-21", "title": "Federal Reserve raises target range by another 75 bps",
             "category": "monetary policy", "description": "The FOMC raised the target range to 3.00–3.25%.",
             "source": "Federal Reserve press release", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "indian-market-correction-2020",
        "title": "2020 Indian market correction (US-listed India ETF proxy)",
        "start": "2020-01-20",
        "end": "2020-04-30",
        "description": "Study the sharp 2020 India equity correction using a US-listed India ETF as a USD proxy; use the India lab for NSE/BSE data.",
        "instruments": [{"symbol": "INDA", "venue": "XNAS", "asset_class": "etf", "label": "iShares MSCI India ETF"}],
        "benchmark": "Buy and hold the India ETF proxy",
        "min_bars": 40,
        "events": [
            {"date": "2020-03-24", "title": "India announces nationwide COVID-19 lockdown",
             "category": "public health / policy", "description": "The Government of India announced a nationwide lockdown starting 25 March 2020.",
             "source": "Government of India public announcement", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "aapl-earnings-announcement-2020",
        "title": "Apple earnings announcement and stock split (2020)",
        "start": "2020-07-20",
        "end": "2020-08-10",
        "description": "Examine how a corporate earnings announcement and 4-for-1 split announcement interacted with price discovery.",
        "instruments": [{"symbol": "AAPL", "venue": "XNAS", "asset_class": "equity", "label": "Apple Inc."}],
        "benchmark": "Buy and hold Apple from the first visible session",
        "min_bars": 10,
        "events": [
            {"date": "2020-07-30", "title": "Apple reports fiscal Q3 2020 results and announces 4-for-1 split",
             "category": "earnings / corporate action",
             "description": "Apple released quarterly results and announced a four-for-one stock split effective in August 2020.",
             "source": "Apple newsroom / SEC filings", "certainty": "verified fact"},
        ],
    },
    {
        "slug": "euro-currency-movement-2022",
        "title": "2022 euro currency movement (FXE ETF proxy)",
        "start": "2022-01-03",
        "end": "2022-09-30",
        "description": "Study euro weakness against the US dollar using the Invesco CurrencyShares Euro Trust ETF as a tradable USD proxy; inspect spot rates in the FX lessons.",
        "instruments": [{"symbol": "FXE", "venue": "XNYS", "asset_class": "etf", "label": "Invesco CurrencyShares Euro Trust"}],
        "benchmark": "Buy and hold the euro ETF proxy",
        "min_bars": 60,
        "events": [
            {"date": "2022-07-13", "title": "Euro traded near parity with the US dollar",
             "category": "currency markets", "description": "EUR/USD fell near 1.00 during July 2022; verify exact rates using the Frankfurter historical lesson.",
             "source": "ECB reference rates via Frankfurter / market data series", "certainty": "market observation"},
        ],
    },
)


def _instrument_availability(connection, item, start, end, min_bars):
    row = connection.execute(
        "SELECT id FROM instruments WHERE symbol = ? AND venue = ? AND asset_class = ?",
        (item["symbol"], item["venue"], item["asset_class"]),
    ).fetchone()
    if row is None:
        return {"available": False, "reason": f"Import the identity {item['symbol']} · {item['venue']} · {item['asset_class']}.",
                "instrument_id": None}
    count, first_date, last_date = connection.execute(
        "SELECT COUNT(*), MIN(trade_date), MAX(trade_date) FROM historical_daily_bars "
        "WHERE instrument_id = ? AND trade_date BETWEEN ? AND ?", (row["id"], start, end),
    ).fetchone()
    if count < min_bars:
        return {"available": False, "instrument_id": row["id"],
                "reason": f"Only {count} imported daily bar(s) cover {start} to {end}; {min_bars} required."}
    if first_date is None or first_date > start or last_date is None or last_date < end:
        return {"available": False, "instrument_id": row["id"],
                "reason": f"Imported coverage {first_date or '—'} to {last_date or '—'} does not span the scenario range."}
    return {"available": True, "reason": "", "instrument_id": row["id"], "bars": count,
            "first": first_date, "last": last_date}


def scenario_cards(connection):
    cards = []
    for scenario in SCENARIOS:
        checks = [_instrument_availability(connection, item, scenario["start"], scenario["end"], scenario.get("min_bars", 30))
                  for item in scenario["instruments"]]
        enabled = all(check["available"] for check in checks)
        reason = scenario.get("replay_note", "") if not enabled and scenario.get("replay_note") else (
            "; ".join(check["reason"] for check in checks if not check["available"]) if not enabled else "")
        cards.append({
            **scenario,
            "enabled": enabled,
            "reason": reason,
            "primary_instrument_id": checks[0]["instrument_id"] if checks and checks[0]["available"] else None,
            "events_count": len(scenario.get("events", [])),
        })
    return cards


def events_visible(as_of, start=None):
    items = []
    for scenario in SCENARIOS:
        for event in scenario.get("events", []):
            if event["date"] > str(as_of)[:10]:
                continue
            if start and event["date"] < str(start)[:10]:
                continue
            items.append({**event, "scenario": scenario["title"]})
    items.sort(key=lambda item: item["date"])
    return items
