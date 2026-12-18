"""Scenario calculators. All input values are fictional and per learner."""

import csv
from io import StringIO
from math import sqrt

WEALTH = [
    ("income", "Monthly take-home pay", 70000, 0, 100000000),
    ("needs", "Monthly essentials", 30000, 1, 100000000),
    ("wants", "Monthly discretionary spending", 10000, 0, 100000000),
    ("reserve", "Available emergency cash", 60000, 0, 1000000000),
    ("months", "Reserve target in months", 6, 1, 24),
    ("balance", "Current investments", 500000, 0, 1000000000),
    ("years", "Years to retirement", 25, 1, 60),
    ("return", "Annual real return after inflation (%)", 4, -5, 15),
    ("draw", "Annual withdrawal rate (%)", 4, 1, 10),
    ("loan", "Outstanding loan principal", 100000, 0, 100000000),
    ("apr", "Annual loan rate (%)", 9, 0, 40),
    ("term", "Remaining loan months", 60, 1, 480),
    ("depend", "Years of family support", 5, 0, 40),
    ("cover", "Existing life cover", 500000, 0, 1000000000),
    ("gross", "Annual taxable income before deductions", 1000000, 0, 1000000000),
    ("deduct", "Eligible deduction in this example", 50000, 0, 100000000),
    ("tax", "Illustrative flat tax rate (%)", 20, 0, 60),
    ("house", "Property price", 5000000, 1, 1000000000),
    ("rent", "Annual rent received", 240000, 0, 100000000),
    ("expense", "Annual property costs and vacancy", 60000, 0, 100000000),
    ("credit", "Revolving credit limit", 100000, 1, 100000000),
    ("used", "Statement balance", 20000, 0, 100000000),
]
MODEL = [
    ("fcf", "Last unlevered cash flow", 40, 1, 10000),
    ("growth", "Five-year annual growth (%)", 6, -20, 30),
    ("wacc", "Discount rate (%)", 10, 5, 30),
    ("terminal", "Perpetual growth (%)", 2, 0, 8),
    ("ebitda", "Annual EBITDA", 75, 1, 10000),
    ("multiple", "Purchase EV / EBITDA", 8, 3, 20),
    ("debt", "New acquisition borrowing", 350, 0, 100000),
    ("coupon", "Annual bond coupon (%)", 5, 0, 20),
    ("yieldrate", "Annual market yield (%)", 6, 0, 25),
    ("maturity", "Years until maturity", 7, 1, 30),
    ("beta", "Equity beta in hundredths (120 = 1.2)", 120, 0, 400),
    ("rf", "Risk-free rate (%)", 4, 0, 20),
    ("premium", "Equity risk premium (%)", 5, 0, 20),
    ("chance", "Probability of upside (%)", 60, 0, 100),
    ("up", "Upside (%)", 20, 0, 200),
    ("down", "Downside magnitude (%)", 10, 0, 100),
]


def inputs(fields, form=None):
    values = {}
    for key, _, default, low, high in fields:
        n = default if form is None else int(form.get(key, ""))
        if not low <= n <= high:
            raise ValueError
        values[key] = n
    return values


def wealth(v):
    monthly = v["apr"] / 1200
    emi = v["loan"] * (
        monthly / (1 - (1 + monthly) ** -v["term"]) if monthly else 1 / v["term"]
    )
    free = v["income"] - v["needs"] - v["wants"] - emi
    gap = max(0, (v["needs"] + emi) * v["months"] - v["reserve"])
    goal = (v["needs"] + v["wants"]) * 1200 / v["draw"]
    balance = v["balance"]
    annual = [balance]
    hit = 0 if balance >= goal else None
    remaining = gap
    for m in range(1, v["years"] * 12 + 1):
        available = free + (emi if m > v["term"] else 0)
        topup = min(remaining, max(0, available))
        remaining -= topup
        balance = max(
            0, balance * (1 + v["return"] / 100) ** (1 / 12) + available - topup
        )
        if hit is None and balance >= goal:
            hit = m
        if m % 12 == 0:
            annual.append(balance)
    return dict(
        emi=emi,
        interest=emi * v["term"] - v["loan"],
        free=free,
        gap=gap,
        goal=goal,
        balance=balance,
        hit=hit,
        annual=annual,
        tax=max(0, v["gross"] - v["deduct"]) * v["tax"] / 100,
        saving=min(v["gross"], v["deduct"]) * v["tax"] / 100,
        insurance=max(
            0, v["needs"] * 12 * v["depend"] + v["loan"] - v["balance"] - v["cover"]
        ),
        utilization=v["used"] * 100 / v["credit"],
        rental=(v["rent"] - v["expense"]) * 100 / v["house"],
    )


def dcf(v, rate, g):
    if rate <= g:
        return None
    flows = [v["fcf"] * (1 + v["growth"] / 100) ** i for i in range(1, 6)]
    terminal = flows[-1] * (100 + g) / (rate - g)
    return (
        sum(x / (1 + rate / 100) ** i for i, x in enumerate(flows, 1))
        + terminal / (1 + rate / 100) ** 5
    )


def deal(v):
    price = v["ebitda"] * v["multiple"]
    equity = price - v["debt"]
    if equity <= 0 or v["wacc"] <= v["terminal"]:
        raise ValueError
    value = dcf(v, v["wacc"], v["terminal"])
    exit_ev = price * (1 + v["growth"] / 100) ** 5
    payoff = max(0, exit_ev - v["debt"])
    n = v["maturity"]

    def bond(y):
        return [
            (v["coupon"] + 100 * (i == n)) / (1 + y / 100) ** i for i in range(1, n + 1)
        ]

    coupons = bond(v["yieldrate"])
    duration = sum(i * p for i, p in enumerate(coupons, 1)) / sum(coupons)
    p = v["chance"] / 100
    return dict(
        value=value,
        price=price,
        buffer=value - price,
        equity=equity,
        payoff=payoff,
        irr=100 * ((payoff / equity) ** 0.2 - 1),
        bond=sum(coupons),
        duration=duration,
        modified=duration / (1 + v["yieldrate"] / 100),
        shock=sum(bond(v["yieldrate"] + 1)),
        capm=v["rf"] + v["beta"] * v["premium"] / 100,
        expected=p * v["up"] - (1 - p) * v["down"],
        risk=sqrt(p * (1 - p)) * (v["up"] + v["down"]),
        rates=range(v["wacc"] - 2, v["wacc"] + 3),
        gs=range(v["terminal"] - 1, v["terminal"] + 2),
    )


def sheet(v):
    out = StringIO()
    writer = csv.writer(out)
    writer.writerows(
        [
            ["Input", "Value"],
            ["Cash flow", v["fcf"]],
            ["Growth %", v["growth"]],
            ["Discount %", v["wacc"]],
            ["Terminal %", v["terminal"]],
            ["Year", "Cash flow", "Present value"],
        ]
    )
    for year in range(1, 6):
        row = year + 6
        writer.writerow(
            [year, f"=$B$2*(1+$B$3/100)^A{row}", f"=B{row}/(1+$B$4/100)^A{row}"]
        )
    writer.writerows(
        [
            ["Terminal", "=B11*(100+B5)/(B4-B5)", "=B12/(1+B4/100)^5"],
            ["Enterprise value", "", "=SUM(C7:C12)"],
        ]
    )
    return out.getvalue()


LESSONS = [
    (
        "Forensic accounting",
        "Compare receivables growth with sales growth. If sales rise 10% but receivables double, inspect cut-off dates and subsequent collections before inferring misconduct.",
        "/learn/lab/course#reports",
    ),
    (
        "Investment banking",
        "An adviser compares cash flow value with transaction multiples, checks debt capacity and negotiates terms. A lender tests repayment even in a downturn. Raise the purchase multiple and compare the funding gap.",
        "#deal",
    ),
    (
        "Private equity",
        "Leverage magnifies gains and losses. Compare an all-equity purchase with one funded half by debt. Hold exit value fixed to isolate the effect of leverage.",
        "#deal",
    ),
    (
        "Yield curve",
        "Plot the same issuer’s yields by maturity. An upward slope can reflect expected rates or a term premium. A parallel rise usually hurts longer-duration bonds more.",
        "#bond",
    ),
    (
        "Portfolio theory",
        "Diversification depends on how returns move together. CAPM prices market exposure through beta. A high stand-alone volatility does not imply high beta.",
        "/learn/lab/quant#frontier",
    ),
    (
        "Central banks",
        "Higher policy rates can raise financing costs and reduce demand. Reprice the same cash flow at higher discount rates and examine the sensitivity grid.",
        "/learn/lab/analyst",
    ),
    (
        "Probability",
        "Expected return weights every outcome by its probability. Test how often a 20% gain must occur to offset a 10% loss. A positive mean can coexist with large losses.",
        "#bond",
    ),
    (
        "Market integrity",
        "Repeated large orders cancelled just before execution can warrant a spoofing investigation. Matched trades under common ownership can inflate volume. Preserve order timestamps and distinguish suspicion from evidence.",
        "/learn/lab/course#flags",
    ),
    (
        "Technical analysis",
        "A moving average smooths prices and reacts late. A long lower candle wick suggests a recovery within that bar. Check the surrounding trend and test the signal on unseen data.",
        "/learn/academy/candles",
    ),
    (
        "Spreadsheet modelling",
        "Keep assumptions separate from formulas. Open the CSV in a spreadsheet. Change cell B4 and inspect C13. The discount rate must exceed perpetual growth.",
        "/learn/lab/valuation.csv",
    ),
]
