"""Market overview: heatmap, movers, sector performance, derived news, calendar and indicative live ticks."""


import time
from collections import defaultdict

from flask import Blueprint, g, jsonify, redirect, request, render_template, url_for

from .content import ASSETS, MARKET_STAGES
from .market_series import live_price, session_change

insights = Blueprint("insights", __name__)

DRIVERS = {
    "Energy": ("on supply-cut chatter", "as inventories draw down", "after OPEC+ signals discipline"),
    "Commodities": ("as real yields move", "on safe-haven flows", "after a surprise inventory report"),
    "Agriculture": ("on weather-risk premiums", "as export demand shifts", "after a crop-report surprise"),
    "Index": ("as macro data lands", "after a rate-path repricing", "on broad risk sentiment"),
    "Layer 1": ("on heavy exchange volume", "as funds rotate in crypto", "after a protocol upgrade headline"),
    "default": ("after an analyst reiteration", "on a sector rotation", "following strong flow data", "after an earnings preview"),
}
CALENDAR = (
    ("Opening", ("Opening auction · all exchanges", "Weekly jobless claims", "Earnings: JPM, KO")),
    ("Rally", ("CPI inflation print", "FOMC minutes", "Earnings: NFLX, TSLA", "IPO pricing: NVRA, ORBT")),
    ("Pullback", ("OPEC+ meeting", "Treasury auction · 10Y", "Earnings: NVDA, AMD", "IPO pricing: LUMA")),
    ("Recovery", ("Retail sales", "Fed speakers", "Earnings: AMZN, META", "IPO pricing: QBIT")),
)


def pct(asset, stage, base):
    old, new = asset.price(base), asset.price(stage)
    return 100 * (new - old) / old if old else 0.0


def stage_changes(stage):
    """Percent change since the previous stage for every instrument listed at `stage`."""
    return {a.symbol: session_change(a, stage) for a in ASSETS.values() if a.listed(stage)}


def headlines(stage):
    items = []
    for s in range(stage, 0, -1):
        moves = sorted(stage_changes(s).items(), key=lambda kv: -abs(kv[1]))[:4]
        for symbol, change in moves:
            asset = ASSETS[symbol]
            drivers = DRIVERS.get(asset.sector, DRIVERS["default"])
            driver = drivers[sum(map(ord, symbol)) % len(drivers)]
            verb = "jumps" if change >= 4 else "gains" if change > 0 else "slides" if change > -4 else "tumbles"
            items.append({"stage": MARKET_STAGES[s], "symbol": symbol, "up": change > 0,
                          "text": f"{asset.name} {verb} {abs(change):.1f}% {driver}"})
        if s == stage:
            for asset in ASSETS.values():
                if asset.is_ipo and asset.listing_stage == s:
                    items.insert(0, {"stage": MARKET_STAGES[s], "symbol": asset.symbol, "up": True,
                                     "text": f"{asset.name} debuts at ${asset.offer / 100:,.2f} offer price"})
    return items


def overview_data(stage):
    changes = stage_changes(stage)
    ranked = sorted(changes.items(), key=lambda kv: kv[1])
    sectors = defaultdict(list)
    for symbol, change in changes.items():
        sectors[ASSETS[symbol].sector or "Other"].append(change)
    return {
        "changes": changes,
        "gainers": [(ASSETS[s], c) for s, c in reversed(ranked[-5:]) if c > 0],
        "losers": [(ASSETS[s], c) for s, c in ranked[:5] if c < 0],
        "sectors": sorted(((n, sum(v) / len(v)) for n, v in sectors.items()), key=lambda kv: -kv[1]),
        "heat": [a for a in ASSETS.values() if a.listed(stage)],
        "news": headlines(stage)[:10],
    }


@insights.get("/overview")
def overview():
    if g.user is None:
        return redirect(url_for("login"))
    stage = g.user["stage"]
    from .db import get_db  # noqa: PLC0415
    from .lessons import LESSONS  # noqa: PLC0415
    passed = get_db().execute("SELECT COUNT(*) FROM lesson_progress WHERE user_id = ? AND best * 100 >= total * 70",
                              (g.user["id"],)).fetchone()[0]
    return render_template("overview.html", stage=stage, stage_name=MARKET_STAGES[stage], calendar=CALENDAR,
                           lessons_passed=passed, lessons_total=len(LESSONS), **overview_data(stage))


@insights.get("/api/quotes")
def quotes():
    """Live ticks around the session price. Market orders fill at the live tick when LIVE_FILLS is on."""
    if g.user is None:
        return jsonify(error="auth_required"), 401
    stage, now = g.user["stage"], time.time()
    out = {}
    selected = request.args.get("symbols", "")
    universe = ASSETS.values()
    if selected:
        names = dict.fromkeys(selected[:2048].split(","))
        universe = (ASSETS[name] for name in names if name in ASSETS)
    for asset in universe:
        if not asset.listed(stage):
            continue
        out[asset.symbol] = {"price": asset.price(stage) if asset.kind == "Fund" else live_price(asset, stage, now), "base": asset.price(stage)}
    return jsonify(stage=stage, quotes=out)
