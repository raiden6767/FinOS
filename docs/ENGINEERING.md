# FinOS | Engineering and evaluation

This supplement covers the local, single-learner project. Pair it with [the project guide](PROJECT_GUIDE.md), [proposal](PROJECT_PROPOSAL.md) and [technical diagrams and viva booklet](submission/FinOS_Engineering.pdf).

## 1. Software requirements specification

**Purpose.** A learner should be able to explain a financial decision, practise it with virtual funds and check the outcome against evidence. A teacher can assess the result during a demonstration without needing an account or a separate dashboard.

**Operating environment.** Python 3.10 or later, a writable local directory, SQLite and a desktop browser. Windows users start with `run.cmd`. External market and model endpoints require internet access. A locally hosted model may run without it. Market orders never reach a broker.

| ID | Requirement | Acceptance evidence |
|---|---|---|
| FR01 | Offer a guided path with visible prerequisites and a full-navigation option. | In Reading & voice enable beginner navigation. Pass the first lesson to reveal Markets and Portfolio. Pass Orders and Risk to reveal all groups. |
| FR02 | Search instruments by ticker or name and find lessons, tools and definitions in one dialog. | Press /, search Microsoft, then volatility. Navigate with the keyboard. |
| FR03 | Keep progress per account and use missed answers to schedule reviews. | A failed question creates a due card. Correct review attempts advance the interval through 1, 3, 7, 14 and 30 days. |
| FR04 | Explain without a model and adapt to stated confusion with an optional model. | Open an example without credentials. With a model, ask for a hint, then say that the explanation is still unclear. |
| FR05 | Assess report analysis, accounting judgement and trading decisions. | Four correct calculations and three correct accounting checks unlock six final questions. The written rationale is self-reviewed. |
| FR06 | Compare a completed sale with holding the same lots. | Show sold and held profit for the last matched spot sale without changing the wallet. |
| FR07 | Make tutor actions inspectable and preserve the financial record. | Differentiate a proposed action from submission in Tutor controls. Verify fills separately in the ledger. |
| FR08 | Report storage usage, stale paper marks and integrity. | The System workshop shows page allocation and timestamps that fail the existing freshness policy. Optimization requires admin access. |
| FR09 | Support recovery. | Restore a verified copy to a new database. Reject stale form versions and duplicate task submissions. |
| NFR01 | Minimize disclosure. | Plain definitions need no account dump. Never include API keys in prompt text or error responses. No research memo is in the course teaching brief. |
| NFR02 | Bound cost and memory. | Reuse matching authored explanations for one hour, at most 128 entries, without caching personal feedback. Observe provider usage and browser heap samples. |
| NFR03 | Keep core education available locally. | Disconnect the model and complete a report and quiz. A provider failure must remain visible. |
| NFR04 | Provide desktop keyboard operation and legible layouts. | Check 1024 and 1440 pixel widths, keyboard search, text sizing and reduced motion. Automated checks supplement manual review. |

## 2. Decisions and assumptions

- Integer cents and thousandths of a share preserve the spot ledger. Educational percentages use tolerances. Net margin accepts one decimal place. Capex is a positive magnitude. Simplified free cash flow equals operating cash flow less purchases of property and equipment.
- The FY2024 extracts are historical. Apple closed in September and Microsoft in June. Differences in fiscal dates, investment cycles and industry mix matter. A red flag motivates investigation and never establishes wrongdoing by itself.
- The held alternative uses the same matched lot costs as the sale, marked at the current synthetic stage. It omits future exit fees, dividends and reinvestment. It cannot prove an exit was mistaken.
- FinOS stores lesson progress and versioned lab answers in SQLite. Review cards schedule recall. The browser holds a short conversation summary. A follow-up may send two short turns when sharing, memory and personalization permit. The hosted provider controls its own retention and pricing.
- The arithmetic checker recognizes standalone binary equations. A local receipt can independently show a fill, fees or spot balances. Narrative claims, complex formulas and future prices require human review.
- The learner can restore dashboard defaults, revoke delegated access, cancel open orders and undo an eligible quiet advance. Ledger fills cannot be erased with undo. Keep database backups and the vault key private.

## 3. Test plan

Use isolated temporary databases and deterministic fixtures. The following are reproducible procedures with expected results, not survey findings.

| Case | Method | Expected result |
|---|---|---|
| T01 | Submit the final before the company exercises. | No final score is recorded. |
| T02 | Enter Apple 24.0 and 108807. Enter Microsoft 36.0 and 74071. Provide a memo for each. | Each company earns two marks. |
| T03 | Submit stale case version, then sign in as another user. | HTTP 409 on stale update. Neither the memo nor the score crosses accounts. |
| T04 | Try false fraud accusations, then select evidence-based checks. | First attempt explains errors. Correct checks open the final. |
| T05 | Give the model output 4 × 5 = 22 as a fixture. | A separate local correction reports 20. |
| T06 | Buy and sell one simulated share. | Mistake detective displays both outcomes. No new order is created. |
| T07 | Submit an authorized watchlist request. | Recent tasks indicates submission. Check actual watchlist membership. |
| T08 | Sign in without admin privileges and submit SQLite maintenance. | HTTP 403. |
| T09 | Run the browser course and control scripts. | Keyboard search, grading, guided questions and simulated controls complete. |
| T10 | Run the endurance script for 7200 seconds. | Session pages return HTTP 200. Inspect errors and repeated heap samples for sustained growth. |
| T11 | Disable the model and open Study partner. | Authored notes, assignments and recall remain available. |
| T12 | Run the full test suite and Windows workflow. | Both complete successfully. The launcher responds twice on a temporary database. |

Run `python -m pytest -q tests`. Browser checks use `python -m scripts.school_browser` and `python -m scripts.control_browser`. For the endurance test, run `python -m scripts.audit_learning /path/to/axe.min.js 7200` with Chromium, Playwright and trusted axe-core. It prints the load index, elapsed seconds and used JavaScript heap after collection. Compare several late samples with the warm baseline. Heap samples exclude GPU and Python process memory.

## 4. Five-minute demonstration

1. **0:00–0:40** Open a temporary demo account. Enable beginner navigation and show the next lesson. Search for volatility using /.
2. **0:40–1:25** Predict the result of a worked example before opening the explanation. Request a simpler hint. Point out local Study partner if no model is connected.
3. **1:25–2:30** Open Course & research. Expand Apple operating cash and capex. Subtract 9,447 from 118,254 to obtain 108,807 million. Explain why this differs from profit.
4. **2:30–3:15** Contrast Microsoft investment spending. Show a fictional revenue warning. Explain why receivables alone cannot prove fraud.
5. **3:15–4:10** Open Mistake detective on a prepared account with a completed sale. Compare the signed results. Ask what information was available at the time.
6. **4:10–5:00** Show the final assessment, a missed skill, the review schedule and tutor usage. Close with the ledger and the recovery options. Use a prepared case to avoid rushing through the questions.

## 5. Viva questions and answers

**Why SQLite?** Transactions, constraints and local backups support a single-person project. Concurrent writers and centralized access would require new design work.

**How does adaptation work?** Saved grades determine the next unpassed lesson. Misses produce review cards. Trade outcomes and exam gaps inform the roadmap. Explicit confusion changes the tutoring prompt.

**Can an LLM grade the final?** FinOS scores the calculations and fixed choices locally. A model can coach and generate bounded inputs for the separate analyst exam. The written memo remains a judgement exercise.

**How are retries controlled?** The first request can retry once on HTTP 502 or 503 within its existing budget. The system does not replay ambiguous timeouts or executed tools through this retry path.

**Why compare holding and selling?** It isolates the timing decision on a single observed path. Hindsight and omitted alternatives limit the conclusion.

**Why can a profitable company run out of cash?** Revenue may precede collection. Inventory, equipment and loan payments can absorb cash before customers pay.

**How do you guard against data leakage?** The server uses the signed-in owner, scoped retrieval and redaction. A locally stored secret protects saved credentials. A provider still receives the selected material.

**What would establish teaching effectiveness?** Compare baseline, immediate and delayed assessments using different unseen cases, then inspect transfer errors. Passing software tests cannot demonstrate educational outcomes.

## Sources

- [Apple FY2024 Form 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm), consolidated statements of operations and cash flows.
- [Microsoft FY2024 annual report](https://www.microsoft.com/investor/reports/ar24/index.html), income statements and cash flows.
- Implementation references include `finos/research_course.py`, `school.py`, `orchestrator.py`, `tutor_review.py`, `spaced_review.py`, `schema.sql` and the migrations.
