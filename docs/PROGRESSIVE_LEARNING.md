# Progressive learning and capability unlocking

`finos/progression.py` is the centralized capability registry and server-side entitlement service. New accounts receive the foundation experience only (dashboard/roadmap, lessons, glossary, basic tutor, wallet overview, settings, help/accessibility). Every restricted feature is enforced on the server, including routes, JSON APIs, form submissions, tutor/control tools, and delegated agent execution.

## Capability-to-prerequisite mapping

Minimum practical requirements are listed below. Opening a lesson or clicking completion is not enough: lesson quiz scores, capability assessment mastery (default 80%; configurable via `FINOS_MASTERY_THRESHOLD`), essential risk questions, and practical exercises are required. Unlimited retries are allowed with no penalties. Placement assessments can bypass lessons for a capability but essential risk questions and required practical exercises still apply.

| Level | Capability key | Focus / unlocks | Required lessons (70% lesson pass threshold; existing course rule) | Assessment essential risk questions | Practical exercise | Unlocks in app |
|---|---|---|---|---|---|---|
| 0 | foundation (always available) | beginner dashboard, lessons, glossary, progress, basic portfolio/wallet overview, settings, help/reading/access, basic tutor | none | none | none | roadmap, lessons, glossary, portfolio, settings, practice hub, isolated learning labs, tutor |
| 1 | `market_basics` | Market Beginner: stocks, exchanges, ownership, prices | `investment-basics` | — | — | `/markets`, stock profiles, `/api/instruments`, watchlist, company comparison |
| 2 | `stock_trading` | First Investor: buying/selling, fees, settlement, risk | `orders`, `fees-and-slippage`, `settlement`, `pnl`, `risk` | Yes (short-horizon risk, position sizing) | `guided_trade` (isolated 10-share buy/sell with fees) | synthetic Stock market/limit? (market orders for Stock; limit/stop need `advanced_orders`), orders history/cancel/amend, basic portfolio |
| 3 | `funds_allocation` | Portfolio Builder: ETFs, mutual funds, allocation | `diversification`, `portfolio-review` | — | `funds_concentration` | ETF/Fund synthetic trading, portfolio Risk panel, equity history/analytics |
| 4 | `market_explorer` | Market Explorer: bonds, crypto, forex, IPOs | `bonds-and-rates`, `forex-crypto`, `ipos` | — | `currency_conversion` | Bond/Forex/Crypto synthetic trading, IPO subscriptions, Indian real lab, sourced paper trading, real-data lessons/exercises |
| 5 | `advanced_orders` | Skilled Trader: limit/stop, indicators, alerts | `orders`, `alerts`, `volatility` | Yes (stop can fill worse than trigger) | `limit_order` (isolated quote path) | limit/stop/bracket/trailing/OCO orders, depth ticket/IOC/FOK, chart wall, alerts |
| 6 | `fundamental_analysis` | Financial Analyst: statements, valuation, macro, research | `company-analysis`, `volatility` | — | `free_cash_flow` | replay, real-labs macro/fundamentals/portfolio/scenarios, market-data research/providers, analytics, Analyst desk, school valuation/firm/course labs |
| 7 | `short_selling` | Advanced Trader: borrowing, cover, collateral | `shorts` | Yes (unlimited loss, price rise, buy-to-cover, collateral) | `short_adverse` | `/shorts` short opening (cover allowed for legacy holders) |
| 8 | `derivatives` | Derivatives Learner: calls, puts, spreads, writes | `options`, `spreads` | Yes (right vs obligation, max loss, call direction, strike, written risk) | `options_payoff` | `/options`, option trade/strategy/spread/write (close/sell allowed for legacy holders) |
| 8 | `futures` | Futures contracts, expiry, multiplier, margin, mark-to-market | direct assessment concepts (no separate existing lesson) | Yes (contract, multiplier, mark-to-market, leveraged losses) | `futures_scenario` | synthetic Future instruments (CL/BZ/NG/GC/SI/...), legacy close allowed |
| 9 | `strategy_labs` | Backtesting, strategy design, statistical risk | `backtests`, `volatility`, `journal` | — | `drawdown_calc` | `/labs/` backtests/Monte Carlo, real strategy lab, school quant lab |
| 10 | `ai_delegation` | AI limits and separate informed authorization | `risk`, `journal`, `behavioral-biases` | Yes (no automatic permission, authorization checks, virtual-only, locked tools blocked) | `permissions_tutorial` | enables request to explicitly authorize bounded virtual delegation in Tutor controls. Unlocking never enables `direct_control` or creates an `agent_grants` row. |

Additional safety notes:

- Legacy holders with existing restricted positions receive a `legacy_exposure` grant only. It allows viewing and safely reducing/closing exposure (sell/cover/close/cancel) but blocks opening new restricted exposure. `has_capability` ignores legacy grants; `can_reduce` allows ONLY reduce paths.
- Educational unlock does not automatically grant AI execution permission: new accounts start with `direct_control=0`; delegation requires an explicit grant form action after `ai_delegation` is unlocked, and grants remain bounded/expiring/revocable.
- No unrestricted "unlock everything" button exists. Placement checks are per capability and still require essential risk correctness and required exercises.
- Practical exercises are isolated deterministic calculations stored in `practical_exercises`; they never touch wallet, positions or trades.
- Assessment attempts are stored in `assessment_attempts` with score, threshold, essential flag and per-question marks; historical lesson records are never rewritten.

## Adaptive roadmap

`/learn/roadmap` combines:

- completed lessons, quiz best scores and capability assessments,
- practical exercise completion,
- weak/review topics from `practice_hub.ranks()`,
- spaced-review due counts,
- recorded practice patterns/order rejections in `agent_memory`,
- learner goal/minutes from academy state.

A profitable trade is not treated as proof of understanding; recommendations use recorded educational evidence. `evaluate_capabilities` runs after lesson quiz, assessment and exercise submissions; results are cached per request (`g._capability_cache`) and invalidated on grant.

## Migration (migration 58)

`finos/migrations/058_progression.sql` adds:

- `capability_grants`, `progression_state`
- `assessment_attempts`, `practical_exercises`, `capability_events`, `capability_settings`
- `instrument_identities`, `provider_requests`, `tutor_tool_calls`

On startup `progression.migrate_existing_users` processes accounts without a `progression_state` row once:

- Grants capabilities whose required lessons were already passed under the historical 70% course pass rule (`source='migration'`).
- Grants `legacy_exposure` for existing options/spreads/writes, shorts, futures, non-stock synthetic positions, advanced open orders, sourced paper positions/open paper orders.
- Preserves all users, portfolios, trades, ledgers, lesson progress and AI settings. Account reset (partial) preserves capability/assessment/exercise records; full reset starts a new foundation account.

## Server enforcement

`progression.request_denied` runs in `before_request` after authentication and maps endpoints/asset classes/order types to capabilities. JSON/tutor endpoints receive JSON `{error, code: "capability_locked"}` with HTTP 403; HTML routes render the branded 403 page with the educational next step and roadmap link. Additional explicit checks exist in `coach_actions.prepare` (tutor proposals/direct commands), `tutor_control.confirm`, `agent.delegated`, and `agent.center` grant/direct actions so view-function dispatch and AI tool calls cannot bypass route checks.
