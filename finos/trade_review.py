"""Deterministic, evidence-based practice trade reviews.

Numbers are computed locally from recorded fills, fees, account equity and journal
plans. Missing evidence is marked unknown and never penalised as a poor decision.
Profit or loss alone does not determine the rating.
"""

from __future__ import annotations

import re

from flask import current_app, g

from .content import ASSETS
from .db import get_db
from .derivs import extra_equity
from .fees import total_cents


def _equity_cents(db, user, stage):
    cash = user["cash"]
    holdings = 0
    for row in db.execute("SELECT symbol, units FROM positions WHERE user_id=?", (user["id"],)):
        asset = ASSETS.get(row["symbol"])
        if asset is not None:
            holdings += total_cents(asset.price(stage), row["units"])
    try:
        holdings += extra_equity(db, user["id"], stage)
    except Exception:  # noqa: BLE001
        pass
    return max(1, cash + holdings)


def _component(key, label, status, points, max_points, note):
    return {
        "key": key,
        "label": label,
        "status": status,
        "points": points if status in ("good", "watch") else 0,
        "max_points": max_points,
        "note": note,
    }


def build_review(fill, *, user=None, db=None, equity_cents=None):
    """Return a transparent deterministic review for one synthetic fill."""
    if not fill or not fill.get("fill_id"):
        return None
    user = user or g.user
    db = db or get_db()
    stage = user["stage"]
    if equity_cents is None:
        equity_cents = _equity_cents(db, user, stage)

    gross = fill.get("gross_value_cents") or 0
    fee = fill.get("fee_cents") or 0
    side = fill.get("side")
    symbol = fill.get("symbol")
    asset = ASSETS.get(symbol)
    quantity = (fill.get("quantity_milliunits") or 0) / 1000
    price = (fill.get("fill_price_cents") or 0) / 100
    size_pct = (gross * 100 / equity_cents) if equity_cents else None
    components = []

    # 1. Position sizing
    if gross and size_pct is not None:
        if size_pct <= 10:
            status, points, note = "good", 3, f"You used {size_pct:.1f}% of your practice account, keeping the trade small."
        elif size_pct <= 25:
            status, points, note = "good", 2, f"You used {size_pct:.1f}% of your practice account, a moderate size."
        else:
            status, points, note = "watch", 1, f"You used {size_pct:.1f}% of your practice account in one trade, which is concentrated."
        components.append(_component("size", "Position sizing", status, points, 3, note))
    else:
        components.append(_component("size", "Position sizing", "unknown", 0, 3, "Trade size could not be measured."))

    # 2. Fees
    if gross and fill.get("fee_cents") is not None:
        fee_pct = fee * 100 / gross
        expected_bps = 0
        try:
            expected_bps = current_app.config.get("SPOT_FEE_BPS", 0)
        except RuntimeError:
            expected_bps = 0
        expected_pct = expected_bps / 100
        if fee_pct <= expected_pct + 0.011:
            status, points = "good", 2
            note = f"Fee was ${fee / 100:,.2f} ({fee_pct:.2f}%)."
        else:
            status, points = "watch", 1
            note = f"Fee was ${fee / 100:,.2f} ({fee_pct:.2f}%), above the standard {expected_pct:.2f}% simulated rate."
        components.append(_component("fees", "Trading fees", status, points, 2, note))
    else:
        components.append(_component("fees", "Trading fees", "unknown", 0, 2, "Fee information was not recorded."))

    # 3. Order execution understanding
    submission = fill.get("submission") or {}
    order_type = (submission.get("order_type") or "market") if isinstance(submission, dict) else "market"
    if side and fill.get("fill_price_cents"):
        status, points, note = "good", 2, f"Executed a {order_type.replace('_', ' ')} {side} order at ${price:,.2f}."
        if order_type in ("limit", "stop", "stop_limit") and submission:
            detail = []
            if submission.get("limit_price"):
                detail.append(f"limit ${submission['limit_price'] / 100:,.2f}")
            if submission.get("stop_price"):
                detail.append(f"stop ${submission['stop_price'] / 100:,.2f}")
            if detail:
                note = f"Executed a {order_type.replace('_', ' ')} {side} order ({', '.join(detail)}) at ${price:,.2f}."
        components.append(_component("execution", "Order execution", status, points, 2, note))
    else:
        components.append(_component("execution", "Order execution", "unknown", 0, 2, "Execution details were incomplete."))

    # 4. Concentration for a purchase (only when the evidence is available)
    if side == "buy" and gross:
        row = db.execute("SELECT units FROM positions WHERE user_id=? AND symbol=?", (user["id"], symbol)).fetchone()
        if row and asset is not None:
            value = total_cents(asset.price(stage), row["units"])
            weight = value * 100 / equity_cents
            if weight <= 25:
                components.append(_component("concentration", "Concentration", "good", 2, 2, f"{symbol} is {weight:.1f}% of your practice portfolio."))
            else:
                components.append(_component("concentration", "Concentration", "watch", 1, 2, f"{symbol} is {weight:.1f}% of your practice portfolio, which is concentrated."))
        else:
            components.append(_component("concentration", "Concentration", "unknown", 0, 2, "Holding weight was not available."))

    # 5. Recorded plan (missing evidence is not treated as a bad decision)
    plans = fill.get("journal_plans") or []
    if plans:
        plan = plans[0]
        if plan.get("exit_plan") and str(plan.get("exit_plan")).strip():
            components.append(_component("plan", "Recorded plan", "good", 2, 2, "A written exit plan was recorded with this trade."))
        else:
            components.append(_component("plan", "Recorded plan", "unknown", 0, 2, "A journal entry exists but no exit plan was recorded. Missing evidence is not proof of a poor decision."))
        if not (plan.get("intended_risk") and str(plan.get("intended_risk")).strip()):
            components.append(_component("risk_plan", "Risk plan", "unknown", 0, 1, "No intended risk amount was recorded."))
        else:
            components.append(_component("risk_plan", "Risk plan", "good", 1, 1, "An intended risk amount was recorded."))
    else:
        components.append(_component("plan", "Recorded plan", "unknown", 0, 2, "No journal plan was linked to this trade. Missing evidence is not proof of a poor decision."))

    evidenced = [item for item in components if item["status"] in ("good", "watch")]
    if not gross or fill.get("fee_cents") is None or not fill.get("fill_price_cents"):
        rating = None
    else:
        points = sum(item["points"] for item in evidenced)
        maximum = sum(item["max_points"] for item in evidenced)
        rating = round(points * 10 / maximum) if maximum else None

    well = [item["note"] for item in components if item["status"] == "good"][:2]
    improve = [item["note"] for item in components if item["status"] == "watch"]
    for item in components:
        if item["key"] == "plan" and item["status"] == "unknown":
            improve.append("You did not record an exit plan.")
        if item["key"] in ("concentration",) and item["status"] == "watch":
            improve.append("Consider smaller position sizes in one company.")
    improve = list(dict.fromkeys(improve))[:2]

    # Outcome facts, kept separate from decision quality.
    realized = fill.get("realized_gain_cents")
    if realized is not None:
        outcome = f"Realized result after fees: ${realized / 100:,.2f}."
    elif side == "buy":
        outcome = "This purchase has no realized gain yet."
    else:
        outcome = ""

    next_step = "Keep recording your plan and review each trade after it closes."
    lesson_slug = None
    if any(item["key"] == "plan" and item["status"] == "unknown" for item in components):
        next_step = "Learn how stop-loss orders work."
        lesson_slug = "orders"
    if any(item["key"] == "size" and item["status"] == "watch" for item in components) or any(
        item["key"] == "concentration" and item["status"] == "watch" for item in components
    ):
        next_step = "Learn about position sizing and risk."
        lesson_slug = "risk"
    if any(item["key"] == "fees" and item["status"] == "watch" for item in components):
        next_step = "Review how fees and slippage affect your result."
        lesson_slug = "fees-and-slippage"

    return {
        "fill_id": fill["fill_id"],
        "symbol": symbol,
        "instrument_name": fill.get("instrument_name") or (asset.name if asset else symbol),
        "side": side,
        "quantity": quantity,
        "fill_price": price,
        "gross_value_cents": gross,
        "fee_cents": fee,
        "equity_cents": equity_cents,
        "size_pct_of_equity": round(size_pct, 2) if size_pct is not None else None,
        "rating": rating,
        "rating_scale": 10,
        "components": components,
        "outcome": outcome,
        "alternative": fill.get("alternative"),
        "well": well,
        "improve": improve,
        "next_step": next_step,
        "lesson_slug": lesson_slug,
        "note": "Ratings use recorded evidence only. Missing intent is marked unknown and is not penalised. A profit or loss alone does not prove a good or bad decision.",
    }


# Only switch straightforward single-trade review requests to a fixed summary.
# Specific questions and multi-trade comparisons still go through normal routing.
BRIEF_REQUEST = re.compile(
    r"(?:please +)?(?:review|rate|analy[sz]e) +"
    r"(?:(?:my|the|this) +(?:(?P<selector>[\w. &-]{1,48}) +)?(?:trade|fill|order|purchase|sale)"
    r"|(?:trade|fill|order) +(?:id +)?#?\d+)[.!?]*",
    re.IGNORECASE,
)


def wants_brief_review(message, review, *, style="", detail_requested=False):
    if style in ("guided", "analyst") or detail_requested:
        return False
    match = BRIEF_REQUEST.fullmatch(" ".join(message.split()))
    if not match:
        return False
    selector = (match.group("selector") or "").casefold()
    symbol = review.get("symbol")
    asset = ASSETS.get(symbol)
    names = (symbol, review.get("instrument_name"), asset.name if asset else None)
    known = {" ".join(name.casefold().split()) for name in names if name}
    # Accept short company names (e.g. Apple for Apple Inc.), not arbitrary words.
    suffix = r",?\s+(?:inc\.?|corp\.?|corporation|ltd\.?|limited|plc)$"
    known |= {re.sub(suffix, "", name) for name in known}
    recency = ("last", "latest", "recent")
    allowed = {"", *recency, *known} | {f"{when} {name}" for when in recency for name in known}
    return selector in allowed


def format_brief_review(review):
    """Use recorded facts for a single at-a-glance practice-trade review."""
    rating = review.get("rating")
    score = f"Rating: {rating}/{review['rating_scale']}" if rating is not None else "Not enough data for a score"
    side = {"buy": "bought", "sell": "sold"}.get(review.get("side"), "traded")
    trade = f"{side} {review['quantity']:g} {review['symbol']} at ${review['fill_price']:,.2f}"
    components = {item["key"]: item["status"] for item in review["components"]}
    well = next(iter(review.get("well") or ()), "No clear strength in the recorded data.")
    if components.get("size") == "watch" or components.get("concentration") == "watch":
        improve = "Too much of your practice account is tied to one trade or holding."
        step = "Practice choosing a smaller trade size."
    elif components.get("fees") == "watch":
        improve = "You paid more than the usual practice fee."
        step = "Check the fee before your next trade."
    elif components.get("plan") == "unknown":
        improve = "No exit plan was recorded."
        step = "Write down when you'd sell before your next trade."
    else:
        improve = "No clear issue in the recorded data."
        step = "Keep writing down your plan before each trade."
    return f"{score} · Practice trade: {trade}.\n\nDid well: {well}\nImprove: {improve}\nNext: {step}"


def format_review(review):
    """Short, simple fallback/format matching the expected trade review shape."""
    if not review:
        return "No completed practice trade was found to review yet. I can guide you through your first practice trade."
    lines = []
    if review.get("rating") is not None:
        lines.append(f"Rating: {review['rating']}/{review['rating_scale']}")
    else:
        lines.append("Review (not enough recorded evidence for a numerical rating)")
    lines.append("")
    if review.get("symbol"):
        lines.append(
            f"Trade: {review.get('side')} {review.get('quantity'):g} {review['symbol']} at ${review.get('fill_price', 0):,.2f}."
        )
    if review.get("size_pct_of_equity") is not None:
        lines.append(
            f"You used ${review['gross_value_cents'] / 100:,.2f} from your "
            f"${review['equity_cents'] / 100:,.2f} practice account "
            f"({review['size_pct_of_equity']:.1f}%)."
        )
    if review.get("outcome"):
        lines.append(review["outcome"])
    if review.get("alternative"):
        lines.append(review["alternative"])
    well = review.get("well") or []
    improve = review.get("improve") or []
    lines.append("")
    lines.append("What you did well: " + (" ".join(well) if well else "There was no single standout strength in the recorded evidence."))
    lines.append("What to improve: " + (" ".join(improve) if improve else "No clear issue appears in the recorded evidence."))
    lines.append("Next step: " + review.get("next_step", "Keep reviewing your plan after each trade."))
    return "\n".join(lines)
