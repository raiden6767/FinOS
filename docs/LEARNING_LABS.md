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
