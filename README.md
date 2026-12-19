# FinOS

[Learning labs, AI routing and demo walkthrough](docs/LEARNING_LABS.md)

**Start learning** in Learn → Study partner. Search for a topic, try an ungraded question and review missed answers. After a synthetic spot trade, return to see how fees affect your result. This works offline without an AI key. See the [local learning and replay guide](HANDOVER.md#local-learning-workflow) for historical practice, alert delivery and simulation controls.

[Project guide](docs/PROJECT_GUIDE.md) · [University project proposal](docs/PROJECT_PROPOSAL.md)

[Workshop guide and audit](docs/WORKSHOPS.md) · [Project report](docs/submission/FinOS_Project_Report.pdf) ? [Market data engine](docs/MARKET_DATA.md)

Classroom submission files are available as [proposal PDF](docs/submission/FinOS_Project_Proposal.pdf), [editable Word proposal](docs/submission/FinOS_Project_Proposal.docx), and [PowerPoint presentation](docs/submission/FinOS_Presentation.pptx).

FinOS is a paper-trading terminal. Each account opens with **$10,000 in virtual USD**. Trade 107 synthetic instruments across stocks, ETFs, mutual funds, bonds, forex, crypto and commodity futures, plus fictional IPOs.

Beyond market, limit and stop orders, the terminal has bracket/OCO/trailing orders with time-in-force, short selling with margin and auto-cover, long options (Black-Scholes, cash-settled), price alerts, a chart wall, market overview, analytics (equity curve, drawdown, Sharpe), a private account snapshot, and virtual funding. Prices follow a four-session synthetic scenario. Eligible market orders can use simulated live ticks and slippage. Other pricing rules depend on the order and instrument.

## Run locally

**Windows:** Install Python 3.10 or newer and double-click `run.cmd`. It saves an incompatible environment under a backup name, prepares the dependencies and opens your browser. Keep the window open. If port 5000 is busy, use the alternate address printed by the launcher. From PowerShell, run `.\run.cmd --check` to run the test suite instead of starting the server.

If the Windows launcher reports an error, leave the window open and read the lines above the pause prompt. If you are using an earlier copy that closes immediately, open PowerShell in the extracted FinOS folder and run `.\run.cmd` there to keep its output visible.

Use Python 3.10 or newer. From the repository directory on Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app finos run
```

On macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app finos run
```

Open http://127.0.0.1:5000 and create an account. SQLite creates `instance/finos.sqlite3` on startup. The database stores users, balances, holdings, fills, and market stages. A fresh installation starts with an empty database.

## Import the sample instrument identities

Use the database backup command below before updating. FinOS applies pending schema migrations on startup and preserves existing accounts.

```powershell
.\.venv\Scripts\python.exe -m flask --app finos import-instruments data/samples/instruments.csv --source-url https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data --retrieved-on 2026-12-07 --permission-note "Manually authored sample of public ticker and issuer identifiers" --dry-run
```

Remove `--dry-run` to commit the validated batch. The CSV contains three manually authored equity identities and no quotes or financial data. The command works locally with an operator-supplied CSV, records provenance and checksum, and rejects the entire file when validation fails. Open **Markets → Imported catalog** to inspect the results.

After committing the instrument identities above, try Replay and Labs with the bundled synthetic sample (random-walk bars for AAPL, MSFT and NVDA; not market data):

```bash
python -m flask --app finos import-history data/samples/history.csv --source-url https://example.invalid/finos-synthetic-sample --retrieved-on 2026-12-07 --permission-note "Synthetic random-walk sample bars generated for FinOS demos; not market data"
```

For licensed daily USD equity or ETF candles, first import the identities and then run `python -m flask --app finos import-history --help` using the virtual environment. Supply UTF-8 columns `symbol,venue,asset_class,date,open,high,low,close,volume`. Use ISO calendar dates, prices in USD to cents precision, and integer volume. Store the dataset's adjustment policy in the source notes. Imports are local, reject overlapping bars, and retain the original batch provenance. The bars are stored separately from the synthetic market.

## Historical replay

Open **Replay**, choose up to 10 imported instruments, and start a workspace with one shared $10,000 virtual wallet. A requested start date selects the first available session on or after that date. Every workspace pins the imported batches available at creation. You see bars only up to the current simulated date, and a queued order waits for its own instrument’s next recorded open. Advance manually or use **Play** and **Pause** with a selectable speed. Playback waits while the tab is hidden and stops at the end of the dataset. You can queue one market order per workspace at a time. **Copy this workspace** starts an independent copy from the current session, including positions and order history.

**Restart on the same dataset** opens a fresh wallet at the saved start date and keeps the original workspace and its history. For older workspaces created before start dates were persisted, restart begins at the first pinned record.

**Save a checkpoint** stores a named, read-only copy of the current date, pinned data, wallet, fills, positions and pending order. Open it from **Replay → Saved checkpoints** and choose **Restore into a new workspace** to continue from that state.

The replay model uses the next recorded open and caps each order to 1% of the prior visible session’s volume, rounded down to whole shares. It fills only what available cash or holdings can cover, including a 0.10% simulated fee, and cancels any remainder. Open **Receipt** on a filled or partially filled order to see the fee, net cash change and journal reference. Replay sells use FIFO to calculate realized P&L, including fees. Sale proceeds count toward equity immediately and become buying power at that instrument’s next recorded session. If the data ends first, use **Settle final proceeds** to release the remaining cash. Previously executed sales retain their original settlement treatment. Replay cash comes from balanced, immutable cash journals and is checked alongside synthetic funds by `reconcile`. Splits and other non-dividend corporate actions are pending.

Both markets offer native Canvas line, area, candlestick, and OHLC charts. Use the chart controls to change range and arrow keys to inspect a bar. **Pause motion** pauses the ambient background. The app also honors system reduced-motion settings.

See [PRD.md](PRD.md) for the original requirements and [IMPLEMENTATION.md](IMPLEMENTATION.md) for the implementation checklist.

## Practice flow

1. Register and open the markets.
2. Find AAPL in **Markets**. Preview one share, then place the practice order.
3. Check **Portfolio** to see your remaining cash and the fill.
4. Advance from Opening to Rally, Pullback, and Recovery. In Recovery, review how your portfolio changed, how many trades you filled, and how much of your portfolio is in its largest holding. You can keep practicing at Recovery prices.
5. Return to **Learn** and check your understanding. FinOS saves completed quizzes.

In synthetic mode, the sample prices move through a fixed offline scenario and round to $10 increments so fractional trades are exact to the cent. Synthetic market orders support 0.001-unit increments and fill at the displayed quote. Limit orders can wait for a later stage. The app uses real instrument identifiers for recognition, with virtual funds and no connections to live feeds or brokers. This release covers market and limit buy and sell orders and guided basics. Options cover calls, puts, straddles, strangles and vertical debit and credit spreads (credit spreads hold their full width as collateral); you can also write calls and puts (calls hold 150% of share value, puts are cash-secured, losses are capped at cash), and the optional AI tutor can explain simulated fills and portfolio challenge results.

Each opening virtual balance and fill posts an immutable, balanced USD cash journal. The portfolio reconciles the wallet against the journal before displaying totals. Existing wallets get an opening entry inferred from their balance and fill history and one entry for each recorded fill. Synthetic spot sales consume the oldest purchase lots first (FIFO). The portfolio shows remaining cost basis and unrealized P&L alongside realized P&L from settled sales. FinOS allocates whole-cent amounts across partial fills without losing the final cent. Existing fills are backfilled during migration. The historical replay wallet still uses its separate accounting model.

**Equity history** charts up to 60 actual synthetic portfolio snapshots. A snapshot records the wallet’s cash and marked holdings after account opening, a completed trade, a scenario advance, or session close. Existing accounts receive a single baseline at migration. Earlier values are not reconstructed.

Synthetic spot fills charge a **0.10% simulated fee** on buys and sells, rounded half up to the nearest cent. Buys add the fee to the FIFO basis and sells deduct the fee from proceeds. Buying power includes the fee when validating a buy. Select a recent trade in **Portfolio** to open its receipt, including the fill price, fee, net cash change, journal reference, and any lot allocations. Older fills retain their original zero fee.

Stocks and ETFs settle on the next synthetic session. Purchases count toward holdings immediately, but the units become sellable only after settlement. Sale proceeds count toward equity at execution and become buying power at settlement. Advancing the practice market settles due fills. On Recovery, **Close session and settle** releases the last deliveries and closes the synthetic order ticket. Crypto spot and pre-migration fills settle immediately. This schedule is a simulated rule for the four-session exercise.

Authenticated catalog search is available at `GET /api/instruments?q=&class=&cursor=`. It returns up to 50 identities, source metadata, a request ID, and the next cursor. The ticker and issuer name filters match prefixes. Catalog identities do not receive synthetic or historical quotes automatically.

Authenticated `GET /api/market/AAPL/candles?tf=1D` returns synthetic daily OHLC prices in USD cents and the simulated as-of date. It only returns bars through the current scenario stage. To check the database, run `python -m flask --app finos reconcile` with the virtual environment’s Python.

For USD cash dividends, run `python -m flask --app finos import-dividends --help` with the virtual environment. Supply licensed CSV rows with `symbol,venue,asset_class,record_date,pay_date,dividend` and use `--unadjusted` only for matching prices that exclude dividend adjustments. Create a new workspace after importing. The simulator credits gross income using shares held after record-date fills, on the first visible workspace session on or after the pay date. Payments are credited after next-open order execution. This educational record-date model omits broker settlement, ex-date and withholding rules. The repo bundles no historical dividends.

## Live fills, start over, CI, Docker

- **Live fills:** market orders for non-fund instruments fill at the live tick (the same small deterministic wobble `/api/quotes` shows) instead of the flat session price. Set `FINOS_LIVE_FILLS=0` to fill at the session price. Tests use the session price unless a test turns it on.
- **Start over:** Portfolio > Start over archives the account (history stays in the database) and opens a fresh $10,000 account with the same login. Lesson and practice progress are kept.
- **Slippage:** with live fills on, a market order moves the price against you by 1 basis point per $2,000 of order value (capped at 1%).
- **Accounts:** registration shows a one-time recovery code. Forgot password uses it; Settings changes the password, makes a new code, downloads your data as JSON and deletes the account (archives it).
- **Goals, glossary, certificate:** `/goals/` shows 13 badges computed from your activity; `/learn/glossary` lists every term; `/learn/certificate` unlocks after all lessons are passed.
- **CI:** `.github/workflows/test.yml` runs the Python tests on every push and pull request.
- **Browser smoke test:** with the app running, `node scripts/smoke.js http://127.0.0.1:5000` crawls the main pages at desktop and phone width, checks Advance and the Help drawer, and fails on overflow or console errors. Set `AXE=/path/to/axe.min.js` to add an accessibility scan.
- **Docker:** `docker build -t finos .` then `docker run -p 8000:8000 -v finos-data:/data finos`. It runs one gunicorn worker because the database is SQLite.

## Learn

Start with the [trading handbook](docs/TRADING_HANDBOOK.md) or search **Trading from A to Z** inside Learn. Use **Info** in the sidebar for the current page. Each lesson has a worked example, prediction and explanation. The next step considers your latest check, the average of up to three recent checks and campaign mistakes. Your best quiz score stays separate. The analyst desk at `/learn/desk` tests seven terminal research skills using fictional cases. FinOS offers practice and does not provide a Bloomberg qualification.

To regenerate the handbook after updating course material, run `python -m scripts.export_handbook`.

Choose **Learn → Hands-on exercises → Personal practice** for the private spot journal, flashcards, chart exercise, stress test and five-question exam. For a populated example, choose **Explore a fresh demo account** on the sign-in page. Demo records remain in the local database after sign-out. See the [demo, diagrams and viva notes](docs/PERSONAL_PRACTICE.md).

Ask the tutor “Help me learn about mutual funds” or open **Learn → Interactive tutor lessons**. Answer one question at a time and review the explanation before continuing. Built-in topics work offline. For a new finance topic, FinOS requests a three-step practice lesson from the configured model, saves it in your local account and grades answers locally. You can resume or repeat it without another model request. Check generated examples independently. Only the graded quizzes for built-in lessons count toward the certificate.

**Learn** organizes 23 lessons into Investment foundations, Trading and execution, and Derivatives and research. Each lesson ends with a quiz. FinOS saves your best score and marks 70% or higher as passing.

Use **Flashcards** to recall glossary definitions or **Practice scenarios** to get feedback on a trading decision. The **Guided trading lab** asks you to choose an order, predict when it will fill and settle, and compare those predictions with a simulated receipt. **Company comparison** asks you to calculate free cash flow and valuation for two fictional companies, then decide what to investigate next.

In the **Portfolio challenge**, allocate a hypothetical $10,000, compare the downturn with a 60/40 benchmark, then test how rebalancing affects the recovery. These exercises use separate virtual balances. **Learning progress** shows your quiz total and saved practice attempts, including demonstrated skills and completed recovery rounds.

**Market event simulator** compares asset responses to a fictional rate hike or earnings miss. **Decision replay** shows the effect of holding versus selling on the same price path. **Spaced review** schedules questions you missed from quizzes or practice scenarios. **Classroom assignment** gives each learner the same rate-hike case and saves their reasoning, reflection and a reproducible calculation snapshot for JSON export.

Open a simulated spot receipt to see **Trade autopsy**, covering accepted orders when submission data exists, fee and cash movement, settlement, realized results, and linked journal notes.

### Optional AI tutor

Choose **Teach this page** in a signed-in workspace to open a short explanation in place. With a configured model this sends a compact authored page brief. Otherwise FinOS identifies the response as offline notes. Switch between Adaptive, First steps, Step by step and Analyst. Adaptive starts simply, supports review after mistakes and adds stress tests for secure topics.

Use **Explain it in my own words** to send a short explanation for coaching. The tutor can point out a misconception and ask you to apply the idea to a different example. This does not change your grade or place an order.

Use **Check my understanding** to try a local question. Its result updates the recent practice recommendation and missed questions join spaced review. Course grades remain separate. **Explain my answer** on quizzes and the analyst desk sends only the selected exercise and reasoning. **Explain my prediction** in order practice uses the simulator’s calculated fill and settlement. Personal selections are included only when sharing and personalization are enabled. Reading and grading need no model calls.

FinOS has no daily or per-minute tutor quota. Provider pricing and rate limits apply. Each answer has bounded tool steps, context size and timeouts to stop runaway requests. See Tutor controls → Model usage for reported token counts.

Open **Tutor → Tutor controls** at `/agent` for local demonstrations, walkthroughs, memory and trading permissions. Try “Show me how a stop-loss order works” or “How do I use historical replay?” These work without an API key. Historical replay needs imported daily prices. The separate next-open demonstration uses bundled observations.

For open-ended questions, add a compatible model in **Settings → AI tutor**. Per-account keys are encrypted. Back up the generated `.finos-vault` file separately from the SQLite database, or provision `FINOS_VAULT_KEY` before saving keys. Old database copies may still contain plaintext. Rotate any previously exposed credentials. See the [agent architecture and verification notes](docs/AGENT.md).

Open **Learn → AI tutor** for a lesson question. On a portfolio challenge or synthetic receipt, choose **Explain with AI**. For trade reviews and actions, use the **Tutor** dock. See [commands and data access](#ask-the-tutor-to-review-or-act).

**OpenAI:** Set `FINOS_OPENAI_API_KEY` in the environment that starts Flask. The default model is `gpt-4.1-mini`. Set `FINOS_OPENAI_MODEL` to use another model that supports the Responses API.

**DeepSeek Flash** uses the base URL `https://api.deepseek.com` and the model ID `deepseek-flash`. [DeepSeek documents](https://api-docs.deepseek.com/) that `deepseek-v4-flash` now routes to the current Flash model. Use a DeepSeek API key in Settings. The optional `/v1` prefix and a full chat-completions URL are accepted. A blank base URL selects OpenAI, so always supply the provider URL. Model access depends on your account.

**Another hosted provider:** Set `FINOS_TUTOR_BASE_URL` to the provider’s HTTPS OpenAI-compatible API base URL, `FINOS_TUTOR_MODEL` to its model ID, and `FINOS_TUTOR_API_KEY` to that provider’s key. For example, the base URL for OpenRouter is `https://openrouter.ai/api/v1`. FinOS appends `/chat/completions` and sends the key as a bearer token. Use the provider’s compatible endpoint or a gateway that provides this API. On Bash, to enter a key without echoing it or recording it in command history:

```sh
read -rsp 'Provider API key: ' FINOS_TUTOR_API_KEY
echo
export FINOS_TUTOR_API_KEY
```

**Local Ollama:** Start Ollama and make a model available, for example with `ollama pull llama3.2`. Then start FinOS with:

```sh
env -u FINOS_TUTOR_API_KEY \
  FINOS_TUTOR_BASE_URL=http://127.0.0.1:11434/v1 \
  FINOS_TUTOR_MODEL=llama3.2 \
  .venv/bin/python -m flask --app finos run
```

For LM Studio or another OpenAI-compatible server, use its API base URL and model ID. The endpoint must be reachable from the machine or container running Flask. HTTP is supported on loopback. Other servers require HTTPS. A custom base URL uses only `FINOS_TUTOR_API_KEY`, if set, and never reuses `FINOS_OPENAI_API_KEY`.

Restart FinOS after changing the configuration. Hosted calls can incur charges. The configuration is shared by signed-in users of that FinOS server. Lessons, quizzes, simulations, and built-in feedback work without a model configured.

### Attach files to a question

Use the paperclip in the tutor drawer, a walkthrough or Learn → AI tutor. You can also drop files onto the composer or paste a screenshot. Press Enter to send in the drawer and Shift+Enter for a new line. Remove an attachment with its × button before sending.

Attach up to three files totaling 4 MB. FinOS accepts UTF-8 text, Markdown, CSV, TSV, JSON, DOCX, XLSX, text PDFs up to 60 pages, and PNG or JPEG images up to 12 megapixels. Extracted text is limited to 24,000 characters per request. Spreadsheets use stored values and never run formulas. For scans, attach a page image and use a vision-capable model.

Files are analyzed for the current question only. The configured provider receives extracted content or resized images. FinOS does not save uploads in the learning database or enable trading tools for file questions. Keep private data out of uploads, especially screenshots. Provider retention policies still apply.

### Ask the tutor to review or act

Under **Settings → AI tutor**, save the provider, then select **Test saved connection**. This makes several synthetic requests without learner records. A successful completion verifies access to the configured endpoint and model. The check reports whether JSON worked and whether the model called a harmless test function and used its result. An unverified capability means the check did not demonstrate it. Hosted requests can cost money. Saving a key in Settings takes effect immediately. Restart the app after changing environment variables.

Try “What went wrong in my last trade? Compare my journal plan and the effect of fees.” The dock selects relevant records and can request additional pages of evidence using scoped read tools. Replay uses its simulated date. Model training data may still include later events.

| Example in the tutor dock | What you can review |
| --- | --- |
| Buy 1 AAPL | Synthetic market buy, estimated amount and fee |
| Sell 0.5 AAPL at 210 | Synthetic sell limit for owned units |
| Paper buy 1 AAPL at 180 | Sourced paper order with a USD limit |
| Cancel order 3 | Open synthetic order number 3 |
| Cancel paper order 3 | Open sourced paper order number 3 |
| Watch AAPL or Unwatch AAPL | Add or remove a watchlist entry |
| Advance market | Move to the next synthetic session, including any resulting fills |
| Undo advance | Reverse an eligible quiet session advance |
| Deposit $500 or Withdraw $100 | Add or withdraw practice cash |
| Alert AAPL above 250 | Set a synthetic price alert |
| Clear watchlist or Clear alerts | Remove the selected collection after review |
| Clear memory | Clear tutor patterns, objective and activity tracking |
| Reset wallet | Archive the wallet and restart with course progress |
| Reset everything | Start a new practice account with a fresh $10,000 and no study history |
| Delegate buy 1 AAPL | Immediate synthetic market buy within an active grant |

The exact commands above for trades, cancellations, watchlists and session changes run through a local parser. Natural-language requests use the configured model. **Confirm virtual action** submits a signed proposal that expires after two minutes. Quantities, ownership, market state, and balances are checked by FinOS. Synthetic market orders reject price moves more than 2% against the displayed reference. Limit orders may stay open. Filled trades cannot be erased. A sale to close an existing position is a new transaction with its own costs.

**Direct tutor control** starts enabled and stays enabled until stopped under **Tutor controls**. The dock immediately submits supported orders, alerts, cancellations, funding, watchlist and market session actions, including actions requested through the model. This permission operates independently of the narrower trading grant. Stop it from Tutor controls. Models can misunderstand you. A reset always requires typing `RESET` and clicking **Confirm reset**. Reset archives prior records and preserves your login, recovery, tutor connection and privacy choices. It does not purge historical data.

Try “Can you help me buy a stock?” and reply with a company or ticker and a quantity. For other operations, start a request with “Control” to make the model’s FinOS tool available. A model supporting native tools can request a registered action, offer a destination or prepare a form on the current page. Choose **Fill and review** and submit the form yourself. Credential and administrative forms are excluded.

For narrower trading permissions, stop direct control first and use a limited grant. Under **Tutor controls**, choose Stock or ETF, cumulative USD limit, operation count and minutes. Sales and cancellations require separate checkboxes. Type `delegate buy 1 AAPL` to execute without another confirmation. **Revoke access** stops future executions. Review the receipt under Recent tasks. Other forms remain under your control.

**Privacy.** The configured model receives your question and selected context. Personal evidence sharing, personalization, practice tracking, memory and proactive suggestions have separate controls. For form requests the dock can send editable field names. Current field values, raw page text and hidden form controls stay out of model context. With memory on, up to three short exchanges remain in the tab. Follow-ups may include the last pair. Optional automatic coaching sends a trade summary when sharing and personalization are enabled. Never type credentials into chat, objectives or journals. Clearing learning memory preserves financial records, course results and execution receipts.

You can ask general finance and coursework questions without selecting a lesson. For example, ask “How do I calculate the weighted average cost of capital?” or “How does refinancing change total interest?” Models with tool support can retrieve saved replay orders, dividends, Monte Carlo summaries, backtests, campaign results, options, alerts, settlements, assignment reflections and journal entries. Ask for trade totals by symbol, mode and UTC date range. Realized results include fees and remain grouped by currency.

## Market discovery

Use **Company market** to filter by India, United States or International (other countries). The main simulator uses practice tickers and fictional USD prices. Use the India lab for INR exercises. Company labels do not imply live exchange listings.

In **Markets**, save instruments to your **Watchlist** and reorder them with the move controls. The full market list can sort by gains or losses since the preceding synthetic stage.

Choose **Limit** in the synthetic order ticket to set a maximum buy or minimum sell price. A limit that crosses the displayed synthetic quote executes immediately at that quote. Otherwise, a buy reserves the limit value plus estimated fees, and a sell reserves settled units. Each scenario advance checks the new quote. From **Orders**, filter market fills and resting orders by status, cancel an open order, or amend a plain limit’s quantity and price. An amendment replaces the order and resets its queue priority.

A **stop-market** order can fill at a different price when a later synthetic stage reaches its stop. Buy stops reserve the estimated cost at the stop price and expire if the triggered quote is unaffordable after fees and other reservations. A **stop-limit** order activates at the stop and waits for its limit or better. Open stage-quote orders expire when the scenario closes.

Choose **Trade with synthetic market depth** from an instrument’s ticket for the three-level order book. Quotes start one spread increment from the stage mark and widen by that increment at deeper levels. The increment is 0.25% of the mark rounded up to a cent, with a one-cent minimum. Liquidity is finite and tracked per account, instrument, side, and stage. Orders take the best price first, charge fees per fill, and can move across levels. **IOC** fills the available portion and cancels the remainder. **FOK** prechecks both liquidity and buying power or sellable units, then fills the whole quantity or consumes nothing. The original stage-quote order ticket remains separate from depth orders.

## Chart indicators

Trade and replay charts offer optional SMA, EMA, WMA and Bollinger overlays. Expand **Indicator values and warm-up** for the recorded-date values, including RSI, ATR, MACD, ROC, stochastic, OBV and MFI. Values use only bars already visible at the workspace clock. Replay seeds indicators with up to 500 visible bars and renders the most recent 120. Synthetic bars have no sourced volume, so the volume-dependent values are blank.

The indicators use closes unless stated otherwise. SMA and WMA use 10 bars, with WMA weights rising from 1 to 10. EMA seeds from a 10-bar mean and smooths with 2/11. Bollinger Bands use that 10-bar SMA plus and minus twice the population standard deviation. RSI uses 14 changes with Wilder smoothing, and ATR uses a 14-bar Wilder-smoothed true range. MACD is EMA(12) minus EMA(26), with a 9-bar EMA signal and their difference as the histogram. ROC compares with the close 10 bars earlier. Stochastic %K locates the close within the 14-bar high-low range. OBV adds or subtracts volume according to the close’s direction. MFI compares the positive and negative typical-price volume flows over 14 changes. Price indicators display in USD, OBV in volume units and ROC in percent. Warm-up and missing volume appear as dashes. RSI and MFI show 50 when both directions are zero.

## Real-world learning, paper trading and labs

FinOS now connects the market data engine directly to education and practice. The synthetic simulator remains a separate mode; historical replay and real-market paper trading are labeled separately everywhere.

- **Real-data lessons** at `/real-labs/lessons` (also linked from relevant lessons): market cap, volatility, inflation, compound returns, valuation/DCF, dividends, FX, corrections, diversification, bonds, Indian mutual funds/SIP and news literacy, each with interactive inputs, charts, source metadata, assumptions and limitations.
- **Real-market paper trading** at `/real-trading`: virtual multi-currency wallets, market/limit/stop-loss/stop-limit orders, sourced crypto order-book fills, disclosed fee/spread/slippage assumptions, stale quote rejection, detailed simulated receipts and account isolation. No real brokerage connection exists.
- **Historical replay scenarios** at `/real-labs/scenarios` (linked from Replay): 2008 crisis, 2020 crash, crypto cycles, 2022 tightening, Indian correction proxy, earnings/split event and euro proxy. Scenarios unlock only when sufficient imported licensed bars cover their range. Replay detail shows a visible-data buy-and-hold benchmark and only events dated up to the simulated clock.
- **Real-data strategy lab** at `/real-labs/strategies`: MA crossover, RSI, MACD, Bollinger Bands, momentum, mean reversion, DCA, grid, rebalancing, buy-and-hold and user rules with training/holdout metrics including CAGR, volatility, Sharpe, Sortino, drawdown, win rate, profit factor, costs and benchmark-relative return.
- **Macro and fundamental labs** at `/real-labs/macro` and `/real-labs/fundamentals`: FRED/World Bank/Treasury observations plus clearly hypothetical scenario assumptions; company statement analysis, ratio comparisons and DCF sensitivity using Twelve Data/Finnhub/Yahoo/SEC data.
- **Portfolio lab** at `/real-labs/portfolio`: multi-asset allocations, correlation, risk contribution, rebalancing, benchmark comparison, hypothetical stress shocks and seeded Monte Carlo projections.
- **Dynamic exercises** at `/real-labs/exercises`: frozen, reproducible exercises generated from real observations with deterministic answers, owner isolation and competency tracking. **India lab** at `/real-labs/india`: NSE/BSE symbols, MFAPI NAV/SIP in INR, FX conversion and session-hour education.
- **AI tutor read-only tools**: quotes, history, financials, comparisons, macro series, news, portfolio risk, saved backtests and read-only exercise generation, plus account-scoped activity history and fill reviews. User-confirmed actions use separate app handlers.

See [docs/REAL_WORLD_LEARNING.md](docs/REAL_WORLD_LEARNING.md) for modes, assumptions, data validation, quota controls and limitations.

## Tests

Run with the virtual environment’s Python:

```sh
python -m unittest discover -s tests -v
```

## Configuration

The development server is for local use. Set a long random `FINOS_SECRET_KEY` in the environment to keep sessions valid across restarts. By default, each process uses a random key. Configure `FINOS_HTTPS=1` when serving over HTTPS to mark the session cookie Secure. Public deployment would also require a production WSGI server and rate limiting for authentication.

### Real and delayed market data

FinOS includes a separate multi-provider market data engine for research. Synthetic practice prices remain the default simulation mode and real/synthetic data is never silently mixed. Keyed providers are optional and read credentials only from backend environment variables: `FINOS_TWELVEDATA_API_KEY`, `FINOS_FINNHUB_API_KEY` and `FINOS_FRED_API_KEY` (`.env.example` lists aliases and optional settings without real values). Keyless adapters cover Yahoo Finance via `yfinance`, Binance public API and public historical datasets, Kraken, Coinbase Exchange, Frankfurter exchange rates, SEC EDGAR, World Bank, US Treasury Fiscal Data, DeFiLlama, Alternative.me Fear & Greed and MFAPI for Indian mutual funds. See [docs/MARKET_DATA.md](docs/MARKET_DATA.md).

Open **Market data** (`/market-data/`) or use authenticated `/api/market-data/...` endpoints for quotes, OHLCV history, financial statements, news, dividends, splits, crypto order books and macro series. Every response includes provider, source, fetched timestamp, as-of time, currency, real-time/delayed status, adjusted status, attribution and license metadata. Provider connection status, capabilities, quota, last success and errors are at `/market-data/providers`; health persists in migration 49.

Provider daily history can be imported for replay and backtests with provenance and no look-ahead beyond `--retrieved-on`:

```sh
python -m flask --app finos fetch-history AAPL --venue XNAS --asset-class equity \
  --start 2024-01-02 --end 2024-03-01 --retrieved-on 2024-03-01
```

Use unadjusted bars (`adjusted=False`, the default) with dividend replay; use adjusted bars for price-return backtests. Currency conversion uses rates dated on or before each bar. See the market data guide for caching, rate limits, retries, fallbacks and licensing notes.

### Historical Strategy Lab

Open **Labs** after importing licensed USD daily bars. Select the instrument,
dates, and fast and slow SMA periods. FinOS assigns the first 70% of dates
to training and the remainder to holdout. Both start with USD 100,000 in
virtual cash. Holdout indicators can warm up on training closes. The last
training close can signal at the first holdout open.

A signal can fill only at the next recorded open, up to 1% of preceding
reported volume. Modeled costs are a 5 bp half-spread, 5 bp slippage, and
10 bp commission. The benchmark holds whole shares without costs. Open
positions are marked to close, and win rate and profit factor use realized
sell fills. No account or replay cash changes. Reports retain the source
batch IDs and are visible only to their owner. Runs are limited to 1,000
bars. The SMA strategy uses long-only whole shares, with no dividends,
splits, or intraday fills in this model.

### Financial calculators

In **Labs**, open **Financial calculators** to explore investment growth,
monthly SIP, CAGR, inflation, position size, margin, short P&L, brokerage,
dividends, allocation, option expiry payoff, and annual-coupon bond yield.
Each calculator explains its assumptions, checks inputs server-side, and
reports results without placing orders or saving the supplied inputs.
The XIRR calculator accepts up to 100 dated cash flows, nets amounts on the
same day, and requires exactly one sign change. It uses actual days over
365. [XIRR formula](https://support.microsoft.com/en-us/excel/functions/xirr-function)

European option pricing and implied volatility use Black–Scholes–Merton
with constant parameters and a continuous dividend yield. Greeks are
unavailable at expiry or zero volatility. The implied-volatility solver
requires a premium strictly inside model bounds and caps volatility at
500% per year. [Option pricing and Greeks](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html)

### Seeded Monte Carlo

In **Labs**, open **Run a Monte Carlo simulation** to compare 100–1,000
paths over 1–120 months. Enter a starting USD balance, annual expected
return, annual volatility and seed. The model compounds independent
lognormal monthly returns with constant parameters. The report charts
the median and 10th–90th percentile band and counts paths that finish
with less than their starting balance. Repeat the inputs and seed in the
same runtime to reproduce a run. Saved inputs and results are private to
the signed-in account. The model excludes flows, costs and taxes and
illustrates assumptions rather than predicting market returns.

To compare SMA settings, select **Compare nearby windows on training data**
in the backtest form. FinOS tests up to 25 pairs within two periods of the
entered windows. Candidates use a shared warm-up and rank by ending
training equity, then by lower drawdown and shorter windows. Only the
selected pair is evaluated on the holdout dates. The report saves the
candidate scores. Choosing parameters from historical results can overfit
even when a separate holdout is used.

In **Build a strategy**, set separate entry and exit comparisons on RSI,
rate of change, or the distance from a moving average. Thresholds are
whole numbers. Use a cash allocation percentage per entry and optionally
a close-based loss threshold relative to the position cost including fees.
Exit wins when both conditions match. A triggered stop stays active until
the position is closed, subject to the next-open fill and volume rules.
Open gaps can cause losses beyond the stop threshold. Reports save the
actual rules and retain the same chronological training/holdout split.

Use **Backtest dollar-cost averaging** in Labs to schedule a fixed-dollar
budget per purchase and an interval measured in recorded sessions. Each
segment starts with its own cash and schedule. Purchases occur at the
next recorded open after each scheduled close, and any unspent budget
stays in cash. Missed purchases do not accumulate. The comparison uses
the same initial capital for buy and hold, with no subsequent deposits.

Use **Backtest a price grid** in Labs to set lower and upper prices,
2–20 intervals, and a cash budget per interval. A downward close crossing
can buy at or below a level after modeled spread and slippage. An upward
close crossing can sell that interval’s position at or above the next
level. Signals apply to the next recorded open only. Intervals crossed
on the same date share the previous session’s volume cap in crossing
order. Unfilled amounts require a new crossing, and the model uses no
intraday price path or short positions.

Use **Backtest portfolio rebalancing** when two imported USD instruments
share at least six recorded sessions. Set the first instrument’s target
weight and rebalance interval. The second gets the remaining weight.
The model sizes whole-share orders from prior shared closes and tries
sells before buys at the next shared open. Cash, liquidity and execution
costs can keep the holdings from reaching the target. Cash proceeds are
available within the simulated rebalance. The benchmark buys the same
target mix at the first shared open and holds without modeled costs.
Training and holdout start independently.

In **Backtest a simulated copy strategy**, choose a local trader
profile with published SMA windows and entry allocation. The follower
tries to match the leader’s most recently observed share count at the
next recorded open. Both use separate virtual balances and separate
modeled costs and volume limits. The follower caps new buys using the
entered fraction of its previous closing equity and available cash.
Market moves can raise exposure after purchase. Reports save leader
fills and compare both returns within each segment. No live trader
accounts or external data feeds are used.

### Trading journal

Open **Trading journal** from Portfolio to record your thesis, intended
risk, exit plan, notes, and post-trade review. Tags let you filter your
entries. Open **Add a journal entry** on a simulated spot fill receipt to
link that fill. Entries are private to the signed-in account and can be
edited or deleted without changing a fill or the cash ledger. Historical
replay fill links are outside this journal workflow.

### Portfolio reports

From Portfolio, open **Reports** to see synthetic spot fill counts, fill
fees, FIFO realized P&L, and posted wallet cash. Download fills, the
balanced cash ledger, or realized gains by FIFO lot as separate CSVs.
Exports contain the signed-in account’s records in UTC, with amounts in
integer cents and quantities in milliunits. Posted wallet cash includes
any proceeds awaiting settlement. The FIFO export reports simulated gains
before any tax calculation.

In a historical replay workspace or checkpoint, open **Replay report**
to see equity, change from starting cash, fees, FIFO gains, dividend
income, and pending settlement. The orders, cash ledger, and realized
gains CSVs belong to that workspace. Orders use simulated session dates,
cash entries include actual booking times in UTC, and dividends appear
as separate balanced cash entries.

The spot **Practice session summary** shows the first and latest
recorded equity, the session state, and unsettled sale proceeds.
Accounts created before equity snapshots use their first recorded
baseline. The **Tax exercise** applies your hypothetical rates to
positive net realized gains within each holding-period group, using
UTC trade booking dates and optional sale-date filters. It uses
simulated USD FIFO lots and no actual jurisdiction’s tax schedule.

### Sign-in throttling

In a five-minute window, FinOS accepts up to 5 sign-in attempts for a
username and client address pair, 25 per client address, and 30 for a
username across client addresses. Attempts count whether they succeed or
fail. Blocked requests receive HTTP 429 with a Retry-After header before
password verification. SQLite stores keyed digests and counters, not
raw client addresses or submitted usernames. Expired buckets are
removed on later sign-in attempts. Client identity uses the address
provided by the server, so untrusted forwarded headers do not affect
these limits. A deployment behind a proxy must configure trusted
client-address forwarding explicitly before relying on per-client limits.

### Database backup and recovery

From the repository directory in PowerShell, with the environment already
set up by the launcher, run:

```powershell
.\.venv\Scripts\python.exe -m flask --app finos backup-db .\finos-backup.sqlite3
.\.venv\Scripts\python.exe -m flask --app finos restore-db .\finos-backup.sqlite3 .\finos-restored.sqlite3
$env:FINOS_DATABASE = (Resolve-Path .\finos-restored.sqlite3).Path
.\run.cmd
```

Use an existing destination folder on a filesystem that supports hard
links, such as NTFS. The backup reads committed SQLite data while the
local server runs. Both commands verify database integrity, foreign
keys, the current FinOS schema version, and the simulated ledger before
publishing a new file. Restore with the FinOS version that wrote the
backup, then update normally to apply newer migrations. Existing database
files are preserved. Backup files contain private account data, including
password hashes, so store them with the same access controls as the
original database. Clear the override with
`Remove-Item Env:FINOS_DATABASE` to return to the default database.

### Admin dataset imports

To grant an existing local account access, run
`python -m flask --app finos set-admin USERNAME` from the FinOS
environment. Use `--revoke` to remove access immediately. Open **Admin**
after signing in. Preview a local identity, historical OHLCV, or
cash-dividend CSV up to 2 MB, then reselect the same file to commit
within 15 minutes. The preview binds the dataset, source metadata, file
contents, and operator. The dashboard displays actual coverage and
recent audit events. Dashboard imports and local role changes are
audited. CLI dataset imports remain available separately.

The Admin dashboard and local import commands also accept UTF-8 JSON.
Use an array of objects whose keys exactly match the corresponding CSV
headers. Prices, dividend amounts and volume may be JSON numbers or
strings that meet the usual precision rules. FinOS checks duplicate
keys, applies the same financial validation as CSV, and hashes the
original file bytes. Committed CLI imports appear in the Admin audit
log under Local CLI. Dry runs and duplicate imports leave the audit log
unchanged. Confirm that historical prices are unadjusted before importing
matching cash dividends.

In **Admin → Historical price batches**, open **Review rollback** to
remove a batch’s price rows. FinOS blocks removal when a replay
workspace or checkpoint depends on the batch. For an eligible batch,
the audit log and archived source metadata retain the original batch
identity. Saved backtest reports remain readable, and reimporting a
removed file creates a new batch ID. This workflow applies to daily
price imports.

In **Admin → Dividend batches**, review and roll back an unused cash
dividend import. FinOS preserves the batch’s source metadata and audit
record, and blocks rollback when a replay workspace can read its events
or a payment references them. Reimporting a rolled-back dataset assigns
new event IDs beyond earlier workspace cutoffs.

## Frontend

FinOS renders its pages with Flask and Jinja. The workspace uses CSS transitions and native browser controls. Its pricing charts and indicative quotes use JavaScript, and financial amounts appear at their calculated values from the first render. Users can pause visual motion in the workspace. The interface also follows the system’s reduced-motion preference.

The repository retains the earlier React island source under `frontend/src`. To rebuild that bundle independently, run `cd frontend && npm ci && npm run build`.

## Trading campaign

Open **Learn → Trading campaign**. Complete five missions, revisit mistakes with My mentor and answer a new daily question at midnight UTC. See [the campaign guide](docs/CAMPAIGN.md) for data sources, exercise rules and simulation limits. The free local exercises work without configuring an AI provider.

## Daily practice and assessment

Open **Learn → Practice plan and final assessment**. The plan prioritizes weak lessons, introduces unseen topics and tracks the three most recent checks per subject. Each UTC day includes one recommended lesson question, one compound-interest calculation and one decision-making scenario. The 23-question final assessment draws one question from each existing lesson. Review explanations, revisit missed material and compare recent reports. This practice score does not change course certificate rules.

**Market crash lab** starts a separate four-year hypothetical portfolio. Set opening capital, initial exposure, the first decline and annual inflation. Change the allocation, hold to the end or undo a year. Reopen one of the last ten scenarios from the practice plan. The lab compares purchasing power with the starting allocation held throughout. No trades are placed in the main wallet.

**Tutor controls → Model usage and diagnostics** shows the last 30 days of tasks grouped by endpoint hostname and model. Enter your provider's blended rate in USD per million tokens to estimate the cost of reported usage. Missing token counts are flagged. Settings also offers a lower-effects mode for slower computers. Charts support Home, End and the arrow keys.

Run `python -m flask --app finos verify-recovery` to verify a disposable backup and restore without overwriting your database. Set `FINOS_VERIFY_RECOVERY=1` to perform that rehearsal automatically at startup. This needs temporary space for two database copies and does not replace a persistent backup.

### Analyst lab

Open **Learn → Analyst lab** to change the inputs of a fictional shop, compare a no-growth discounted cash flow model with a peer P/E, and see the effect of a rate shock. Test your current simulated spot holdings against selected S&P 500 declines and compare fixed weights across uneven historical intervals. The returns exclude costs and dividends. For execution practice, follow the links to Replay, Labs and synthetic market depth.

**Final practical** checks six calculations locally. Generating a new case replaces the current one. The optional provider receives numerical constraints and a focus topic. Invalid or unavailable output produces a clearly labeled local exercise. The learner keeps the latest report and ten recent scores. My roadmap uses up to 20 matched spot exits and the latest skill gaps. Tutor memory follows the learner's activity and retention settings. See **Tutor controls → Model usage** for provider-reported tokens and estimated cost. HTTP 502 and 503 responses to an initial model request can trigger one retry within the existing task budget. Tool execution and ambiguous timeouts are never retried by this mechanism.

### Local recovery and browser checks

Launching through `run.cmd` or `python launch.py` saves a verified snapshot on the first launch of the day in a private directory beside the database, normally `instance/finos.sqlite3.snapshots/`. The latest seven startup dates are retained. The first snapshot precedes that day's work. Use the manual backup command above before important changes. Protect snapshots like the original database and keep the vault key private. A separate Flask CLI launch does not trigger a daily snapshot.

To recover, stop FinOS. With the matching FinOS schema version, run `python -m flask --app finos restore-db instance/finos.sqlite3.snapshots/YYYY-MM-DD.sqlite3 instance/recovered.sqlite3` using an actual snapshot date. If the active database prevents Flask startup, point FINOS_DATABASE at a new temporary database first. Set FINOS_DATABASE to the recovered file before restarting. Check your holdings and journal before retiring any files.

Developers with Chromium and Playwright can run `python -m scripts.school_browser` and `python -m scripts.audit_learning /path/to/axe.min.js` with a trusted local axe-core distribution. The second script prints automated accessibility findings, checks desktop overflow and samples JavaScript heap usage across repeated navigation. For a populated wallet use `python -m scripts.stress_practice`.

### Guided learning and research

Open **Learn → Course & research** for a 23-lesson sequence, FY2024 Apple and Microsoft statement extracts, fictional accounting investigations and an integrated final. Review due questions from Overview. The course uses published historical figures and runs without external AI. Research memos are ungraded and saved locally. Only the optional memo review sends the selected saved note and its company figures to the configured model. A wrong calculation or missed accounting check keeps the final closed until corrected.

Enable **Learn → Reading & voice → Beginner navigation** for a smaller menu. Search with **/** to reach any tool or look up a company, term or lesson. On Overview use **Customize layout** to select cards, restore defaults or reorder cards with Alt and the arrow keys. In **Mistake detective** compare your last sale with the same lots held to the current simulated stage.

Ask the tutor for a hint or say “I'm confused” to change the teaching approach. A second missed tutor check offers a practical exercise. Local arithmetic checks cover simple standalone equations. Recorded spot details provide an independent reference on relevant reviews. These checks cannot validate every statement a model generates. For maintenance open **Learn → Workshop → System** or search for Database health.

See the [engineering supplement](docs/ENGINEERING.md) and [printable submission booklet](docs/submission/FinOS_Engineering.pdf) for requirements, five design diagrams, test procedures, the demonstration script and viva preparation.

### Revision and market simulations

**Learn → Learning progress** shows a 23-topic skill map, a rolling seven-day schedule, final and research scores, a print view and a CSV export. The plan prioritizes missed final topics and recent weak checks. Review counts use UTC. CSV exports exclude free text, provider settings and trading records.

**Learn → Course & research** gives local feedback after you save each assignment. To request optional feedback on one memo, use its named AI button. This requires personalization and sharing. Ordinary page explanations omit both memos. Save revisions before requesting another review.

**Markets → Exchange day** starts a separate fictional account with ₹10,000 and 40 shares. Buy or sell across four price levels with an optional limit. Available depth is consumed in order and replenished at the next event. Results and inflation releases, a rate decision, a halt, a rights issue, a split, a merger, an acquisition and an exit payment all occur on an accelerated timeline. This deterministic exercise uses immediate settlement and no charges. The last 30 actions are visible. The main portfolio never changes.

**Markets → India dealing desk** includes an October 2024 classroom case for T+1 settlement and eligible listed-equity capital gains. October 2 and November 1 are excluded along with weekends. The separate circuit-breaker calculator covers the first 10%, 15% or 20% index trigger during regular hours. These are limited historical assumptions for teaching, not a current exchange calendar or tax advice.

**Markets → Strategy research** uses the four stocks in the bundled 2015 dataset. Each of four tests chooses one of six moving averages on the previous 90 training returns. The first execution price and all 30 test returns are unseen during selection. Each window starts and ends in cash, with entry and exit costs for both the rule and benchmark. Repeated underperformance is a warning, not statistical proof of overfitting. The separate in-sample frontier compares 286 long-only allocations in 10% increments and assumes costless daily rebalancing. Changing the risk-free rate changes Sharpe ratios. It does not change the underlying returns.


### Progressive learning, tutor policy and market data accuracy (migration 58)

New accounts begin with the foundation experience only (roadmap, lessons, glossary, basic tutor, basic wallet overview and settings). inos/progression.py is the centralized capability registry and server-side entitlement service. Features unlock from completed lessons, capability assessments (80% default, configurable with FINOS_MASTERY_THRESHOLD), essential risk questions and isolated practical exercises. /learn/roadmap shows prerequisites, remaining requirements and placement checks. Existing accounts are migrated from recorded progress and existing restricted positions remain viewable and reducible (legacy_exposure). See [docs/PROGRESSIVE_LEARNING.md](docs/PROGRESSIVE_LEARNING.md) for the full capability-to-prerequisite mapping.

AI tutor responses use one versioned communication policy in inos/tutor_policy.py with deterministic validation, at most one simplification retry and a concise fallback. Natural-language trade review requests resolve trades from explicit ids, the current receipt, conversation context, named companies or the latest fill; typed and button reviews share deterministic 	rade_review.py calculations. Read-only owner-scoped tools are audited in 	utor_tool_calls. See [docs/TUTOR_POLICY.md](docs/TUTOR_POLICY.md).

Instrument identities are curated in inos/instruments.py and persisted in instrument_identities (official names, exchange, currency, country, provider mappings, provenance, verification timestamp and unverified practice identities). Provider symbols are resolved explicitly; unknown identities never receive guessed suffixes. Provider health shows usage, budgets, cache hit rate, freshness and fallback status. See [docs/MARKET_DATA_AUDIT.md](docs/MARKET_DATA_AUDIT.md). Tests in 	ests/test_progression.py, 	ests/test_tutor_review.py and 	ests/test_market_accuracy.py cover the new acceptance criteria.
