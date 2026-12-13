"""Personal exercises, offline review and tutor context."""
from .content import ASSETS
from .fees import total_cents
from .inventory import spot_costs

# Topic, prompt, correct answer, distractor, explanation, related lesson
CARDS = [
    ("Candles", "Open $90, close $94, high $99. Upper wick?",
     "$5", "$9", "The upper wick runs from the higher body edge to the high. Here it spans $94 to $99.", "orders"),
    ("Indicators", "Closes are 90, 100 and 110. Three-bar simple moving average?",
     "100", "110", "Sum all three closes and divide by three. A moving average smooths history and lags reversals.", "backtests"),
    ("Risk", "Budget $60 of risk with entry $52 and stop $49. Maximum whole shares before fees?",
     "20", "60", "Each share risks $3. A gap through the stop can still cause a larger loss.", "risk"),
    ("Futures", "One long contract moves down 4 points at $50 per point. Result?",
     "Lose $200", "Lose $4", "Multiply the move by the contract multiplier. Initial margin is collateral and does not cap losses.", "shorts"),
    ("Hedging", "Which option protects a stockholder below a strike until expiry?",
     "Long put", "Long call", "A put gives the right to sell at the strike. The premium reduces the net protection.", "options"),
    ("Psychology", "A rally makes you want to double your planned size. First step?",
     "Recheck the risk limit", "Double immediately", "Fear of missing out can lead to oversizing. Write down the invalidation price before entry.", "journal"),
    ("Discipline", "Two losses in a row. How should you recover?",
     "Review the plan before trading", "Raise leverage to break even", "Loss chasing increases exposure without improving the odds of the next trade.", "journal"),
    ("Research", "You tuned 40 strategies on one year. Where should the winner be evaluated?",
     "Untouched later data", "The same year", "Testing on data used for selection rewards noise. Lock the rule before evaluating it.", "backtests"),
    ("Fundamentals", "Price $60 and annual earnings $3 per share. P/E?",
     "20×", "5×", "Divide price by earnings per share. Compare peers and growth before interpreting this multiple.", "company-analysis"),
    ("Recovery", "A fund falls from $100 to $75. Gain required to recover?",
     "33.3%", "25%", "The $25 gain must come from a smaller base. Divide 25 by 75.", "pnl"),
]


def review(db, uid, stage):
    costs = spot_costs(db, uid)
    holdings = []
    for row in db.execute("SELECT symbol, units FROM positions WHERE user_id=?", (uid,)):
        symbol = row["symbol"]
        value = total_cents(ASSETS[symbol].price(stage), row["units"])
        holdings.append(dict(symbol=symbol, value=value, cost=costs[symbol], pnl=value-costs[symbol]))
    trades = [dict(row) for row in db.execute(
        """SELECT t.id, symbol, side, total, fee, executed_at, SUM(m.cost) AS basis,
                  SUM(m.proceeds-m.cost) AS pnl
           FROM trades t LEFT JOIN spot_lot_matches m ON m.sell_id=t.id
           WHERE t.user_id=? GROUP BY t.id ORDER BY t.id DESC""", (uid,))]
    warnings = []
    if holdings and max(h["value"] for h in holdings) * 2 > sum(h["value"] for h in holdings):
        warnings.append(("diversification", "One symbol exceeds half your invested spot value. Compare a diversified allocation."))
    losses = [t for t in trades if (t["pnl"] or 0) < 0]
    if len(losses) >= 2:
        warnings.append(("journal", f"{len(losses)} losing sales. Compare entry reasons and exits before changing your rules."))
    if sum(1 for t in losses if t["pnl"] + t["fee"] >= 0) >= 2:
        warnings.append(("pnl", "Selling fees turned at least two break-even or profitable exits into losses. Check turnover."))
    return holdings, trades, warnings
