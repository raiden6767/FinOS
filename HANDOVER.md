# FinOS handover

FinOS is a local browser-based financial education, research and paper-trading platform built with Flask, Jinja, SQLite and vanilla JavaScript/CSS (plus a small React islands bundle). Everything is virtual: there is no real money, brokerage connection or live order execution.

## Run and verify

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m flask --app finos run        # http://127.0.0.1:5000
.venv/bin/python -m pytest -q tests
.venv/bin/python -m flask --app finos reconcile
```

Windows: use `run.cmd` (and `run.cmd --check` for tests). The Dockerfile exists and runs one Gunicorn worker against a `/data` volume because SQLite is the database. The React bundle is checked in at `finos/static/dist/islands.js`.

Environment configuration: see `.env.example`. Core variables are `FINOS_SECRET_KEY`, `FINOS_DATABASE`, `FINOS_HTTPS=1`, `FINOS_LIVE_FILLS=0`. Optional keyed market data providers use `FINOS_TWELVEDATA_API_KEY`, `FINOS_FINNHUB_API_KEY`, `FINOS_FRED_API_KEY` and `FINOS_SEC_USER_AGENT`; all keyless providers work without credentials. Never commit real keys (`.env` is ignored).

## What is built

- **Synthetic learning mode:** 107 instruments across stocks, ETFs, mutual funds, bonds, forex, crypto, commodities and futures; four synthetic sessions per day with advance/next-day controls; market, limit, stop, stop-limit, trailing, OCO, bracket, depth IOC/FOK orders; T+1 settlement; options, spreads, written options, shorts and margin. Separate from real data.
- **Accounts and money:** register/login, persistent sessions, one-time recovery code, password reset, Settings, JSON/CSV data export, delete/archive, Start over, funding, portfolio risk panel, equity history, goals and leaderboard snapshot.
- **Learning:** 22 lessons with quizzes, glossary/flashcards, practice scenarios, guided trading lab, company comparison, portfolio challenge, classroom assignment/events, spaced review, certificate, badges and help drawers.
- **Personal workshops/campaign:** study plan, blind portfolios, technical analysis, India desk, performance/mood calendar, study plan AI, campaign, daily challenge, candle academy, trading psychology, Indian market simulator, event replay, strategy builder and mentor.
- **Market data engine:** multi-provider adapters for Twelve Data, Finnhub, FRED, Yahoo Finance via `yfinance`, Binance API and public datasets, Kraken, Coinbase Exchange, Frankfurter, SEC EDGAR, World Bank, US Treasury Fiscal Data, DeFiLlama, Alternative.me Fear & Greed and MFAPI. Includes fallback chains, in-memory TTL cache, single-flight deduplication, per-provider rate limits, retries with exponential backoff, circuit breaker, quota-header parsing, health persistence, provider settings page and authenticated `/api/market-data/...` endpoints.
- **Real-market paper trading:** `/real-trading`, virtual USD 10,000 start, multi-currency wallets, market/limit/stop-loss/stop-limit orders, sourced crypto order-book fills, disclosed simulated fee/spread/slippage assumptions, stale-quote rejection, delayed/EOD labels, explicit quote refresh and detailed receipts.
- **Historical replay:** imported daily bars with batch ceilings, next-open execution, dividends, checkpoints/copies/restarts and reports. `/real-labs/scenarios` gates historical scenarios on sufficient imported data; detail pages show visible-only benchmark performance and point-in-time event notes.
- **Real-data labs:** `/real-labs/lessons` (12 interactive sourced examples), `/real-labs/strategies` (SMA, RSI, MACD, Bollinger, momentum, mean reversion, DCA, grid, rebalancing, rules with train/holdout metrics), `/real-labs/macro` (FRED/World Bank/Treasury observations plus clearly hypothetical scenarios), `/real-labs/fundamentals` (statements, ratios, comparison, DCF sensitivity), `/real-labs/portfolio` (correlation, risk contribution, currency/class/sector/geography exposure, rebalancing, stress, seeded Monte Carlo), `/real-labs/exercises` (frozen reproducible exercises) and `/real-labs/india` (NSE/BSE, MFAPI, SIP, FX, session hours).
- **AI tutor:** global page-aware chat dock and lesson/workshop tutor with per-account or environment provider configuration. Context includes bounded learner account/profile/page data, app guide, matching docs/concepts, mentioned-instrument synthetic market facts, conditional activity/instrument lists and optional after-trade coaching. Read-only market tools cover quotes, history, financials, comparisons, macro indicators, news, portfolio risk, saved backtests and read-only exercise generation. Tutor responses can include validated navigation action buttons; provider keys are never exposed. Provider content is treated as untrusted data.
- **Data integrity and modes:** synthetic, historical replay and real-market paper modes are explicitly separated. Real-data outputs show provider/source, timestamp, currency, delay status, adjustment, attribution and license metadata. Failed providers never silently fall back to synthetic data. OHLC validation, duplicate/date filtering, stale quote rejection, cutoff checks and on-or-before-date FX conversion are enforced.
- **Skills/docs:** project design/reference skills are under `.claude/skills/`; docs include `docs/MARKET_DATA.md`, `docs/REAL_WORLD_LEARNING.md`, `docs/PROJECT_GUIDE.md`, `docs/PERSONAL_PRACTICE.md`, `docs/CAMPAIGN.md` and `docs/WORKSHOPS.md`.

## Schema and code map

- Schema currently has **50 migrations** (`finos/migrations/001..050`, registered in `finos/db.py`). Migration 49 adds provider health and historical provenance columns; migration 50 adds real paper trading wallets/positions/orders/fills and frozen market exercises/attempts.
- App factory, synthetic routes, portfolio, receipts and template filters: `finos/__init__.py`.
- Database/migrations/ledger/backup: `finos/db.py`, `finos/migrations/`, `finos/ledger.py`, `finos/backup.py`.
- Synthetic spot/options/derivatives: `spot.py`, `inventory.py`, `settlement.py`, `advanced.py`, `book.py`, `derivs.py`, `options.py`, `ipo.py`, `pro.py`.
- Learning: `learn.py`, `lessons.py`, `practice.py`, `portfolio_challenge.py`, `classroom.py`, `spaced_review.py`, `goals.py`, `help.py`, `studio.py`, `academy.py`, `workshop.py`.
- Market engine: `finos/market_data/` (`engine.py`, `http.py`, `cache.py`, `base.py`, `integration.py`, `routes.py`, `providers/*`) plus `.env.example`.
- Real-world features: `finos/real_core.py`, `real_trading.py`, `real_labs.py`, `scenarios.py`, `ai_market_tools.py`, `tests/test_market_data.py`, `tests/test_real_world.py`.
- AI tutor context/knowledge: `finos/ai_context.py`, `finos/knowledge.py`, `finos/concepts.py`, `finos/coach.py`, `finos/tutor.py`; template `coach.js`/`base.html`/`settings.html`.
- UI assets: `finos/templates/`, `finos/static/` (`app.css`, `glass.css`, `live.js`, `coach.js`, `tour.js`, `replay.js`, etc.).

## Gotchas and rules

- **Money in synthetic mode is integer cents** and must go through the ledger (`post_entry`/`post_cash`); run `reconcile`. Real paper trading uses integer minor units plus micro prices (`real_core.py`) for FX precision; never mix the two ledgers.
- **Migrations:** add a new `migrations/NNN_*.sql`, register it in `finos/db.py`, and update the `list(range(1, N+1))` expectation in `tests/test_foundation.py`.
- **CSP is strict:** no inline scripts/styles or `javascript:` URLs; keep JS in `finos/static/` and use existing CSS classes.
- **Jinja template caching:** restart the app after editing templates when manually testing.
- **Tutor compatibility:** `tutor.explain_with_tools` gracefully falls back to a three-argument `explain` when tests/host code replace it with a simple callable; keep both paths working.
- **Tutor action buttons** are validated through `knowledge.action` and only point to allowlisted routes or listed synthetic symbols; never trust model URLs.
- **No external calls on every page load or every tutor message:** pages fetch provider data only on explicit form submission, refresh/order actions, or when the model explicitly calls a read-only tool; results are cached.
- **Adjusted vs unadjusted:** use unadjusted historical bars with dividend replay; adjusted history is for total-return price backtests. Never mix both conventions in one calculation.
- **Look-ahead prevention:** historical replay queries filter by workspace `as_of` and `batch_ceiling`; import rejects dates after `--retrieved-on`; FX conversion uses rates on or before each bar; event notes only appear on/after their date up to the simulated clock.
- **Test pattern:** many test classes borrow `setUp`, `hidden`, `post`, `register`, `order` from `tests/test_finos.py`; `order_id` must be 32 hex chars. On Windows, close SQLite connections in tests to avoid temp-dir cleanup failures.
- **Archived users** are renamed `~<id>~<name>` with `archived=1`; login, leaderboard and exports ignore them.

## Known limitations and open items

1. **Real data / free tiers:** provider coverage, delays and endpoints vary; free tiers can be stale or unavailable. Yahoo/yfinance is unofficial and can change. Paid-only endpoints fall back or return clear errors.
2. **Replay import scope:** legacy replay/backtest import supports USD daily equity/ETF bars; crypto replay scenarios stay locked until compatible imported data exists. Splits are supported by engines/providers but the legacy replay corporate-action model remains cash-dividend based; use adjusted prices for split effects.
3. **Real paper trading scope:** cash spot instruments only. Real options/short-margin trading is disabled because free providers do not supply reliable option chains, borrow or margin data; synthetic options/shorts remain available. No embedded exchange holiday calendar—use timestamp/status labels plus stale-quote rejection. Simulated fills are never actual exchange executions.
4. **Metadata limitations:** sector/geographic exposures use provider metadata when supplied and show missing values as unavailable. Point-in-time historical news archives are not available from keyless news providers; replay uses curated verified event notes.
5. **AI tutor:** tool calling depends on provider/model support; local models that ignore tools still receive structured context. AI explanations can be wrong and must not be treated as advice. Never expose real credentials in chat.
6. **Short-selling report was never reproduced:** normal sell paths reject unowned sells; only the Shorts page opens shorts by design. Get exact reproduction steps if it resurfaces.
7. **Dockerfile/cloud deployment untested** here; GitHub Pages cannot host a Flask/SQLite server. Use Render/Fly/VPS with persistent `/data`.
8. **Accessibility:** automated axe/core checks and keyboard checks exist, but there has been no formal screen-reader or beginner usability study.
9. **Not built:** email/push notifications, full intraday bars, portfolio dividend feed, undo-advance, partial fills on plain synthetic market orders, markets pagination, formal admin curriculum editors.

## Suggested next steps

1. Import licensed historical datasets for the desired replay scenarios and verify scenario enablement end-to-end.
2. Wire real-provider credentials in a local environment and run provider health checks against live services.
3. Add exchange calendar/status handling for specific venues and extend real paper trading to verified derivatives data if a licensed free source is available.
4. Run browser/assistive-technology and usability checks on the new real-data labs and paper-trading screens.
5. Build and deploy the Docker image with a persistent SQLite volume and backups.
