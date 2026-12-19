# FinOS handover

FinOS is a local browser-based financial education, research and paper-trading platform built with Flask, Jinja, SQLite and vanilla JavaScript/CSS (plus a small React islands bundle). Everything is virtual: there is no real money, brokerage connection or live order execution.

## Run and verify

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m flask --app finos run        # http://127.0.0.1:5000
.venv/bin/python -m unittest discover -s tests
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
- **AI tutor** uses the existing dock for local lessons, scoped model reads, confirmed commands, isolated examples and explicitly delegated synthetic trades. See [the agent handover](docs/AGENT.md) for scopes, controls, test evidence and limitations.
- **Data integrity and modes:** synthetic, historical replay and real-market paper modes are explicitly separated. Real-data outputs show provider/source, timestamp, currency, delay status, adjustment, attribution and license metadata. Failed providers never silently fall back to synthetic data. OHLC validation, duplicate/date filtering, stale quote rejection, cutoff checks and on-or-before-date FX conversion are enforced.
- **Skills/docs:** project design/reference skills are under `.claude/skills/`; docs include `docs/MARKET_DATA.md`, `docs/REAL_WORLD_LEARNING.md`, `docs/PROJECT_GUIDE.md`, `docs/PERSONAL_PRACTICE.md`, `docs/CAMPAIGN.md` and `docs/WORKSHOPS.md`.

## Schema and code map

- Schema has 54 migrations registered in `finos/db.py`. Version 53 adds tutor preferences, learning patterns, task receipts, grants and a credential migration marker. Back up the vault key separately. Verify the key before restoring an encrypted database.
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

## Tutor integration

Read [the command guide](README.md#ask-the-tutor-to-review-or-act) and [architecture](docs/AGENT.md). The local command parser owns action proposals. The model is limited to read tools and validated navigation suggestions. The server binds authority to the current learner. Preserve CSRF, signed expirations, replay date checks and atomic execution receipts.

## Local learning workflow

Migration 52 starts a per-account practice timeline. It records feature names, interaction types, UTC timestamps and response categories. A submission does not imply a successful fill. It skips logging when the database is busy. Migration 51 adds lesson supplements, alert preferences and a one-use advance marker. Existing accounts migrate on startup. Back up the local SQLite database before updating.

1. Open Learn → Study partner at `/learn/study`. Search a term such as “limit order” to retrieve an authored course section and related lessons. Missed checks enter `/learn/review` without changing quiz scores. Recommendations use course progress and practice history. The latest synthetic spot fill shows entry cost or realized proceeds and matched cost basis. Configuring a hosted or local model in Settings is optional.
2. An administrator can add or remove a plain-text explanation, question and solution from each lesson. Supplements apply across this installation. Graded course content stays in `finos/lessons.py` to keep progress and saved review identifiers stable.
3. Markets shows 40 instruments per page. Watchlists retain manual ordering. Tickets offer 60 one-minute, five-minute or fifteen-minute bars reconstructed from one-second synthetic ticks for the current stage. Funds stay flat. The last UTC bucket can be incomplete. These are illustrative curves, independent of exchange history.
4. Optional partial market fills use available cash including fees or sellable units. Unfilled quantity is cancelled. Use the separate depth ticket to model liquidity across levels. Ordinary sells cannot open short positions.
5. Portfolio allows one undo after a quiet advance. The server records an additional equity observation when returning. No orders, settlement, triggered alerts or other financial changes can be reversed. The dividend list shows the latest 20 credited replay payments across the current user's workspaces, separate from synthetic cash.
6. Desktop alerts require browser permission and an active FinOS session. They fire on navigation after a session change. There is no background push service. For optional email, configure `FINOS_SMTP_HOST`, `FINOS_SMTP_FROM`, `FINOS_SMTP_TO` and optionally `FINOS_SMTP_PORT` (587), `FINOS_SMTP_USER`, `FINOS_SMTP_PASSWORD` in the launch environment. Enable delivery under Alerts. STARTTLS is required. This single-user installation sends to the configured owner address.

## Historical practice and market data

When your use of the bundled Plotly data is permitted, run the following from the activated environment, substituting your own permission note.

```sh
python -m flask --app finos import-apple-practice --permission-note "your basis for use"
python -m flask --app finos reconcile
```

This command imports a USD XNAS Apple identity if missing and 147 unadjusted daily bars in two separate date windows. It preserves existing bars and rejects overlaps. Open `/real-labs/scenarios` and choose a 2015 or 2016 window. There is a gap between the windows. Stop at the stated end date when comparing results. The general replay workspace can advance to later imported observations.

Other scenarios require matching historical coverage and permission. The daily importer supports USD equity, ETF and crypto bars. Use venue CRYPTO for crypto provider imports. The legacy replay engine requires whole units and uses cent precision. Split events are not booked separately. Never combine adjusted prices with cash-dividend credits.

Real paper trading requires sourced cash spot prices. Schedules cover recognized US, London, Hong Kong and Tokyo venue codes using exchange-calendars, with NYSE regular sessions as a US Nasdaq proxy. Crypto is labeled normally continuous. Schedules are informational and cannot identify trading halts. The simulator permits delayed prices up to seven days old and rejects missing quote timestamps, future timestamps beyond five minutes and currency mismatches.

## Remaining external verification

- Public provider requests failed in the cloud test environment. Twelve Data, Finnhub and FRED had no credentials. Verify the intended providers locally. Yahoo is unofficial and availability may change. Real derivatives remain disabled without reliable chains, margin and borrow data.
- No additional licensed datasets were provided. Historical news uses curated notes. Coverage of sectors, geography and corporate actions depends on source metadata.
- Local and hosted models differ in tool support. Check explanations against source timestamps and calculations. Do not enter credentials into chat.
- Desktop Chromium and automated accessibility tests complement manual screen-reader and beginner testing. Live SMTP delivery and Windows launcher execution require their respective environments.

## Agent verification

See [the scenario matrix, test counts and remaining work](docs/AGENT.md#verification-and-limits). To repeat the focused tests, run `python -m pytest -q tests/test_agent.py tests/test_coach_actions.py`. The optional browser check uses `python -m scripts.agent_browser` with Playwright and Chromium installed. It creates a temporary local database. The guide and isolated stop-loss lesson do not require a provider key.

## Practice and reliability update

Migration 54 adds account-owned assessment records and resumable stress scenarios. The implementation is in `practice_hub.py` and templates `hub.html`, `exam.html` and `stress.html`. The account export includes these scores and scenarios. They are course records and survive clearing tutor memory. The tutor selects the three priority topics for personalized learning questions.

Use `python -m scripts.stress_practice` for a disposable 1,000-fill performance and recovery run. `python -m scripts.agent_browser` checks desktop spacing, guide progress and chart keys. `tests/test_practice_hub.py` covers daily submissions, assessment ownership, version conflicts, undo, follow-ups, local HTTP integration, usage and recovery. The Windows CI job invokes `run.cmd --check`. Verify actual interactive startup on Windows before claiming desktop compatibility.

A model provider is optional. The test endpoint replies with fixed JSON. It validates the HTTP exchange, not the quality of an installed model. Credentials and model weights are absent from this environment. Timings from Flask test clients exclude network, rendering and GPU costs.

### Migration 54 test results

All 360 pytest cases passed when run by module. After the final UI edits, the focused suite passed 25 cases. Chromium completed the stop-loss demo, guided replay, crash lab with undo, exam through grading, chart keyboard inspection and desktop layout checks. A separate axe-core 4.10.3 scan reported no violations on the practice plan, assessment, tutor controls, usage and settings screens. This is automated coverage only.

The disposable load run used 1,000 fills, 97 positions and 25 requests to each of four pages. Median Flask response times were 24.9 ms for Portfolio, 19.7 ms for Orders, 19.0 ms for the practice plan and 27.8 ms for tutor controls. Reconciliation and the restore rehearsal passed. Native cross-document transitions produced an intermittent Chromium abort and were removed. CSS page entry transitions remain enabled.


## Migration 58: progressive learning and tutor policy

Migration 58 adds capability grants, assessments, practical exercises, unlock events, instrument identities, provider usage records and tutor tool audit records. Schema migration versions are 1..58. inos/progression.py enforces capabilities on server routes, trading asset classes/order types, tutor actions and delegated AI execution. New accounts start with foundation capabilities and direct AI control off. docs/PROGRESSIVE_LEARNING.md, docs/TUTOR_POLICY.md and docs/MARKET_DATA_AUDIT.md document the capability map, centralized tutor policy/root-cause fix and provider audit. New acceptance tests are in 	ests/test_progression.py, 	ests/test_tutor_review.py and 	ests/test_market_accuracy.py.
