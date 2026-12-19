"""Centralized educational capability registry, prerequisites and server enforcement.

A capability is a real, implemented FinOS feature area. New accounts receive the
foundation experience only. Everything else unlocks from completed lessons,
capability assessments (80% default), essential risk questions and practical
exercises. Existing accounts are migrated from their recorded progress and keep
read/reduce access to positions they already hold.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from flask import abort, current_app, g, has_request_context, jsonify, request

from .db import get_db
from .lessons import BY_SLUG

DEFAULT_MASTERY = 0.8
LESSON_PASS = 0.7
FOUNDATION = "foundation"

# Ordered capability registry. `endpoints` are guarded centrally; asset-class and
# order-type checks are applied in addition by the trading routes.
CAPABILITIES = {
    "market_basics": {
        "title": "Stocks and company profiles",
        "level": 1,
        "level_name": "Market Beginner",
        "summary": "Discover companies, read profiles and understand ownership and prices.",
        "concepts": [
            ("A share is ownership", "Buying a share makes you a part owner of a company. You are not lending money; you own a small slice."),
            ("Prices come from buyers and sellers", "An exchange matches buyers and sellers. The price moves as their expectations change."),
            ("Risk is real", "A share price can fall, and you can lose part of what you invested. Understanding the business comes before acting."),
        ],
        "lessons": ["investment-basics"],
        "exercise": None,
        "extra_questions": [
            ("Which statement best describes a share of stock?", ["A loan to a company", "An ownership stake in a company", "A guaranteed monthly payment"], 1, "A share is part ownership of a company.", False),
            ("Where are shares usually bought and sold?", ["A bank branch", "A stock exchange", "A tax office"], 1, "Exchanges match buyers and sellers.", False),
            ("What does a share price mainly reflect right now?", ["Guaranteed future profit", "What buyers and sellers agree it is worth", "The number of employees"], 1, "Prices are current agreements between buyers and sellers.", False),
            ("If a company performs poorly, what can happen to its share price?", ["It always rises", "It can fall and you can lose money", "The exchange guarantees it"], 1, "Share prices can fall, which is why investment risk matters.", False),
        ],
        "unlock_message": "Market discovery unlocked! You can now explore companies and read their profiles.",
        "endpoints": ["markets", "ticket", "instrument_api", "catalog", "catalog_params", "search_catalog", "candle_api", "insights.overview", "watchlist.update", "learn.company_comparison"],
        "nav": ["insights.overview", "markets"],
    },
    "stock_trading": {
        "title": "Guided stock paper trading",
        "level": 2,
        "level_name": "First Investor",
        "summary": "Buy and sell virtual stocks, understand fees, settlement and basic risk.",
        "concepts": [
            ("Start with a plan", "Write down why you are buying, how much you could lose and when you would sell."),
            ("Fees and settlement", "Fees reduce your result. Sale proceeds settle on the next session before you can spend them."),
            ("Small size first", "Risking a small slice of your practice account lets you learn without one mistake wiping you out."),
        ],
        "lessons": ["orders", "fees-and-slippage", "settlement", "pnl", "risk"],
        "exercise": "guided_trade",
        "extra_questions": [
            ("Why write your thesis, risk and exit plan before trading?", ["To guarantee a profit", "To decide before emotions take over", "To avoid all fees"], 1, "A plan is made before the outcome is known.", False),
            ("You buy a stock with money you may need next month. What is the main risk?", ["Prices can fall before you need the money", "The exchange refunds losses", "Stocks can never fall"], 0, "Short horizons leave little time to recover from a fall.", True),
            ("How much should a beginner risk on one idea?", ["The entire account", "A small part of the account they could afford to lose", "Borrowed money"], 1, "Small risk per trade helps you survive mistakes.", True),
            ("What does a trading fee do to your result?", ["It increases every gain", "It reduces your result, so a trade must overcome costs", "It has no effect"], 1, "Costs must be covered before a gain is real.", False),
        ],
        "unlock_message": "Stock trading unlocked! You now understand the basics. Try your first practice trade.",
        "endpoints": ["spot_orders", "amend_spot_order", "cancel_spot_order"],
        "nav": [],
    },
    "funds_allocation": {
        "title": "ETFs, funds and portfolio allocation",
        "level": 3,
        "level_name": "Portfolio Builder",
        "summary": "Use funds and ETFs, diversify holdings and compare against a benchmark.",
        "concepts": [
            ("Funds hold baskets", "An ETF or mutual fund can hold many assets at once, which spreads risk across them."),
            ("Concentration", "If one holding dominates your portfolio, its price decides your result."),
            ("Allocation and rebalancing", "A target mix and a consistent rebalancing rule keep risk from drifting."),
        ],
        "lessons": ["diversification", "portfolio-review"],
        "exercise": "funds_concentration",
        "extra_questions": [
            ("An ETF and a mutual fund are both...", ["Single company shares", "Baskets of many assets", "Government guarantees"], 1, "Both can hold a diversified basket.", False),
            ("What is the main benefit of diversification?", ["Guaranteed returns", "One bad position hurts less of the total portfolio", "It removes all risk"], 1, "Diversifying spreads risk, though it does not remove it.", False),
            ("One stock is 70% of your portfolio. What is your main risk?", ["Concentration risk", "No risk", "Only settlement risk"], 0, "A single holding can dominate the outcome.", False),
            ("What does rebalancing do?", ["Moves weights back toward your target plan", "Guarantees a profit", "Removes all fees"], 0, "Rebalancing restores planned weights.", False),
        ],
        "unlock_message": "Funds and allocation unlocked! Explore ETFs, mutual funds and diversification.",
        "endpoints": [],
        "nav": [],
    },
    "market_explorer": {
        "title": "Bonds, crypto, forex and IPOs",
        "level": 4,
        "level_name": "Market Explorer",
        "summary": "Explore bonds, cryptocurrencies, currency pairs and new listings.",
        "concepts": [
            ("Bonds and rates", "A bond is a loan to an issuer. When market rates rise, existing bond prices usually fall."),
            ("Currencies", "A currency pair quotes how much of one currency buys another."),
            ("Crypto and IPOs", "These markets can be volatile. New listings can trade far from their offer price."),
        ],
        "lessons": ["bonds-and-rates", "forex-crypto", "ipos"],
        "exercise": "currency_conversion",
        "extra_questions": [
            ("What is a bond?", ["An ownership share", "A loan to an issuer that usually pays interest", "A stock exchange"], 1, "Bondholders lend money to the issuer.", False),
            ("When market interest rates rise, what usually happens to an existing bond's price?", ["It rises", "It falls", "Nothing changes"], 1, "Newer bonds pay more, so older lower-coupon bonds fall in price.", False),
            ("What does an IPO represent?", ["A company selling shares to the public for the first time", "A bank paying interest", "A currency exchange"], 0, "An IPO is a first public share sale.", False),
            ("In EUR/USD, what does the quote show?", ["How many euros equal one dollar", "How many US dollars one euro costs", "The price of gold"], 1, "The base currency is one euro.", False),
        ],
        "unlock_message": "Market explorer unlocked! Bonds, crypto, forex and IPOs are now available.",
        "endpoints": ["ipo.index", "ipo.subscribe", "real_labs.india", "real_labs.lessons", "real_labs.lesson_topic", "real_labs.exercises", "real_labs.exercise", "real_labs.generate"],
        "nav": ["ipo.index"],
    },
    "advanced_orders": {
        "title": "Limit, stop orders, charts and alerts",
        "level": 5,
        "level_name": "Skilled Trader",
        "summary": "Use limit and stop orders, indicators, chart tools and price alerts.",
        "concepts": [
            ("Limit orders", "A limit order sets the most you will pay or the least you will accept. It may stay pending or never fill."),
            ("Stop orders", "A stop becomes a market order when triggered. In a gap it can fill worse than the trigger."),
            ("Indicators and alerts", "Indicators describe past price behaviour. They do not guarantee what happens next."),
        ],
        "lessons": ["orders", "alerts", "volatility"],
        "exercise": "limit_order",
        "extra_questions": [
            ("You want to buy only if a stock drops to $95. Which order fits?", ["Market buy", "Buy limit at $95", "Sell stop at $95"], 1, "A buy limit caps the price you pay.", False),
            ("What does a stop order do when triggered?", ["Becomes a market order", "Cancels itself", "Always fills at the trigger price"], 0, "A stop becomes a market order once triggered.", False),
            ("Why can a stop order fill below its trigger?", ["Prices can gap or move quickly before execution", "The broker refunds the difference", "Stops never fill below trigger"], 0, "A stop is a trigger, not a guaranteed price.", True),
            ("A limit order may...", ["Always fill immediately", "Never fill if the market does not reach your price", "Guarantee a profit"], 1, "A limit order only fills at your price or better.", False),
            ("What does a high RSI often suggest?", ["The price may have risen quickly, but it does not guarantee a fall", "The stock must fall tomorrow", "The company is bankrupt"], 0, "RSI is a descriptive indicator, not a prediction.", False),
        ],
        "unlock_message": "Advanced orders unlocked! You can now use limit and stop orders, chart tools and alerts.",
        "endpoints": ["depth_ticket", "depth_receipt", "derivs.charts", "pro.alerts", "pro.delete_alert", "pro.delivery"],
        "nav": ["pro.alerts", "derivs.charts"],
    },
    "fundamental_analysis": {
        "title": "Financial statements and research",
        "level": 6,
        "level_name": "Financial Analyst",
        "summary": "Read financial statements, value businesses and study economic data.",
        "concepts": [
            ("Statements tell a story", "Revenue, profit, operating cash flow and debt together describe how a business works."),
            ("Cash beats opinion", "Compare reported profit with cash flow to see whether earnings turn into cash."),
            ("Economics and history", "Macro data and historical prices give context, but they do not predict the future."),
        ],
        "lessons": ["company-analysis", "volatility"],
        "exercise": "free_cash_flow",
        "extra_questions": [
            ("Revenue is $120m and net income is $12m. What is net margin?", ["5%", "10%", "20%"], 1, "12 divided by 120 is 10%.", False),
            ("Operating cash flow is $14m and capital spending is $9m. Simple free cash flow is...", ["$23m", "$5m", "$14m"], 1, "14 minus 9 equals 5.", False),
            ("A P/E ratio of 20 means...", ["A guaranteed 20% return", "The market values shares at 20 times annual earnings", "The company has 20 employees"], 1, "P/E compares price with earnings per share.", False),
            ("Why compare profit with operating cash flow?", ["Cash flow helps show whether reported profit turns into real cash", "They are always identical", "Cash flow is always higher"], 0, "Cash flow can reveal earnings quality.", False),
        ],
        "unlock_message": "Financial analysis unlocked! You can now use statements, macro labs and research tools.",
        "endpoints": [
            "replay.index", "replay.detail", "replay.submit", "replay.step", "replay.fork",
            "replay.restart", "replay.cancel", "replay.settle", "replay.receipt",
            "real_labs.strategies", "real_labs.macro_lab", "real_labs.fundamentals",
            "real_labs.portfolio_lab", "real_labs.scenarios",
            "pro.analytics", "market_data.research", "market_data.providers",
            "learn.desk",
        ],
        "nav": ["pro.analytics", "replay.index", "market_data.research"],
    },
    "short_selling": {
        "title": "Short selling",
        "level": 7,
        "level_name": "Advanced Trader",
        "summary": "Understand borrowing, collateral, buy-to-cover and unlimited risk.",
        "concepts": [
            ("Borrow and sell", "A short seller borrows an asset, sells it, and later buys it back to return it."),
            ("Losses can grow without limit", "Because a price has no ceiling, a short position's theoretical loss is unlimited."),
            ("Collateral and margin", "Cash or collateral is held while the short is open and can be lost if prices rise."),
        ],
        "lessons": ["shorts"],
        "exercise": "short_adverse",
        "extra_questions": [
            ("How does short selling work?", ["You buy shares and wait for a rise", "You borrow an asset, sell it and later buy it back", "You lend money to a company"], 1, "Shorting sells borrowed assets and buys them back later.", False),
            ("What is the theoretical maximum loss on a short position?", ["The amount you sold it for", "Zero", "Unlimited, because price can rise without a ceiling"], 2, "A price can rise without limit.", True),
            ("What happens if the shorted asset's price rises sharply?", ["You profit", "Your loss grows and collateral may be at risk", "The exchange refunds you"], 1, "Rising prices create losses on a short.", True),
            ("How do you close a short position?", ["Sell more shares", "Buy back or cover the borrowed asset", "Wait for it to expire"], 1, "Closing a short means buying it back.", True),
            ("What is collateral in a short sale?", ["A fee paid to the exchange", "Cash or assets held to cover potential losses", "A guaranteed profit"], 1, "Collateral protects against losses on the borrowed position.", False),
        ],
        "unlock_message": "Short selling unlocked. Remember: losses on a short can be unlimited.",
        "endpoints": ["derivs.shorts"],
        "nav": ["derivs.shorts"],
    },
    "derivatives": {
        "title": "Options, spreads and written options",
        "level": 8,
        "level_name": "Derivatives Learner",
        "summary": "Understand calls, puts, strikes, premiums, expiry, payoff and collateral.",
        "concepts": [
            ("Rights and obligations", "A buyer of an option has a right. A writer takes on an obligation and posts collateral."),
            ("Strike, premium and expiry", "The strike sets the trade price, the premium is the option's cost and expiry limits its life."),
            ("Maximum loss", "A long option can lose at most its premium. Written options can carry much larger or unlimited risk."),
        ],
        "lessons": ["options", "spreads"],
        "exercise": "options_payoff",
        "extra_questions": [
            ("What is an option?", ["An obligation to buy a stock", "A right, but not an obligation, to buy or sell at a set price before expiry", "A loan to a company"], 1, "An option is a right.", True),
            ("When you buy a call option, what is your maximum loss?", ["Unlimited", "The premium you paid", "The strike price"], 1, "A long option's maximum loss is the premium.", True),
            ("A call option gives the buyer the right to...", ["Sell at the strike", "Buy at the strike", "Receive a dividend"], 1, "A call is a right to buy.", True),
            ("What is an option's strike price?", ["The price at which the underlying can be bought or sold", "The option's trading fee", "The stock's opening price"], 0, "The strike is the agreed exercise price.", False),
            ("Writing a naked option can...", ["Only ever make money", "Carry large or potentially unlimited risk depending on the option and collateral", "Have no collateral requirement"], 1, "Writers can face large or unlimited losses.", True),
            ("One standard option contract usually covers how many shares?", ["1", "10", "100"], 2, "The standard multiplier is 100 shares.", False),
            ("A long call's payoff at expiry becomes positive when...", ["Price exceeds strike plus premium", "Price falls below strike", "Price equals strike"], 0, "The stock must rise enough to cover the premium too.", False),
        ],
        "unlock_message": "Options trading unlocked! Start with small contracts and check maximum loss first.",
        "endpoints": ["derivs.options", "derivs.option_strategy", "derivs.option_spread", "derivs.option_write", "derivs.option_trade"],
        "nav": ["derivs.options"],
    },
    "futures": {
        "title": "Futures contracts",
        "level": 8,
        "level_name": "Derivatives Learner",
        "summary": "Understand futures contracts, expiry, multipliers, margin and mark-to-market.",
        "concepts": [
            ("A contract for later", "Futures are agreements to buy or sell an asset at a fixed price on a future date."),
            ("Multiplier and margin", "One contract represents a set quantity. Margin is a deposit, not your maximum risk."),
            ("Mark-to-market", "Gains and losses are settled as prices move. A small price change on a large contract value can exceed your margin."),
        ],
        "lessons": [],
        "exercise": "futures_scenario",
        "extra_questions": [
            ("What is a futures contract?", ["A right without obligation", "A standardized agreement to buy or sell an asset at a set price on a future date", "A savings account"], 1, "Futures create an obligation for a future date.", True),
            ("What is a contract multiplier?", ["A fee per trade", "The amount of the underlying represented by one contract", "The number of days until expiry"], 1, "The multiplier sets how much one contract covers.", True),
            ("What does mark-to-market mean for futures?", ["Gains or losses are credited or debited as prices move and margin must be maintained", "The price never changes", "You only settle at expiry with no adjustments"], 0, "Futures are revalued as the market moves.", True),
            ("Why can leverage make futures losses exceed your initial margin?", ["A small price move on a large contract value can exceed the margin posted", "Multipliers are always zero", "Futures cannot lose money"], 0, "Leverage magnifies gains and losses.", True),
            ("What happens at futures expiry?", ["The contract may be cash-settled or delivered per its rules", "The contract automatically doubles", "The price resets to zero"], 0, "Expiry follows the contract specification.", False),
        ],
        "unlock_message": "Futures practice unlocked. Remember that margin is not a limit on your losses.",
        "endpoints": [],
        "nav": [],
    },
    "strategy_labs": {
        "title": "Backtesting and strategy design",
        "level": 9,
        "level_name": "Strategy Developer",
        "summary": "Test rules on history, measure drawdown and avoid overfitting.",
        "concepts": [
            ("Test on history", "A backtest shows how a rule behaved on past data. It does not prove future results."),
            ("Drawdown matters", "A large fall from a peak can be harder to endure than a modest return is rewarding."),
            ("Holdout and overfitting", "Keep unseen data separate. A rule tuned to fit past noise usually fails later."),
        ],
        "lessons": ["backtests", "volatility", "journal"],
        "exercise": "drawdown_calc",
        "extra_questions": [
            ("What does drawdown measure?", ["The biggest fall from a peak to a later trough", "Total revenue", "A trading fee"], 0, "Drawdown is a peak-to-trough decline.", False),
            ("What is overfitting in backtesting?", ["Making a rule fit past noise so it fails on new data", "A type of stop order", "A guarantee of future returns"], 0, "Overfitting fits noise, not a durable pattern.", False),
            ("Why keep a holdout period?", ["To test whether a rule works on data not used to choose it", "To increase fees", "To guarantee profits"], 0, "A holdout checks out-of-sample behaviour.", False),
            ("Does a good backtest guarantee future results?", ["Yes", "No - markets and conditions change", "Only for bonds"], 1, "Past results do not guarantee future performance.", False),
        ],
        "unlock_message": "Strategy Lab unlocked! Test ideas on history and compare with a holdout period.",
        "endpoints": [
            "labs.index", "labs.create", "labs.report", "labs.monte_carlo", "labs.monte_carlo_report",
            "real_labs.strategies",
        ],
        "nav": ["labs.index"],
    },
    "ai_delegation": {
        "title": "Delegated AI practice controls",
        "level": 10,
        "level_name": "Advanced Practitioner",
        "summary": "Understand AI limits and separately authorize bounded virtual delegation.",
        "concepts": [
            ("Delegation is separate", "Passing lessons never gives the AI permission to trade. You must explicitly grant narrow limits and can revoke them."),
            ("AI limits", "The model can request only allowlisted operations. Server rules enforce capabilities, budgets and receipts."),
            ("Virtual only", "Every FinOS trade is simulated. Never share credentials with the tutor."),
        ],
        "lessons": ["risk", "journal", "behavioral-biases"],
        "exercise": "permissions_tutorial",
        "extra_questions": [
            ("Once you complete educational lessons, can the AI tutor trade automatically?", ["Yes, always", "No - educational progress never grants AI execution permission; you must separately authorize specific limits", "Yes, on real brokerages"], 1, "Educational eligibility is not execution permission.", True),
            ("What should you check before authorizing a delegated virtual trade?", ["Execution rules, position size, risk limits and what the AI cannot do", "Only the AI's confidence", "Nothing"], 0, "Informed authorization needs clear limits.", True),
            ("Which is true about all FinOS trades?", ["They are real market orders", "They are virtual practice transactions, not real financial transactions", "They use your bank account"], 1, "FinOS is a virtual education platform.", True),
            ("What happens if an AI tool requests a locked feature?", ["The server blocks it and explains the educational next step", "The AI silently unlocks it", "The server executes it anyway"], 0, "Server-side capability checks block locked actions.", False),
            ("Why never share an API key or password with the tutor?", ["They are private credentials the tutor never needs", "The tutor needs them to place trades", "They are public"], 0, "Credentials must never be shared or requested.", False),
        ],
        "unlock_message": "Delegation controls unlocked. Remember: AI execution still requires a separate explicit grant.",
        "endpoints": [],
        "nav": [],
    },
}

ORDER = sorted(CAPABILITIES, key=lambda key: (CAPABILITIES[key]["level"], key))

# Asset kinds unlocked by each capability. Stock trading is also gated by
# stock_trading; ETFs/funds by funds_allocation; bonds/crypto/forex by
# market_explorer; futures by futures.
ASSET_CAPABILITY = {
    "Stock": "stock_trading",
    "ETF": "funds_allocation",
    "Fund": "funds_allocation",
    "Bond": "market_explorer",
    "Forex": "market_explorer",
    "Crypto": "market_explorer",
    "Future": "futures",
}

# Extra endpoint-to-capability map (exact Flask endpoint names).
ENDPOINT_CAPABILITY = {
    "replay.index": "fundamental_analysis",
    "pro.analytics": "fundamental_analysis",
    "market_data.research": "fundamental_analysis",
    "market_data.providers": "fundamental_analysis",
    "real_labs.strategies": "strategy_labs",
    "labs.index": "strategy_labs",
    "labs.create": "strategy_labs",
    "labs.report": "strategy_labs",
    "labs.monte_carlo": "strategy_labs",
    "labs.monte_carlo_report": "strategy_labs",
    "advanced.place": "advanced_orders",
}
for _key, _definition in CAPABILITIES.items():
    for _endpoint in _definition["endpoints"]:
        ENDPOINT_CAPABILITY.setdefault(_endpoint, _key)

# School lab pages are served by one endpoint; page-level requirements.
SCHOOL_PAGE_CAPABILITY = {
    "analyst": "fundamental_analysis",
    "valuation": "fundamental_analysis",
    "firm": "fundamental_analysis",
    "course": "fundamental_analysis",
    "quant": "strategy_labs",
    "india": "market_explorer",
    "exchange": "market_explorer",
}

# Blueprint fallbacks for routes not listed individually.
BLUEPRINT_CAPABILITY = {"replay": "fundamental_analysis"}

EXERCISES = {
    "guided_trade": {
        "capability": "stock_trading",
        "title": "Guided practice trade (isolated)",
        "prompt": (
            "This exercise uses a separate $10,000 practice wallet, not your account. "
            "You buy 10 shares at $100 each and pay a $5 fee. Later you sell all 10 shares at $110 each "
            "and pay another $5 fee. What is your net profit in dollars?"
        ),
        "kind": "number",
        "answer": "90",
        "solution": "Buy cost = $1,000 + $5 fee = $1,005. Sale proceeds = $1,100 - $5 fee = $1,095. Net profit = $1,095 - $1,005 = $90.",
    },
    "limit_order": {
        "capability": "advanced_orders",
        "title": "Limit order exercise (isolated)",
        "prompt": (
            "An isolated classroom stock has quotes: Opening $105, Rally $98, Pullback $104. "
            "You place a buy limit for 1 share at $100 that stays open. At what price does it first fill? "
            "Enter the dollar price."
        ),
        "kind": "number",
        "answer": "98",
        "solution": "A buy limit fills at $100 or lower. Opening is $105 (no fill). Rally is $98, so it fills at $98.",
    },
    "funds_concentration": {
        "capability": "funds_allocation",
        "title": "Concentration exercise",
        "prompt": "One stock is 60% of your portfolio and falls 10%. The rest stays flat. By what percentage does the whole portfolio fall? Enter a number.",
        "kind": "number",
        "answer": "6",
        "solution": "60% x 10% = 6% of the whole portfolio.",
    },
    "currency_conversion": {
        "capability": "market_explorer",
        "title": "Currency exercise (isolated)",
        "prompt": "EUR/USD is quoted at 1.0850. How many US dollars is EUR 1,000 worth? Enter a number.",
        "kind": "number",
        "answer": "1085",
        "solution": "1,000 x 1.0850 = $1,085.",
    },
    "free_cash_flow": {
        "capability": "fundamental_analysis",
        "title": "Cash flow exercise",
        "prompt": "Cedar Tools reports $14 million operating cash flow and $9 million capital spending. What is simple free cash flow in millions? Enter a number.",
        "kind": "number",
        "answer": "5",
        "solution": "$14m operating cash flow - $9m capital spending = $5m free cash flow.",
    },
    "short_adverse": {
        "capability": "short_selling",
        "title": "Adverse price move exercise (isolated)",
        "prompt": "You short 10 shares at $100. The price rises to $120. Ignoring fees, what is your loss in dollars? Enter a number.",
        "kind": "number",
        "answer": "200",
        "solution": "You must buy back at $120 to cover. Loss = 10 x ($120 - $100) = $200. Losses can keep growing if price rises further.",
    },
    "options_payoff": {
        "capability": "derivatives",
        "title": "Options payoff exercise (isolated)",
        "prompt": (
            "You buy 1 call contract (100 shares) with a $100 strike for a $4 per-share premium. "
            "At expiry the stock is $110. Ignoring fees, what is your net profit in dollars? Enter a number."
        ),
        "kind": "number",
        "answer": "600",
        "solution": "Intrinsic value = ($110 - $100) x 100 = $1,000. Premium paid = $4 x 100 = $400. Net profit = $600.",
    },
    "futures_scenario": {
        "capability": "futures",
        "title": "Futures mark-to-market exercise (isolated)",
        "prompt": "You are long 1 futures contract with a multiplier of 100 at $50. At settlement the price is $54. Ignoring fees, what is your gain in dollars? Enter a number.",
        "kind": "number",
        "answer": "400",
        "solution": "Gain = ($54 - $50) x 100 = $400. With leverage, a fall would create a loss of similar size.",
    },
    "drawdown_calc": {
        "capability": "strategy_labs",
        "title": "Drawdown exercise",
        "prompt": "An equity curve peaks at $120 and later falls to $90. What is the drawdown in percent? Enter a number.",
        "kind": "number",
        "answer": "25",
        "solution": "($120 - $90) / $120 = 25%.",
    },
    "permissions_tutorial": {
        "capability": "ai_delegation",
        "title": "AI permissions tutorial",
        "prompt": (
            "Read carefully: AI delegation is always optional, bounded by explicit limits and separate from "
            "educational progress. Which statement is correct?"
        ),
        "kind": "choice",
        "choices": [
            "Unlocking this capability automatically lets the AI trade my account.",
            "Educational unlocks never grant AI execution permission; I must separately authorize explicit limits.",
            "The AI can change its own limits or unlock features for me.",
        ],
        "answer": "1",
        "solution": "Educational eligibility and AI execution permission are separate. You must explicitly grant bounded permission, and the server enforces limits. All trades are virtual.",
    },
}


def mastery_threshold():
    """Configurable capability-assessment threshold, default 80%."""
    env = os.environ.get("FINOS_MASTERY_THRESHOLD")
    value = None
    if env:
        try:
            value = float(env)
        except ValueError:
            value = None
    if value is None and has_request_context():
        try:
            row = get_db().execute("SELECT value FROM capability_settings WHERE key='mastery_threshold'").fetchone()
            value = float(row["value"]) if row else DEFAULT_MASTERY
        except Exception:  # noqa: BLE001
            value = DEFAULT_MASTERY
    if value is None:
        value = DEFAULT_MASTERY
    return min(0.95, max(0.5, value))


def definition(key):
    return CAPABILITIES.get(key)


def exists(key):
    return key in CAPABILITIES


def _uid(user_id=None):
    if user_id is not None:
        return user_id
    return g.user["id"] if getattr(g, "user", None) else None


def _cache():
    if has_request_context():
        cache = getattr(g, "_capability_cache", None)
        if cache is None:
            cache = {}
            g._capability_cache = cache
        return cache
    return None


def _invalidate_cache():
    if has_request_context() and hasattr(g, "_capability_cache"):
        g._capability_cache.clear()


def has_capability(key, user_id=None):
    if key == FOUNDATION or key is None:
        return True
    uid = _uid(user_id)
    if uid is None or not exists(key):
        return False
    cache = _cache()
    marker = ("has", uid, key)
    if cache is not None and marker in cache:
        return cache[marker]
    try:
        row = get_db().execute(
            "SELECT source FROM capability_grants WHERE user_id=? AND capability=? AND source!='legacy_exposure'",
            (uid, key),
        ).fetchone()
    except Exception:  # noqa: BLE001
        return False
    value = bool(row)
    if cache is not None:
        cache[marker] = value
    return value


def can_reduce(key, user_id=None):
    """Existing holders may always view and close/reduce legacy exposure."""
    if has_capability(key, user_id):
        return True
    uid = _uid(user_id)
    if uid is None or not exists(key):
        return False
    cache = _cache()
    marker = ("reduce", uid, key)
    if cache is not None and marker in cache:
        return cache[marker]
    row = get_db().execute(
        "SELECT 1 FROM capability_grants WHERE user_id=? AND capability=? AND source='legacy_exposure'",
        (uid, key),
    ).fetchone()
    value = bool(row)
    if cache is not None:
        cache[marker] = value
    return value


def locked_message(key):
    item = CAPABILITIES.get(key)
    if not item:
        return "That feature is not available yet."
    remaining = []
    if item["lessons"]:
        remaining.append("Complete " + ", ".join(BY_SLUG[s][1] for s in item["lessons"] if s in BY_SLUG))
    remaining.append("pass the capability assessment")
    if item.get("exercise"):
        remaining.append("finish the practical exercise")
    return (
        f"{item['title']} is not unlocked yet. "
        + " and ".join(remaining)
        + f". Open the learning roadmap at /learn/roadmap/{key} to continue."
    )


def unlock_events(uid, limit=3):
    rows = get_db().execute(
        "SELECT id, capability, event, detail FROM capability_events WHERE user_id=? AND seen=0 ORDER BY id DESC LIMIT ?",
        (uid, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def pop_unlocks(uid):
    rows = unlock_events(uid)
    if rows:
        with get_db() as db:
            db.executemany(
                "UPDATE capability_events SET seen=1 WHERE id=? AND user_id=?",
                [(row["id"], uid) for row in rows],
            )
    return rows


def grant_capability(key, source, user_id=None):
    """Idempotently grant a capability and record an unlock notification."""
    uid = _uid(user_id)
    if uid is None or not exists(key):
        return False
    db = get_db()
    with db:
        changed = db.execute(
            "INSERT OR IGNORE INTO capability_grants(user_id, capability, source) VALUES(?,?,?)",
            (uid, key, source),
        ).rowcount
        if changed:
            db.execute(
                "INSERT INTO capability_events(user_id, capability, event, detail) VALUES(?,?,?,?)",
                (uid, key, "unlocked", CAPABILITIES[key]["unlock_message"]),
            )
    if changed:
        _invalidate_cache()
    return bool(changed)


def _lesson_done(uid, slug, threshold=LESSON_PASS):
    row = get_db().execute(
        "SELECT best, total FROM lesson_progress WHERE user_id=? AND slug=?", (uid, slug)
    ).fetchone()
    return bool(row and row["total"] and row["best"] * 100 >= row["total"] * threshold * 100)


def assessment_items(key):
    """Deterministic capability assessment: lesson checks plus risk questions."""
    item = CAPABILITIES[key]
    questions = []
    for slug in item["lessons"]:
        lesson = BY_SLUG.get(slug)
        if not lesson:
            continue
        for index, q in enumerate(lesson[8][:1]):
            questions.append({
                "id": f"{slug}:{index}",
                "prompt": q[0],
                "options": list(q[1]),
                "answer": q[2],
                "why": q[3],
                "essential": False,
                "source": lesson[1],
            })
    for index, (prompt, options, answer, why, essential) in enumerate(item["extra_questions"]):
        questions.append({
            "id": f"extra:{index}",
            "prompt": prompt,
            "options": list(options),
            "answer": answer,
            "why": why,
            "essential": essential,
            "source": "Essential risk" if essential else item["title"],
        })
    return questions


def _best_assessment(uid, key):
    rows = get_db().execute(
        "SELECT * FROM assessment_attempts WHERE user_id=? AND capability=? ORDER BY id DESC",
        (uid, key),
    ).fetchall()
    passed = [row for row in rows if row["passed"] and row["essential_ok"]]
    placement = None
    for row in passed:
        try:
            detail = json.loads(row["detail"] or "{}")
        except ValueError:
            detail = {}
        try:
            if "placement" in str(detail.get("mode", "")):
                placement = row
        except Exception:  # noqa: BLE001
            pass
    # A standalone placement pass is stored as its own row when regular attempts fail.
    placement_row = get_db().execute(
        "SELECT * FROM assessment_attempts WHERE user_id=? AND capability=? AND passed=1 AND essential_ok=1 "
        "AND detail LIKE '%placement%' ORDER BY id DESC LIMIT 1",
        (uid, key),
    ).fetchone()
    return (passed[0] if passed else None), (placement_row or placement)


def _exercise_done(uid, exercise):
    if not exercise:
        return True
    row = get_db().execute(
        "SELECT 1 FROM practical_exercises WHERE user_id=? AND exercise=? AND passed=1 LIMIT 1",
        (uid, exercise),
    ).fetchone()
    return bool(row)


def requirements(key, user_id=None):
    """Requirement breakdown for the roadmap UI and server-side evaluation."""
    uid = _uid(user_id)
    item = CAPABILITIES[key]
    lessons = [
        {"slug": slug, "title": BY_SLUG[slug][1] if slug in BY_SLUG else slug, "passed": _lesson_done(uid, slug)}
        for slug in item["lessons"]
    ]
    passed, placement = _best_assessment(uid, key)
    lesson_ok = all(row["passed"] for row in lessons)
    assessment_ok = bool(passed)
    placement_ok = bool(placement)
    exercise_ok = _exercise_done(uid, item.get("exercise"))
    # A placement pass replaces lesson and assessment requirements; the
    # practical exercise remains required because it demonstrates application.
    eligible = (lesson_ok or placement_ok) and (assessment_ok or placement_ok) and exercise_ok
    remaining = []
    if not lesson_ok and not placement_ok:
        remaining.extend({"type": "lesson", "slug": row["slug"], "title": row["title"]} for row in lessons if not row["passed"])
    if not assessment_ok and not placement_ok:
        remaining.append({"type": "assessment", "label": "Pass the capability assessment"})
    if not exercise_ok and item.get("exercise"):
        remaining.append({"type": "exercise", "key": item["exercise"], "label": EXERCISES[item["exercise"]]["title"]})
    return {
        "key": key,
        "capability": item,
        "lessons": lessons,
        "lesson_ok": lesson_ok,
        "assessment_ok": assessment_ok,
        "placement_ok": placement_ok,
        "exercise_ok": exercise_ok,
        "exercise": item.get("exercise"),
        "eligible": eligible,
        "granted": has_capability(key, uid),
        "can_reduce": can_reduce(key, uid),
        "remaining": remaining,
    }


def evaluate_capabilities(user_id=None):
    """Grant every capability whose prerequisites are now satisfied."""
    uid = _uid(user_id)
    if uid is None:
        return []
    granted = []
    for key in ORDER:
        if has_capability(key, uid):
            continue
        try:
            if requirements(key, uid)["eligible"]:
                if grant_capability(key, "assessment", uid):
                    granted.append(key)
        except Exception:  # noqa: BLE001 - evaluation must not break a lesson submission
            continue
    return granted


def record_assessment(key, form, mode="assessment", user_id=None):
    """Grade an assessment; unlimited retries, no penalties."""
    uid = _uid(user_id)
    item = CAPABILITIES[key]
    items = assessment_items(key)
    marks = []
    essentials_ok = True
    answers = []
    for index, question in enumerate(items):
        raw = str(form.get(f"q{index}", "")).strip()
        options = {str(i) for i in range(len(question["options"]))}
        chosen = raw if raw in options else None
        correct = chosen is not None and int(chosen) == question["answer"]
        marks.append(correct)
        if question["essential"] and not correct:
            essentials_ok = False
        answers.append({"id": question["id"], "correct": correct, "essential": question["essential"]})
    score = sum(marks)
    total = len(items)
    threshold = mastery_threshold()
    ratio_ok = total > 0 and score / total >= threshold
    passed = bool(ratio_ok and essentials_ok)
    record = {
        "capability": key,
        "score": score,
        "total": total,
        "passed": int(passed),
        "essential_ok": int(essentials_ok),
        "detail": json.dumps({"mode": mode, "threshold": threshold, "answers": answers}),
    }
    db = get_db()
    with db:
        db.execute(
            "INSERT INTO assessment_attempts(user_id,capability,score,total,passed,essential_ok,detail) "
            "VALUES(?,?,?,?,?,?,?)",
            (uid, key, score, total, record["passed"], record["essential_ok"], record["detail"]),
        )
        if passed:
            db.execute(
                "INSERT INTO capability_events(user_id,capability,event,detail) VALUES(?,?,?,?)",
                (uid, key, "assessment_passed", "Capability assessment passed."),
            )
    unlocked = evaluate_capabilities(uid) if passed else []
    return {
        "key": key,
        "mode": mode,
        "score": score,
        "total": total,
        "threshold": threshold,
        "passed": passed,
        "essential_ok": essentials_ok,
        "marks": marks,
        "unlocked": unlocked,
        "items": items,
        "feedback": [
            {"correct": mark, "why": question["why"], "essential": question["essential"], "prompt": question["prompt"]}
            for mark, question in zip(marks, items)
        ],
    }


def record_exercise(exercise_key, form, user_id=None):
    """Grade one isolated practical exercise and evaluate eligibility."""
    uid = _uid(user_id)
    item = EXERCISES.get(exercise_key)
    if not item:
        return None
    raw = str(form.get("answer", "")).strip()
    expected = item["answer"]
    if item["kind"] == "number":
        try:
            given = float(raw)
            passed = abs(given - float(expected)) < 1e-6
        except ValueError:
            passed = False
    else:
        passed = raw == expected
    db = get_db()
    with db:
        db.execute(
            "INSERT INTO practical_exercises(user_id,exercise,capability,passed,detail) VALUES(?,?,?,?,?)",
            (uid, exercise_key, item["capability"], int(passed), json.dumps({"answer": raw[:40]})),
        )
        if passed:
            db.execute(
                "INSERT INTO capability_events(user_id,capability,event,detail) VALUES(?,?,?,?)",
                (uid, item["capability"], "exercise_passed", item["title"]),
            )
    unlocked = evaluate_capabilities(uid) if passed else []
    return {
        "key": exercise_key,
        "capability": item["capability"],
        "passed": passed,
        "solution": item["solution"],
        "unlocked": unlocked,
    }


def needs_legacy_exposure(uid, key, db=None):
    """Existing positions in a restricted area get read/reduce access."""
    db = db or get_db()
    if key == "derivatives":
        return bool(
            db.execute("SELECT 1 FROM option_positions WHERE user_id=? LIMIT 1", (uid,)).fetchone()
            or db.execute("SELECT 1 FROM option_spreads WHERE user_id=? LIMIT 1", (uid,)).fetchone()
            or db.execute("SELECT 1 FROM option_writes WHERE user_id=? LIMIT 1", (uid,)).fetchone()
        )
    if key == "short_selling":
        return bool(db.execute("SELECT 1 FROM short_positions WHERE user_id=? LIMIT 1", (uid,)).fetchone())
    if key == "futures":
        return bool(
            db.execute(
                "SELECT 1 FROM positions p WHERE p.user_id=? AND p.symbol IN "
                "('CL','BZ','NG','GC','SI','HG','ZC','ZW','ES','NQ','PL','PA','HO','KC','CT','ZS','CC','YM') LIMIT 1",
                (uid,),
            ).fetchone()
        )
    if key == "advanced_orders":
        return bool(
            db.execute("SELECT 1 FROM spot_limits WHERE user_id=? AND order_type!='market' LIMIT 1", (uid,)).fetchone()
            or db.execute("SELECT 1 FROM spot_depth_orders WHERE user_id=? LIMIT 1", (uid,)).fetchone()
        )
    if key in ("funds_allocation", "market_explorer"):
        kinds = ("ETF", "Fund") if key == "funds_allocation" else ("Bond", "Forex", "Crypto")
        from .content import ASSETS

        symbols = [asset.symbol for asset in ASSETS.values() if asset.kind in kinds]
        if symbols:
            placeholders = ",".join("?" for _ in symbols)
            if db.execute(
                f"SELECT 1 FROM positions WHERE user_id=? AND symbol IN ({placeholders}) LIMIT 1",
                (uid, *symbols),
            ).fetchone():
                return True
        if key == "market_explorer":
            # Existing sourced paper positions or open paper orders get view/cancel access.
            classes = ("bond", "forex", "crypto", "commodity")
            if db.execute(
                "SELECT 1 FROM real_positions WHERE user_id=? AND units_milliunits>0 "
                "AND asset_class IN ('bond','forex','crypto','commodity') LIMIT 1",
                (uid,),
            ).fetchone():
                return True
            if db.execute(
                "SELECT 1 FROM real_orders WHERE user_id=? AND status='open' LIMIT 1", (uid,)
            ).fetchone():
                return True
        return False
    return False


def migrate_existing_users(connection):
    """Grant capabilities from existing recorded progress and legacy positions once."""
    rows = connection.execute(
        "SELECT u.id FROM users u LEFT JOIN progression_state s ON s.user_id=u.id WHERE s.user_id IS NULL"
    ).fetchall()
    if not rows:
        return
    for row in rows:
        uid = row["id"] if hasattr(row, "keys") else row[0]
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            for key in ORDER:
                item = CAPABILITIES[key]
                lessons_ok = True
                for slug in item["lessons"]:
                    progress = connection.execute(
                        "SELECT best,total FROM lesson_progress WHERE user_id=? AND slug=?", (uid, slug)
                    ).fetchone()
                    best = progress[0] if progress is not None and not hasattr(progress, "keys") else (progress["best"] if progress else None)
                    total = progress[1] if progress is not None and not hasattr(progress, "keys") else (progress["total"] if progress else None)
                    if not progress or not total or best * 100 < total * LESSON_PASS * 100:
                        lessons_ok = False
                        break
                if lessons_ok and item["lessons"]:
                    connection.execute(
                        "INSERT OR IGNORE INTO capability_grants(user_id,capability,source) VALUES(?,?,?)",
                        (uid, key, "migration"),
                    )
                if needs_legacy_exposure(uid, key, connection):
                    connection.execute(
                        "INSERT OR IGNORE INTO capability_grants(user_id,capability,source) VALUES(?,?,?)",
                        (uid, key, "legacy_exposure"),
                    )
            connection.execute("INSERT OR IGNORE INTO progression_state(user_id) VALUES(?)", (uid,))


def init_new_user(connection, uid):
    """New accounts begin with foundation capabilities only and no AI execution permission."""
    connection.execute("INSERT OR IGNORE INTO progression_state(user_id) VALUES(?)", (uid,))
    connection.execute(
        "INSERT OR IGNORE INTO agent_preferences(user_id,direct_control) VALUES(?,0)", (uid,)
    )


def visible_kinds(user_id=None):
    kinds = set()
    if has_capability("market_basics", user_id):
        kinds.add("Stock")
    if has_capability("funds_allocation", user_id):
        kinds.update(("ETF", "Fund"))
    if has_capability("market_explorer", user_id):
        kinds.update(("Bond", "Forex", "Crypto"))
    if has_capability("futures", user_id):
        kinds.add("Future")
    return kinds


def asset_capability(symbol_or_asset):
    """Return the capability needed to open new exposure in an asset."""
    from .content import ASSETS

    asset = ASSETS.get(symbol_or_asset) if isinstance(symbol_or_asset, str) else symbol_or_asset
    if asset is None:
        return None
    return ASSET_CAPABILITY.get(asset.kind, "stock_trading")


def can_trade_asset(symbol, side="buy", order_type="market", user_id=None):
    """Check capability and legacy reduce-only rules for a synthetic order."""
    from .content import ASSETS

    asset = ASSETS.get(symbol)
    if asset is None:
        return False, "Unknown instrument."
    key = asset_capability(asset)
    if has_capability(key, user_id):
        # Advanced order types require their own capability.
        simple = str(order_type or "market").lower()
        if simple not in ("market",):
            if not has_capability("advanced_orders", user_id):
                return False, locked_message("advanced_orders")
        return True, ""
    if str(side).lower() == "sell" and can_reduce(key, user_id):
        # Legacy holders may reduce/close existing exposure only.
        return True, ""
    return False, locked_message(key)


def required_capability(endpoint, page=None):
    if not endpoint:
        return None
    if endpoint in ENDPOINT_CAPABILITY:
        return ENDPOINT_CAPABILITY[endpoint]
    if endpoint.startswith("real_labs."):
        if endpoint in ("real_labs.strategies",):
            return "strategy_labs"
        if endpoint in ("real_labs.india", "real_labs.lessons", "real_labs.lesson_topic", "real_labs.exercises", "real_labs.exercise", "real_labs.generate"):
            return "market_explorer"
        return "fundamental_analysis"
    if endpoint.startswith("market_data.") and not endpoint.endswith("api_health_root"):
        return "fundamental_analysis"
    if endpoint == "school.lab":
        return SCHOOL_PAGE_CAPABILITY.get(page)
    if endpoint.startswith("replay."):
        return "fundamental_analysis"
    if endpoint.startswith("real_trading."):
        return "market_explorer"
    if endpoint == "ipo.subscribe":
        return "market_explorer"
    return None


def endpoint_visible(endpoint, user_id=None):
    """Navigation visibility: legacy holders keep access to view/reduce pages."""
    key = required_capability(endpoint)
    if key is None:
        return True
    return can_reduce(key, user_id)


def _wants_legacy_reduce():
    """For restricted trade endpoints: existing holders may close/reduce, not open."""
    form = request.form if request.method == "POST" else request.args
    action = str(form.get("action", "") or "").lower()
    side = str(form.get("side", "") or "").lower()
    return action in ("cover", "close", "cancel", "revoke") or side == "sell" or "cancel" in request.path


def request_denied(uid):
    """Return a capability error message for the current request, or None."""
    endpoint = request.endpoint
    if endpoint is None or endpoint == "static":
        return None
    page = (request.view_args or {}).get("page")
    key = required_capability(endpoint, page)
    # Asset-class and order-type checks for synthetic trading.
    if endpoint == "trade":
        symbol = (request.view_args or {}).get("symbol", "")
        from .content import ASSETS

        asset = ASSETS.get(symbol)
        if asset is None:
            return None
        if request.method == "GET":
            key = "market_basics" if asset.kind == "Stock" else asset_capability(asset)
        else:
            side = request.form.get("side", "buy")
            order_type = request.form.get("order_type", "market")
            ok, message = can_trade_asset(symbol, side, order_type, uid)
            if ok:
                return None
            if can_reduce(asset_capability(asset)) and side == "sell":
                return None
            return message
    if endpoint in ("ticket", "depth_ticket", "depth_receipt", "candle_api"):
        symbol = (request.view_args or {}).get("symbol", "")
        from .content import ASSETS

        asset = ASSETS.get(symbol)
        if asset is not None:
            asset_key = asset_capability(asset)
            if not has_capability("market_basics", uid) and not can_reduce(asset_key, uid):
                return locked_message("market_basics")
            # Stock profiles are readable at level 1; other asset modules unlock
            # at their own capability level. The order form itself is hidden and
            # POST /markets/<symbol> enforces stock_trading separately.
            if asset.kind != "Stock" and not has_capability(asset_key, uid) and not can_reduce(asset_key, uid):
                return locked_message(asset_key)
            if endpoint in ("depth_ticket",) and not has_capability("advanced_orders", uid):
                return locked_message("advanced_orders")
    if endpoint == "watchlist.update":
        symbol = (request.view_args or {}).get("symbol", "")
        if symbol:
            from .content import ASSETS

            asset = ASSETS.get(symbol)
            if asset:
                # Saving a read-only stock profile is part of market discovery.
                asset_key = "market_basics" if asset.kind == "Stock" else asset_capability(asset)
                if not has_capability("market_basics", uid):
                    return locked_message("market_basics")
                if not has_capability(asset_key, uid) and not can_reduce(asset_key, uid):
                    return locked_message(asset_key)
    if endpoint == "derivs.options" and request.method == "GET":
        key = "derivatives"
    if endpoint in ("derivs.option_trade", "derivs.option_spread", "derivs.option_write"):
        if not has_capability("derivatives", uid):
            # legacy holders may only close/sell existing contracts
            action = str(request.form.get("action", "")).lower()
            if can_reduce("derivatives", uid) and action in ("close", "sell"):
                return None
            return locked_message("derivatives")
    if endpoint == "derivs.shorts":
        if not has_capability("short_selling", uid):
            if can_reduce("short_selling", uid) and request.method == "POST":
                action = str(request.form.get("action", "")).lower()
                if action == "cover":
                    return None
                return locked_message("short_selling")
            if can_reduce("short_selling", uid) and request.method == "GET":
                return None
            return locked_message("short_selling")
    if endpoint == "agent.center":
        # AI delegation needs a separate capability and explicit grant; viewing
        # tutor controls remains available.
        if request.method == "POST" and request.form.get("op") in ("grant", "direct"):
            if not has_capability("ai_delegation", uid):
                return locked_message("ai_delegation")
        return None
    if endpoint == "coach.chat":
        message = str(request.form.get("message", "")).strip().lower()
        if message.startswith("delegate "):
            if not has_capability("ai_delegation", uid):
                return locked_message("ai_delegation")
        return None
    if key is None:
        return None
    if has_capability(key, uid) or can_reduce(key, uid):
        # Legacy exposure holders must not open new restricted derivatives/shorts exposure.
        if can_reduce(key, uid) and not has_capability(key, uid) and request.method == "POST":
            if endpoint.startswith(("derivs.", "products.", "ipo.", "real_trading.")) and not _wants_legacy_reduce():
                return locked_message(key)
        return None
    return locked_message(key)


def capability_roadmap(user_id=None):
    uid = _uid(user_id)
    result = []
    for key in ORDER:
        item = CAPABILITIES[key]
        req = requirements(key, uid)
        result.append({
            "key": key,
            "title": item["title"],
            "level": item["level"],
            "level_name": item["level_name"],
            "summary": item["summary"],
            "unlock_message": item["unlock_message"],
            "granted": req["granted"],
            "can_reduce": can_reduce(key, uid),
            "eligible": req["eligible"],
            "lessons": req["lessons"],
            "assessment_ok": req["assessment_ok"],
            "placement_ok": req["placement_ok"],
            "exercise_ok": req["exercise_ok"],
            "exercise": req["exercise"],
            "remaining": req["remaining"],
        })
    return result


def current_level_summary(user_id=None):
    uid = _uid(user_id)
    unlocked = [key for key in ORDER if has_capability(key, uid)]
    next_key = next((key for key in ORDER if not has_capability(key, uid)), None)
    return {
        "level": max([0] + [CAPABILITIES[key]["level"] for key in unlocked]),
        "unlocked": [CAPABILITIES[key]["title"] for key in unlocked],
        "next": CAPABILITIES[next_key]["title"] if next_key else None,
        "next_key": next_key,
        "locked": [CAPABILITIES[key]["title"] for key in ORDER if not has_capability(key, uid)],
    }
