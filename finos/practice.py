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
    "spread-cost": {
        "title": "Count the cost of a round trip",
        "prompt": "A stock shows a bid of $50.00 and an ask of $50.20. You buy one share at market and sell it straight away at market, with no price change and no fees. What happens?",
        "choices": (
            ("You break even", "The buy fills near the ask and the sell near the bid, so you do not get the same price both ways."),
            ("You lose about $0.20", "You buy at $50.20 and sell at $50.00. The spread is the cost of the round trip, before any fees."),
            ("You gain about $0.20", "That would require buying at the bid and selling at the ask, which is the market maker's side."),
        ),
        "answer": 1,
        "lesson": "fees-and-slippage",
    },
    "dca-average": {
        "title": "Work out an average cost",
        "prompt": "You invest $200 at $10 a share and $200 more at $20 a share. What is your average cost per share?",
        "choices": (
            ("$15", "That is the simple average of the two prices, but you bought more shares at the lower price."),
            ("$13.33", "You bought 20 shares at $10 and 10 shares at $20: $400 for 30 shares, about $13.33 each."),
            ("$20", "That is only the second price. The first purchase bought twice as many shares."),
        ),
        "answer": 1,
        "lesson": "dca",
    },
    "bond-rates": {
        "title": "Predict a bond's price move",
        "prompt": "You own a bond that pays a 4% coupon. New bonds from similar issuers now pay 6%. What usually happens to your bond's market price?",
        "choices": (
            ("It rises", "Buyers can get 6% on new bonds, so they will pay less for a bond that pays 4%."),
            ("It falls", "A lower coupon is less attractive, so the price drops until the bond's yield is competitive."),
            ("It does not change", "A bond's price responds to market rates even though its coupon is fixed."),
        ),
        "answer": 1,
        "lesson": "bonds-and-rates",
    },
    "recovery-gain": {
        "title": "Plan a recovery",
        "prompt": "Your $10,000 portfolio drops 20%. What percentage gain does it need to return to $10,000?",
        "choices": (
            ("20%", "After a 20% fall you have $8,000. A 20% gain adds only $1,600, reaching $9,600."),
            ("25%", "$8,000 needs $2,000 more to reach $10,000, and $2,000 is 25% of $8,000."),
            ("40%", "That is more than needed. A 40% gain on $8,000 would take you to $11,200."),
        ),
        "answer": 1,
        "lesson": "compounding",
    },
    "forex-quote": {
        "title": "Read a currency quote",
        "prompt": "GBP/USD moves from 1.25 to 1.30. What does this mean?",
        "choices": (
            ("The pound got weaker", "A pound now costs more dollars, so the pound strengthened against the dollar."),
            ("The pound got stronger", "One pound buys 1.30 dollars instead of 1.25. The base currency gained value."),
            ("The dollar got stronger", "If the dollar strengthened, one pound would buy fewer dollars, so the quote would fall."),
        ),
        "answer": 1,
        "lesson": "forex-crypto",
    },
    "bias-check": {
        "title": "Spot the bias",
        "prompt": "A stock you own is down 30%. You refuse to sell because you want to wait until it gets back to what you paid. Your analysis shows the company has weakened. Which bias is most likely at work?",
        "choices": (
            ("Loss aversion", "Selling would make the loss real, so you avoid it even when the evidence says to reconsider."),
            ("Diversification", "Diversification is a way of spreading risk, not a bias."),
            ("Rebalancing", "Rebalancing follows a plan. Holding to avoid regret does not."),
        ),
        "answer": 0,
        "lesson": "behavioral-biases",
    },
}
