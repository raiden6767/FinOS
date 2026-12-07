# FinOS — Master Product Requirements Document

**Version:** 1.0 | **Status:** Proposed implementation specification | **Repository:** https://github.com/raiden6767/FinOS

## 1. Product vision
FinOS is an education-first, multi-asset paper trading platform with the polish of Groww and Zerodha, the analytical depth of TradingView, and the breadth of a crypto exchange. A person with no financial knowledge must be able to learn a concept, practice it with virtual money, understand the outcome, and improve. Advanced functionality must be discoverable without cluttering the beginner experience. This is not a brokerage, investment adviser, live exchange, or cryptocurrency custodian.

### 1.1 Non-negotiable constraints
- Python Flask, Python standard library, HTML5, CSS3, vanilla JavaScript, SQLite/SQL. No React, Node, Tailwind, external chart libraries, numerical libraries or additional application frameworks. Flask's normal dependencies are permitted.
- No external API calls during ordinary operation. Exactly one optional AI-provider integration, exclusively for final session feedback. Use server-side standard-library HTTP; never expose credentials.
- Real instrument identities; clearly distinguish historical observations, synthetic prices and hypothetical events. Never label synthetic quotes as live market data.
- All funds, securities, rewards and transactions are virtual. No payment gateway, real order routing, real wallets, deposits, KYC or custody.
- Every visible action must work or be explicitly marked unavailable; no fake controls, fabricated current financial statements, placeholder success messages or hardcoded portfolio totals.
- Build incrementally; the requirements below are targets, not claims of existing implementation or exact commercial-platform parity.

## 2. Users and outcomes
| Persona | Need | Success criterion |
|---|---|---|
| Complete beginner | Learn what assets and orders mean | Complete first lesson and guided trade without external help |
| Student | Practice financial concepts | Complete exercises across asset classes and explain outcomes |
| Intermediate learner | Research, chart and test strategies | Build a diversified virtual portfolio and interpret performance |
| Advanced learner | Derivatives, execution, risk and backtesting | Complete a reproducible scenario with accurate accounting |
| Administrator | Maintain data and curriculum | Import validated datasets, publish lessons and audit system health |

Proposed usability targets: first guided trade within five minutes after onboarding; at least 80% task completion in a small usability test; no critical accessibility failures; 100% passing financial accounting invariants. Do not use trading frequency or profit as primary engagement goals.

## 3. Information architecture and design system
### 3.1 Navigation
Desktop: compact left navigation or top navigation, persistent global search, market status, notifications, profile. Primary destinations: Home, Explore, Learn, Trade, Portfolio, Labs. Secondary pages: watchlists, orders, transactions, research, journal, reports, settings, help. Mobile: bottom navigation for primary destinations with overflow menu; no horizontal page overflow except deliberately scrollable tables/charts.

### 3.2 Visual language
- Original FinOS identity; do not copy competitor logos, proprietary layouts or branding. Use clean neutral backgrounds, subtle borders, restrained shadows, clear typography and consistent spacing (4/8/12/16/24/32px). System font stack; no remote font dependency.
- Light and dark themes via CSS variables; persist preference. Green/red price movements must also use signs, labels and accessible indicators. Use a distinct accent for primary actions, not for every card.
- Desktop layouts at 1440 and 1024px; tablet 768px; mobile 360px. Cards should collapse into a single column; advanced panels may be drawers. Keep navigation and order actions accessible by keyboard.
- Charts are primary content, not decorative sparklines. Use tabular numerals, local currency formatting, clear units, consistent date/time labels, skeletons, empty states, error states and retry controls.
- Beginner mode defaults to simple language, line chart, buy/sell and contextual definitions. Intermediate reveals indicators, screeners and more orders. Advanced exposes depth, derivatives, margin and strategy tools. Users can switch; risk education is required before advanced leveraged exercises.
- WCAG 2.2 AA target: contrast, visible focus, labels, keyboard navigation, reduced motion, chart data table alternatives, live-region announcements for order status. Never rely on color alone.

### 3.3 Screen requirements
| Screen | Required content and interactions |
|---|---|
| Landing | Value proposition, educational disclaimer, feature overview, sign-in/register, sample lesson |
| Onboarding | Experience level, learning goals, currency preference, guided tour, virtual wallet creation |
| Home | Portfolio equity, available cash, performance chart, continue learning, watchlist, market overview, recent activity, suggested lesson |
| Explore | Asset-class tabs, global search, exchange/sector filters, sort, pagination, gainers/losers, market cap and volume, saved filters |
| Instrument detail | Identity, exchange, currency, data timestamp/mode, price, change, chart, buy/sell, watchlist, overview, financials, news, derivatives where supported |
| Trade | Chart, order ticket, estimated fees, buying power, positions, open orders, optional depth and trade tape; confirmation and execution receipt |
| Orders | Open/history tabs, filters, status timeline, modify/cancel eligible orders, partial fills, rejection reasons |
| Portfolio | Equity curve, holdings, positions, cash, liabilities, realized/unrealized P&L, allocation, benchmark, risk, transaction history |
| Learn | Curriculum map, progress, lessons, glossary, quizzes, guided practice, bookmarks, accessible explanations |
| Labs | Scenario library, replay controls, strategy builder, backtesting, calculators, saved experiments |
| Session review | Metrics, mistakes with evidence, strengths, lesson links, optional AI review, retry/fallback |
| Settings | Profile, password, theme, mode, currency, notification preferences, export/delete account, virtual account reset |
| Admin | Dataset imports, validation results, instrument management, scenario and lesson editor, audit logs, health |

## 4. Instrument universe and data
### 4.1 Proposed scale targets
Launch target: at least 2,000 real listed equity identities and 1,000 real cryptocurrency identities, contingent on lawful usable datasets. Expansion target: 10,000 equities and 5,000 coins/tokens, plus funds, ETFs, indices, commodities, FX and derivatives. Count distinct canonical instruments, not trading pairs or duplicates. Report actual coverage in admin and never pad counts with fictional assets. Prioritize India (NSE/BSE), US (NYSE/Nasdaq), and major crypto assets. Smaller markets are expansion scope.

### 4.2 Data model and sourcing
Instrument fields: stable internal ID, asset class, symbol, full name, exchange/MIC, currency, country, sector, ISIN where available, crypto chain/contract identifier where relevant, tick size, lot size, quantity precision, trading status, listing/delisting dates, source ID, last verified date. Symbols are not globally unique. Crypto trading pairs reference base and quote instruments. Derivatives reference underlying, expiry, strike, multiplier, settlement type and contract specification.

Candidate sources: NSE/BSE official reports, AMFI NAV files, SEC EDGAR filings, Binance public historical archives, Stooq and FRED. Verify licenses, terms, coverage and redistribution before bundling any data. No automated scraping or bypassing access controls. Import locally supplied CSV/JSON via administrator tools. Store source URL, license/permission notes, retrieval date, coverage, checksum and import batch ID. Use actual historical IPO details and company financials only when sourced; missing fields display unavailable. No invented news attributed to real companies.

Import pipeline: upload with size limit -> parse strict schema -> normalize time zones/currencies -> validate numeric ranges and OHLC consistency -> deduplicate -> preview errors -> transactional upsert -> audit report. Support dry run, rollback and incremental import. Reject malformed rows and formula-injection risks on export. Keep raw source data separate from normalized records. Handle splits, dividends, delistings, symbol changes, missing sessions and adjusted versus unadjusted prices. Avoid survivorship bias in replay datasets where possible; disclose gaps.

### 4.3 Market modes
- Historical replay: imported OHLCV/ticks, user-selected date and speed, future data hidden from UI, API and strategies; pause/step/resume. Historical fills are modeled, not actual user executions.
- Synthetic market: real identities with seeded reproducible simulated prices, correlated sector/index factors, volatility, volume, spreads and liquidity. Label every quote/chart. No unsupported implication that generated prices forecast real prices.
- Scenario: controlled bull, bear, sideways, crash, recovery, short squeeze, liquidity crisis, inflation, rate shock, crypto depeg and hypothetical earnings shock. Historical crisis replay only where data exists; otherwise label approximation. Save seed, settings, clock and snapshot.
- Separate account/workspace per scenario; no leakage of positions, clock or future data between workspaces. Pause and reset are explicit and audited. Exchange calendars and time zones are configurable; crypto operates 24/7 in simulation.

## 5. Charts and market discovery
Native Canvas rendering with device-pixel-ratio scaling, requestAnimationFrame, visible-window rendering and cached aggregates. No external chart libraries. Provide line, area, candlestick, OHLC and Heikin Ashi charts; volume bars; crosshair with timestamp/OHLCV; zoom, pan, reset, fullscreen, resize, keyboard controls and accessible data table. Timeframes 1m/5m/15m/30m/1h/4h/1D/1W/1M only when data resolution supports them. Never fabricate intraday historical candles from daily observations. Synthetic intraday data is allowed with label. Chart ranges 1D/1W/1M/3M/6M/1Y/5Y/MAX when available. Overlay comparisons normalized to percentage change; log/linear scale; optional multi-chart layout. Show execution markers, average entry, stops and targets. Drawing tools: trendline, horizontal/vertical lines, rectangle, channel, Fibonacci retracement; save per instrument/workspace, undo/delete.

Indicators: SMA, EMA, WMA, RSI, MACD, Bollinger Bands, ATR, VWAP, OBV, MFI, stochastic, ROC, Supertrend, Ichimoku, Keltner channels and volume profile. Define formulas, parameters, warm-up/null handling, units and test vectors. Indicators must not use future candles; VWAP session reset must be explicit. Tooltips explain interpretation and limitations, not buy/sell recommendations.

Discovery: watchlists with reorder/remove, recent searches, favorites, saved screens, price/volume alerts, sector heatmap, market breadth, top gainers/losers, volume leaders, market cap, 52-week range, technical/fundamental/crypto filters. Use server-side indexed search and pagination (default 50, max 200). Price alerts use simulated clock and trigger once or repeat per preference; notifications persist and are markable as read.

## 6. Trading and execution engine
### 6.1 Orders
Market, limit, stop-market, stop-limit, trailing stop, take-profit, bracket, OCO, cover, basket, iceberg, after-market, conditional, recurring; time-in-force DAY/GTC/IOC/FOK; GTT triggers; crypto post-only/reduce-only. Availability depends on asset/exchange/mode. Explain unsupported combinations. Order ticket shows side, quantity, price, product, time-in-force, estimated fees, collateral, buying power, risk and confirmation. Never imply market orders guarantee displayed price.

Lifecycle: draft -> validated -> accepted/open -> partially filled -> filled; terminal canceled/rejected/expired; conditional orders pending trigger. Server validates ownership, instrument status, session, quantity precision, price tick, limits, funds, collateral, borrowing availability and order compatibility. Use idempotency key for submissions; atomic transactions; immutable fills; reserve/release funds and quantities; cancellation cannot undo fills. Amendments that lose priority must be modeled. OCO siblings cancel or resize after fills according to documented rules. FOK must precheck executable quantity atomically; IOC cancels remainder; post-only rejects crossing orders; reduce-only cannot increase exposure. Basket orders report each leg and partial failure, not pretend atomicity unless explicitly implemented.

### 6.2 Matching and accounting
Synthetic order book uses price-time priority, bid/ask depth, virtual market makers and rule-based participants; orders consume liquidity and may partially fill. Model spread, slippage, tick/lot constraints, price bands, halts, latency and fees. Historical replay uses a documented conservative execution model; if only OHLC exists, intrabar ordering is ambiguous and must not assume favorable fills. Use next eligible tick/candle and volume participation caps. Do not present reconstructed depth as actual historical depth.

Use Decimal or scaled integer amounts; never binary floats for money ledger. Double-entry ledger with immutable entries, currency, reference and timestamp; every journal balances per currency. Distinguish settled cash, unsettled cash, reserved cash, collateral, assets, liabilities, realized and unrealized P&L. Maintain lot-level cost basis (document FIFO or weighted-average policy), corporate actions, fees and FX conversions. Equity = cash + marked asset value - liabilities; avoid double-counting collateral. Short proceeds are restricted as appropriate. Use transaction locks/SQLite write serialization, idempotent settlement jobs, reconciliation and rollback on error. No negative available funds except explicitly modeled debt/liquidation deficit. Mark positions using documented price source. Every fill produces receipt and ledger entries.

### 6.3 Asset-specific requirements
| Asset | Required behavior |
|---|---|
| Equities | Delivery, intraday, long/short where allowed, borrowing fees, margin, settlement, auto square-off, dividends/splits/rights/buybacks, circuit limits, corporate actions |
| Crypto spot | Fractional quantity, base/quote balances, pair conversion, maker/taker fees, 24/7 trading, virtual wallet transfers |
| Crypto margin/perpetuals | Isolated/cross margin, one-way/hedge modes, leverage, borrowing interest, mark/index/last price, funding payments, maintenance margin, liquidation and reduce-only |
| Futures | Contract multiplier, expiry, long/short, initial/maintenance margin, daily mark-to-market, rollover and settlement |
| Options | Calls/puts, long/written positions, premiums, strikes, expiries, chain, Greeks, implied volatility, open interest, PCR, exercise/assignment and settlement, multi-leg payoff |
| Mutual funds | NAV, units, SIP/STP/SWP, step-up SIP, lump sum, redemption, expense ratio, exit load, lock-in, growth/IDCW, benchmark, XIRR |
| ETFs | Exchange-traded units, underlying benchmark, expense ratio, tracking difference and premium/discount when available |
| IPOs | Historical offering or explicitly hypothetical offering, price band, lots, bidding, category, funds block, subscription, allotment, refund, listing and history |
| Bonds | Face value, coupon, maturity, accrued interest, yield, price/rate relationship, coupon payments and redemption |
| FX/commodities | Pairs/contracts, quote conventions, FX conversion, sessions, tick/lot, spreads, rollover and settlement where modeled |
| Crypto earn/DeFi | Virtual staking, lockups, rewards, lending, liquidity pools, impermanent loss and yield scenarios; no real blockchain or guaranteed returns |

Short selling: borrow availability, restricted proceeds, borrow fee, recall, buy-to-cover, margin and forced close. Explain theoretically unlimited short losses. Derivatives: configurable contract specifications and risk tiers; simplified margin models labeled, no claim of exchange-identical SPAN. Black-Scholes for eligible European-style options, binomial model where appropriate; document assumptions, rates, dividends, volatility, expiry and edge cases. Greeks and IV solver handle invalid/no-solution cases. Payoff strategies: covered call, protective put, vertical spreads, straddle, strangle, iron condor, butterfly, collar and calendar (calendar requires model-based valuation). Show max loss/profit when mathematically bounded, break-even, collateral and expiry assumptions. Never display unlimited exposure as finite. Crypto funding uses position notional and signed rate on scheduled simulated timestamps; liquidation is atomic and auditable. Mutual fund NAV and expenses must not double count fees; recurring jobs execute once per due date. IPO allotment follows documented simplified category rules and deterministic seed; blocked funds released exactly once.

## 7. Research and portfolio
Company research: overview, business description, sector, sourced financial statements, earnings, dividends, corporate actions, market cap, EPS, P/E, P/B, ROE, ROCE, debt/equity, margins, EBITDA, peer comparison and filing links. Display reporting period, currency and source. Undefined ratios show N/A; do not invent current values. Crypto research: chain, supply, market cap, volume, tokenomics, funding, open interest and risks when available. Funds: category, NAV history, expense ratio, benchmark, holdings, risk and returns when sourced.

Portfolio: equity curve, daily/total return, realized/unrealized P&L, cash and collateral, allocation by asset/sector/currency, exposure including derivatives, benchmark, drawdown, volatility, concentration, turnover, fees, dividends and funding. Support time-weighted returns and XIRR where appropriate, with explicit assumptions and unavailable states. Multi-currency valuation uses historical or synthetic FX consistent with workspace clock. Reports: transaction ledger, order/fill history, virtual contract notes, capital gains estimate, CSV exports, session summaries. Tax rules configurable and educational, not official tax advice. Trading journal supports thesis, intended risk, exit plan, notes, tags and review; no assumption of user psychology without evidence.

## 8. Education-first learning system
### 8.1 Curriculum
Each module contains objectives, plain-language explanation, glossary, interactive visualization, worked example, guided simulation, quiz with explanations, practical assessment and next lesson. Save progress and resume. Use original educational content and cite authoritative sources. Certificates indicate platform course completion only, not accredited qualifications.

| Module | Topics and practical assessment |
|---|---|
| Foundations | Savings, inflation, compounding, risk/return; compare purchasing power |
| Markets | Exchanges, brokers, demat, indices, shares, liquidity; identify instruments |
| First trade | Bid/ask, market/limit, fees, settlement; execute and explain first order |
| Market cycles | Bull/bear, corrections, crashes, recovery, volatility; compare scenarios |
| Funds/ETFs | NAV, SIP, diversification, expense ratio, tracking; schedule SIP and redeem |
| IPOs | Prospectus, pricing, subscription, allotment; apply and reconcile refund |
| Crypto | Blockchain, wallets, custody risks, tokenomics, spot, staking, scams; spot trade |
| Technical analysis | Candles, volume, trend, indicators, false signals; annotate chart |
| Fundamental analysis | Statements, ratios, valuation, uncertainty; compare sourced companies |
| Shorting/margin | Borrowing, leverage, short squeeze, liquidation; demonstrate loss scenario |
| Futures/options | Contract mechanics, Greeks, expiry, payoff and hedging; compare strategies |
| Fixed income/FX | Yield, duration, rates, currencies, commodities; simulate rate shock |
| Risk/psychology | Position sizing, concentration, drawdown, biases, fraud; review decisions |
| Strategy | Rules, backtesting, costs, bias, overfitting; compare out-of-sample results |
| Economics/tax | GDP, rates, inflation, monetary policy, educational tax concepts; scenario review |

### 8.2 Learning mechanics
Onboarding diagnostic optional; recommended pathway based on results. Beginner definitions available inline via tooltips/glossary. Guided tasks validate actual actions from backend events, not button clicks alone. Example: limit-order lesson requires submitting a valid order, observing pending status and explaining fill conditions. Provide hints, retries and feedback; quiz attempts tracked; mastery threshold proposed 80%, configurable. No punitive streaks, profit-only rankings, casino-like animations or pressure to trade. Risk lessons required before guided leveraged challenges; advanced sandbox access remains clearly labeled with warnings. Rule-based FinGuide explains current actions, rejection reasons, margin, concentration, expiry and losses without AI or trade recommendations. Feedback distinguishes decision quality from random outcome.

## 9. Labs and analytics
Scenario controls: choose assets, starting balance (proposed default INR 100,000, configurable), date/seed, volatility, correlation, liquidity, rate shocks, time acceleration; pause/step/reset/snapshot/restore; compare runs. Historical scenarios preserve point-in-time data. Strategy builder uses allowlisted declarative rules (indicator, operator, threshold, entry/exit, sizing, risk limit); no eval/exec or arbitrary user code. Support grid, DCA, rebalancing and simulated copy of transparent rule-based traders. Backtest chronological data with warm-up, next eligible execution, costs, spread, slippage, volume limits, benchmark, train/test split and no look-ahead. Report trade count, win rate, profit factor, total return, drawdown, Sharpe/Sortino with annualization assumptions, turnover and costs. Handle zero denominators. Parameter optimization bounded; warn about overfitting. Monte Carlo uses seeded scenarios and clearly states assumptions, not predictions. Calculators: SIP, compound interest, CAGR, XIRR, inflation, position size, margin, short P&L, option payoff/pricing, brokerage, dividend, bond yield and allocation. Validate inputs and provide formula/explanation.

## 10. FinMentor AI — final review only
Trigger only on explicit request after session completion or saved challenge; no AI calls for quotes, lessons, orders, recommendations or ordinary navigation. Python calculates authoritative metrics first. Review payload contains anonymized session ID, mode, time range, trades, fees, exposure, leverage, drawdown, benchmark, documented plan, quiz outcomes and rule-based flags with evidence IDs. Exclude names, email, credentials, raw private notes by default and unrelated account data. Obtain informed opt-in before sending to provider.

Expected structured JSON: summary, strengths[{claim,evidence_ids}], improvements[{claim,evidence_ids,explanation}], alternative practice scenarios, lesson_ids, limitations. Validate schema, length, evidence references and allowlisted lesson IDs; escape output; reject unsupported numeric claims; display authoritative metrics separately. Instruct model to distinguish losses from mistakes, avoid inferring intent, avoid predictions and real investment recommendations, and identify insufficient evidence. Mentor styles optional: beginner, professional, Socratic. Server environment variables AI_API_KEY, AI_API_URL, AI_MODEL; provider endpoint allowlisted; timeout, bounded retry, rate limit, token budget, caching by report hash/model/prompt version; no key logging. On failure or no key, deterministic rule-based review remains available. Store report provenance, timestamp, model and consent; allow deletion. AI provider not selected; costs and privacy terms must be verified before deployment.

## 11. Technical architecture
Flask application factory; blueprints auth, market, trading, portfolio, learning, labs, review, admin. Separate domain services for data import, clock, price simulation, matching, risk, ledger, settlement, corporate actions, funds, IPOs, derivatives, analytics and AI. Jinja templates for shell/pages; static CSS/JS modules and Canvas; JSON endpoints for interactive updates; polling with visibility-aware backoff, no external websocket dependency. SQLite WAL, foreign keys, busy timeout, parameterized SQL, migrations with version table, indexes and transactional writes. Python unittest and deterministic fixtures. Use a single authoritative simulation worker or database-backed lease; never run duplicate schedulers under Flask reloader/multiple workers. Persist clock and jobs; recover idempotently after restart. No unbounded background threads per user. SQLite is suitable for prototype; production-scale concurrency requires later architectural review.

### 11.1 Proposed repository layout
```
app/__init__.py
app/config.py
app/db.py
app/blueprints/
app/services/
app/domain/
app/templates/
app/static/css/
app/static/js/
app/static/img/
migrations/
data/samples/
tests/
scripts/
requirements.txt
.env.example
.gitignore
README.md
PRD.md
```
Only Flask in direct Python dependency list unless user approves changes. Provide local setup, database initialization, sample dataset import, test command and configuration instructions. Never commit secrets or restricted datasets.

### 11.2 Database entities
| Domain | Tables and essential fields |
|---|---|
| Identity | users(id,email,password_hash,role,created_at), preferences(user_id,theme,mode,currency), sessions, consent_records |
| Data | sources, import_batches, instruments, trading_pairs, exchanges, calendars, candles(instrument_id,timeframe,ts,open,high,low,close,volume,source_id), corporate_actions, financial_statements, fund_nav, ipo_offerings, contract_specs |
| Simulation | workspaces(user_id,mode,seed,clock,state), simulation_events, snapshots, jobs, synthetic_quotes, book_levels |
| Trading | accounts, orders(account_id,instrument_id,side,type,qty,limit,stop,tif,status,idempotency_key), fills(order_id,qty,price,fee,ts), reservations, positions, lots, borrowings, margin_records |
| Accounting | ledger_accounts, journals, ledger_entries(journal_id,account_id,currency,amount), settlements, cashflows, equity_snapshots |
| Funds/IPO | fund_plans, fund_transactions, ipo_applications, allotments, coupon_events, funding_events |
| UX | watchlists, watchlist_items, alerts, notifications, drawings, journal_notes, saved_screens |
| Learning | courses, modules, lessons, quizzes, questions, attempts, progress, challenges, challenge_events |
| Labs | strategies, backtest_runs, backtest_trades, scenario_templates |
| Reviews | session_summaries, rule_flags, ai_reviews, audit_logs |

Use foreign keys, unique constraints on canonical identity and candle keys, indexes on user/account/status/time and instrument/timeframe/time. Store timestamps UTC plus exchange timezone; quantities and prices scaled integers or canonical Decimal strings with documented scale. Schema migrations tested on empty and populated DB. Enforce account ownership on every query. Historical source records immutable or versioned; synthetic records workspace-scoped. Never trust client P&L, balance or simulation clock.

### 11.3 API contracts (internal same-origin)
| Method/path | Behavior |
|---|---|
| POST /auth/register, /auth/login, /auth/logout | Authentication, CSRF, rate limits |
| GET /api/instruments?q=&class=&cursor= | Search, filters, stable pagination |
| GET /api/instruments/{id} | Metadata, source and coverage |
| GET /api/market/{id}/candles?tf=&from=&to= | Bounded OHLCV up to workspace clock |
| GET /api/market/{id}/quote, /depth, /trades | Mode-labeled simulated/replay data |
| POST /api/orders/preview | Validate and estimate fees/margin; no execution |
| POST /api/orders | Idempotent submit; server recalculates |
| GET /api/orders; PATCH/DELETE /api/orders/{id} | List, amend, cancel eligible order |
| GET /api/portfolio, /positions, /ledger | Authoritative account state |
| POST /api/workspaces; POST /api/workspaces/{id}/control | Create, pause, step, resume, reset with confirmation |
| POST /api/funds/plans; POST /api/ipos/applications | Validate and schedule/apply |
| GET /api/learn/courses; POST /api/learn/attempts | Curriculum and assessment |
| POST /api/labs/backtests; GET /api/labs/backtests/{id} | Bounded job and result |
| POST /api/reviews/{session_id} | Explicit final AI review request, consent and fallback |
| POST /api/admin/imports; GET /api/admin/imports/{id} | Admin-only validation/import |

All responses consistent JSON with data or error{code,message,field_errors}, request ID and relevant data mode/timestamp. Use 400/401/403/404/409/422/429/500 appropriately; no stack traces. CSRF for mutations, content-type validation, payload limits, ownership checks and idempotency for financial mutations. Cursor pagination and max chart range/point count. Endpoint names proposed; document actual contracts as implemented.

## 12. Security, privacy and reliability
Password hashing using Werkzeug supported secure defaults; secure HttpOnly SameSite cookies, HTTPS in deployment, session rotation on login, CSRF tokens, login throttling, admin role checks, parameterized SQL, Jinja escaping, safe DOM textContent, CSP, clickjacking protection, upload size/type checks and no arbitrary file paths. No eval, exec, shell execution or untrusted pickle. Validate all numeric values including NaN/infinity, bounds and precision. Prevent IDOR, XSS, SQL injection, replayed orders, race-condition overspending and cross-workspace data access. Log security and financial events without secrets; backup SQLite safely, test restore; account export/delete with documented retention. No collection of real brokerage credentials, wallet seeds or financial account data. Optional AI consent and deletion. Admin audit trail for imports and changes. Errors preserve ledger consistency; restart resumes jobs exactly once. Production deployment requires secure configuration and review; Flask development server is local only.

## 13. Performance and quality targets
Proposed local benchmark: 10,000 instrument identities, 1 million candle rows, 20 concurrent simulated users; indexed search p95 under 300ms, ordinary API p95 under 500ms, first page under 2s on documented test hardware; chart pan/zoom responsive at approximately 60fps for 1,000 visible points on typical desktop, degrade gracefully on mobile. Measure rather than claim. Paginate tables, aggregate candles server-side, lazy-load panels, cache immutable data, bound simulation and backtest jobs, avoid per-tick full-universe writes. Only active instruments need high-frequency synthetic updates; deterministic lazy generation for others. Test mobile widths and keyboard navigation. Use browser-native features; no third-party telemetry required.

## 14. Acceptance criteria and test matrix
| ID | Requirement / acceptance test |
|---|---|
| AC-01 | Register, login, logout; another user cannot read or mutate account resources |
| AC-02 | Import real identities with duplicate symbols across exchanges; reject invalid rows; report actual counts |
| AC-03 | Search 10k identities with filters and pagination; no duplicate or missing cursor results |
| AC-04 | Every price and chart indicates historical/synthetic mode and timestamp; future replay data inaccessible |
| AC-05 | Candle OHLC invariant low <= open/close <= high; indicator fixtures match known values |
| AC-06 | Market order consumes depth; partial fill and fees reconcile; insufficient funds rejected |
| AC-07 | Limit order never fills at worse price; stop triggers correctly; IOC/FOK/OCO semantics verified |
| AC-08 | Duplicate submission and concurrent orders cannot double spend; ledger balances after every transaction |
| AC-09 | Cancel releases only remaining reservation; filled quantities remain immutable |
| AC-10 | Short sale and cover calculate liability, fees and P&L; adverse move triggers modeled margin response |
| AC-11 | Futures multiplier, mark-to-market and expiry settle once; options payoff matches fixtures |
| AC-12 | Crypto fractional trades preserve precision; funding and liquidation execute once; reduce-only enforced |
| AC-13 | SIP schedules execute once, NAV units reconcile, redemption applies documented charges |
| AC-14 | IPO application blocks funds, allotment and refund reconcile; listing creates correct holdings |
| AC-15 | Dividends/splits preserve correct cash and quantity; corporate actions not applied twice |
| AC-16 | Portfolio totals reconcile with ledger and marks; FX conversion uses correct workspace time |
| AC-17 | Guided lesson verifies real domain event; quiz feedback and progress persist |
| AC-18 | Same seed/config/data yields reproducible scenario; snapshots restore isolated state |
| AC-19 | Backtest uses no future data, includes costs and benchmark; zero-trade metrics handled |
| AC-20 | AI never called outside explicit final review; no key in frontend/logs; fallback works on timeout |
| AC-21 | AI evidence references validated; unsupported claims rejected; consent and deletion available |
| AC-22 | Responsive layouts at 360/768/1024/1440px; keyboard and contrast checks pass |
| AC-23 | Restart recovery does not duplicate settlement, funding, SIP or IPO jobs |
| AC-24 | Invalid input, XSS, CSRF, SQL injection and IDOR tests pass; admin routes restricted |
| AC-25 | All visible controls function or show explicit unavailable state; no fabricated live data |

Unit tests: financial formulas, precision, indicators, state transitions, ledger, risk and schedules. Integration tests: Flask routes, DB transactions, imports, isolation, replay and AI stub. Manual browser tests: responsive design, chart interactions, onboarding, accessibility and complete learning journey. Load tests use standard-library scripts where feasible. Regression tests for every financial bug. Definition of done: code, migration, tests, accessible UI, error states, documentation, data provenance and acceptance criteria verified; no secrets or restricted data committed.

## 15. Delivery roadmap and priorities
| Phase | Deliverables | Exit gate |
|---|---|---|
| P0 | Repo inspection, design tokens, architecture, migrations, auth, sample import | App runs locally; tests pass |
| P1 | Real asset catalog, search, wallet, synthetic/replay clock, chart, basic stock/crypto spot, ledger | First guided trade end-to-end; reconciliation |
| P2 | Advanced orders, watchlists, depth, portfolio, fees, shorting, screeners | Order lifecycle and concurrency tests |
| P3 | Academy, interactive lessons, guided tasks, glossary, FinGuide | Beginner usability test and persisted mastery |
| P4 | Mutual funds, SIP, IPOs, ETFs, bonds, FX/commodities | Asset-specific settlement tests |
| P5 | Futures/options, crypto margin/perpetuals, staking, risk engine | Margin/expiry/funding/liquidation tests |
| P6 | Advanced charts, research, historical replay, scenario snapshots, strategies/backtests | No look-ahead; reproducibility |
| P7 | Final AI review, reports, journal, admin and security hardening | Consent/fallback and security tests |
| P8 | Scale data coverage, performance, accessibility, polish and release | Benchmarks and full regression pass |

Implement vertical slices, not disconnected mock screens. Education begins in P1 and expands in P3; do not defer all learning until trading is complete. Prioritize accounting correctness over feature count. Commit small reviewable changes, keep main stable, document incomplete modules and do not mark them done without tests. Full feature scope is ambitious; no delivery date assumed.

## 16. Risks, exclusions and open decisions
- Dataset licensing/coverage is the primary blocker for thousands of real instruments and historical data. Real identities alone do not guarantee price history, financials or tradability. Verify permissions and report actual coverage.
- No live market feeds under current API constraint. Historical/synthetic data is sufficient for education but not live trading decisions.
- Exact exchange rules, tax rules, corporate actions and derivative margin vary by venue/date; implement documented educational approximations and version rules. No claim of regulated exchange equivalence.
- SQLite and pure Python constrain throughput; benchmark before scaling. Do not silently add dependencies.
- AI can misinterpret results; evidence validation, opt-in and deterministic fallback are mandatory. Provider, budget and model remain open.
- Proposed defaults (INR 100,000, India-first with US/crypto, 80% mastery, scale/performance targets, design tokens) require owner confirmation and should be configurable where appropriate.
- Excluded: actual money, broker integration, real custody, real P2P payments, live investment recommendations, price predictions, guaranteed returns, accredited certification, commercial exchange parity, external market APIs and copying proprietary branding.

## 17. Codex implementation directive
Read this PRD and existing repository before editing. Create a phase-by-phase checklist with requirement IDs, identify blockers, implement the next smallest complete vertical slice, run tests and document results. Never fabricate data or claim features are complete without verification. Keep the UI professional, approachable and consistent. Preserve the strict stack and the single optional final-review AI integration. The product's central loop is **Learn → Visualize → Practice → Review → Improve**.
