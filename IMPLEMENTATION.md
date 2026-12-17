# FinOS implementation checklist

[PRD.md](PRD.md) governs scope. A phase exits only when its gate has been verified. Partial implementation does not satisfy an acceptance criterion in full.

## P0 — foundation

- [x] Inspect the existing GitHub tree, keep the Flask application factory, and preserve the existing account, trade and lesson flows. §§1, 11, 15
- [x] Centralize SQLite connection settings and versioned transactional migrations, including an upgrade from the original schema. §§11, 12
- [x] Establish shared design tokens and locally persisted light/dark themes with a keyboard-operable control. §3
- [x] Provide a Windows launcher that bootstraps Flask and supports running the tests with `run.cmd --check`. §11
- [x] Retain password hashing, CSRF checks, rotated sign-in sessions, and per-account data isolation. AC-01, AC-24 (partial security matrix)
- [x] Import a local identity-only CSV with strict validation, normalized venue and asset class, dry run, atomic upsert, checksum, retrieval date, and permission notes. Duplicate symbols are allowed across venues. AC-02 (identity import slice)
- [ ] Complete four-width browser and assistive-technology checks, part of P8. AC-22
- **P0 gate passed:** 9 integration tests, JavaScript syntax check, and a three-identity sample dry run.

## P1 — first guided trade and ledger

- [x] Expose normalized catalog identities and provenance in authenticated UI and same-origin API search with stable cursor pagination. AC-02, AC-03 (functional slice)
- [ ] Measure indexed search against 10,000 identities and connect imported instruments to detail, quote and tradability rules. AC-03
- [ ] Isolate workspace/account state, persist a reproducible clock, and expose mode and timestamp on market data. AC-04, AC-18
- [x] Render a device-scaled Canvas line chart with an accessible OHLC table, a simulated date, deterministic data and tests that verify no future scenario bar is included. AC-04, AC-05 (synthetic slice)
- [x] Add immutable balanced USD cash journals for account opening and fills, backfill existing accounts, and reconcile current cash. AC-08, AC-16 (cash slice)
- [x] Verify concurrent orders cannot double-spend and provide local reconciliation of posted cash and net fill quantities. AC-08, AC-16 (current spot model)
- [x] Validate and store local 1D USD equity/ETF OHLCV with immutable import keys, strict price precision, repeat import detection and batch provenance. AC-04, AC-05 (ingestion only)
- [x] Add owner-scoped single-instrument historical replay with separate wallets, a persisted manual clock, pinned datasets, next-open fills and a prior-volume cap. Verify no future bars, repeated request handling, cancelled and partial orders, and cross-account authorization. AC-04, AC-06, AC-09, AC-18 (daily replay slice)
- [x] Attribute synthetic spot sales to FIFO purchase lots, migrate past sales, show realized and unrealized P&L, and reconcile lot allocations. AC-08, AC-12, AC-16 (synthetic spot slice)
- [x] Record owner-scoped equity snapshots within committed account events and chart the observed values with an accessible data table. Existing accounts start with a captured baseline. AC-16, AC-22 (equity history slice)
- [x] Charge and preview synthetic spot fees, include them in buying power and FIFO accounting, and expose immutable owner-scoped fill receipts with journal references. AC-06, AC-08, AC-16 (immediate spot fills)
- [x] Settle synthetic stock and ETF fills in the next session, block sale of unsettled shares and spending of unsettled proceeds, and release final deliveries once at session close. AC-08, AC-16, AC-23 (synthetic spot settlement)
- [x] Apply the shared integer-cent fee policy to historical replay fills and enforce buying power with fees included. AC-06, AC-16 (single-instrument replay)
- [x] Add historical start-date selection, manual step and browser play/pause at selectable speeds. Stop at the end of the dataset and suspend playback in hidden tabs. AC-04, AC-18 (replay controls slice)
- [x] Replay up to 10 instruments with one wallet, per-instrument marks and next-open execution across differing data calendars. Copy an active workspace with its pinned data, fills and pending order. AC-04, AC-06, AC-18 (multi-instrument and copy slices)
- [x] Post balanced replay opening and fill journals atomically, backfill existing workspaces, show owner-scoped replay receipts, and reconcile replay and synthetic cash through one operator command. AC-08, AC-16 (cash accounting)
- [x] Attribute replay sales to FIFO lots with fees, show realized and unrealized P&L, and preserve lot allocations when copying a workspace. AC-08, AC-16
- [x] Delay replay sale buying power until the instrument’s next recorded session, or an explicit final settlement. Preserve pending proceeds in workspace equity and keep settlement state when copying a workspace. AC-08, AC-16, AC-23
- [x] Support a confirmed replay restart at the saved start date in a separate workspace, preserving the original fills and pinned data. AC-18 (non-destructive reset)
- [x] Import sourced USD dividends for unadjusted replay data, pin events to new workspaces, and journal record-date entitlement once at payment. Report dividend income separately from price P&L. AC-15 (cash dividends)
- [x] Save named read-only checkpoints and restore their pinned data, ledger and queued orders into an independent workspace. AC-18 (non-destructive restore)
- [ ] Add in-place snapshot restoration, splits and other corporate actions, and venue-specific entitlement rules. AC-15, AC-18
- [x] Require an actual account buy fill as well as a passed quiz for the first guided lesson. AC-17 (first trade)
- **P1 remains open.** Seven synthetic instruments, basic spot orders, balanced cash journals, the verified first trade, and multi-instrument replay are usable. General scenario workspaces, corporate actions and in-place snapshot restore are outstanding.
- **P1 verification:** 28 tests including cash-journal backfill and immutability, synthetic and replay settlement, mixed replay calendars, shared wallet math, replay FIFO, workspace copies, restart isolation, dividend timing and checkpoint restore. Earlier verification included JavaScript syntax checks, sample import, database reconciliation, and a browser walkthrough of chart and replay controls. Full keyboard and assistive-technology checks remain open.

## P2 — execution and market tools

- [x] Save, remove and reorder synthetic watchlist instruments per account. Sort the main market list by simulated stage gains or losses. §§5, 6 (market discovery slice)
- [x] Show finite synthetic bid/ask depth and consume account-scoped liquidity at the best prices first. Keep per-level fee and settlement receipts. AC-06, AC-08
- [ ] Add multiple named watchlists, imported catalog favorites, full screeners, trade tape and cross-account order-book participants. §§5, 6
- [x] Submit synthetic stage-quote limit orders with fee-aware cash or settled-share reservations, scoped cancellation, fills at the limit or better, and expiry at session close. AC-07–09 (limit slice)
- [x] Replace open limits atomically when amending price or quantity. A failed amendment preserves the original reservation, and a successful amendment gets new queue priority. AC-07–09
- [x] Add stop-market and stop-limit behavior at scenario boundaries, gap handling with funding checks, and a combined, paginated order history with status filters. AC-06–09 (stop and order history slices)
- [x] Support partial fills in the depth ticket. Apply IOC and atomic FOK to modeled liquidity and available resources. AC-06–09 (depth slice)
- [ ] Add remaining conditional order types, resting depth-book orders with time priority, DAY/GTC and remaining execution rules. AC-06–09
- **P2 verification:** 36 regression tests, including equity snapshot integrity, finite liquidity consumption, IOC and FOK, watchlist isolation, reservations, cancellation, amendment priority, and stop behavior at gaps. The P2 exit gate remains open.
- [ ] Borrow availability, short sale/cover, restricted proceeds and margin response. AC-10
- [ ] Position P&L, cash and exposure reporting, and concurrency tests. AC-08, AC-16

## P3 — learning and FinGuide

- [x] Real-data lessons and interactive examples with source metadata, assumptions and limitations: market cap, volatility, inflation, compound returns, valuation/DCF, dividends, FX, corrections, diversification, bonds, Indian mutual funds/SIP and news literacy (`/real-labs/lessons`). AC-17
- [x] Dynamic reproducible exercises generated from sourced observations with frozen data, deterministic answers, attempts and competency tracking (`/real-labs/exercises`, migration 50). AC-17
- [x] Real-data strategy laboratory with chronological training/holdout splits, additional indicators/strategies and extended metrics (`/real-labs/strategies`). AC-19
- [x] Real macroeconomic simulator and fundamental analysis laboratory with measured observations separated from hypothetical assumptions (`/real-labs/macro`, `/real-labs/fundamentals`). AC-19
- [x] Portfolio laboratory with real-data allocation, correlation, risk contribution, rebalancing, stress and Monte Carlo projections (`/real-labs/portfolio`). AC-19
- [x] Historical replay scenario catalogue with availability gates, visible-only benchmark and point-in-time events (`/real-labs/scenarios`). AC-04, AC-18
- [x] Real-market paper trading mode with sourced quotes/order books, virtual multi-currency wallets and disclosed simulated fills (`/real-trading`). AC-06–10
- [x] AI tutor allowlisted read-only market-data tools with source/timestamp grounding and instruction-injection controls. AC-17
- [ ] Curriculum, interactive examples, glossary, quiz attempts and mastery, resumable progress, guided tasks backed by domain events, and deterministic FinGuide. AC-17 (remaining: broader curriculum content and domain-event guidance)
- [ ] Run and document a beginner usability test. §§2, 8

## P4 — additional asset classes

- [ ] Mutual fund NAV, SIP/STP/SWP and redemption. AC-13, AC-23
- [ ] IPO funds block, allotment, refund and listing. AC-14, AC-23
- [ ] ETFs, bonds and coupons, FX, commodities, corporate actions and reconciled settlement. AC-15, AC-16, AC-23

## P5 — derivatives and margin

- [ ] Futures and options contracts, payoff/Greeks, margin, expiry and settlement. AC-10, AC-11
- [ ] Crypto leverage, borrow, funding, liquidation and staking. AC-12, AC-23

## P6 — charts, replay, research and labs

- [ ] Advanced chart types, indicators and drawings with fixtures. AC-04, AC-05
- [x] Native line, area, candlestick and OHLC views with range and pointer/keyboard inspection. AC-05 (chart controls slice)
- [x] Compute and test SMA, EMA, WMA, Bollinger Bands, RSI, ATR, MACD, ROC, stochastic %K, OBV and MFI. Draw price overlays and expose warm-up and missing values in accessible tables without future bars. AC-05 (indicator slice)
- [ ] Add the remaining indicators, explicit intraday VWAP sessions, and configurable indicator parameters. AC-05
- [ ] Validated historical OHLCV import and replay, point-in-time research, snapshots and reproducible scenarios. AC-04, AC-18
- [x] Run and save owner-scoped historical SMA experiments with a chronological holdout, next-open fills, modeled costs, buy-and-hold benchmark, and zero-trade metrics. AC-19 (SMA slice)
- [x] Add working Labs calculators for compound interest, SIP, CAGR, inflation, position size, margin, short P&L, brokerage, dividends, allocation, single-option expiry payoff, and annual-coupon bond yield. §9 (calculator slice)
- [x] Add dated cash-flow XIRR and European option pricing, Greeks, and implied volatility with explicit limits and undefined states. §9 (calculator slice)
- [x] Save private seeded Monte Carlo experiments with an interactive percentile chart, tabular results, and stated model assumptions. §9 (simulation slice)
- [x] Compare a bounded grid of nearby SMA windows with shared warm-up, training-only ranking, and one holdout evaluation. §9, AC-19 (optimization slice)
- [x] Build and save allowlisted indicator entry/exit rules with fixed cash allocation and a close-based stop. §9, AC-19 (rule builder slice)
- [x] Backtest fixed-dollar DCA with an independent schedule per segment, fee-aware cash limits, and next-open volume caps. §9, AC-19 (DCA slice)
- [x] Backtest a long-only price grid with per-interval lots, close crossings, next-open price limits and shared volume caps. §9, AC-19 (grid slice)
- [x] Backtest scheduled two-asset USD rebalancing on shared dates with target weights, cash and volume controls, and a matching buy-and-hold benchmark. §9, AC-19 (rebalancing slice)
- [x] Backtest simulated copy strategies with published SMA profiles, a one-session delay after leader fills, and a separate follower balance and exposure cap. §9, AC-19 (copy slice)

## P7 — reports, final review and operations

- [x] Create, edit, tag, filter, and delete private trade plans and reviews with optional owner-scoped spot fill links. §7 (journal slice)
- [x] Add an owner-scoped spot reporting page and CSV exports for fills, posted cash entries and FIFO realized gains. §7 (spot reports slice)
- [x] Summarize individual historical replay workspaces and export orders, cash journals, and realized FIFO gains. §7 (replay report slice)
- [x] Show spot practice session equity and unsettled proceeds, and estimate hypothetical tax from FIFO gains with configurable rates, holding periods, and sale dates. §7 (spot session and tax exercise slice)
- [x] Restrict the Admin dashboard to local administrator roles. Preview and import identity, daily OHLCV, and dividend CSVs with signed preview binding, coverage, and immutable audit entries for dashboard imports and role changes. §§4, 12 (admin import slice)
- [x] Accept strict JSON alongside CSV for identity, daily OHLCV and dividend datasets, retain original file digests and audit successful CLI imports. §§4, 12 (formats and audit slice)
- [x] Roll back unpinned daily historical price batches with one transaction, archived provenance and an audit entry. Preserve replay dependencies and assign a new ID if a dataset is reimported. §4 (historical rollback slice)
- [x] Roll back unpinned dividend batches while retaining import provenance and protecting posted payments, existing workspace cutoffs, and historical event IDs. §4 (dividend rollback slice)
- [ ] Add settings, identity rollback, admin health, and curriculum/scenario editors. §§4, 7, 10, 12
- [ ] Explicit opt-in final review, evidence validation, deterministic fallback and deletion. AC-20, AC-21
- [x] Throttle sign-in before password hashing using atomic, expiring client and account budgets. Verify concurrent requests, expiry and restart behavior. §12
- [x] Create and restore verified SQLite copies with the online backup API. Test recovery of committed WAL data, sign-in, ledger reconciliation and preservation of existing files. §12 (backup and restore slice)
- [x] Verify administrator route authorization, immediate role revocation, CSRF, upload size limits and preview/file binding. AC-24 (admin import slice)
- [ ] Account privacy workflows and remaining recovery tests. AC-23, AC-24

## Real-world data and simulation modes

- [x] Central multi-provider market data engine with fallback, cache, single-flight deduplication, rate limits, exponential backoff, circuit breaker and health persistence (migration 49).
- [x] Provider settings/health page and authenticated market-data API; no credential values exposed.
- [x] Real paper trading, real-data lessons/labs, scenario replay gates and AI tools with tests (`tests/test_market_data.py`, `tests/test_real_world.py`).
- [ ] Crypto/forex replay instruments beyond USD daily equity/ETF import and full sector/geographic holding metadata (documented limitations).

## P8 — release

- [ ] Measure documented load and rendering performance, complete data coverage review, and run full responsive, accessibility and financial regression suites. AC-03, AC-22, AC-25
- [x] Add bottom navigation on small screens and an optional animated background with local pause and reduced-motion support. §3 (responsive slice)

## Data, decisions and limits

- Sample catalog includes three equity identities, with zero imported historical price records. The separate seven-instrument synthetic trading fixture remains the executable universe.
- Historical datasets, broad market coverage and redistribution permissions remain open. No live feeds, brokerage connection or custody are in scope.
- The inherited wallet starts at USD 10,000. The proposed INR default, broader asset coverage and AI provider remain open.
- The local CSV tools support instrument identities and daily USD equity/ETF bars. Adjustment-aware replay and rollback of identity imports remain open. Importing an identity does not make it tradable. Historical tests use isolated fixtures, and the repo bundles no historical price dataset.

## Integrated tutor update

- [x] Replace eager dock account snapshots and positional form control capture with scoped evidence, server guides and allowlisted read tools.
- [x] Add migration 53, encrypted model credentials, memory controls, bounded request loops and account-owned task receipts.
- [x] Implement isolated demonstration recipes, an interactive historical replay guide and expiring authorization for explicit synthetic trading commands.
- [x] Add assessment and crash lab walkthroughs, topic tracking, daily exercises and local HTTP provider tests. See [technical handover](docs/AGENT.md).
- [x] Add migration 54, resumable stress scenarios, practice report history, account export and token cost estimates.
- [x] Add disposable recovery rehearsal, Windows CI launcher job, chart keyboard controls and browser regression checks.
- [ ] Verify real hosted and local model behavior, interactive Windows startup and prolonged performance on physical low-power hardware.
