"""Isolated, turn-based case studies. No access to the trading wallet."""

import itertools
from decimal import ROUND_HALF_UP, Decimal
from random import SystemRandom

rng = SystemRandom()

# Selected S&P 500 index closes (points, excluding dividends), historical daily
# series ^GSPC. Steps span unequal intervals. Never serialize future rows.
HISTORY = {
    "2008": [
        (
            "2008-09-12",
            1251.70,
            "Credit markets are under pressure. Lehman is looking for a buyer.",
        ),
        ("2008-09-15", 1192.70, "Lehman Brothers files for bankruptcy."),
        ("2008-09-19", 1255.08, "US officials discuss a rescue of troubled assets."),
        ("2008-09-29", 1106.42, "The House rejects the rescue bill."),
        ("2008-10-10", 899.22, "Selling intensifies across global markets."),
        ("2008-10-13", 1003.35, "Governments announce more bank support."),
        ("2008-11-20", 752.44, "Concerns about recession deepen."),
    ],
    "2020": [
        ("2020-02-19", 3386.15, "The index closes at a record as a new virus spreads."),
        ("2020-02-28", 2954.22, "Companies warn about disruptions to supply chains."),
        ("2020-03-09", 2746.56, "Oil prices plunge and trading pauses."),
        ("2020-03-12", 2480.64, "Travel restrictions expand."),
        ("2020-03-16", 2386.13, "The Fed cuts rates to near zero."),
        ("2020-03-23", 2237.40, "The Fed announces additional credit support."),
        ("2020-03-24", 2447.33, "Investors await a fiscal relief package."),
        ("2020-08-18", 3389.78, "The index closes above its February high."),
    ],
    "2022": [
        ("2022-01-03", 4796.56, "Stocks start the year near record highs."),
        ("2022-03-16", 4357.86, "The Fed raises its policy rate."),
        ("2022-06-13", 3749.63, "Inflation worries pressure valuations."),
        ("2022-08-16", 4305.20, "Stocks rally off their June lows."),
        ("2022-10-12", 3577.03, "Investors await the next inflation report."),
        ("2022-12-30", 3839.50, "The last session of the year closes."),
    ],
}
NEWS = [
    (
        "The central bank unexpectedly raises rates.",
        -4,
        "Higher discount rates can reduce the present value of future earnings.",
    ),
    (
        "A shipping strike delays deliveries.",
        -3,
        "Higher costs can squeeze margins if sellers cannot raise prices.",
    ),
    (
        "A rival enters with a cheaper product.",
        -2,
        "Competition may reduce pricing power.",
    ),
    (
        "A factory opens ahead of schedule.",
        3,
        "Capacity can support sales if demand holds up.",
    ),
    (
        "An export contract is renewed.",
        4,
        "Future revenue may become easier to estimate.",
    ),
    (
        "Inflation comes in below forecasts.",
        2,
        "Investors may expect easier financing conditions.",
    ),
    (
        "The company issues a profit warning.",
        -6,
        "Lower expected earnings can reduce valuation.",
    ),
    (
        "A regulator approves a new product.",
        5,
        "New sales are possible. Launch costs still matter.",
    ),
]
POLICIES = ("You", "Steady", "Momentum", "Contrarian", "Adaptive")


def adaptive_weight(records):
    """Online Bayesian estimate of an up move given the previous direction."""
    if len(records) < 2:
        return 50
    rising = records[-1]["move"] > 0
    outcomes = [
        b["move"] > 0
        for a, b in itertools.pairwise(records)
        if (a["move"] > 0) == rising
    ]
    # A symmetric beta prior keeps small samples from driving all-in trades.
    return round(100 * (1 + sum(outcomes)) / (2 + len(outcomes)))


def start_arena(key):
    if key not in (*HISTORY, "news"):
        raise ValueError
    if key == "news":
        date, price, event = (
            "Round 1",
            100,
            "No announcements yet. A fictional manufacturer opens at ₹100.",
        )
    else:
        date, price, event = HISTORY[key][0]
    return {
        "key": key,
        "date": date,
        "price": price,
        "event": event,
        "records": [],
        "balances": {name: 100000 for name in POLICIES},
        "done": False,
    }


def advance(state, weight, mood):
    if (
        not state
        or state["done"]
        or weight not in (0, 25, 50, 75, 100)
        or mood not in MOODS
    ):
        raise ValueError
    records = state["records"]
    i = len(records) + 1
    up = records and records[-1]["move"] > 0
    weights = [
        weight,
        50,
        (100 if up else 0) if records else 50,
        (0 if up else 100) if records else 50,
        adaptive_weight(records),
    ]
    price = state["price"]
    if state["key"] == "news":
        event, shock, why = rng.choice([n for n in NEWS if n[0] != state["event"]])
        next_price = round(price * (100 + shock + rng.randint(-5, 5)) / 100, 2)
        date = f"Round {i + 1}"
        done = i == 8
    else:
        series = HISTORY[state["key"]]
        date, next_price, event = series[i]
        why = "Several factors can move prices. A headline alone cannot establish the cause."
        done = i == len(series) - 1
    move = next_price / price - 1
    before = state["balances"]["You"]
    for name, w in zip(POLICIES, weights):
        state["balances"][name] = round(state["balances"][name] * (1 + move * w / 100))
    records.append(
        {
            "date": date,
            "price": next_price,
            "weight": weight,
            "move": round(move * 100, 2),
            "mood": mood,
            "pnl": state["balances"]["You"] - before,
            "event": event,
            "weights": weights,
        }
    )
    state.update(date=date, price=next_price, event=event, why=why, done=done)


MOODS = ("Calm", "Worried", "Excited", "Frustrated")


def behavior(records):
    notes = []
    for a, b in itertools.pairwise(records):
        if a["pnl"] < 0 and b["weight"] - a["weight"] >= 25:
            notes.append(
                "You increased risk after a loss. Was this a planned rebalance or an attempt to win money back?"
            )
        if a["move"] <= -3 and a["weight"] - b["weight"] >= 50:
            notes.append(
                "You cut exposure sharply after a fall. Check whether an exit rule or fear drove the sale."
            )
        if a["pnl"] > 0 and b["weight"] == 100 and a["weight"] < 100:
            notes.append(
                "You went all in after a win. Check for overconfidence by writing down a loss limit."
            )
    return list(dict.fromkeys(notes))


STORY = [
    (
        "Open a lemonade stand",
        "You have ₹100. Each cup costs ₹2 and sells for ₹5. Ten customers arrive.",
        [
            ("Make 10 cups", 30, "Ten sales bring ₹50. Subtract ₹20 of costs."),
            (
                "Make 20 cups",
                10,
                "Ten unsold cups spoil. You spent ₹40 for ₹50 in sales.",
            ),
        ],
    ),
    (
        "Price a busy afternoon",
        "At ₹4 you can sell 20 cups. At ₹7 you can sell eight. Each costs ₹2.",
        [
            ("Charge ₹4", 40, "20 × ₹2 margin = ₹40 profit."),
            ("Charge ₹7", 40, "8 × ₹5 margin earns the same ₹40 with fewer cups."),
        ],
    ),
    (
        "Borrow for a cart",
        "A new cart costs ₹100. You sell it for ₹100 after the festival. A loan would cost ₹12 in interest.",
        [
            (
                "Pay cash",
                0,
                "You recover the cost at resale, but tie up ₹100 during the festival.",
            ),
            (
                "Borrow ₹100",
                -12,
                "Resale repays the principal. Interest still costs ₹12.",
            ),
        ],
    ),
    (
        "Protect your margins",
        "A shortage might lift the cost per cup. You have 20 orders at ₹5 each.",
        [
            ("Lock costs at ₹3", 40, "Your fixed cost protected a ₹2 margin."),
            (
                "Accept the market price",
                20,
                "Ingredients rose to ₹4. Only ₹1 per cup remains.",
            ),
        ],
    ),
    (
        "Invite an investor",
        "You own 100 shares. An investor offers ₹100 for 25 new shares.",
        [
            (
                "Issue 25 shares",
                100,
                "You retain 100 of 125 shares, or 80%. Investment adds cash without creating profit.",
            ),
            ("Stay independent", 0, "You keep 100% and forgo extra capital."),
        ],
    ),
    (
        "Go public",
        "New investors offer ₹4 for each new share. Listing costs ₹20. You keep your original 100 shares.",
        [
            ("Issue 50 shares", 180, "₹200 raised less the ₹20 listing fee."),
            (
                "Issue 100 shares",
                380,
                "₹400 raised less the ₹20 listing fee. More new shares dilute your ownership further.",
            ),
        ],
    ),
]


def story_step(state, choice):
    steps = state.setdefault("steps", [])
    i = len(steps)
    if i >= len(STORY) or choice not in (0, 1):
        raise ValueError
    label, amount, why = STORY[i][2][choice]
    state["cash"] = state.get("cash", 100) + amount
    state["shares"] = state.get("shares", 100) + (
        25 if i == 4 and not choice else 50 * (1 + choice) if i == 5 else 0
    )
    steps.append([label, amount, why])


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def india_trade(venue, kind, underlying, qty, exit_price, rate):
    """Fictional classroom schedule in rupees. Long positions only."""
    if venue not in ("NSE", "BSE") or kind not in (
        "Delivery",
        "Intraday",
        "Future",
        "Call",
        "Put",
    ):
        raise ValueError
    if not (
        1 <= qty <= 1000
        and 1 <= exit_price <= 100000
        and 0 <= rate <= 40
        and 1 <= underlying <= 100000
    ):
        raise ValueError
    deriv = kind in ("Call", "Put", "Future")
    units = qty * (25 if deriv else 1)
    premium = max(1, round(underlying * 0.04))
    start, end = underlying, exit_price
    if kind in ("Call", "Put"):
        start = premium
        end = max(0, (exit_price - underlying) * (1 if kind == "Call" else -1))
    buy, sell = start * units, end * units
    turnover = buy + sell
    brokerage = (
        0
        if kind == "Delivery"
        else sum(min(20, x * Decimal(".0003")) for x in (buy, sell))
    )
    exchange = turnover * Decimal(".00003" if venue == "NSE" else ".00004")
    stt = (
        turnover * Decimal(".001")
        if kind == "Delivery"
        else sell
        * Decimal(
            {
                "Intraday": ".00025",
                "Future": ".0002",
                "Call": ".00125",
                "Put": ".00125",
            }[kind]
        )
    )
    regulator = turnover * Decimal(".000001")
    charges = {
        "Brokerage": money(brokerage),
        "Transaction tax": money(stt),
        "Exchange": money(exchange),
        "Regulator": money(regulator),
        "GST": money((brokerage + exchange + regulator) * Decimal(".18")),
        "Stamp": money(buy * Decimal(".00015" if kind == "Delivery" else ".00003")),
    }
    gross = sell - buy
    taxable = max(0, gross - sum(charges.values()))
    charges["Illustrative income tax"] = money(Decimal(taxable) * rate / 100)
    capital = money(buy * Decimal(".15") if kind == "Future" else buy)
    net = money(gross - sum(charges.values()))
    return {
        "venue": venue,
        "kind": kind,
        "units": units,
        "entry": underlying,
        "exit": exit_price,
        "buy": buy,
        "sell": sell,
        "premium": premium,
        "gross": gross,
        "charges": {k: str(v) for k, v in charges.items()},
        "net": str(net),
        "capital": str(capital),
        "return_pct": str(money(100 * net / capital)),
        "notional": underlying * units,
        "rate": rate,
    }
