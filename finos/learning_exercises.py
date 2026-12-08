"""Deterministic classroom exercises and saved practice outcomes."""

from .fees import execution_fee

LAB_QUOTES = (("Opening", 10_500), ("Rally", 10_900), ("Pullback", 9_800), ("Recovery", 10_400))
LAB_LIMIT = 10_000
LAB_CASH = 1_000_000

COMPANIES = (
    {"name": "Cedar Tools", "revenue": 120, "profit": 12, "cash_flow": 14,
     "capex": 9, "debt": 30, "market_value": 240},
    {"name": "Harbor Works", "revenue": 200, "profit": 20, "cash_flow": 28,
     "capex": 12, "debt": 60, "market_value": 240},
)


def lab_fill(order):
    """Execute a one-share order against the fixed classroom quotes."""
    fill_index = 0 if order == "market" else next(
        index for index, (_, quote) in enumerate(LAB_QUOTES) if quote <= LAB_LIMIT
    )
    session, price = LAB_QUOTES[fill_index]
    fee = execution_fee(price, 10)
    return {
        "session": session, "price": price, "fee": fee, "debit": price + fee,
        "cash_left": LAB_CASH - price - fee,
        "settlement": LAB_QUOTES[fill_index + 1][0],
    }


def company_metrics(company):
    return {
        **company,
        "free_cash_flow": company["cash_flow"] - company["capex"],
        "margin": 100 * company["profit"] // company["revenue"],
        "pe": company["market_value"] // company["profit"],
    }


def record_skill(connection, user_id, activity, mastered):
    with connection:
        connection.execute(
            "INSERT INTO skill_progress (user_id, activity, attempts, mastered) VALUES (?, ?, 1, ?) "
            "ON CONFLICT(user_id, activity) DO UPDATE SET attempts = attempts + 1, "
            "mastered = MAX(mastered, excluded.mastered)",
            (user_id, activity, mastered),
        )
