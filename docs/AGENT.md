# FinOS tutor architecture and handover

This update extends the Flask tutor for local, single-learner use. Start with the [baseline audit](AGENT_AUDIT.md). All execution uses virtual money. The model requests actions via `tutor_control.py`. The learner authorizes execution.

## Setup and recovery

Install `requirements.txt` and start Flask using the [handover](../HANDOVER.md). On Windows the launcher also checks for `cryptography`. Sign in and open **Tutor → Tutor controls**. No provider is needed for walkthroughs, scripted demonstrations, local review or explicit commands. Open **Settings → AI tutor** for OpenAI Responses or an OpenAI-compatible chat endpoint. HTTP is accepted only for loopback. Leave the key blank for a keyless local endpoint and specify the model ID. Use Test saved connection before relying on model output. Custom providers can have different data policies, capabilities and charges.

Before upgrading, back up SQLite and restrict access to previous copies. Version 53 adds `users.key_protected`, `agent_preferences`, `agent_memory`, `agent_runs` and `agent_grants`. Startup encrypts legacy nonempty keys with Fernet and binds the plaintext to the owner before encryption. Set `FINOS_VAULT_KEY` to a Fernet key before first use or preserve the generated `.finos-vault` beside the database. Back up the key separately. A database-only restore on a new machine needs the matching key or re-entry of provider credentials. Changing the environment key does not re-encrypt existing entries. Protect both files with OS permissions, including Windows ACLs. Encryption cannot protect a compromised host, old backups or previous WAL copies. Rotate exposed credentials.

## Runtime and changed files

| Boundary | Implementation |
|---|---|
| Request routing | `coach.py` handles explicit commands and local answers. `orchestrator.py` classifies questions, selects evidence and projects provider input. `learn.py` avoids the old unconditional snapshot. `ai_context.py` supplies owner-filtered queries. |
| Provider | `tutor.py` owns protocol, redaction, request bounds and fallback. `ai_market_tools.py` declares read schemas. `agent_runtime.py` validates arguments, records run state and enforces scope. `market_data/engine.py` counts adapter attempts during model reads. |
| App integration | `agent.py` registers controls, guides, demo, export, run and cancellation endpoints. `__init__.py`, `db.py`, `account.py`, `vault.py` and `migrations/053_agent.sql` handle startup, storage and credentials. `activity.py`, `labs.py` and `spaced_review.py` feed local memory. |
| Lessons and permissions | `capabilities.py` binds help to the Flask URL map. `demonstrations.py` calls the existing spot, calculator, indicator, historical practice and backtest services. `coach_actions.py` signs learner-reviewed commands. |
| Interface | `templates/agent.html`, `base.html`, `settings.html`, `tutor.html`, feature templates with stable IDs, `static/coach.js` and `static/glass.css`. The browser only fills known editable fields after review and never runs model selectors. |
| Verification and setup | `tests/test_agent.py`, `test_coach_actions.py`, `test_tutor_key.py`, `test_foundation.py`, `scripts/agent_browser.py`, `.env.example`, `.gitignore`, `requirements.txt` and `run.cmd`. Earlier learning, market and UI changes in the working tree predate this audit. |

## Data flow

1. The signed-in dock submits a question, route path, task ID and at most two short preceding turns. The server validates CSRF. It ignores DOM text, hidden fields, legacy targets and query strings. Local guides, greetings and exact commands bypass model execution.
2. The router selects a read scope. A general definition requires no trade retrieval. A trade review uses a selected receipt or the latest fill, fees, realized FIFO result, up to three lots and relevant recorded rejection evidence. An explicit plan question may add a linked journal excerpt. Replay reads only an owned historical workspace at its recorded date, without current market tools. Profile, learning and portfolio questions have distinct projections. Cash-flow-inclusive drawdown is labelled accordingly.
3. The model receives instructions and a compact question or exercise payload. Optional context depends on sharing and personalization. A follow-up may use the last pair of turns. Optional trade hints require separate opt-in. Provider authentication goes in the HTTP header. Secrets and credential-shaped keys are filtered from prompt fields, tool results and returned text. Free-text redaction is best effort. Never type secrets into learning data. The app cannot control retention by the selected provider.
4. Read requests are validated against scoped server schemas. Price history is summarized locally. Cached market adapters retain existing fallback and provenance behavior. Provider failures return an unavailable result. A model rejecting tools can be retried without tools within the request budget. No synthetic price is substituted for missing sourced data.
5. Model text is displayed as text. Only allowlisted page keys and valid instrument links produce navigation. Task records contain status, timing, selected fields, calls, source metadata and usage when supplied. Ordinary prompts, chat replies and raw provider payloads are excluded. Demo transcripts and completed delegated receipts are retained locally.

## Tools, authority and failure semantics

| Operation | Scope |
|---|---|
| `get_quote`, `get_history`, `compare_assets`, `get_financials`, `get_economic_indicator`, `get_news`, `generate_exercise` | Read-only sourced evidence, selected by intent. |
| `review_fill`, `trade_summary`, `activity_history`, `portfolio_risk`, `explain_backtest` | Authenticated owner only. Activity sections are narrowed by question. Initial history is capped at two sections of three records. Further pages use offsets. |
| `finos_control` | Available on action requests outside historical replay. Inspect editable field names and learner routes, propose field values, open a registered destination or request one signed command. |
| Direct control | Optional 30-minute session permission for the browser to submit signed orders, watch changes, cancellations, funding, alerts and session changes immediately. Independent of limited delegation. Resets require typed confirmation and bulk clears require review. |
| Ordinary commands | Signed two-minute review for synthetic market and limit orders, paper limit orders, cancellation, watchlist changes, market advance and eligible quiet undo. Existing handlers recheck ownership and resources. Fills stay in the ledger. |
| Demonstrations | Ten fixed local recipes. Spot recipes use a new in-memory SQLite wallet per execution and discard it on exit. Other recipes use separate in-process data. No session grant is needed. |
| Delegation | A login-bound nonce and database grant authorize an explicit `delegate` command. Stock or ETF only, one category, market orders, cash only, no borrowing. Optional sales and cancellations. Limit USD 1–100,000 including costs, 1–20 operations, 1–60 minutes. A sale also consumes its gross value plus costs. Revocation deletes the grant. |

The task ID is unique. Repeating a delegated task returns the stored status and receipt. A different ID is a new command. Grant validation, balance checks, ledger writes, equity mark, grant debit and completion share one immediate transaction. Cancellation before authorization prevents execution. A committed operation cannot be unwound by Stop. Status updates check for terminal states and no model retry can place an order. Stop is cooperative between operations. An in-flight HTTP request can continue until its timeout. A stale run is marked failed on a later task or controls visit after five minutes. Run lookup and cancellation use the owner's session. Recent tasks shows the most recent 30. Set Flask config `AGENT_DIAGNOSTICS=True` for task IDs and update times.

## Memory and controls

The current task has request-scoped state. The browser stores up to three abbreviated exchanges and a guide cursor in session storage, namespaced per login and preference generation. Navigation events store route-level feature and outcome, never form bodies. Local patterns count repeated lesson or exercise misses, calculator validation failures and selected rejected orders. These are evidence of difficulty, not a diagnosis. The learner can correct a pattern, clear it, export active memory or erase all patterns, objective and navigation history. Erasing disables memory and activity tracking. It preserves course progress, review cards, financial history and task records. Disable personalization to exclude those source records from future personal answers. The 7, 30 or 90 day retention policy prunes inactive patterns and activity on task, control or export access. Guidance after repeated errors is optional and dismissible.

## Coverage

The 30 registered guides cover the crash lab, the final assessment, replay, trading tickets, search, charts and indicators, backtests, calculators, model settings, crypto research, company comparison, macro assumptions, fundamentals, journal, portfolio, receipts, learning paths, tutor controls, options, shorts, funding, chart wall, alerts, analytics, IPOs, reports, goals, glossary, order history and overview. Some guides highlight the page or section and provide instructions. Replay has verified cross-page progress from instrument choice and start date through creation, order entry, pending state, session advance and results. Full replay needs imported daily bars. No bars are required for the bundled Apple example.

Examples include a stop gap, a resting buy limit, a market fill with fees, two-stock allocation, next-open Apple practice, a moving-average holdout test, compounding, position sizing, inflation and RSI. In the stop example a separate USD 10,000 wallet buys one AAPL at 190, sets a sell stop at 199 after a rally to 200 and fills at 170. The wallet ends at 9,979.64 including 0.36 in fees. The sample uses immediate settlement. The historical example uses the Academy next-open engine. Full replay separately applies its own liquidity and settlement rules.

## Budgets

All environment options below use the prefix `FINOS_AGENT_`. Restart after changing them.

| Option | Default and meaning |
|---|---|
| CONTEXT_BYTES, LOCAL_BYTES | 24,000 for Responses, 16,000 for compatible chat and 48,000 for DeepSeek reasoning transcripts. Loopback selects LOCAL_BYTES. Serialized payloads are checked before transport. |
| STEPS, REQUESTS | Four rounds and four model requests, including fallback. |
| TOOLS, DATA_REQUESTS | Six distinct tool calls and five market adapter attempts. Repeated identical calls terminate the loop. |
| RESULT_BYTES, OUTPUT_TOKENS | 6,000 bytes per tool result, 650 output tokens for plain answers or 1,100 for structured answers. DeepSeek gets 8,192 tokens including reasoning. |
| SECONDS | 90 seconds as the model-loop deadline. Slow network operations may finish later. |

## Verification and limits

Run `python -m pytest -q`. For the optional browser check install Playwright and Chromium, then run `python -m scripts.agent_browser`. It starts an ephemeral loopback server and uses a temporary three-session fixture. Tests require no paid provider.

| Scenario | Evidence |
|---|---|
| A and F · Tutorial and cross-page replay | All guide URLs and initial target IDs resolved in Flask. The Chromium script checked the stop-loss transcript, six replay targets, queue, advance, receipt link and dismissal, watching for HTTP and console errors. |
| B · Autonomous simulation | All ten recipes returned backend results. The test compared the learner's cash and stage before and after, and checked that spot orders, trades and positions remained empty. |
| C · Mistake investigation | A recorded buy and sale verified FIFO attribution. A captured provider round trip retrieved an earlier owner-scoped receipt without its journal text. |
| D and J · Minimal context and privacy | The definition test fails if fill lookup or the old account snapshot runs. Capture tests inspect payloads, tool subsets, reported usage, sharing controls and redaction. |
| E · Personalized practice | Two invalid calculator submissions produced a count and representative validation feedback. Correction, export and deletion were checked. Wrong quiz choices use the existing review flow. |
| G · Provider failure | Mock HTTP errors, tool fallback, output validation and budget exhaustion exercise recoverable failure paths. |
| H · Unauthorized actions | Tests cover wrong owner, forged arguments, model-proposed edits, task cancellation, expired grants, category and cancellation flags, owner-bound key migration and rollback. |
| I · Duplicate execution | A repeated delegated task ID returned the original receipt and only one trade existed. Execution has no downstream model dependency. The cancellation test also rejects a late provider answer. |

### Remaining work

- Classification uses English patterns. Ambiguous or combined requests can need rephrasing. Replay, crash scenarios and assessment reports have cross-page walkthroughs. A topic guide is not a complete tutorial for every possible page state. The registry describes routes and coarse prerequisites, without live provider readiness checks for every instrument.
- Memory covers selected structured events. It cannot infer unrecorded intent, diagnose every valid-but-incorrect calculator entry or reconstruct forgotten activity. Tab summaries are shortened excerpts. Closing the tab clears continuity. Historical task receipts have no automated archival policy yet.
- Demonstrations follow fixed recipes. They cannot persist and resume an arbitrary portfolio simulation after a process restart. Delegation uses explicit learner commands, excludes leverage, derivatives and sourced orders and has no background trading loop. Normal signed proposals use existing handler protections, separate from delegated receipts.
- Tests used fixtures and mocked provider responses. Live provider compatibility, rate limits, real cost, long-running model behavior and the Windows launcher require separate verification. This is a local educational implementation. Multi-worker rate limiting, key rotation automation, a formal security review and load testing remain outstanding.

### Recorded verification

The full pytest run passed 351 tests and 42 subtests in 250.49 seconds. Three more agent cases were then added for key migration, grant constraints and successful progressive tool retrieval. The expanded agent module passed all 11 tests in 7.39 seconds. The current collection has 354 distinct tests. The final Playwright run passed in desktop Chromium, including the browser error checks. An earlier fast navigation run reported a Chromium view-transition abort. The dock now closes before guide navigation. Broader navigation stress testing remains open.

### Practice integration in migration 54

The practice plan combines recent topic grades, using the existing best score as fallback before any new checks. Daily calculation and psychology results are tracked separately. The local tutor can clarify a broad review request, recover a prior question category for short follow-ups and calculate a hypothetical downside for each synthetic spot fill. Fixed-fee comparisons do not model changed liquidity. The scenario engine uses integer cents, annual rebalancing on request, a selected decline followed by −8%, +12% and +25%, and annual compounding of inflation. Revision checks reject stale actions from another tab. Undo is limited to the separate simulation and previously supported quiet session advances. Committed fills remain immutable.

The model meter sums provider-reported tokens and shows incomplete reports. A user-entered blended rate applies only to the active hostname and model. This is an estimate. Similar endpoints on different paths or ports at one hostname share a group. Costs from other apps, non-metered calls and provider-specific rates are outside its scope.
