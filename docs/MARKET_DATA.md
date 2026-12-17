# FinOS market data engine

FinOS separates **synthetic paper-trading prices** from **real or delayed third-party market data**. The simulator continues to use its deterministic synthetic scenario. The market data engine never substitutes synthetic prices when a real provider is unavailable: it returns a `data_unavailable` error with provider failure reasons and `is_synthetic: false`.

## Provider architecture

The engine lives in `finos/market_data/`:

- `engine.py` — centralized `MarketDataEngine`, asset-class routing, fallback chains, source metadata, health tracking.
- `providers/` — one adapter per provider with a shared `Provider` interface.
- `http.py` — shared HTTP client with per-provider rate limits, bounded responses, request timeouts, retries, and exponential backoff.
- `cache.py` — thread-safe bounded in-memory TTL cache and single-flight request deduplication.
- `integration.py` — converts provider OHLCV into the existing replay/backtest import pipeline with strict provenance and cutoff checks.
- `routes.py` — market data research page, provider settings/health page, and authenticated JSON API.

Every result has a standard envelope:

```json
{
  "data": {},
  "meta": {
    "provider": "yahoo",
    "source": "yahoo",
    "fetched_at": "2026-12-16T00:00:00+00:00",
    "as_of": "2024-01-03",
    "currency": "USD",
    "realtime": false,
    "delayed": true,
    "market_status": "delayed",
    "adjusted": false,
    "attribution": "...",
    "license": "...",
    "cached": false,
    "is_synthetic": false,
    "fallback_used": true,
    "attempted_providers": ["twelve_data"]
  }
}
```

Amounts ending in `_cents` in the legacy simulator are integer cents. Market data engine prices are decimal numbers in the provider's currency (for example USD dollars). The result metadata states the currency explicitly.

## Supported providers

Keyed providers are optional server-side integrations. Keys are read only from environment variables on the Flask process and are never stored in templates, responses, logs or provider metadata. Keyless providers work without any key.

| Provider | Credentials | Key capabilities | Notes |
| --- | --- | --- | --- |
| Twelve Data | `FINOS_TWELVEDATA_API_KEY` (aliases `FINOS_TWELVE_DATA_API_KEY`, `TWELVEDATA_API_KEY`) | quotes, OHLCV, financials, news, dividends, splits | Uses `adjust=all` for adjusted history. Free plan rate limits apply. |
| Finnhub | `FINOS_FINNHUB_API_KEY` (alias `FINNHUB_API_KEY`) | quotes, candles, financials, news, dividends, splits, search | Candles are unadjusted and reported as such. |
| FRED | `FINOS_FRED_API_KEY` (alias `FRED_API_KEY`) | US macro series | Cite FRED/St. Louis Fed attribution. |
| Yahoo Finance via `yfinance` | none | quotes, OHLCV, financials, news, dividends, splits, search | Quotes are delayed and attributed as Yahoo Finance via yfinance. |
| Binance Public API | none | crypto quotes, klines, order book | Real-time public market data; unadjusted. |
| Binance Public Datasets | none | historical crypto klines | Downloads public daily/monthly ZIP archives from `data.binance.vision`. |
| Kraken Public API | none | crypto/FX quotes, OHLC, depth | Unadjusted public market data. |
| Coinbase Exchange Public API | none | crypto quotes, candles, book | Public exchange endpoints. |
| Frankfurter (ECB) | none | FX quotes/history and conversion | Daily ECB reference rates; OHLC fields carry the single reference rate and say so. |
| SEC EDGAR | none; set `FINOS_SEC_USER_AGENT` with contact details | US company identity, financial statement facts | Follow SEC fair-access policy. |
| World Bank Indicators | none | macro indicators by country | Open data attribution required. |
| US Treasury Fiscal Data | none | US Treasury debt, rates, receipts, outlays | Public domain US government data. |
| DeFiLlama | none | DeFi protocols, TVL history, stablecoins, yields | Attribution required. |
| Alternative.me Fear & Greed | none | crypto sentiment index | Daily observations. |
| MFAPI | none | Indian mutual fund NAV, search, NAV history | AMFI-sourced Indian mutual fund data; NAV-only bars are labeled `ohlc_basis: MFAPI NAV`. |

Credentials belong in the environment that launches Flask. Copy `.env.example` to `.env` for local reference and export the values in your shell/process manager; FinOS itself does not commit or display real keys.

## Fallback chains

The engine chooses compatible providers by asset class and feature and falls back automatically:

- **Stocks / ETFs / indices / commodities / bonds:** Twelve Data → Finnhub → Yahoo Finance.
- **Crypto:** Binance → Binance datasets → Kraken → Coinbase → Yahoo → Twelve Data.
- **Forex:** Frankfurter → Twelve Data → Finnhub → Yahoo.
- **Indian mutual funds:** MFAPI first; Yahoo/Twelve Data can handle Indian exchange tickers where supported.
- **Financial statements:** Twelve Data → Finnhub → Yahoo → SEC EDGAR.
- **News / dividends / splits:** Finnhub → Twelve Data → Yahoo.
- **Order books:** Binance → Kraken → Coinbase.
- **Macro:** FRED, World Bank, US Treasury, DeFiLlama and Fear & Greed are explicit dataset providers.
- **Currency conversion:** Frankfurter ECB rates.

If every compatible provider fails, the engine raises `MarketDataUnavailable` and the API responds with HTTP 503, `error.code = "data_unavailable"`, `is_synthetic = false`, and per-provider `attempts`. Explicit `provider=...` selection restricts the request to that provider and does not silently switch to another.

## Research UI and API

Open **Market data** in the navigation or `/market-data/` to query quotes, OHLCV history, financial statements, news, dividends, splits, crypto order books, symbol search, FX conversion, and macro datasets. Every result panel displays provider, source, fetched timestamp, as-of time, currency, real-time/delayed/EOD status, adjusted status, attribution, license, cache status, and fallback usage.

Authenticated JSON endpoints are under `/api/market-data/`:

- `GET /api/market-data/quote?symbol=AAPL&asset_class=stock`
- `GET /api/market-data/history?symbol=AAPL&start=2024-01-01&end=2024-03-01&interval=1d&adjusted=1`
- `GET /api/market-data/financials?symbol=AAPL&statement=income&period=annual`
- `GET /api/market-data/news?symbol=AAPL&limit=10`
- `GET /api/market-data/dividends?symbol=AAPL`
- `GET /api/market-data/splits?symbol=AAPL`
- `GET /api/market-data/orderbook?symbol=BTC&limit=20`
- `GET /api/market-data/search?q=apple&asset_class=stock`
- `GET /api/market-data/convert?amount=10&base=USD&quote=EUR`
- `GET /api/market-data/macro?kind=fred&series_id=GDPC1`
- `GET /api/market-data/providers` and `GET /api/market-data/health`

Provider history can optionally be converted to `USD` with `target_currency=USD` (or the `currency=USD` query parameter). Conversion uses daily FX rates available on or before each bar date, never later rates.

## Provider settings and health

Open `/market-data/providers` (also linked from Settings) to see every provider's configured state, capabilities, attribution/license terms, rate-limit and cache settings, quota remaining/limit when the provider returns quota headers, last successful request timestamp/latency/endpoint, and last error. Health rows persist in SQLite (`provider_health`, migration 49) so last success/error survives restarts. Health checks make lightweight provider probes and are triggered explicitly from the page.

Monitoring endpoints: `/api/market-data/health` (JSON), CLI `flask provider-health`.

## Caching, rate limits, retries and deduplication

- In-memory TTL cache only. Market data is not persisted to the database because several provider licenses restrict storage/redistribution; TTLs are per feature category and configurable on each provider.
- Identical concurrent requests are deduplicated with single-flight locks.
- Per-provider sliding-window rate limits are enforced by the shared HTTP client.
- Retries apply to network errors, HTTP 429 and 5xx responses with exponential backoff and `Retry-After` support. Ordinary 4xx responses are not retried.
- Errors redact credential query parameters before being stored or displayed.
- Cache controls: provider settings page **Clear in-memory cache** button and `MarketDataEngine.clear_cache()`.

## Historical data in replay and backtesting

Provider OHLCV can be imported into the existing replay/backtest dataset using strict provenance and the existing `historical_batches` / `historical_daily_bars` tables:

```sh
flask --app finos import-instruments data/samples/instruments.csv ...
flask --app finos fetch-history AAPL --venue XNAS --asset-class equity \
  --start 2024-01-02 --end 2024-03-01 --retrieved-on 2024-03-01
```

Or from Python:

```python
from finos.db import get_db
from finos.market_data.integration import fetch_and_import
from finos import market_data_engine

fetch_and_import(get_db(), market_data_engine(), "AAPL", "XNAS", "equity",
                 start="2024-01-02", end="2024-03-01", retrieved_on="2024-03-01",
                 adjusted=False)
```

Safeguards:

- The instrument identity must already exist in the imported catalog (same provenance workflow as admin imports).
- Only daily bars are accepted.
- Every bar date must be on or before `--retrieved-on`; a bar after the retrieval date is rejected, preventing accidental look-ahead data from entering replay/backtests.
- Duplicate dates, inconsistent OHLC, missing volume, non-USD bars without conversion, and non-equity/ETF classes are rejected with clear errors rather than fabricated.
- Provenance stores `provider`, `adjusted`, `currency`, `source_attribution`, source URL, permission note, retrieval date and SHA-256 in `historical_batches`.
- Existing replay workspace ceilings (`batch_ceiling`), start dates, visible-bar queries and backtest chronological train/holdout rules remain unchanged, so imported data is only visible up to each workspace's simulated clock.
- **Adjusted vs unadjusted:** use unadjusted bars (`adjusted=False`) when running dividend replay so cash dividends are not double-counted. Adjusted bars are labeled `adjusted=1` and should be used for price-return backtests instead of mixing with dividend events. Splits are exposed by the engine as split events; the legacy replay engine's corporate-action support remains limited to cash dividends, so adjusted history is the correct way to incorporate split effects in backtests today.
- **Currency conversion:** `convert_history_currency` and `target_currency=USD` convert bars using only rates dated on or before each bar. Bars without an earlier/on-date rate are rejected rather than backfilled from the future.

## Licensing, attribution and limitations

- Provider attribution and license notes are attached to every result and shown in the research UI, provider settings page and stored import provenance.
- Free providers have coverage, delay and rate-limit limitations; some endpoints (for example certain financial statements, news or filings) may require a paid plan, in which case the engine reports the provider error and tries the next compatible provider.
- Yahoo Finance via yfinance is an unofficial integration and may be delayed or change without notice.
- Keyless public crypto endpoints can be blocked by region or exchange policy; multiple crypto providers provide fallback.
- SEC EDGAR access requires a descriptive `FINOS_SEC_USER_AGENT` contact string and fair-access compliance.
- Synthetic FinOS market prices, paper trading, depth books, options, shorts and synthetic charts remain a separate simulation mode and are labeled synthetic in the UI.
