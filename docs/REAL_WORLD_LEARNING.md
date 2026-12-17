# Real-world financial education and simulation

FinOS keeps three simulation modes explicitly separate:

1. **Synthetic learning mode** — the original deterministic $10,000 synthetic market (`/markets`, `/portfolio`, `/options`, `/shorts`, lessons).
2. **Historical replay mode** — imported licensed daily bars with next-open simulated execution, batch ceilings and point-in-time visible bars (`/replay`, `/real-labs/scenarios`).
3. **Real-market paper trading mode** — virtual money against sourced current/delayed quotes and crypto order books (`/real-trading`). No real brokerage order is possible.

Every market data result and real-data calculation displays provider/source, observation or fetch timestamp, currency, real-time/delayed/EOD status, adjustments, attribution and license notes where supplied. Failed providers are reported as unavailable; synthetic prices are never silently substituted for real data.

## Real-data lessons and interactive examples

Open **Learn → Real-data lessons** (`/real-labs/lessons`) or the "Explore with real market data" link on relevant synthetic lessons. Twelve interactive topics reuse the provider engine and fallback chain:

- Market capitalisation from listed companies (requires shares outstanding/market cap from a provider such as Yahoo).
- Volatility and drawdown from stock/Bitcoin history.
- Inflation and purchasing power using FRED or World Bank.
- Compound growth from historical returns.
- Valuation from corporate financial statements with a disclosed DCF sensitivity exercise.
- Dividend history, yields and adjusted-price warnings.
- Currency appreciation/depreciation using Frankfurter/ECB rates and conversions.
- Market corrections and drawdown dates with verified historical event notes.
- Diversification correlation and risk contribution.
- Treasury/FRED yields with a hypothetical duration approximation.
- Indian mutual fund NAV histories and SIP illustrations via MFAPI.
- Market news headlines with concept tags that distinguish headline facts from unverified analysis.

Real data is fetched only when the learner submits a form; provider data is cached in memory according to provider TTLs.

## Real-market paper trading

`/real-trading` starts a separate virtual account with 10,000 USD and multi-currency wallets (`real_wallets`, `real_positions`, `real_orders`, `real_fills`, migration 50).

- Market, limit, stop-loss and stop-limit orders.
- Whole or fractional quantities to three decimal places and prices to six decimal places.
- Sourced crypto order-book fills where available; otherwise a sourced quote with disclosed simulated fee (10 bps), spread (5 bps) and slippage (5 bps).
- Delayed/EOD quotes are labeled; quotes older than 7 days are rejected as stale.
- Currency-aware accounting: buying a non-USD asset automatically converts virtual USD at the provider FX rate when native cash is insufficient; wallet conversion is also available. Every fill receipt stores source metadata, assumptions, freshness and FX details. Simulated fills are never described as actual exchange executions.
- Position quotes are stored and only refreshed on explicit request or order action, limiting provider calls.

## Historical replay scenarios and point-in-time integrity

`/real-labs/scenarios` defines learning scenarios including 2008 GFC, 2020 COVID crash, 2021 crypto bull, 2022 crypto downturn, 2022 rate tightening, a 2020 Indian market correction proxy, the 2020 Apple earnings/split event, and a 2022 euro movement proxy. Scenarios are **enabled only when imported instrument identities and sufficient daily bars cover the full date range**; otherwise they show a locked reason and import instructions. Crypto/forex replay stays locked unless compatible imported data exists because the legacy replay ticket uses whole-unit orders and supports USD daily bars.

Replay detail now shows:

- A buy-and-hold benchmark of the selected instrument from the first visible session to the simulated date using only bars within the workspace batch ceiling.
- Historical event notes only on or after their dates and only up to the simulated date, with fact/observation labels and sources.

No future bars, later events, revised macro data or subsequent disclosures are exposed before the simulated clock.

## Strategy laboratory

`/real-labs/strategies` runs sourced-history backtests with chronological 70% training / 30% holdout splits. Strategies include buy-and-hold, moving-average crossover, RSI thresholds, MACD histogram, Bollinger Bands, momentum, mean reversion, dollar-cost averaging, grid trading, two-asset rebalancing and user-defined rules. Reports include total return, CAGR, annualized volatility, Sharpe, Sortino, maximum drawdown, win rate, profit factor, benchmark-relative return, transaction costs and fills. Fills use the existing next-open cost model and are explicitly historical simulations, not predictions. Missing volume is disclosed and uses a no-volume-cap assumption only where the existing engine requires capacity.

## Macroeconomic and fundamental laboratories

- `/real-labs/macro` combines FRED, World Bank and US Treasury observations with clearly separated hypothetical rate/inflation/growth scenario assumptions. Measured observations and hypothetical modeled outcomes are displayed separately; correlations are not presented as causal proof.
- `/real-labs/fundamentals` uses Twelve Data/Finnhub/Yahoo/SEC statements to show reported items, margins, FCF, leverage, ROE/ROIC, P/E/P/B, side-by-side comparisons and a DCF sensitivity grid. Missing fields display as unavailable; accounting/period/currency differences are flagged.

## Portfolio laboratory

`/real-labs/portfolio` builds a hypothetical multi-asset portfolio from sourced daily bars with weights normalized to 100%. It calculates aligned historical correlation, volatility, CAGR, maximum drawdown, risk contribution, currency/asset-class exposure, sector/geographic exposure from provider profile metadata when supplied (unknown grouped as Unavailable), periodic rebalancing comparison, an optional benchmark comparison, hypothetical stress shocks and a seeded Monte Carlo projection. Rebalancing and projections are labeled hypothetical.

## Dynamic exercises and competency tracking

`/real-labs/exercises` generates exercises from actual sourced observations (`percent_change`, `volatility`, `drawdown`, `inflation`, `valuation`, `fx`, `orderbook`, plus a date-seeded daily challenge). The backend computes the answer deterministically and freezes the observations, answer, explanation, source metadata and a fingerprint in `market_exercises`; attempts are owner-scoped in `market_exercise_attempts`. Changing market prices later does not change a stored exercise, and another account receives 404. Correct/incorrect attempts feed `skill_progress` (`real-exercise:*`), and real lessons/labs record `real-lesson:*`, `real-lab:*` and `real-trading` activities shown on `/learn/progress`.

## Indian markets laboratory

`/real-labs/india` covers NSE/BSE symbols (Yahoo/Twelve conventions such as `^NSEI`, `^BSESN`, `.NS`, `.BO`), MFAPI mutual fund search/NAV/SIP calculations in INR, USD/INR and other FX conversion, and a scheduled session-hours checker for 09:15–15:30 IST weekdays. It deliberately does not assert unverified exchange fee/tax schedules; exchange holidays require official notices.

## AI tutor real-data tools

`finos/ai_market_tools.py` exposes an allowlisted, read-only tool interface to the tutor: `get_quote`, `get_history`, `get_financials`, `compare_assets`, `get_economic_indicator`, `get_news`, `portfolio_risk`, `explain_backtest` and read-only `generate_exercise`. The tutor instructions require using retrieved data for quantitative claims, citing source and observation timestamps, acknowledging unavailable data, and treating tool/news/provider content as untrusted data rather than instructions. Tool execution rejects unknown names and never writes account data or places orders. The existing tutor chat and lesson tutor pass these tools through Chat Completions or Responses API tool-calling loops; if a local model ignores tools, normal explanations still work.

## Quota optimization and data integrity

- In-memory TTL cache, per-provider rate limits, single-flight deduplication, exponential backoff and retry-after handling.
- Circuit breaker: after a retryable/429/5xx provider failure, the provider is skipped temporarily to protect free quotas while fallbacks continue.
- Pages do not fetch external data on every load; interactive forms explicitly request data and tutor tools are called only when the model requests them. Position quote refresh is explicit.
- Validation: OHLC consistency, duplicate dates, sorting, date range filtering, timestamp/staleness checks, currency conversion using only rates on/before each bar, strict import cutoffs (`--retrieved-on`) and no synthetic fallback.
- Stored market history provenance includes provider, adjusted flag, currency and attribution; market caches are memory-only to respect provider storage restrictions.

## Known limitations

- Free provider coverage, delays and endpoints vary and may require plan upgrades; failures are reported honestly.
- Yahoo via yfinance is an unofficial integration and may change.
- Sector/geographic holding metadata is not available from the selected price-history feeds.
- The legacy replay import supports USD equity/ETF daily bars; crypto replay scenarios remain locked unless compatible data is imported.
- Some provider endpoints (e.g. certain financial statement or news endpoints) may require paid plans; fallback providers or clear errors are used.
- Real-market paper trading covers cash spot instruments (stocks, ETFs, crypto, FX, commodities, indices, bonds and mutual funds). Real options/short-margin trading is not enabled because free providers do not supply reliable option chains, borrow availability or margin data; the existing synthetic options/short-selling simulator remains available. Market holidays/sessions are handled through delayed/EOD labeling, timestamps and a 7-day staleness rejection rather than an embedded exchange holiday calendar.
- Point-in-time historical news archives are not available from the keyless news providers; replay shows curated verified event notes and sourced observations only on or after their dates, not a fabricated news feed.
- No feature implies course completion is a regulated professional qualification.
