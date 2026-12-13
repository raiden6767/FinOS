# Personal workshops

Open **Learn → Personal study plan and workshops**. The **Explore a fresh demo account** button on Sign in creates a separate account and seeds three synthetic fills. Signing out ends access to that demo. Choose a named account for persistent study.

## Study and practice

- **Study plan** asks about goals, preferred difficulty, available time and three decision preferences. A tie uses the first preference. This is a reflection exercise. Missed questions and weak quizzes guide the recommended topic. The skill tree unlocks a new graded question after each campaign milestone. Revisit mastered questions at any time.
- **Blind portfolios** contains three independent practice accounts. Each run samples one of four stocks and a starting point from 2015 [Plotly stock data](https://github.com/plotly/datasets/blob/master/stockdata.csv). Daily observations are rebased to $100 and rounded to cents. Twenty-one observations precede the first decision. Simulated trades fill at the displayed close without fees. See the stock and decision date after 15 advances. Two fills and at most 5% maximum drawdown qualify for promotion. Starting capital increases from $10,000 to $25,000 to $100,000. This measures adherence to a constraint, not predictive skill.
- **Technical analysis** calculates RSI, MACD, Bollinger bands and Fibonacci levels from the selected historical window. Change the length and test the effect. Draw trend lines using two points or support and resistance using one point. Keyboard users can use the arrows and Enter. Escape cancels. F toggles full screen. Reloading clears drawings.
- **Fundamentals** uses fictional annual statements. Adjust price and growth, compare P/E and price to book, and calculate the present value of five payments with a 10% discount rate and no terminal value.
- **NSE desk** uses an illustrative October 2024 session calendar in IST, including weekends and October 2. The circuit exercise models the first index threshold crossing for a chosen time. It does not block self-paced paper orders. Prices in the Nifty chain use Black–Scholes with continuous rates and a zero dividend yield. These are theoretical per-unit quotes.
- **Costs** models one equity buy and one sale. Delivery STT is 0.1% on each side. Intraday STT is 0.025% on the sale. Stamp duty on the purchase is 0.015% for delivery and 0.003% for intraday. Turnover charges are 0.00297% for the exchange and 0.0001% for SEBI. GST of 18% applies to brokerage and those charges. The teaching calculator omits statutory rounding, DP charges and income tax. Confirm applicable schedules with the exchange and broker.
- **Performance** reports spot fills and realized FIFO results by UTC day. Record one editable mood per trading day. Mood averages cover all labeled sale days. The seven-day summary is relative to today even when reviewing a past month. The risk score is mean realized daily P&L divided by population standard deviation on sale days. It excludes open positions and is not an annualized Sharpe ratio. Choose Print or save PDF to keep a report.

## Optional services

**Market data** requests one spot price from Coinbase for BTC, ETH or SOL over HTTPS on demand. No key is needed. Connectivity and region restrictions can prevent quotes. The source does not affect paper fills.

**Settings → AI tutor** accepts a local compatible endpoint or a hosted key. Settings stores keys in SQLite. Protect the database and its snapshots. AI requests can send the study focus, level, goal and the data described next to each action. Chat uses the saved learning profile. Dictation requires compatible browser speech recognition, permission and confirmation. A browser speech service can receive audio. Read answer uses browser speech synthesis. All non-AI trading and grading remain available offline.

## Workspace and recovery

Use Customize layout on Overview to hide panels. Drag panels or use Alt and the arrow keys. Desktop trade tickets have a width slider. Browser preferences persist on the device. Ctrl/Cmd+K opens search, Shift+M opens Markets and Shift+L opens the study plan. Hover or focus the allocation bars on Analytics for values.

FinOS runs SQLite quick_check at startup. Settings opens the System workshop with manual full checks, a clickable order-flow diagram and local admin backup controls. Use the existing set-admin command in the README for the account that manages the local installation. Keep other sessions closed during recovery. A verified backup lives in the snapshots directory beside the database. Restore requires the current admin password, an explicit RESTORE confirmation and a valid snapshot. It saves a safety snapshot, replaces the entire database including all accounts and credentials, and signs out the requesting session. Use the CLI recovery procedure if startup fails.

## Audit notes

An eight-request Flask test-client sample on a temporary seeded database measured median response times in milliseconds. Results include rendering and exclude browser paint, network and production traffic.

| Route | Before | After |
|---|---:|---:|
| Markets | 15.49 | 15.08 |
| Overview | 4.52 | 4.90 |
| Campaign | 3.30 | 3.63 |
| Portfolio | 4.17 | 5.03 |
| Quotes | 1.71 | 1.95 |
| Personal practice | 3.88 | 4.88 |

The changes do not show a general server speedup. Study pages now poll every 15 seconds instead of every 2.5 seconds, with overlapping requests suppressed. Markets remains at 2.5 seconds. At 390 and 1366 pixels, Chromium rendered the workshops without horizontal document overflow. Wide tables scroll inside their containers. Full-screen drawing, temporary snapshot recovery and account isolation were checked. External quote access was blocked in the build environment. Voice support and hosted tutor responses depend on the user's browser and provider.
