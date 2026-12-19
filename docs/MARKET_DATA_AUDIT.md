# Market data provider audit, routing and free-tier policy

This document records the providers and policies implemented in `finos/market_data/`. Rate limits below are the **conservative client-side limits in this repository**, not a claim about a provider's current published quota. Verify current provider terms and quotas before enabling or relying on a provider. No live provider verification was performed in the test environment; automated tests use controlled provider responses.

## Provider inventory

| Provider | Integration type | Key / env | Capabilities | Client rate limit | Attribution / license notes |
|---|---|---|---|---|---|
| Twelve Data | Official REST (keyed) | `FINOS_TWELVEDATA_API_KEY` (or aliases) | quote, history, financials, news, dividends, splits, search | 7 / 60 s | Twelve Data terms; do not redistribute beyond plan. |
| Finnhub | Official REST (keyed) | `FINOS_FINNHUB_API_KEY` (or `FINNHUB_API_KEY`) | quote, history, financials, news, dividends, splits, search | 60 / 60 s | Finnhub terms and free-tier storage restrictions. |
| FRED | Official API (keyed) | `FINOS_FRED_API_KEY` (or `FRED_API_KEY`) | macro, search | 90 / 60 s | Cite series and source; FRED endorsement disclaimer. |
| Yahoo Finance via `yfinance` | Unofficial library | Keyless | quote, history, financials, news, dividends, splits, search | 30 / 60 s | Personal/research use; respect Yahoo terms; unofficial. |
| Binance | Public API | Keyless | quote, history, order book | 1200 / 60 s | Public market data only; respect Binance limits. |
| Binance historical datasets | Public archives | Keyless | history | 20 / 60 s | Verify terms before redistribution. |
| Kraken | Public API | Keyless | quote, history, order book | 60 / 60 s | Public market data only. |
| Coinbase Exchange | Public API | Keyless | quote, history, order book | 30 / 60 s | Public market data only. |
| Frankfurter | Public reference rates | Keyless | quote, history, convert | 30 / 60 s | ECB reference rates via Frankfurter; reference rates, not transaction rates. |
| SEC EDGAR | Public company facts | Descriptive User-Agent via `FINOS_SEC_USER_AGENT` | financials, search | 8 / 1 s | SEC fair-access policy; descriptive User-Agent required; do not exceed fair access. |
| World Bank | Public indicators API | Keyless | macro | 30 / 60 s | World Bank open data terms; attribution required. |
| US Treasury Fiscal Data | Public API | Keyless | macro | 60 / 60 s | US government public domain data; cite Treasury Fiscal Data. |
| DeFiLlama | Public API | Keyless | macro | 60 / 60 s | Attribution required; respect public API limits. |
| Alternative.me Fear & Greed | Public API | Keyless | macro | 30 / 60 s | Informational use; attribution required. |
| MFAPI.in | Public API | Keyless | quote, history, search | 60 / 60 s | Indian mutual fund NAV (AMFI sourced); informational only. |

## Routing

`finos/market_data/engine.py` routes by feature and asset class (`CHAINS`):

- Stock/ETF/index/commodity/bond quotes: Twelve Data → Finnhub → Yahoo.
- Stock/ETF/index/commodity/bond history: Twelve Data → Yahoo → Finnhub.
- Crypto quotes: Binance → Kraken → Coinbase → Yahoo → Twelve Data → Finnhub.
- Crypto history: Binance → Binance datasets → Kraken → Coinbase → Yahoo → Twelve Data.
- Forex quotes: Frankfurter → Twelve Data → Finnhub → Yahoo.
- Forex history: Frankfurter → Yahoo → Twelve Data.
- Mutual fund quotes: MFAPI → Yahoo → Twelve Data; history: MFAPI.
- Financials: Twelve Data → Finnhub → Yahoo → SEC EDGAR.
- News: Finnhub → Twelve Data → Yahoo.
- Dividends/splits: Twelve Data → Finnhub → Yahoo.
- Order books: Binance → Kraken → Coinbase.
- Symbol search: Finnhub → Yahoo → SEC EDGAR (MFAPI for `mutual_fund`).
- Conversion: Frankfurter.
- Macro: FRED → World Bank → Treasury → DeFiLlama → Fear & Greed.

Providers are skipped when unconfigured, missing a capability, in an open circuit, over a configured budget, or without a **verified provider symbol mapping** for a known canonical identity.

## Canonical instrument identity and provider symbols

`finos/instruments.py` is the central registry persisted in `instrument_identities` on startup. It holds:

- Stable internal id, symbol, official name, exchange, currency, country, asset class.
- Explicit provider symbols and provenance/verification timestamp.
- Active flag.

Examples:

| Instrument | Canonical exchange | Currency | Yahoo | Other mappings |
|---|---|---|---|---|
| Apple Inc. (AAPL) | NASDAQ | USD | AAPL | Twelve Data/Finnhub/SEC AAPL |
| Reliance Industries Limited (RELIANCE) | NSE | INR | RELIANCE.NS | Not sent to providers without a verified mapping (avoids US ADR/ticker confusion) |
| Tata Consultancy Services Limited (TCS) | NSE | INR | TCS.NS | same |
| Infosys Limited (INFY) | NSE | INR | INFY.NS | same |
| HDFC Bank Limited (HDFCBANK) | NSE | INR | HDFCBANK.NS | same |
| Bitcoin | CRYPTO | USD | BTC-USD | Binance BTCUSDT, Kraken XBTUSD, Coinbase BTC-USD, Twelve Data BTC/USD |
| EUR/USD | OTC-FX | USD (quote) | EURUSD=X | Frankfurter EUR/USD |

Unknown symbols are marked `unverified`; the app does not guess a company name or append a suffix. Synthetic futures and bond indices are explicitly marked synthetic aggregates, not specific listed contracts or CUSIPs. Corporate actions (splits, dividends, symbol changes) require preserving historical identity; the registry uses explicit internal ids and does not rewrite historical transaction records. Unknown or unverified corporate actions are not fabricated.

## Free-tier usage management

Implemented in `MarketDataEngine`:

- TTL cache (`TTLCache`, default max 512 entries) shared per app process, plus single-flight deduplication (`SingleFlight`) for identical concurrent requests.
- Per-provider token-bucket rate limits in provider adapters.
- Retries with exponential backoff inside `HttpClient` and exponential circuit-breaker backoff (60 s doubling to a 600 s cap) after repeated retryable/quota/server failures.
- Configurable daily/monthly budgets:
  - `FINOS_PROVIDER_DAILY_BUDGET`
  - `FINOS_PROVIDER_MONTHLY_BUDGET`
  - `FINOS_PROVIDER_<PROVIDER>_DAILY_BUDGET` (e.g. `FINOS_PROVIDER_TWELVE_DATA_DAILY_BUDGET`)
  - or app config `MARKET_DATA_DAILY_BUDGET` / `MARKET_DATA_MONTHLY_BUDGET`.
  - `0`/unset means no configured cap; the app never upgrades plans or incurs charges automatically.
- Usage recorded in memory and `provider_requests` (`provider`, capability, day, month, cache hit, latency, ok, error); loaded on startup.
- There is no account rotation, scraping, or limit bypass.

### Caching TTLs

Provider defaults (seconds): quote 15, history 900, financials 21600, news 300, dividends 86400, splits 86400, order book 5, search 3600, convert 3600, macro 21600. Historical candle caching is allowed only in memory where provider terms permit; statements and macro series use longer TTLs rather than quote refresh intervals. `market_data.routes` refreshes only on explicit form submission, refresh/order actions, or model tool calls.

## Data labeling and failure behavior

- Every result metadata includes provider, source, fetched_at, as_of, currency, delayed/realtime, market_status, adjusted, cached, attribution, license, `is_synthetic: false`, `data_mode` (`historical_data`, `delayed_external_data`, `recent_external_realtime`, `recent_external_data`, or cached variant), `stale`, requested/provider symbol and canonical identity.
- Synthetic simulator prices live in `content.py` and are never substituted for failed external providers. All-provider failure raises `MarketDataUnavailable`; APIs return 503 with `is_synthetic: false`; the tutor tool returns `ok: false`.
- Malformed quote prices/currencies and malformed/inconsistent OHLC bars are rejected before caching and trigger fallback to the next eligible provider.
- Health report (`/market-data/providers`, `/api/market-data/providers`, `/api/market-data/health`) shows configured providers, capabilities, health, last success/error, quota, usage today/month, cache hits/rate, budgets/remaining, freshness age, fallback status, unsupported markets note, and terms. API keys and secret values are never rendered.

## Verification status

- Automated provider parser and engine tests use controlled stub responses; they verify routing, caching, budgets, circuit breaker, malformed data rejection, labeling, no synthetic fallback, and credential redaction.
- Live keyless checks performed during this session (network available):
  - Frankfurter `convert(1 USD → EUR)` and `quote(EURUSD)`: succeeded after updating the blocked-redirect host to the current `https://api.frankfurter.dev/v1` endpoint (ECB reference rate, dated 2026-12-18, labeled delayed/EOD).
  - Yahoo via yfinance `quote(AAPL)` and `quote(EURUSD)`: succeeded, labeled delayed external data with provider timestamp (unofficial source).
  - Binance public `quote(BTCUSDT)`: succeeded and returned a real-time public quote labeled `recent_external_realtime` with quote asset `USDT` (kept explicit, not relabelled USD).
- Keyed providers (Twelve Data, Finnhub, FRED) and providers requiring a descriptive contact header (SEC EDGAR) were not live-verified because credentials/contact configuration were absent. Their adapters were verified with controlled responses only. Re-verify them locally with valid credentials and confirm current published free-tier limits before relying on them.
