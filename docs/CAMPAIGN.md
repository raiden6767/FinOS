# Trading campaign

Find these tools under **Learn → Trading campaign**. You can practice in any order. The five milestones award progress for demonstrating a skill, independent of profit.

| Mission | What to do |
| --- | --- |
| Beginner | Identify three distinct patterns from the six in Candle academy. Compare the body with the wicks and read the preceding trend. |
| Apprentice | Buy and sell whole shares in Indian markets. Inspect the position and index returns after each step. |
| Intermediate | Follow the written plan in three different psychology scenarios. The feedback compares your decision with the plan, including a case where breaking the rules makes money. |
| Advanced | Finish either AAPL event with a recorded fill. Advance only skips trading but still moves time forward. |
| Professional | Save a strategy that executes in both the training and holdout periods. Check how much of the result came from the underlying market. |

**Daily challenge** rotates through ten questions at midnight UTC. Retry after a mistake. One successful completion counts per calendar day. Skipping a full day resets the active streak.

**My mentor** prioritizes excess mistakes over correct attempts, plus lesson quizzes below 70%. It links a lesson and worked example even offline. Requesting an AI exercise sends the recommended topic and its correct and missed counts to the configured provider. The tutor dock also receives the study focus and counts with the usual account context. Never put credentials in chat.

**Indian markets** starts with ₹100,000 separate from the main terminal. The twelve-session price paths for NSE Reliance and Infosys, BSE TCS and HDFC Bank, Nifty 50 and Sensex are illustrative. The indices are benchmarks. Orders fill at the displayed price and advance one session. No conversion, tax, commission, shorting or live exchange connection is involved.

**Event replay** uses AAPL daily OHLCV from [Plotly's historical CSV](https://github.com/plotly/datasets/blob/master/finance-charts-apple.csv). The bundled file retains 73 sessions from June 1 to September 11, 2015 and 74 from April 1 to July 15, 2016. Prices are the source's open, high, low and close rounded to integer cents. Adjusted close is excluded. Replay starts just before the August sell-off or Brexit vote. Each run starts with $100,000. Orders execute at the next open, then the new close appears. The comparison uses the starting close. No taxes, fees, dividends or slippage apply here.

**Strategy builder** uses the complete selected window, so finish a blind replay before exploring the same dates here. Assemble an entry, exit, allocation and closing stop. The preview changes while you edit. Save to rerun and replace the last rule. The engine evaluates closing signals, applies exit priority and trades at the following open. Each segment starts with $100,000. The benchmark buys whole shares at the segment's first open and holds the cash remainder. The strategy models volume limits, a 0.1% execution fee, 0.05% spread and 0.05% slippage per side. Reusing holdout results for tuning biases evaluation.

**Data and privacy.** Migration 48 stores progress, simulated wallets and the current rule in SQLite keyed by account. Settings exports include this state. Starting over in the main portfolio carries it forward. Restarting an exercise clears only that wallet's trades. Another open tab may require a refresh after an update.
