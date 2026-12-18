---
title: "FinOS"
subtitle: "A paper-trading and investment learning platform"
lang: en
---

**University project proposal**

**Student name and ID** ______________________________________

**Course and section** ________________________________________

**Submitted to** ______________________________________________

## Project summary

FinOS is a locally run web application that teaches investing and trading through short lessons, guided exercises, and simulated market activity. Learners begin with USD 10,000 in virtual funds and can follow a decision from the order ticket to its receipt, cash movement, settlement, and effect on the portfolio. The project combines software engineering, financial modeling, and learning design. A working prototype supports the proposal and will be demonstrated from a fresh local account.

## Problem and motivation

Finance students can memorize the definition of a limit order or diversification and still struggle to predict what happens after placing a trade. Fees, unfilled orders, pending proceeds, and concentrated holdings are easier to understand when the learner can connect a choice to an observable result. FinOS gives beginners a place to make and review those decisions with repeatable scenarios and virtual funds.

The project addresses this question: **Can a local paper-trading application help learners explain the consequences of their decisions in terms of order rules, costs, settlement, and risk?**

## Objectives

1. Teach learners to distinguish core order types, explain transaction costs, and understand when sale proceeds become spendable.
2. Connect investing concepts such as time horizon, diversification and valuation to decisions the learner can practice.
3. Give learners a way to allocate a portfolio, observe a downturn, compare with a benchmark, and explain what drove the result.
4. Make the application reproducible for classroom assessment with a local setup, documented sample data, and automated checks of financial calculations and account isolation.

## Proposed scope

The classroom workflow begins with three learning tracks covering investment foundations, trading and execution, and derivatives and research. It includes 22 lessons with quizzes, glossary flashcards, practice scenarios and a portfolio challenge. The simulated market supports 107 instruments and four market sessions. A reviewer can place a trade, inspect the recorded fee and settlement state, and compare the cash and holdings before and after execution.

Historical replay, backtesting and financial calculators provide optional extensions for demonstrating analytical concepts. An optional tutor can respond to lesson questions and explain simulated results using a configured hosted or local model. The core demonstration uses the built-in explanations and has no API-key requirement.

The project is scoped to local classroom use, simulated assets or permitted historical imports, and educational exercises. It excludes brokerage integration, real-money execution, and public hosting.

## Method and system design

The application uses Python and Flask for request handling and financial logic, SQLite for accounts and records, and Jinja, JavaScript, and CSS for the interface. A small React bundle supports selected interface components. Monetary amounts are stored in integer cents. Financial events produce balanced cash journal entries, and a reconciliation command checks consistency.

The learning design follows a short progression. A learner first reads a concept, applies it in a scenario, compares the outcome with a numerical explanation, and then revisits the concept through a quiz or journal entry. For example, the portfolio challenge asks the learner to allocate stocks, bonds and cash for a time-bound goal. After a fixed downturn, FinOS presents each asset’s contribution and a 60/40 benchmark. The learner identifies the largest source of loss and can retry with a different allocation.

The local market model makes this exercise repeatable. A configured AI tutor can offer another explanation, while the simulator remains the source of the official figures used for assessment.

## Evaluation plan

| Outcome | Evidence for assessment |
| --- | --- |
| Select an order that matches an objective | Explain when a buy limit can fill and select it for a stated maximum purchase price. |
| Trace a simulated transaction | Use a receipt to reconcile gross value, fee and net cash movement, then explain pending settlement. |
| Interpret portfolio risk | Allocate the virtual balance, compare the result with the benchmark, and identify the holding responsible for the largest dollar loss. |
| Demonstrate technical correctness | Run the automated suite and ledger reconciliation, and show that separate accounts cannot access each other’s records. |
| Run a reproducible demonstration | Launch from the setup guide with a fresh local database and complete the core workflow without a model provider. |

The evaluation measures whether learners can explain their choices and interpret outcomes. Investment returns are scenario outputs. If a classroom pilot is approved, a short exercise before and after the demonstration could assess changes in understanding. No learner study results are claimed in this proposal.

## Deliverables and completion plan

| Stage | Deliverable |
| --- | --- |
| Prepare | Source repository, local setup guide, project documentation and bundled synthetic data. |
| Verify | Automated test results, ledger reconciliation and a rehearsed demonstration using a fresh account. |
| Present | A classroom walkthrough showing a lesson, portfolio downturn, trade receipt and settlement. Include optional replay or tutor examples if time allows. |

## Limitations and expected outcome

The market deliberately simplifies liquidity, pricing, settlement and derivatives. Replay results depend on the source data and assumptions documented in the application. Generated explanations can be wrong, so learners should compare them with computed results. The expected outcome is a reproducible university demonstration in which a learner can trace a simulated decision, explain its cost and risk, and describe what they would change on a second attempt.


## Analyst lab and practical assessment

**Learning objective**
Can the learner explain why a profitable shop might be worth less after interest rates rise? The analyst lab asks students to connect accounting, valuation and portfolio risk in one worked case.

**Worked example**
The shop earns 200 in revenue and spends 80 in expenses. Its profit is 120. Operating cash flow of 60 less 20 spent on equipment leaves 40 in annual free cash flow. All company figures are in thousands.

**Two ways to value the shop**
With constant cash flow and no debt, 40 divided by a 10% required return gives 400. At 12%, the same cash flow is worth 333.33. A peer trading at five times earnings suggests 600. Discuss which growth or risk assumptions could explain the difference.

**Simulation and assessment**
Compare a fully invested portfolio with a mix of shares and cash during selected historical intervals. Then complete six numerical tasks. The report shows the calculation for each missed skill. A follow-up case can target that skill. Compare scores and ask the learner to explain the change.

**Controls and limits**
The optional model chooses bounded inputs. FinOS calculates answers locally and labels fallback cases. The simulation assumes a common market shock across spot holdings. It excludes derivatives and pending settlement. These exercises assess classroom skills and cannot establish professional readiness.

**Demonstration**
Open Learn > Analyst lab. Raise the policy shock, compare portfolio drawdowns, then submit a new exam. Return to My roadmap to see the next exercise. Use Tutor controls to inspect reported model usage.
