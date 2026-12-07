"""Bounded educational calculations. Currency inputs use virtual USD."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from .options import european, implied_volatility
from .xirr import calculate as xirr

HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    minimum: str = "0"
    maximum: str = "1000000000"
    integer: bool = False
    choices: tuple = ()
    multiline: bool = False

    def parse(self, raw):
        if self.multiline:
            return raw
        try:
            value = Decimal(raw) if len(raw) <= 40 else Decimal("NaN")
        except InvalidOperation:
            value = Decimal("NaN")
        if not value.is_finite() or not Decimal(self.minimum) <= value <= Decimal(self.maximum):
            raise ValueError(f"{self.label} must be between {self.minimum} and {self.maximum}.")
        if self.integer and value != value.to_integral_value():
            raise ValueError(f"{self.label} must be a whole number.")
        return int(value) if self.integer else value


@dataclass(frozen=True)
class Calculator:
    name: str
    formula: str
    fields: tuple
    compute: object


def compound(principal, rate, years, periods):
    value = principal * (1 + rate / HUNDRED / periods) ** (years * periods)
    return (("Ending balance", value, "USD"), ("Interest earned", value - principal, "USD"))


def sip(payment, rate, months):
    monthly = rate / HUNDRED / 12
    contributed = payment * months
    value = Decimal(0)
    for _ in range(months):
        value = value * (1 + monthly) + payment
    return (("Ending balance", value, "USD"), ("Contributions", contributed, "USD"),
            ("Investment growth", value - contributed, "USD"))


def cagr(start, end, years):
    return (("Annualized growth", ((end / start) ** (1 / Decimal(years)) - 1) * HUNDRED, "%"),)


def inflation(amount, rate, years):
    factor = (1 + rate / HUNDRED) ** years
    return (("Future cost of the same basket", amount * factor, "USD"),
            ("Purchasing power of the original amount", amount / factor, "USD"))


def position(account, risk, entry, stop):
    if entry == stop:
        raise ValueError("Entry and stop prices must differ.")
    budget = account * risk / HUNDRED
    shares = min(budget / abs(entry - stop), account / entry).to_integral_value(rounding=ROUND_FLOOR)
    return (("Whole shares", shares, "shares"), ("Capital required", shares * entry, "USD"),
            ("Modeled loss at stop", shares * abs(entry - stop), "USD"))


def margin(notional, initial, maintenance):
    if maintenance > initial:
        raise ValueError("Maintenance margin cannot exceed initial margin.")
    return (("Initial collateral", notional * initial / HUNDRED, "USD"),
            ("Maintenance collateral", notional * maintenance / HUNDRED, "USD"))


def short(shares, entry, cover, rate, days, fees):
    gross = shares * (entry - cover)
    borrow = shares * entry * rate / HUNDRED * days / 365
    return (("Gross P&L", gross, "USD"), ("Borrow cost", borrow, "USD"),
            ("Net P&L", gross - borrow - fees, "USD"))


def dividend(shares, distribution, price):
    return (("Annual income", shares * distribution, "USD"),
            ("Annual dividend yield", distribution / price * HUNDRED, "%"))


def brokerage(notional, bps, fixed):
    return (("Total brokerage", notional * bps / 10000 + fixed, "USD"),)


def allocation(portfolio, target, current):
    target_value = portfolio * target / HUNDRED
    if current > portfolio:
        raise ValueError("Current allocation cannot exceed the portfolio value.")
    return (("Target allocation", target_value, "USD"),
            ("Trade amount (positive to buy)", target_value - current, "USD"))


def option_payoff(strike, premium, expiry_price, contracts, multiplier, kind, side):
    direction = 1 if kind == 1 else -1
    intrinsic = max(Decimal(0), direction * (expiry_price - strike))
    position_sign = 1 if side == 1 else -1
    return (("Gross intrinsic value", intrinsic * contracts * multiplier, "USD"),
            ("Position P&L at expiry", position_sign * (intrinsic - premium) * contracts * multiplier, "USD"))


def bond_yield(price, face, coupon_rate, years):
    coupon = face * coupon_rate / HUNDRED

    def present_value(rate):
        factor = 1 / (1 + rate)
        discount = Decimal(1)
        value = Decimal(0)
        for _ in range(years):
            discount *= factor
            value += discount * coupon
        return value + face * discount

    low, high = Decimal("-0.99"), Decimal(100)
    if not present_value(high) <= price <= present_value(low):
        raise ValueError("Yield is outside the supported range of −99% to 10,000%.")
    for _ in range(110):
        midpoint = (low + high) / 2
        if present_value(midpoint) > price:
            low = midpoint
        else:
            high = midpoint
    return (("Annual yield to maturity", (low + high) * HUNDRED / 2, "%"),
            ("Annual coupon", coupon, "USD"))


def option_price(spot, strike, days, rate, dividends, volatility, kind):
    if 0 < volatility < Decimal("0.0001"):
        raise ValueError("Enter zero volatility or at least 0.0001%.")
    quote = european(float(spot), float(strike), days, float(rate / HUNDRED),
                     float(dividends / HUNDRED), float(volatility / HUNDRED), 1 if kind == 1 else -1)
    return (("Theoretical premium per unit", quote.price, "USD"), ("Delta", quote.delta, "ratio"),
            ("Gamma", quote.gamma, "ratio"), ("Theta per calendar day", quote.theta, "USD"),
            ("Vega per volatility point", quote.vega, "USD"), ("Rho per rate point", quote.rho, "USD"))


def option_iv(spot, strike, days, rate, dividends, premium, kind):
    volatility = implied_volatility(float(spot), float(strike), days, float(rate / HUNDRED),
                                    float(dividends / HUNDRED), float(premium), 1 if kind == 1 else -1)
    return (("Annual implied volatility", volatility * 100, "%"),)


OPTION_MARKET = (
    Field("spot", "Underlying price (USD)", "0.01"), Field("strike", "Strike (USD)", "0.01"),
    Field("days", "Calendar days to expiry", "0", "3650", True),
    Field("rate", "Annual risk-free rate (%)", "-50", "100"), Field("dividends", "Continuous dividend yield (%)", "0", "100"),
)
OPTION_KIND = Field("kind", "Option type", "1", "2", True, (("1", "Call"), ("2", "Put")))

RATE = Field("rate", "Annual rate (%)", "-95", "100")
YEARS = Field("years", "Years", "1", "100", True)
SHARES = Field("shares", "Whole shares", "0", "1000000000", True)
ENTRY = Field("entry", "Entry price (USD)", "0.01")

CALCULATORS = {
    "compound-interest": Calculator("Compound interest",
        "Ending balance = principal × (1 + annual rate ÷ periods per year) raised to the total number of periods.",
        (Field("principal", "Principal (USD)"), RATE, YEARS,
         Field("periods", "Compounding periods per year", "1", "365", True)), compound),
    "sip": Calculator("Monthly SIP",
        "Contributions occur at month-end. Each grows at the annual rate divided by 12 for its remaining months. At zero return, the balance equals total contributions.",
        (Field("payment", "Monthly contribution (USD)"), RATE,
         Field("months", "Months", "1", "1200", True)), sip),
    "cagr": Calculator("Compound annual growth rate",
        "Annual growth = (ending value ÷ beginning value) raised to 1 ÷ years, minus 1. Assumes no intermediate cash flows.",
        (Field("start", "Beginning value (USD)", "0.01"), Field("end", "Ending value (USD)"), YEARS), cagr),
    "inflation": Calculator("Inflation",
        "Future cost multiplies the amount by (1 + annual inflation) raised to years. Future purchasing power divides by the same factor.",
        (Field("amount", "Current amount (USD)"), Field("rate", "Annual inflation (%)", "-20", "100"), YEARS), inflation),
    "position-size": Calculator("Position size",
        "Divide the cash risk budget by the distance between entry and stop. Round down to whole shares and cap at available cash. Gaps and trading costs may increase realized losses.",
        (Field("account", "Available cash (USD)"), Field("risk", "Risk budget (%)", "0", "100"),
         ENTRY, Field("stop", "Stop price (USD)", "0.01")), position),
    "margin": Calculator("Margin collateral",
        "Multiply notional exposure by each collateral rate. This uses the supplied model rates for both initial and maintenance margin.",
        (Field("notional", "Notional exposure (USD)"), Field("initial", "Initial margin (%)", "0", "100"),
         Field("maintenance", "Maintenance margin (%)", "0", "100")), margin),
    "short-pnl": Calculator("Short-sale P&L",
        "Gross P&L = shares × (entry − cover). Subtract fees and simple borrow cost on entry notional using a 365-day year. Short losses are theoretically unlimited.",
        (SHARES, ENTRY, Field("cover", "Cover price (USD)", "0.01"), Field("rate", "Annual borrow rate (%)", "0", "1000"),
         Field("days", "Calendar days", "0", "36500", True), Field("fees", "Other fees (USD)")), short),
    "dividend": Calculator("Dividend income and yield",
        "Multiply shares by annual distributions per share for income. Divide distributions per share by share price for yield. Assumes unchanged distributions and excludes taxes.",
        (SHARES, Field("distribution", "Annual distribution per share (USD)"),
         Field("price", "Share price (USD)", "0.01")), dividend),
    "brokerage": Calculator("Brokerage",
        "Brokerage = fixed fee + notional × commission basis points ÷ 10,000.",
        (Field("notional", "Trade notional (USD)"), Field("bps", "Commission (basis points)", "0", "10000"),
         Field("fixed", "Fixed fee (USD)")), brokerage),
    "allocation": Calculator("Portfolio allocation",
        "Target value = portfolio × target weight. Subtract the current holding value to estimate how much to buy or sell.",
        (Field("portfolio", "Portfolio value (USD)"), Field("target", "Target weight (%)", "0", "100"),
         Field("current", "Current holding value (USD)")), allocation),
    "option-payoff": Calculator("Single-option expiry payoff",
        "Intrinsic value is the positive difference between spot and strike for a call, or strike and spot for a put. Subtract premium per unit for a long and reverse the sign for a short.",
        (Field("strike", "Strike (USD)", "0.01"), Field("premium", "Premium per unit (USD)"),
         Field("expiry_price", "Underlying at expiry (USD)"), Field("contracts", "Contracts", "1", "1000000", True),
         Field("multiplier", "Units per contract", "1", "10000", True),
         OPTION_KIND,
         Field("side", "Position", "1", "2", True, (("1", "Long"), ("2", "Short")))), option_payoff),
    "bond-yield": Calculator("Bond yield to maturity",
        "Solve for the annual discount rate that equates price to the present value of annual coupons plus face value. Assumes whole years, par redemption, and no accrued interest or default.",
        (Field("price", "Price (USD)", "0.01"), Field("face", "Face value (USD)", "0.01"),
         Field("coupon_rate", "Annual coupon (%)", "0", "100"), YEARS), bond_yield),
    "xirr": Calculator("Dated cash-flow return (XIRR)",
        "Enter one YYYY-MM-DD, amount pair per line. Use negative amounts for investments and positive amounts for receipts, including the final value. XIRR sets total discounted cash flow to zero using actual days over 365. The calculator supports one sign change after netting same-day flows.",
        (Field("cashflows", "Dated cash flows (USD)", multiline=True),), xirr),
    "option-pricing": Calculator("European option pricing and Greeks",
        "Black–Scholes–Merton discounts the weighted stock and strike values using constant volatility, interest rate and continuous dividend yield. Exercise occurs only at expiry. Time is in calendar days over 365. At expiry or zero volatility, only the limiting price is shown. Positive volatility must be at least 0.0001%.",
        (*OPTION_MARKET, Field("volatility", "Annual volatility (%)", "0", "500"), OPTION_KIND), option_price),
    "option-iv": Calculator("European option implied volatility",
        "Find the annual volatility that matches the supplied premium under Black–Scholes–Merton. Uses calendar days over 365 and constant rates and continuous dividend yield. The premium must fall strictly within the model bounds.",
        (*OPTION_MARKET, Field("premium", "Observed premium per unit (USD)"), OPTION_KIND), option_iv),
}
