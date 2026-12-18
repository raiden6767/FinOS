# FinOS learning labs

Open **Learn** with a signed-in practice account. Use a sample account for presentations. Financial figures are hypothetical. All client allocations are separate from the trading wallet.

## A guided session

1. Visit **My roadmap** and try the placement questions. In **AI seminar**, leave Suggested topic selected for a weak skill or choose one yourself. With personalization disabled, the default is investment basics. Ask for a simple analogy, then submit your attempt for feedback. Disable everyday examples for a harder prompt on secure topics.
2. In **Money plan**, change an expense and recalculate. Compare the monthly surplus, emergency fund and time to the independence target. The example uses real returns, a fixed monthly loan payment, a static reserve target and illustrative tax assumptions. It cannot model every tax jurisdiction or predict a credit score.
3. In **Deal desk**, increase borrowing and inspect the equity return. Then change the discount rate and compare enterprise values. The five-year buyout assumes unchanged exit multiples, no interim distributions and debt repayment at exit. Download the formula CSV and import with comma separation and formula evaluation to explore the DCF. Only validated numeric assumptions and fixed formulas enter this file.
4. Open **Market desk**. Select a sector, ticker and interval. Scrub both charts with the date control. Resize panels and save a size preset, detach panels in separate tabs or press F8 to focus. Detached tabs are snapshots with independent controls. Session and intraday prices are simulated. External quotes open separately, depend on the provider and may be delayed. Check exchange, currency and symbol.
5. Try **Client challenge** with a cash floor and stock ceiling. Each round compounds the previous balance. One rival invests half the stock cap. The adaptive rival compares earlier arithmetic average returns of stocks and bonds. It uses the full stock cap only if stocks led. Neither uses future returns. The monthly UTC reset keeps up to twelve prior summaries. Presets can run the remaining rounds immediately.
6. In **AI seminar**, try challenging an investment thesis or predicting an outcome. A new case replaces the previous case. The independent exam keeps its answer key on the server until graded. Generated answers can be wrong. The result is practice feedback and does not award certificate credit.
7. Use **Project guide** for a rehearsal checklist, printable progress summary, table relationships, viva prompts and route reference. The signed-in route inventory is also available at `/learn/lab/routes.json`. It describes methods and paths. Individual endpoints enforce their own authentication, authorization and CSRF checks.

## Data and model usage

Only explicit generation in the seminar requests a model. Grading, revealing a case, calculators and strategies work locally. The model receives the task, selected lesson introduction and submitted text. Personalization can add a skill band. Discussion follow-ups may include the last two messages truncated to 700 characters each when memory and personalization are enabled. Seminar exercises and messages persist in the local account until replaced or cleared. **Clear seminar work** retains routing settings. Avoid submitting personal details.

The seminar defaults to the tutor configured in Settings. Its optional local route accepts a keyless OpenAI-compatible server on loopback. Smart mode sends lessons and follow-ups locally and uses the primary provider for structured exercises and debate. Smart and fallback modes can retry temporary primary failures locally. The local route never retries against a hosted service. Other tutor features keep their usual model and action settings. A blended USD rate enables illustrative estimates in chat and the seminar. Actual billing depends on provider rates, input, reasoning, output and retries.

Journal screenshots are re-encoded as JPEG, capped at 1,800 pixels on the longest side and stored in SQLite. Upload PNG or JPEG up to 4 MiB and 12 megapixels. Only the entry owner can retrieve them. They are separate from AI attachments. Database backups include them. Layout sizes and the last lab path are browser-local and scoped by learner ID.

## Verification

Run `python -m pytest -q tests`. With Playwright and Chromium installed, run `python -m scripts.school_browser` and `python -m scripts.audit_learning /path/to/axe.min.js`. These use temporary accounts. The seminar transport tests simulate providers so no live credentials or paid requests are necessary.

## Daily study and practice path

Open **Learn** to resume the most recently active lesson. Once you have finished, the daily suggestion prioritizes due reviews and then the existing skill plan. The seven-day plan still uses course checks and missed concepts. Generated practice has its own review schedule. Miss a question and the next review is tomorrow. Consecutive perfect runs move the review out to 3, 7, 14 and then 30 days. Review dates use UTC. A missed concept stays in the lesson record until answered correctly or the lesson is replaced or deleted.

Open **Interactive tutor lessons** to search, resume, repeat, regenerate or delete saved work. Regeneration makes a model request and replaces the old version only after validation. Topic matching recognizes common phrases and spelling variants. Requests already in progress in this local server are deduplicated. Different names for the same idea may still need a new generation.

During a lesson, choose **Ask about this step** to send the title, current explanation and question to the model without sending the quiz key. The browser restores an interrupted step when you reopen the tutor in the same tab. The saved library also works after a restart. Use **Full screen** for reading or drag the left edge to resize. Keyboard users can focus the separator and use the left and right arrows. The tutor renders basic Markdown emphasis, headings, tables, inline code and common math symbols as text. No model HTML runs in the browser.

**Explore fund value** demonstrates how NAV changes. Other lessons include a gain and loss slider. Miss a check to see feedback and a follow-up exercise. Follow-ups are ungraded. The model can provide choice-specific explanations and a fresh retry prompt. If those are missing, the tutor uses a local worked example or the original explanation and reorders the choices. FinOS checks the answer index, distinct options, explicit answer text and simple arithmetic where supplied. These checks cannot establish the truth of an investment claim or verify arbitrary word problems.

**Practice path** includes a skill tree, four branching cases and a trading assignment. Each case unlocks the next when you answer its outcome question correctly. Open lessons remain available regardless of level. For the assignment, place a one-share simulated AAPL buy after starting the task. Return to **Learn → Trading homework**. The evaluator reads the first matching fill, including its recorded fee. An open order or a trade from another account does not count. The walkthrough leaves order submission to the learner.

## Additional checks

- Run `python -m scripts.fieldwork_browser` for the new Chromium interactions.
- Run `python -m pytest -q tests/test_fieldwork.py tests/test_lesson_provider.py` for assignment, review, validation and loopback provider checks.
- To run against your own provider, set `FINOS_TUTOR_BASE_URL`, `FINOS_TUTOR_MODEL` and, for hosted models, `FINOS_TUTOR_API_KEY` in the process environment. Run `python -m scripts.live_lessons --live`. This opt-in test uses a temporary SQLite account and sends fictional examples. Provider calls may cost money. Printed usage covers tracked tasks only.
- **Tutor controls → Performance** shows counts and the longest browser task in the current tab on browsers supporting the Long Tasks API. Only two numbers are kept in session storage. No measurements are sent to a server.
