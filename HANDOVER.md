# FinOS handover

This handover records an earlier project snapshot. See the [current project guide](docs/PROJECT_GUIDE.md) for the expanded curriculum, optional AI tutor, and Docker smoke-test status.

State of the project as of the real-world data integration: the test suite passes, the schema has 50 migrations, and no known page fails. Written for whoever picks this up next. `README.md` has the user-facing docs; `docs/REAL_WORLD_LEARNING.md` and `docs/MARKET_DATA.md` cover the real-data engine and labs; this file is the map and the gotchas.

## What it is

A paper-trading terminal that teaches how markets work. Flask + Jinja + SQLite, no real money, synthetic prices. Every user starts with $10,000 and trades across 107 instruments (stocks, ETFs, crypto, forex, futures, bonds, funds) through four market sessions (Opening, Rally, Pullback, Recovery). It was built for a university project, so there is no admin tooling beyond what already exists.

## Run it

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m flask --app finos run        # http://127.0.0.1:5000
.venv/bin/pip install pytest && .venv/bin/python -m pytest -q tests
```

Windows: `run.cmd` (and `run.cmd --check` for tests). Docker: `Dockerfile` exists but has **never been built** (no Docker daemon was available). It runs one gunicorn worker because SQLite is the database.

Config (environment variables): `FINOS_SECRET_KEY`, `FINOS_DATABASE`, `FINOS_HTTPS=1`, `FINOS_LIVE_FILLS=0` (fill at the flat session price). Tests run with `TESTING` on, which turns live fills off so prices are deterministic.

## What is built

**Trading:** market, limit, stop, stop-limit, trailing stop, OCO and bracket exits, depth (order-book) orders with IOC/FOK, IPO subscription and allocation, T+1 settlement, FIFO lots and realized P&L, a trade-size confirmation above 25% of cash.

**Derivatives:** long calls/puts (Black-Scholes bid/ask, 100x multiplier), straddles and strangles, debit and credit vertical spreads, written (naked) options with collateral, short selling with 150% margin and auto-cover at +40% (flagged from +20%), and a per-account toggle to switch shorting off.

**Account and money:** register/login, one-time recovery code and password reset, Settings (change password, new recovery code, JSON data export, delete account), Start over (archives the account, opens a fresh one), funding (deposit/withdraw excluded from return), portfolio with a Risk panel (exposure by class, concentration over 40%, collateral), trades CSV export.

**Insight tools:** overview heatmap, movers, sectors and derived news, charts and indicators, chart wall, price alerts, leaderboard, analytics and cash statement, trading journal, historical replay (needs imported price data), Labs (backtests, rules strategies, calculators, Monte Carlo), reports and CSV downloads, tax exercise.

**Learning:** Learn has 12 lessons with quizzes (70% passes, best score saved), recommendations based on features you have used, a glossary, and a certificate once all lessons are passed. Goals shows 13 badges computed live from activity. Every page has a Help drawer with step-by-step instructions, a first-run tour, and a Getting-started panel on Markets.

**Quality:** 125 Python tests (including randomized fuzz sessions and a ledger reconcile after most trade tests), `scripts/smoke.js` browser crawl, GitHub Actions workflow running the tests, strict CSP, axe-core 0 violations on the crawled pages.

## Where things live

| Area | Files |
| --- | --- |
| App factory, spot trading, portfolio, receipts | `finos/__init__.py` |
| Cash ledger (journals/entries, reconcile) | `finos/ledger.py` |
| Spot order logic, reservations | `finos/spot.py`, `inventory.py`, `settlement.py`, `advanced.py`, `book.py` |
| Options, spreads, shorts, funding, risk summary | `finos/derivs.py` |
| Price model and live ticks | `finos/content.py` (instruments), `market_series.py`, `insights.py` (`/api/quotes`) |
| Learn, lessons, goals, help text | `learn.py`, `lessons.py`, `goals.py`, `help.py` (all lesson/help content is plain data) |
| Accounts | `account.py` |
| Migrations | `finos/migrations/001..042`, registered in the list in `finos/db.py` |
| Styles / scripts | `finos/static/app.css`, `live.js`, `tour.js` |
| Real-data engine and labs | `finos/market_data/`, `finos/real_core.py`, `finos/real_trading.py`, `finos/real_labs.py`, `finos/scenarios.py`, `finos/ai_market_tools.py`, migrations `049..050` |
| React islands (only ClickSpark and CountUp) | `frontend/src/main.jsx` → built to `finos/static/dist/islands.js` |

## Rules that bite

- **Money is integer cents.** Always go through `post_entry`/`post_cash` so the ledger stays balanced; tests call `reconcile()` to check it. Never update `users.cash` without a journal entry.
- **Adding a migration** means a new `finos/migrations/NNN_*.sql` **and** an entry in `MIGRATIONS` in `finos/db.py` **and** updating `list(range(1, N+1))` in `tests/test_foundation.py`.
- **Strict CSP:** no inline styles, no `javascript:` URLs, no inline scripts. Put scripts in `finos/static/`.
- **Jinja caches templates:** restart the dev server after editing a template or you will test stale HTML.
- **Large orders** need the `confirm` form field. The test helper `FinOSTest.order()` adds it; tests that build their own form need to pass `confirm="1"`.
- **Test pattern:** many test classes borrow `setUp, hidden, post, register` from `tests/test_finos.py` instead of subclassing. `order_id` must be 32 hex characters.
- **Archived users** (Start over, Delete account) are renamed `~<id>~<name>` and flagged `archived = 1`; the leaderboard and login ignore them.
- **Live fills** use `live_price()` plus size slippage (1 bp per $2,000, capped at 1%); limit orders and funds still use the session price.
- **Count-up and scroll-reveal animations** can make screenshots look wrong (half-animated numbers, hidden rows). Wait ~1.5s before judging a screenshot.

## Known gaps and open items

1. **Real-data limitations:** provider free tiers may be delayed or unavailable; Yahoo/yfinance is unofficial; replay import supports USD equity/ETF daily bars (crypto scenarios stay locked until compatible data exists); sector/geographic metadata is not supplied by price-history providers; crypto paper fills without an order book use disclosed simulated assumptions. See `docs/REAL_WORLD_LEARNING.md`.
2. **The short-selling report was never reproduced.** The user said they could "short sell stocks I do not own". Every normal sell path rejects unowned sells (tested in `test_derivs.py`); only the Shorts page allows shorting, by design. If this resurfaces, get the exact page and clicks.
3. **Dockerfile untested.**
4. **Help text accuracy:** written from the code, with the sign-in, replay and portfolio steps checked against the forms. There is no automated check that Help wording matches button labels.
5. **No real screen-reader testing**, only axe-core.
6. **Not built:** email/push notifications, intraday bars (the ticket only shows a live-tick strip since you opened the page), a dividends feed on the portfolio, undo-advance, partial fills on plain market orders (depth orders do partial fill), markets-list pagination, a hosted deployment.
7. **Hosting:** GitHub Pages and Actions cannot host the app (it needs a server and a database). Use Render/Fly.io/a VPS with the Dockerfile and a persistent disk at `/data`.

## Suggested next steps

Build and run the Docker image, deploy to a real host, add a check that Help text matches the UI, add intraday bars, and get a user to walk through every page to catch wording that does not match.
