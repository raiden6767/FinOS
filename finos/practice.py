"""Self-contained trading exercises for Learn."""

SCENARIOS = {
    "limit-order": {
        "title": "Set a maximum purchase price",
        "prompt": "A stock is quoted at $105. You want to buy a share only if you can pay $100 or less before fees. Which order fits?",
        "choices": (
            ("Market buy", "A market order seeks an immediate fill without setting a maximum price."),
            ("Buy limit at $100", "A buy limit sets the highest price you will accept. The order can remain open if the market stays above $100."),
            ("Buy stop at $110", "A buy stop triggers as the price rises to its stop. It does not cap the purchase price at $100."),
        ),
        "answer": 1,
        "lesson": "orders",
    },
    "settlement": {
        "title": "Read your buying power",
        "prompt": "You have $200 in buying power and just sold a stock for $500 net. FinOS settles the sale next session. How much can you spend now?",
        "choices": (
            ("$200", "The sale increases your total cash, but its proceeds are unavailable for new buys until settlement."),
            ("$500", "The $500 is unsettled. The $200 you already had remains available."),
            ("$700", "That includes the pending proceeds. Buying power excludes them until the next session."),
        ),
        "answer": 0,
        "lesson": "settlement",
    },
    "concentration": {
        "title": "Spot concentrated risk",
        "prompt": "One stock makes up 60% of your portfolio by value. It drops 10% while everything else stays flat. How much does the portfolio drop?",
        "choices": (
            ("10%", "A 10% loss would require your entire portfolio to be in that stock."),
            ("4%", "The other 40% stays flat. Apply the price change to the 60% exposed."),
            ("6%", "Multiply the position weight by its loss. 60% × 10% = 6% of the whole portfolio."),
        ),
        "answer": 2,
        "lesson": "diversification",
    },
    "call-option": {
        "title": "Find an option’s break-even",
        "prompt": "You buy one call with a $100 strike for $4 per share. Ignoring fees, what stock price at expiration lets you recover the premium exactly?",
        "choices": (
            ("$100", "At the strike, the option has no intrinsic value, so you lose the premium."),
            ("$104", "The call is worth $4 per share at expiration. That offsets the $4 premium per share."),
            ("$96", "A call has value at expiration only above the strike. A price below the strike cannot recover the premium."),
        ),
        "answer": 1,
        "lesson": "options",
    },
}
