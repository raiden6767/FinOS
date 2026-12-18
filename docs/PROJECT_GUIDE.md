# FinOS project guide

FinOS is a local university project for learning trading and investment concepts through paper trading. Learners can read a lesson, practice a decision, place a simulated trade, and inspect the resulting cash movement, fees, settlement, and portfolio performance. The app uses virtual USD, synthetic market prices, and locally imported historical data. It requires no brokerage account.

## 1. Run the application

Use Python 3.10 or later. GitHub Actions uses Python 3.12. From the repository root on Linux or macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app finos run
```

On Windows, double-click `run.cmd` or run it from PowerShell. Open `http://127.0.0.1:5000`, register a new account, and save the one-time recovery code if you plan to keep using the account. SQLite initializes `instance/finos.sqlite3` and applies migrations on startup. The React bundle is checked in, so Node is needed only to rebuild the frontend components.

To keep a demo separate from your existing data on Bash, set `FINOS_DATABASE` to a new absolute path before launching the server. Set `FINOS_LIVE_FILLS=0` when you want the standard market ticket to execute at the fixed session quote during a repeatable demo.

## 2. Feature map

| Area | What learners can do |
| --- | --- |
| Markets and discovery | Browse 107 synthetic instruments across stocks, ETFs, mutual funds, bonds, forex, crypto, and commodity futures. Filter and search, maintain a watchlist, set price alerts, and explore charts, a heatmap, movers and sectors. Fictional IPOs use a separate subscription flow. |
| Spot trading | Submit market, limit, stop, stop-limit, trailing, OCO or bracket orders where applicable. The separate depth ticket has finite liquidity and supports immediate-or-cancel and fill-or-kill. Receipts show each fill and fee. |
| Derivatives and funding | Practice long calls and puts, spreads and straddles, option writing with collateral, and shorts with simulated margin and auto-cover. Add or withdraw virtual funds. |
| Portfolio and reports | Inspect holdings, available buying power, pending settlement, FIFO cost basis, realized and unrealized P&L, concentration, collateral, equity history, and analytics. Export fills, cash journals, and realized lots. Record a thesis, exit plan and post-trade review in the journal. |
| Learning and goals | Follow three learning tracks, take quizzes, study glossary flashcards, answer four practice scenarios, and complete either portfolio challenge. Goals award activity badges. The certificate unlocks after all lesson quizzes pass. |
| Historical replay | Import daily bars and run a separate virtual portfolio through recorded sessions. Advance or play, submit next-open orders, copy or restart a workspace, and save or restore checkpoints. View replay reports and exports. |
| Strategy Lab | Compare rule-based backtests, including moving averages, dollar-cost averaging, price grids, rebalancing, and simulated copy strategies. Run seeded Monte Carlo simulations and use calculators for returns, position sizing, fees, options, and bonds. |
| Account and dataset tools | Register, sign in, reset a password with a recovery code, change credentials, download account data, archive an account, or start fresh. Local administrators can review and import datasets, inspect provenance and audit history, and roll back eligible batches. |
| Market data engine | Research real or delayed data across keyed (Twelve Data, Finnhub, FRED) and keyless providers (Yahoo Finance via yfinance, Binance, Kraken, Coinbase, Frankfurter, SEC EDGAR, World Bank, US Treasury, DeFiLlama, Fear & Greed, MFAPI). See [market data engine](MARKET_DATA.md), `/market-data/`, and provider health at `/market-data/providers`. |
| Real-world learning and labs | Real-data lessons (`/real-labs/lessons`), real-market paper trading (`/real-trading`), historical replay scenarios (`/real-labs/scenarios`), real-data strategies (`/real-labs/strategies`), macro/fundamental/portfolio/India labs, frozen dynamic exercises and read-only AI tutor market tools. See [real-world learning](REAL_WORLD_LEARNING.md). |

For detailed behavior and examples, see the [README](../README.md). The [PRD](../PRD.md) records original requirements, including proposed capabilities.

## 3. Learning experience

**Investment foundations** covers investment types and time horizons, diversification, company analysis and valuation, and benchmarks and rebalancing. **Trading and execution** covers orders, settlement, P&L, position sizing, price alerts and IPOs. **Derivatives and research** covers options, spreads, short selling, backtests and journaling.

FinOS saves each signed-in learner’s best quiz score and attempt count. A score of at least 70% passes a lesson. Recommendations use the course order and features the learner has tried. Flashcards reveal definitions from the glossary. Practice scenarios give feedback on limit orders, settlement, concentration and option break-even.

The **Portfolio Challenge** starts with a hypothetical $10,000. Learners choose a near-term tuition goal or a longer-horizon goal, allocate whole percentages across a broad stock fund, bond fund and cash, and run a fixed downturn. FinOS calculates each holding’s dollar contribution, the ending balance, whether it met the target, and how it compared with a 60% stock and 40% bond benchmark. Learners identify the largest dollar loss and can retry. A second round lets learners rebalance the remaining funds and compare the recovery with holding the original allocation. The guided trading lab compares predicted order execution and settlement with a simulated receipt. The company comparison exercise asks learners to interpret cash flow, valuation and debt before choosing what to investigate. Learning progress shows practice attempts separately from quiz scores. These exercises use separate virtual balances.

The **Market event simulator** applies a fictional rate hike or earnings miss to a chosen allocation. **Decision replay** compares holding the stock fund with selling it immediately after the shock, using identical starting conditions and subsequent price changes. **Classroom assignment** provides a fixed rate-hike case, stores the learner’s decision and reflection with the computed results, and offers a private JSON export or printable report. **Spaced review** queues missed quiz and practice questions, then schedules correct repeats after 1, 3, 7, 14 and 30 days. Trade receipts include a **Trade autopsy** timeline, with recorded submission and release details when available and current linked journal notes for comparison.

### Optional AI tutor

The tutor uses local calculations and a scoped evidence selection for each request. It can run isolated examples and guide historical replay. See [agent architecture](AGENT.md) for tools, delegated virtual orders, privacy controls and limits.

Hosted or local models are optional. Personal credentials use authenticated encryption, with the vault key stored separately from SQLite. A personal configuration takes priority over server defaults. Chat, explicit reviews and opt-in after-trade hints can contact the configured provider.

| Configuration | Values |
| --- | --- |
| OpenAI Responses API | `FINOS_OPENAI_API_KEY`, with optional `FINOS_OPENAI_MODEL`. The default model is `gpt-4.1-mini`. |
| Hosted OpenAI-compatible Chat Completions | Set `FINOS_TUTOR_BASE_URL` to the provider’s HTTPS API base, `FINOS_TUTOR_MODEL` to its model ID and `FINOS_TUTOR_API_KEY` to the provider’s bearer key. |
| Local compatible model | Set the base URL and model ID. For Ollama running on the same machine, an example base is `http://127.0.0.1:11434/v1`. Leave the tutor key unset if the server does not require authentication. |

Keep keys in the environment that launches Flask. FinOS uses the custom provider’s key when a base URL is configured. Hosted requests can incur charges, and the configured provider is shared by signed-in users of the local server. The built-in feedback and core exercises work offline after installation. See [provider setup](../README.md#optional-ai-tutor).

## 4. How the simulation works

### Synthetic market and accounting

Each account opens with $10,000 virtual USD. The scenario advances through Opening, Rally, Pullback and Recovery. Synthetic marks and staged bars update as the account advances. Standard market orders on eligible instruments can use deterministic live ticks and size-based slippage. Setting `FINOS_LIVE_FILLS=0` uses the fixed session quote. Funds and staged order rules use their respective session pricing rules.

The simulator uses integer cents for money and milliunits for fractional spot quantities. A fill reports gross value, fee and net cash change. Spot buys add fees to cost basis, and spot sales deduct fees from proceeds. FIFO matches sales against the earliest eligible purchase lots. Stock and ETF deliveries and sale proceeds generally settle at the next synthetic session. Pending proceeds count toward equity before they become buying power. Closing the last session releases remaining scheduled deliveries.

Opening balances and trades post cash journals. The reconciliation command checks journal balance and wallet consistency. Reserved cash, unsettled proceeds and collateral are tracked separately from spendable cash. The exercise models liquidity, slippage and fees with simplified, documented rules.

### Historical replay and research

Replay uses a different wallet and advances through dates in the workspace’s pinned data. Orders queued from visible information can execute at the instrument’s next recorded open, subject to available cash or holdings, a simulated fee and a volume cap based on the preceding visible session. Replay snapshots and copied workspaces preserve their pinned data and working state. No sourced live feed is required.

Bundled historical sample bars are synthetic. Import the instrument identities first, then the bars. Run both commands from the repository root:

```sh
.venv/bin/python -m flask --app finos import-instruments data/samples/instruments.csv \
  --source-url https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data \
  --retrieved-on 2026-12-07 \
  --permission-note "Manually authored sample of public ticker and issuer identifiers"
.venv/bin/python -m flask --app finos import-history data/samples/history.csv \
  --source-url https://example.invalid/finos-synthetic-sample \
  --retrieved-on 2026-12-07 \
  --permission-note "Bundled synthetic data for classroom practice"
```

For outside datasets, record source and permitted use, and follow the import schemas in the [README](../README.md#import-the-sample-instrument-identities). The app validates batches, rejects overlapping historical data, and preserves provenance. Cash dividend exercises require matching daily bars and imported dividend records. Some rollback operations are restricted while replay workspaces or checkpoints depend on a batch.

Backtests use chronological train and holdout segments, carry forward only the data needed for indicators, and simulate fills according to the strategy’s assumptions. Costs, liquidity rules and benchmark treatment are explained on each report. Results are hypothetical and do not establish how a strategy will perform in a real market.

## 5. Architecture and maintenance

A browser sends same-origin requests to Flask. Blueprint handlers validate input and check the signed-in account or administrator role, then invoke simulation, learning, or reporting logic. SQLite stores accounts, portfolios, cash entries, replay data, course progress, and research records. Jinja renders HTML. CSS and vanilla JavaScript handle most presentation and chart interactions, with a small React bundle built through Vite.

| Component | Main files |
| --- | --- |
| Application factory, session, main spot routes and receipts | `finos/__init__.py`, `finos/account.py`, `finos/sign_in.py` |
| Storage, schema upgrades, cash ledger and operations | `finos/db.py`, `finos/migrations/`, `finos/ledger.py`, `finos/backup.py` |
| Spot orders and positions | `finos/spot.py`, `finos/book.py`, `finos/advanced.py`, `finos/inventory.py`, `finos/settlement.py`, `finos/fees.py` |
| Market data and derivatives | `finos/content.py`, `finos/market_series.py`, `finos/indicators.py`, `finos/derivs.py`, `finos/options.py` |
| Learning and optional model requests | `finos/learn.py`, `finos/lessons.py`, `finos/practice.py`, `finos/portfolio_challenge.py`, `finos/tutor.py`, `finos/ai_context.py`, `finos/coach.py` |
| Replay, datasets and operator tools | `finos/replay.py`, `finos/catalog.py`, `finos/history.py`, `finos/dividends.py`, `finos/admin.py` |
| Research, reports and reflection | `finos/labs.py`, `finos/backtest.py`, `finos/calculators.py`, `finos/monte_carlo.py`, `finos/reports.py`, `finos/journal.py` |
| Multi-provider market data engine | `finos/market_data/` (`engine.py`, `http.py`, `cache.py`, `providers/`, `integration.py`, `routes.py`), `.env.example` |
| Real-world learning, paper trading and labs | `finos/real_trading.py`, `finos/real_labs.py`, `finos/real_core.py`, `finos/scenarios.py`, `finos/ai_market_tools.py`, `finos/templates/real_*.html`, migrations `049_market_data.sql`, `050_real_world.sql` |
| Interface and automated verification | `finos/templates/`, `finos/static/`, `frontend/`, `tests/`, `scripts/smoke.js` |

The default SQLite schema currently has 50 registered migrations. When changing the database, add a numbered migration, register it in `finos/db.py`, and update the migration expectation in the foundation tests. Route templates should respect the app’s content security policy. Cash-changing operations should go through the ledger and preserve transactional invariants.

Passwords are hashed, forms use CSRF tokens, sign-in attempts are throttled, and receipts, replay workspaces and reports check ownership. SQLite files and backups contain account data and should be kept private. The process generates a session key by default. A persistent random `FINOS_SECRET_KEY` keeps sessions valid across restarts. Set `FINOS_HTTPS=1` only when using HTTPS for browser access.

## 6. Verification and classroom demonstration

See [Personal practice](PERSONAL_PRACTICE.md) for the updated demo, diagrams and viva questions.

From the repository root:

```sh
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest -q tests
.venv/bin/python -m flask --app finos reconcile
```

The current workspace passed 143 tests and 42 subtests. The Python suite covers migration and ledger behavior, account isolation, trading and settlement, replay, reports, strategy calculations and the learning flows. Tutor tests use controlled provider responses. A separate keyless loopback check exercised the HTTP protocol. GitHub Actions runs pytest on Python 3.12. The browser smoke script needs Playwright and Chromium. It crawls its listed pages at desktop and mobile widths and can use a local axe-core script. A separate keyboard check covered registration, sign-in errors, a simulated stock order, the portfolio’s equity-data table, and the new exercises. Axe reported zero WCAG A/AA violations in the five main-content areas scanned.

To rebuild the React bundle after changing its source:

```sh
cd frontend
npm ci
npm run build
```

The build writes to `finos/static/dist`. The repository also includes a Dockerfile for a single Gunicorn worker and a SQLite volume at `/data`. Its container defaults to Secure cookies. Use the Flask launcher for the simplest classroom setup. An earlier Docker build and smoke test verified the base application, with the cloud proxy CA mounted for the package-install step when needed.

### Suggested five-minute demonstration

1. Register a fresh account and show the $10,000 opening balance.
2. Open Learn, review a lesson, and answer a practice scenario.
3. In Portfolio Challenge, select the near-term goal and enter 20% stocks, 40% bonds and 40% cash. The downturn leaves $9,300 against the $9,500 target and an $8,300 benchmark. Identify stocks as the largest contributor to the loss.
4. Place a small simulated stock trade. Use the receipt to explain the gross amount, fee, and cash movement, then show pending settlement and buying power in Portfolio.
5. Advance the scenario and check settlement. If a model is configured, ask for an explanation and compare it with the underlying numbers.

### Scope and limitations

The classroom workflow runs locally with simulated funds. Prices, liquidity, margins, sessions, options, corporate actions and taxes are simplified models. Imported historical data needs appropriate permission. FinOS includes neither a live market feed nor broker execution. Screen-reader evaluation and measured learning outcomes would require separate user studies. AI explanations may contain errors and should be checked against the simulator’s figures.

For the academic submission, see the [project proposal](PROJECT_PROPOSAL.md).


## Analyst lab and practical assessment

**Learning objective**
Can the learner explain why a profitable shop might be worth less after interest rates rise? The analyst lab asks students to connect accounting, valuation and portfolio risk in one worked case.

**Worked example**
The shop earns 200 in revenue and spends 80 in expenses. Its profit is 120. Operating cash flow of 60 less 20 spent on equipment leaves 40 in annual free cash flow. All company figures are in thousands.

**Two ways to value the shop**
With constant cash flow and no debt, 40 divided by a 10% required return gives 400. At 12%, the same cash flow is worth 333.33. A peer trading at five times earnings suggests 600. Discuss which growth or risk assumptions could explain the difference.

**Simulation and assessment**
Compare a fully invested portfolio with a mix of shares and cash during selected historical intervals. Then complete six numerical tasks. The report shows the calculation for each missed skill. A follow-up case can target that skill. Compare scores and ask the learner to explain the change.

**Controls and limits**
The optional model chooses bounded inputs. FinOS calculates answers locally and labels fallback cases. The simulation assumes a common market shock across spot holdings. It excludes derivatives and pending settlement. These exercises assess classroom skills and cannot establish professional readiness.

**Demonstration**
Open Learn > Analyst lab. Raise the policy shock, compare portfolio drawdowns, then submit a new exam. Return to My roadmap to see the next exercise. Use Tutor controls to inspect reported model usage.
