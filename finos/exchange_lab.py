"""A deterministic practice market. Integer rupees, whole shares, no wallet writes."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

# Time, public calendar label, information released on arrival, price response in percent, depth.
CALENDAR = (
    (
        "09:15",
        "Opening auction",
        "River Foods opens at ₹100. Inspect both sides of the book.",
        0,
        18,
    ),
    (
        "09:40",
        "Quarterly results",
        "Earnings of ₹6 per share beat the ₹5 consensus. Offers thin out.",
        6,
        6,
    ),
    (
        "10:00",
        "Inflation report",
        "Inflation surprises on the upside. The broad index falls 10% and trading pauses.",
        -10,
        0,
    ),
    (
        "11:00",
        "Reopening",
        "After the halt and reopening auction, sellers return. Spreads are wider.",
        0,
        5,
    ),
    (
        "11:30",
        "Rights issue",
        "One new share is offered for every four owned at the record time, for ₹80 each.",
        0,
        12,
    ),
    (
        "12:00",
        "Policy rate decision",
        "The central bank cuts rates by 25 basis points. Borrowing gets cheaper.",
        4,
        14,
    ),
    (
        "12:30",
        "Share split",
        "Every share becomes two. The reference price halves.",
        0,
        24,
    ),
    (
        "13:00",
        "Merger",
        "Two River shares convert into one Harbour share. Any odd share is paid in cash.",
        0,
        10,
    ),
    (
        "13:30",
        "Acquisition",
        "Summit acquires Harbour. Each share receives one Summit share plus ₹10 cash.",
        0,
        8,
    ),
    (
        "14:00",
        "Delisting notice",
        "A buyer offers ₹95 per share. Compare selling into the book with accepting the exit.",
        0,
        4,
    ),
    (
        "15:30",
        "Delisting",
        "Trading ends. The classroom buyout pays ₹95 per remaining share.",
        0,
        0,
    ),
)


def initial():
    return {
        "step": 0,
        "cash": 10000,
        "shares": 40,
        "price": 100,
        "issuer": "River Foods",
        "rights": 0,
        "used": {"buy": 0, "sell": 0},
        "history": [],
    }


def levels(state, side):
    capacity = CALENDAR[state["step"]][4]
    if not capacity:
        return []
    consumed = state["used"][side]
    spread = 2 if capacity < 8 else 1
    result = []
    for i in range(4):
        size = capacity * (i + 1)
        price = state["price"] + (spread + i) * (1 if side == "buy" else -1)
        result.append((price, max(0, size - consumed)))
        consumed = max(0, consumed - size)
    return [(price, n) for price, n in result if n]


def trade(state, form):
    side = form.get("op")
    qty = int(form.get("qty", ""))
    limit = int(form.get("limit") or 0)
    if (
        not 1 <= qty <= 1000
        or not 0 <= limit <= 10000
        or not CALENDAR[state["step"]][4]
    ):
        raise ValueError
    direction = 1 if side == "buy" else -1
    filled = total = 0
    for p, size in levels(state, side):
        if limit and direction * (p - limit) > 0:
            break
        n = min(
            qty - filled,
            size,
            state["cash"] // p if direction == 1 else state["shares"],
        )
        if not n:
            break
        state["cash"] -= direction * n * p
        state["shares"] += direction * n
        filled += n
        total += n * p
    state["used"][side] += filled
    detail = f"{side.title()} {filled}/{qty} shares. {qty - filled} cancelled."
    if filled:
        detail += f" Average ₹{total / filled:.2f} · slippage vs mark ₹{direction * (total - filled * state['price'])}."
    return detail


def advance(s):
    if s["step"] >= len(CALENDAR) - 1:
        raise ValueError
    expired = s["rights"]
    s["rights"] = 0
    s["step"] += 1
    s["used"] = {"buy": 0, "sell": 0}
    _, _, message, move, _ = CALENDAR[s["step"]]
    s["price"] = round(s["price"] * (100 + move) / 100)
    if s["step"] == 4:
        s["rights"] = s["shares"] // 4
        s["price"] = round((s["price"] * 4 + 80) / 5)
    elif s["step"] == 6:
        # Preserve wealth exactly on a half-rupee split by using an even cum-split mark.
        assert s["price"] % 2 == 0
        s["shares"] *= 2
        s["price"] //= 2
    elif s["step"] == 7:
        s["issuer"] = "Harbour"
        s["cash"] += s["shares"] % 2 * s["price"]
        s["shares"] //= 2
        s["price"] *= 2
    elif s["step"] == 8:
        s["issuer"] = "Summit"
        s["cash"] += 10 * s["shares"]
        s["price"] -= 10
    elif s["step"] == 10:
        s["cash"] += 95 * s["shares"]
        s["shares"] = 0
        s["price"] = 0
    return message + (f" {expired} unused rights expired." if expired else "")


def update(state, form):
    op = form.get("op")
    if op == "restart" and state.get("step") == len(CALENDAR) - 1:
        return initial()
    s = state or initial()
    if op in ("buy", "sell"):
        message = trade(s, form)
    elif op == "advance":
        message = advance(s)
    elif op == "exercise" and s["rights"] and s["cash"] >= 80:
        n = min(s["rights"], s["cash"] // 80)
        s["cash"] -= n * 80
        s["rights"] -= n
        s["shares"] += n
        message = f"Subscribed to {n} shares for ₹{n * 80}."
    else:
        raise ValueError
    s["history"] = [
        [CALENDAR[s["step"]][0], message, s["cash"], s["shares"], s["issuer"]],
        *s["history"],
    ][:30]
    return s


def delivery(form):
    """A fixed post-July 2024 listed-equity exercise, independent of the broker model."""
    day = date.fromisoformat(form.get("date", ""))
    holidays = {date(2024, 10, 2), date(2024, 11, 1)}
    if (
        not date(2024, 10, 1) <= day <= date(2024, 10, 31)
        or day.weekday() > 4
        or day in holidays
    ):
        raise ValueError
    settle = day + timedelta(days=1)
    while settle.weekday() > 4 or settle in holidays:
        settle += timedelta(days=1)
    cost, proceeds, months, prior = [
        int(form.get(k, "")) for k in ("cost", "proceeds", "months", "prior")
    ]
    if not (
        1 <= cost <= 10**9
        and 0 <= proceeds <= 10**9
        and 1 <= months <= 120
        and 0 <= prior <= 10**9
    ):
        raise ValueError
    long = months > 12
    exemption = max(0, 125000 - prior) if long else 0
    gain = proceeds - cost
    base = max(0, gain - exemption)
    rate = Decimal("12.5" if long else "20")
    tax = (base * rate / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    return {
        "inputs": {
            "cost": cost,
            "months": months,
            "prior": prior,
            "proceeds": proceeds,
        },
        "date": str(day),
        "settle": str(settle),
        "term": "Long" if long else "Short",
        "gain": gain,
        "exemption": exemption,
        "base": base,
        "rate": str(rate),
        "tax": str(tax),
    }


def breaker(form):
    """India market-wide first trigger. Times are minutes since midnight IST."""
    from datetime import time

    stamp = time.fromisoformat(form.get("clock", ""))
    minutes = stamp.hour * 60 + stamp.minute
    threshold = int(form.get("threshold", ""))
    if not 555 <= minutes < 930 or threshold not in (10, 15, 20):
        raise ValueError
    if threshold == 20 or threshold == 15 and minutes >= 840:
        outcome = "Closed for the rest of the session."
    elif threshold == 10 and minutes >= 870:
        outcome = "No halt at this threshold this late in the session."
    else:
        pause = (
            (45 if minutes < 780 else 15)
            if threshold == 10
            else (105 if minutes < 780 else 45)
        )
        restart = minutes + pause + 15
        outcome = f"{pause} minutes halted, then a 15-minute pre-open. Continuous trading resumes at {restart // 60:02}:{restart % 60:02} IST."
    return f"{threshold}% at {stamp.hour:02}:{stamp.minute:02} IST · {outcome}"
