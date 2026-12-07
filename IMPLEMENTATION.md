# FinOS implementation checklist

[PRD.md](PRD.md) governs scope. A phase exits only when its gate has been verified. Partial implementation does not satisfy an acceptance criterion in full.

## P0 — foundation

- [x] Inspect the existing GitHub tree, keep the Flask application factory, and preserve the existing account, trade and lesson flows. §§1, 11, 15
- [x] Centralize SQLite connection settings and versioned transactional migrations, including an upgrade from the original schema. §§11, 12
- [x] Establish shared design tokens and locally persisted light/dark themes with a keyboard-operable control. §3
- [x] Retain password hashing, CSRF checks, rotated sign-in sessions, and per-account data isolation. AC-01, AC-24 (partial security matrix)
- [x] Import a local identity-only CSV with strict validation, normalized venue and asset class, dry run, atomic upsert, checksum, retrieval date, and permission notes. Duplicate symbols are allowed across venues. AC-02 (identity import slice)
- [ ] Complete four-width browser and assistive-technology checks, part of P8. AC-22
- **P0 gate:** Local Flask startup, upgrade, auth, and sample import are covered by the verification recorded below.

## P1 — first guided trade and ledger

- [ ] Connect the normalized catalog to indexed search, stable pagination, and the instrument detail page. AC-02, AC-03
- [ ] Isolate workspace/account state, persist a reproducible clock, and expose mode and timestamp on market data. AC-04, AC-18
- [ ] Add a native Canvas chart with accessible data, tested OHLC invariants, and bounded data requests. AC-04, AC-05
- [ ] Replace balance-only settlement with immutable, balanced journals, owner-scoped access, and reconciliation. AC-08, AC-12, AC-16
- [ ] Verify a guided first trade from authoritative fills and progress events. AC-17
- **Available from the original app:** Seven synthetic instruments, a fractional buy/sell flow, basic holdings, and three quiz-based lessons. These provide a baseline and do not meet the full P1 gate.

## P2 — execution and market tools

- [ ] Watchlists, screeners, simulated depth and trade tape. §§5, 6
- [ ] Atomic reservations, amendment and cancel, limit/stop and conditional orders, partial fills, fees, and time in force. AC-06–09
- [ ] Borrow availability, short sale/cover, restricted proceeds and margin response. AC-10
- [ ] Position P&L, cash and exposure reporting, and concurrency tests. AC-08, AC-16

## P3 — learning and FinGuide

- [ ] Curriculum, interactive examples, glossary, quiz attempts and mastery, resumable progress, guided tasks backed by domain events, and deterministic FinGuide. AC-17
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
- [ ] Validated historical OHLCV import and replay, point-in-time research, snapshots and reproducible scenarios. AC-04, AC-18
- [ ] Bounded rule-based strategies, backtesting and calculators with benchmark, costs and no-look-ahead tests. AC-19

## P7 — reports, final review and operations

- [ ] Journal, reports, exports, settings, admin workflows and audit logs. §§7, 10, 12
- [ ] Explicit opt-in final review, evidence validation, deterministic fallback and deletion. AC-20, AC-21
- [ ] Authentication throttling, admin security, privacy and recovery tests. AC-23, AC-24

## P8 — release

- [ ] Measure documented load and rendering performance, complete data coverage review, and run full responsive, accessibility and financial regression suites. AC-03, AC-22, AC-25

## Data, decisions and limits

- Sample catalog includes three equity identities, with zero imported historical price records. The original synthetic trading list is a separate seven-instrument fixture until the P1 catalog integration is complete.
- Historical datasets, broad market coverage and redistribution permissions remain open. No live feeds, brokerage connection or custody are in scope.
- The inherited wallet starts at USD 10,000. The proposed INR default, broader asset coverage and AI provider remain open.
- The P0 CSV tool supports local identity files. JSON, OHLC validation, import rollback UI and historical data are future slices. Importing an identity does not make it tradable.
