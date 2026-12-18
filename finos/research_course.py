"""Local, source-linked annual report assignments and a transfer assessment."""

from .lessons import COURSE_ORDER, COURSE_TRACKS

# USD millions. Consolidated statements of operations and cash flows, FY2024.
REPORTS = {
    "Apple": (
        391035,
        93736,
        118254,
        9447,
        "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
    ),
    "Microsoft": (
        245122,
        88136,
        118548,
        44477,
        "https://www.microsoft.com/investor/reports/ar24/index.html",
    ),
}

STAGES = (
    ("Own a business", COURSE_TRACKS[0][1]),
    ("Plan and execute", COURSE_TRACKS[1][1]),
    ("Assess complex risks", COURSE_TRACKS[2][1]),
)
FLAGS = [
    (
        "Sales rise 40% while receivables triple just before year-end. What should you check?",
        (
            "Assume fraud",
            "Inspect shipment dates, returns and cash collected after year-end",
            "Trust sales growth alone",
        ),
        1,
        "Check revenue cut-off. Credit sales can increase profit before cash arrives. Seasonality can also explain the gap.",
    ),
    (
        "A retailer moves ordinary repairs into long-term assets. What could happen?",
        ("Current profit looks too high", "Cash doubles", "Sales must fall"),
        0,
        "Capitalizing routine costs can delay expense recognition. Compare the accounting policy with invoices.",
    ),
    (
        "A bank statement conflicts with the cash balance. What evidence is strongest?",
        (
            "Management's forecast",
            "The share price",
            "Independent bank confirmation and reconciliation",
        ),
        2,
        "Verify the balance independently and check outstanding payments. A discrepancy alone does not establish fraud.",
    ),
]
FINAL = [
    (
        "A share represents which claim?",
        (
            "A guaranteed payment",
            "Residual ownership after creditors",
            "A fixed interest rate",
        ),
        1,
        "Creditors rank ahead of shareholders.",
    ),
    (
        "A customer pays next quarter for a sale recognized today. What can rise now?",
        (
            "Revenue and receivables",
            "Cash from that payment",
            "Cash dividends automatically",
        ),
        0,
        "Accrual earnings can precede collection.",
    ),
    (
        "An issuer changes its revenue policy during a sales surge. Your first move?",
        (
            "Buy immediately",
            "Declare a fraud",
            "Read the policy note and reconcile cash",
        ),
        2,
        "Look for corroborating evidence.",
    ),
    (
        "A stock trades at 52. You can pay at most 50. Choose an order.",
        ("Market buy", "Limit buy at 50", "Buy stop at 55"),
        1,
        "A buy limit protects price and may never fill.",
    ),
    (
        "You budget 100 of risk. Entry 50, planned exit 45. Ignore fees and gaps. Maximum shares?",
        ("20", "100", "5"),
        0,
        "100 divided by 5 gives 20. A real gap can increase losses.",
    ),
    (
        "Your 1,000 portfolio holds 60% in a stock. It falls 25%. Cash stays flat. Loss?",
        ("250", "60", "150"),
        2,
        "1,000 × 0.60 × 0.25 = 150.",
    ),
]


def grade(items, form):
    picks = [int(form.get(f"q{i}", "-1")) for i in range(len(items))]
    if any(p not in range(len(item[1])) for p, item in zip(picks, items)):
        raise ValueError
    return [p == item[2] for p, item in zip(picks, items)]


def update(state, form):
    action = form.get("op")
    if action == "report":
        name = form.get("company")
        if name not in REPORTS:
            raise ValueError
        sales, profit, cash, capex, _ = REPORTS[name]
        margin = float(form.get("margin", ""))
        fcf = int(form.get("fcf", ""))
        if not -100 <= margin <= 100 or abs(fcf) > 1000000:
            raise ValueError
        note = form.get("note", "").strip()
        if not 20 <= len(note) <= 700:
            raise ValueError
        state.setdefault("reports", {})[name] = {
            "note": note,
            "margin": margin,
            "fcf": fcf,
            "marks": [abs(margin - 100 * profit / sales) <= 0.051, fcf == cash - capex],
        }
    elif action == "flags":
        state["flags"] = grade(FLAGS, form)
    elif action == "final":
        if not ready(state):
            raise ValueError
        state["final"] = grade(FINAL, form)
    else:
        raise ValueError
    return state


def ready(state):
    return all(
        all(state.get("reports", {}).get(name, {}).get("marks", [False]))
        for name in REPORTS
    ) and sum(state.get("flags", [])) == len(FLAGS)


def path(db, uid):
    passed = {
        r[0]
        for r in db.execute(
            "SELECT slug FROM lesson_progress WHERE user_id=? AND best*10>=total*7",
            (uid,),
        )
    }
    due = db.execute(
        "SELECT COUNT(*) FROM review_cards WHERE user_id=? AND due_on<=date('now')",
        (uid,),
    ).fetchone()[0]
    return {
        "passed": passed,
        "due": due,
        "stages": STAGES,
        "next_skill": next((s for s in COURSE_ORDER if s not in passed), None),
    }


def sale_comparison(db, uid, stage):
    """Hold the last sold lots to the current synthetic stage. No hypothetical re-trading."""
    from .content import ASSETS
    from .fees import total_cents

    row = db.execute(
        """SELECT t.symbol, SUM(m.units),SUM(m.cost),SUM(m.proceeds)
        FROM trades t JOIN spot_lot_matches m ON m.sell_id=t.id
        WHERE t.user_id=? GROUP BY t.id ORDER BY t.id DESC LIMIT 1""",
        (uid,),
    ).fetchone()
    if not row:
        return None
    symbol, units, cost, received = row
    mark = total_cents(ASSETS[symbol].price(stage), units)
    return {
        "symbol": symbol,
        "sold": received - cost,
        "held": mark - cost,
        "difference": mark - received,
    }
