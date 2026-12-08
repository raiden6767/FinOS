"""Deterministic portfolio exercises with whole-percent allocations."""

STARTING_CENTS = 1_000_000
ASSETS = (
    ("stocks", "Broad stock fund"),
    ("bonds", "Bond fund"),
    ("cash", "Cash"),
)
BENCHMARK = (60, 40, 0)
CHALLENGES = {
    "near-term": {
        "title": "Protect a near-term goal",
        "goal": "You need at least $9,500 for tuition in one year. Allocate $10,000, then see whether your plan keeps enough money available after a sell-off.",
        "returns": (-25, -5, 0),
        "market": "Stocks fall 25%, bonds fall 5%, and cash is unchanged.",
        "minimum": 950_000,
    },
    "long-term": {
        "title": "Plan for a longer horizon",
        "goal": "You have ten years to invest $10,000 and want to keep at least $8,500 through this stress test. Think about how much near-term loss you can tolerate while pursuing growth.",
        "returns": (-30, 5, 0),
        "market": "Stocks fall 30%, bonds rise 5%, and cash is unchanged.",
        "minimum": 850_000,
    },
}


def allocation_result(weights, returns):
    rows = []
    for (key, label), weight, asset_return in zip(ASSETS, weights, returns):
        start = STARTING_CENTS * weight // 100
        change = start * asset_return // 100
        rows.append({
            "key": key, "label": label, "weight": weight, "asset_return": asset_return,
            "start": start, "change": change, "end": start + change,
        })
    total_change = sum(row["change"] for row in rows)
    largest_loss = min(row["change"] for row in rows)
    drivers = tuple(row["key"] for row in rows if row["change"] == largest_loss) if largest_loss < 0 else ("none",)
    return {"rows": rows, "end": STARTING_CENTS + total_change, "change": total_change, "drivers": drivers}


RECOVERY_RETURNS = (20, 2, 0)


def parse_weights(values):
    if any(not (1 <= len(value) <= 3 and value.isascii() and value.isdecimal())
           for value in values):
        return None
    weights = tuple(map(int, values))
    return weights if sum(weights) == 100 else None


def recovery_result(downturn, benchmark, weights):
    """Apply a second shock to post-downturn holdings and a rebalanced copy."""
    starting_value = downturn["end"]
    products = [starting_value * weight for weight in weights]
    revised = [value // 100 for value in products]
    remainder_order = sorted(range(len(weights)), key=lambda index: products[index] % 100, reverse=True)
    for index in remainder_order[:starting_value - sum(revised)]:
        revised[index] += 1

    def apply_recovery(holdings):
        return sum(amount + (amount * rate + 50) // 100
                   for amount, rate in zip(holdings, RECOVERY_RETURNS))

    return {
        "hold": apply_recovery([row["end"] for row in downturn["rows"]]),
        "rebalance": apply_recovery(revised),
        "benchmark": apply_recovery([row["end"] for row in benchmark["rows"]]),
        "rows": tuple(zip((label for _, label in ASSETS), revised, RECOVERY_RETURNS)),
    }
