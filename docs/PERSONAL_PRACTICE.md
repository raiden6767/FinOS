# Personal practice

## Five-minute demonstration

1. **First minute.** Run `run.cmd` and choose Sign in → Explore a fresh demo account. Each launch of this demo creates a new local account with a virtual $10,000 deposit, two purchases and a partial sale. Sign-out ends access. Use a named account for lasting progress.
2. **Second minute.** Open Trade review and expand the AAPL sale. Subtract the selling fee and matched purchase cost from gross proceeds. Compare realized profit with the remaining shares' unrealized result.
3. **Third minute.** In When markets fall, change exposure to the index. With 70% exposure and a 22.6% drop, the portfolio loses $1,582. Recovering from $8,418 requires about 18.8%. These are rounded one-day index moves applied to a hypothetical portfolio. Cash earns zero.
4. **Fourth minute.** Draw a line across two candles. Click two points or use arrow keys and Enter at each close. Lines remain until cleared or the page reloads. Guess the hidden candle direction. The bars are synthetic and separate from scored practice.
5. **Final minute.** Take the exam. Four correct answers demonstrate the skill. Open My progress and choose Print or save PDF. The certificate separately requires passing every lesson. Keep one exam tab open because starting another set replaces the previous attempt.

## Architecture

```mermaid
flowchart LR
  Browser[Browser and local assets] -->|Session and CSRF| Flask[Flask routes]
  Flask --> Engine[Orders and FIFO accounting]
  Engine --> DB[(SQLite)]
  Flask --> Learning[Lessons and practice]
  Learning --> DB
  Learning -. Optional explanation .-> Model[Local or hosted model]
```

## Data model

```mermaid
erDiagram
  USERS ||--o{ TRADES : executes
  USERS ||--o{ POSITIONS : holds
  USERS ||--o{ LESSON_PROGRESS : studies
  USERS ||--o{ SKILL_PROGRESS : practices
  TRADES ||--o{ SPOT_LOT_MATCHES : buy_id
  TRADES ||--o{ SPOT_LOT_MATCHES : sell_id
```

## Exam sequence

```mermaid
sequenceDiagram
  actor Learner
  participant Flask
  participant SQLite
  Learner->>Flask: Open personal practice
  Flask->>SQLite: Read own progress and trades
  Flask-->>Learner: Five questions and attempt token
  Learner->>Flask: Submit choices with CSRF and attempt token
  Flask->>Flask: Validate and grade on server
  Flask->>SQLite: Update attempts and mastery
  Flask-->>Learner: Score and explanations
```

## Viva questions

**Why use a synthetic market?** It lets a learner test order rules locally without real funds or price subscriptions. Simulated outcomes cannot establish the profitability of a strategy.

**How is cost assigned on a partial sale?** The oldest available purchase units are matched first. The engine allocates their cost including fees. Open units retain the remaining cost.

**What happens if the tutor fails?** The deterministic ledger, review, lesson recommendations and exam still work. AI requests include the learner's bounded practice account snapshot (portfolio, holdings, derivatives, orders, recent fills, journal and learning progress), plus the current page's visible text and relevant route facts for chat. Portfolio and strategy prompts also include warnings and the focus lesson; the quiz request uses only the focus topic. The strategy review can identify patterns but cannot infer intent from fills alone.

**Why is the number needed for recovery larger than the decline?** The gain is measured from the smaller balance after the loss.

**How is privacy handled?** Requests are scoped to the signed-in account, including the existing Leaderboard menu item. It shows only a personal snapshot. The server binds to loopback. Protect the local database because Settings can store a provider key there.

## Visual references

The existing FinOS black glass material, navigation and landing layout are retained. The practice controls adapt ideas from [React Bits GlassSurface](https://github.com/DavidHDev/react-bits/tree/main/src/content/Components/GlassSurface) and [Magic UI Number Ticker](https://magicui.design/docs/components/number-ticker) using local CSS and JavaScript. No live design service is required.
