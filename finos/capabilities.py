"""Read-only UI registry derived from the active Flask application and authored help."""

import re

from flask import current_app, url_for

from .help import for_endpoint

# Stable DOM IDs are only consumed by the local guide. Model output never provides selectors.
GUIDES = {
    "replay": (
        "Historical replay",
        "replay.index",
        "historical replay|replay feature|replay workspace",
        "Practice with a separate wallet and only the history available on the simulated date.",
        [
            "Open Replay. Select one to ten instruments with imported daily bars.",
            "Choose a start date or leave it blank for the earliest available session. Create replay.",
            "Submit a whole-share order. Advance one session to check next-open execution, liquidity and costs.",
            "Compare the wallet with buy and hold. Stop at the end of the scenario.",
        ],
        "Without imported bars use the built-in Apple event practice. A submission is not a fill.",
        "replay-start",
        "replay",
    ),
    "ticket": (
        "Practice orders",
        "ticket",
        "limit order|market order|stop loss|stop-loss|order ticket|place an order",
        "Choose when an order may fill and how much virtual cash to risk.",
        [
            "Open Markets and search for AAPL. Open its ticket.",
            "Choose the side and order type. Enter the quantity.",
            "A buy limit caps price. A sell stop triggers at or below the stop and may fill lower.",
            "Check available cash or sellable units and submit. Review Orders for pending orders or Portfolio for fills.",
        ],
        "A stop is a trigger, not a guaranteed execution price. Unsettled units cannot be sold.",
        "order-kind",
        "stop",
    ),
    "search": (
        "Find an instrument",
        "markets",
        "search for|find a stock|search stocks|getting started|get started",
        "Search the synthetic markets before opening a practice ticket.",
        ["Type a ticker or name in Search instruments.", "Submit the filter and open a matching symbol."],
        "Clear asset filters if the list is empty.",
        "market-search",
        "market",
    ),
    "chart": (
        "Charts and indicators",
        "ticket",
        "technical indicator|chart(?! wall)|moving average",
        "Read the selected interval before interpreting momentum.",
        [
            "Choose a chart interval on the AAPL ticket.",
            "Select Candles and compare open, high, low and close.",
            "Add an overlay. Compare direction and volatility with the underlying price.",
        ],
        "The final intraday candle may be incomplete.",
        "chart-view",
        "indicators",
    ),
    "labs": (
        "Strategy backtests",
        "labs.index",
        "backtest|strategy lab|trading strategy|create a strategy",
        "Test rules against imported history and examine unseen observations separately.",
        [
            "Choose an imported series and date range.",
            "Set a fast window shorter than the slow window.",
            "Run the test. Compare training with holdout, benchmark, fees and drawdown.",
        ],
        "Insufficient history prevents warm-up. Never select rules using holdout returns.",
        "content",
        "backtest",
    ),
    "calculator": (
        "Financial calculators",
        "labs.calculators",
        "calculator|compound interest|position sizing",
        "Estimate outcomes from explicit assumptions.",
        ["Open a calculator.", "Check amount, rate units and period before calculating."],
        "Use the percentage convention printed on the form.",
        "content",
        "compound",
    ),
    "settings": (
        "Configure the tutor",
        "account.settings",
        "api key|configure ai|configure.*api|local model|set up the tutor",
        "Connect a compatible model to explain results.",
        [
            "Open Settings and find AI tutor.",
            "For a custom server enter its API base and model ID. Save and test the connection.",
        ],
        "Never paste keys into chat. HTTP is for loopback servers only.",
        "model-settings",
        None,
    ),
}
EXTRA = {
    "crypto": (
        "market_data.research",
        "Sourced crypto prices",
        "crypto|bitcoin",
        "Choose quote and enter the trading pair. Check provider, currency and timestamp.",
    ),
    "companies": (
        "learn.company_comparison",
        "Company comparison",
        "compare companies",
        "Compare cash flow, valuation and debt maturities. Submit your choices to see feedback.",
    ),
    "macro": (
        "real_labs.macro_lab",
        "Economic indicators",
        "economic indicator|macro",
        "Adjust rates in basis points and inflation or growth in percentage points. Run the scenario and distinguish assumptions from measured observations.",
    ),
    "fundamentals": (
        "real_labs.fundamentals",
        "Statements",
        "financial statement|fundamental",
        "Enter a symbol and compare earnings, operating cash flow and leverage over matching periods.",
    ),
    "journal": (
        "journal.index",
        "Trading journal",
        "journal",
        "Record the thesis, intended risk and exit plan. Link a trade and add a review after closing.",
    ),
    "portfolio": (
        "portfolio",
        "Virtual portfolio",
        "manage.*portfolio",
        "Compare equity and available cash. Review risk weights, unsettled cash and reservations before advancing.",
    ),
    "receipt": (
        "spot_orders",
        "Trade receipts",
        "trade receipt|fill receipt",
        "Find a filled order and follow its receipt. Reconcile quantity times fill price with fees and net cash change.",
    ),
    "start": (
        "learn.index",
        "Learning paths",
        "study plan|learning path",
        "Choose a track. Complete its lesson quiz, then open Spaced review to revisit errors.",
    ),
    "assistant": (
        "agent.center",
        "Tutor controls",
        "use the tutor|ai tutor",
        "Choose local tutoring or provider assistance. Select a walkthrough or a separate demo. Inspect memory and permissions here.",
    ),
}
FORM_TARGETS = {
    "crypto": "source-request",
    "macro": "macro-assumptions",
    "fundamentals": "statement-request",
    "companies": "company-data",
}
for key, (endpoint, name, pattern, step) in EXTRA.items():
    GUIDES[key] = (
        name,
        endpoint,
        pattern,
        step,
        [step],
        "Check the mode and units before comparing results.",
        FORM_TARGETS.get(key, "content"),
        None,
    )


for endpoint, pattern, target in (
    ("derivs.options", "option|straddle|strangle", "options-chain"),
    ("derivs.shorts", "short sell|short a stock|cover a short", "short-ticket"),
    ("derivs.funding", "funding|withdraw|deposit", "funding-form"),
    ("derivs.charts", "chart wall", "chart-wall"),
    ("pro.alerts", "alert", "alert-ticket"),
    ("pro.analytics", "analytics|measure performance", "analytics-view"),
    ("ipo.index", "ipo|new listing", "ipo-calendar"),
    ("reports.index", "reports|download|export transactions", "reports-list"),
    ("goals.index", "goals|badges", "goals-list"),
    ("learn.glossary", "glossary|flashcards", "glossary-list"),
    ("spot_orders", "cancel an order|order history", "orders-list"),
    ("insights.overview", "heatmap|market overview", "content"),
):
    name, purpose, steps, concepts = for_endpoint(endpoint)
    GUIDES[endpoint] = (
        name,
        endpoint,
        pattern,
        purpose,
        steps,
        concepts[0][1] if concepts else "Check your current session before submitting.",
        target,
        None,
    )


GUIDES["stress"] = ("Crash scenarios","hub.home","crash lab|market crash|stress test",
    "Explore exposure and inflation in a private hypothetical scenario.",
    ["Choose capital, exposure, decline and inflation, then start the scenario.",
     "Change exposure or hold through the downturn. Each decision advances one year.",
     "Compare purchasing power and the hold benchmark. Undo a year to try a different choice."],
    "Fixed returns illustrate a scenario, not future prices.","stress-start",None)
GUIDES["exam"] = ("Final assessment","hub.home","final assessment|final exam|mastery report",
    "Check your understanding across all lesson topics.",
    ["Open the final assessment.", "Answer each question and submit for grading.",
     "Review explanations and open the mastery report to see your next priorities."],
    "Results are separate from certificates.","exam-start",None)


def registry():
    app = current_app._get_current_object()
    if "guide_registry" in app.extensions:
        return app.extensions["guide_registry"]
    entries = {}
    for rule in app.url_map.iter_rules():
        if (
            "GET" not in rule.methods
            or rule.endpoint == "static"
            or rule.rule.startswith(("/api/", "/export"))
        ):
            continue
        endpoint = rule.endpoint
        service = app.view_functions[endpoint]
        info = for_endpoint(endpoint)
        entries[endpoint] = dict(
            id=endpoint,
            name=info[0] if info else endpoint.replace(".", " ").replace("_", " "),
            description=info[1] if info else (service.__doc__ or rule.rule)[:300],
            navigation=rule.rule.split("/")[1],
            route=rule.rule,
            operations=sorted(rule.methods & {"GET", "POST"}),
            inputs=sorted(rule.arguments),
            permission="admin"
            if endpoint.startswith("admin.")
            else "public"
            if endpoint in {"login", "register", "home", "account.forgot"}
            else "learner",
            prerequisite="Valid route parameters" if rule.arguments else "Open registered page",
            outcome=info[2][-1] if info and info[2] else "Open page",
            concepts=info[3] if info else [],
            target="content",
            backend=service.__module__,
            tutorial=info[2] if info else [],
            available=True,
        )
    for key, (_, endpoint, _, _, _, _, target, _) in GUIDES.items():
        if endpoint not in entries:
            raise RuntimeError(f"Unregistered guide endpoint {endpoint}")
        entries[endpoint].setdefault("guides", []).append(key)
        entries[endpoint]["target"] = target
    app.extensions["guide_registry"] = entries
    return entries


def match(message):
    return next((key for key, guide in GUIDES.items() if re.search(guide[2], message, re.IGNORECASE)), None)


def guide(key):
    name, endpoint, _, purpose, steps, caution, target, demo = GUIDES[key]
    entry = registry()[endpoint]
    return dict(
        key=key,
        name=name,
        purpose=purpose,
        steps=steps,
        caution=caution,
        target=target,
        demo=demo,
        url=url_for(endpoint, **({"symbol": "AAPL"} if endpoint == "ticket" else {})),
        route=entry["route"],
    )


def walkthrough(key):
    """Shared displayed steps for the walkthrough and its inline discussion."""
    item = guide(key)
    steps = item["steps"]
    if key == "ticket":
        item["steps"] = [
            "Choose side and order type on this AAPL ticket.",
            "Enter a quantity and any required trigger or limit price.",
            steps[3],
        ]
    elif key == "replay":
        item["steps"] = [
            *steps[:2],
            "Click Create replay. The guide continues in your new wallet.",
            "Queue a whole-share order. The next recorded open determines the fill.",
            "Click Advance one session. Check whether this instrument traded.",
            "Inspect the order status and fee. Open a receipt for filled shares. Compare the wallet to the benchmark.",
        ]
    return item
