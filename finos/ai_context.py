"""Bounded, owner-scoped context supplied to the optional AI tutor.

Only the signed-in learner's own data is read. Credentials, account identifiers and
other secrets are never included. Amounts keep the simulator's storage units so the
model can reason exactly; the tutor instructions explain how to convert them.
"""

from urllib.parse import parse_qs, unquote, urlsplit

from flask import g, has_request_context

from .content import ASSETS, MARKET_STAGES
from .db import get_db
from .derivs import extra_equity, open_positions, short_collateral
from .fees import total_cents
from .indicators import calculate
from .inventory import spot_costs
from .ledger import net_funding
from .lessons import BY_SLUG, COURSE_ORDER, LESSONS
from .market_series import daily_bars, session_change
from .settlement import pending_cash
from .spot import available_cash, held_units, reserved_cash, sellable_units
from .watchlist import symbols as watched_symbols

MAX_RECENT_FILLS = 10
MAX_JOURNAL_ENTRIES = 5
MAX_LIST_ITEMS = 20
NOTE = "All prices, balances and results are synthetic practice data."


def _text(value, limit):
    return str(value or "")[:limit]


def _academy_state():
    try:
        from .academy import load, weakness  # noqa: PLC0415

        state, _revision = load()
        focus = weakness(state)
        return state, focus
    except Exception:  # noqa: BLE001 - context extraction must never stop a tutor request
        return {}, "risk"


def learner_profile():
    """Learning profile, study focus, quiz record and campaign progress."""
    state, focus = _academy_state()
    scores = state.get("scores", {})
    focus_counts = scores.get(focus, [0, 0])
    progress_rows = get_db().execute(
        "SELECT slug, best, total, attempts FROM lesson_progress WHERE user_id = ? ORDER BY slug",
        (g.user["id"],),
    ).fetchall()
    lessons = []
    for row in progress_rows:
        item = BY_SLUG.get(row["slug"])
        lessons.append({
            "slug": row["slug"],
            "title": item[1] if item else row["slug"],
            "best": row["best"],
            "total": row["total"],
            "attempts": row["attempts"],
            "passed": row["best"] * 100 >= row["total"] * 70,
        })
    passed = sum(1 for row in lessons if row["passed"])
    focus_item = BY_SLUG.get(focus)
    return {
        "teaching_level": state.get("level", "Beginner"),
        "learning_goal": state.get("goal", "Investing"),
        "study_focus": focus_item[1] if focus_item else focus,
        "study_focus_slug": focus,
        "correct_and_missed": focus_counts,
        "practice_scores": {slug: list(counts) for slug, counts in list(scores.items())[:30]},
        "daily_minutes": state.get("minutes", 20),
        "learning_style": state.get("style"),
        "profile_answers": state.get("profile", {}),
        "streak_days": state.get("days", 0),
        "last_daily": state.get("last"),
        "achievements": {
            key: len(value) for key, value in state.get("achievements", {}).items()
        },
        "skills_mastered": [
            key for key, ok in state.get("skills", {}).items() if ok
        ],
        "lessons_passed": passed,
        "lessons_total": len(LESSONS),
        "lesson_progress": lessons,
        "weak_lessons": [
            row["slug"] for row in lessons
            if not row["passed"] and row["attempts"] > 0
        ][:10],
        "curriculum": [
            {"slug": slug, "title": BY_SLUG[slug][1], "level": BY_SLUG[slug][2], "minutes": BY_SLUG[slug][3]}
            for slug in COURSE_ORDER if slug in BY_SLUG
        ],
    }


def lesson_brief(slug):
    """One lesson's teaching material, quiz and the learner's own score."""
    item = BY_SLUG.get(slug)
    if item is None:
        return None
    row = get_db().execute(
        "SELECT best, total, attempts FROM lesson_progress WHERE user_id = ? AND slug = ?",
        (g.user["id"], slug),
    ).fetchone()
    quiz = [
        {"question": q[0], "options": list(q[1]), "answer_index": q[2], "explanation": q[3]}
        for q in item[8]
    ]
    return {
        "slug": slug,
        "title": item[1],
        "level": item[2],
        "minutes": item[3],
        "intro": item[6],
        "sections": [{"heading": heading, "text": text} for heading, text in item[7]],
        "quiz": quiz,
        "progress": dict(row) if row else None,
    }


def market_overview():
    stage = g.user["stage"]
    assets = [asset for asset in ASSETS.values() if asset.listed(stage)]
    changes = sorted(
        ((asset, session_change(asset, stage)) for asset in assets),
        key=lambda pair: -abs(pair[1]),
    )
    return {
        "stage_index": stage,
        "stage_name": MARKET_STAGES[stage],
        "listed_instruments": len(assets),
        "largest_movers": [
            {"symbol": asset.symbol, "name": asset.name, "kind": asset.kind, "change_percent": round(change, 3)}
            for asset, change in changes[:10]
        ],
    }


def asset_context(symbol, include_chart=True):
    """Live synthetic quote and the learner's position for one instrument."""
    asset = ASSETS.get(symbol)
    if asset is None:
        return None
    db, uid = get_db(), g.user["id"]
    stage = g.user["stage"]
    listed = asset.listed(stage)
    price = asset.price(stage)
    held = held_units(db, uid, symbol)
    result = {
        "symbol": asset.symbol,
        "name": asset.name,
        "kind": asset.kind,
        "sector": asset.sector,
        "description": asset.about,
        "listed": listed,
        "listed_stage": MARKET_STAGES[asset.listing_stage] if asset.is_ipo else None,
        "synthetic_price_cents": price,
        "session_change_percent": round(session_change(asset, stage), 3),
        "settles_next_session": bool(asset.settles_next_session),
        "held_milliunits": held,
        "sellable_milliunits": sellable_units(db, uid, symbol, held) if listed else 0,
    }
    if listed:
        result["watching"] = symbol in watched_symbols(db, uid)
        if include_chart:
            bars = daily_bars(asset, stage)
            result["recent_bars"] = [
                {
                    "date": bar["date"],
                    **{key: bar[key] for key in ("open", "high", "low", "close")},
                }
                for bar in bars[-10:]
            ]
            try:
                result["indicators"] = calculate(bars)[-1]["indicators"]
            except Exception:  # noqa: BLE001
                pass
    return result


def fill_details(fill_id):
    """Owner-scoped details for a spot fill receipt, used by explanations and page chat."""
    db, uid = get_db(), g.user["id"]
    fill = db.execute(
        "SELECT * FROM trades WHERE id = ? AND user_id = ?", (fill_id, uid),
    ).fetchone()
    if fill is None:
        return None
    journal = db.execute(
        "SELECT j.id, e.amount FROM cash_journals j JOIN cash_entries e ON e.journal_id = j.id "
        "WHERE j.trade_id = ? AND j.user_id = ? AND j.posted = 1 AND e.account = 'wallet'",
        (fill_id, uid),
    ).fetchone()
    allocations = db.execute(
        "SELECT m.units, m.cost, m.proceeds, b.executed_at FROM spot_lot_matches m "
        "JOIN trades b ON b.id = m.buy_id WHERE m.sell_id = ? AND b.user_id = ? ORDER BY m.buy_id",
        (fill_id, uid),
    ).fetchall()
    settlement = db.execute(
        "SELECT s.due_session, r.released_session, r.released_at FROM spot_settlements s "
        "LEFT JOIN spot_settlement_releases r USING (trade_id) WHERE s.trade_id = ?", (fill_id,),
    ).fetchone()
    submission = db.execute(
        "SELECT order_type, submitted_at, triggered_stage, limit_price, stop_price FROM spot_limits "
        "WHERE user_id = ? AND fill_id = ? UNION ALL "
        "SELECT 'depth', o.submitted_at, NULL, NULL, NULL FROM spot_depth_orders o "
        "JOIN spot_depth_fills f ON f.order_id = o.id WHERE o.user_id = ? AND f.fill_id = ?",
        (uid, fill_id, uid, fill_id),
    ).fetchone()
    plans = db.execute(
        "SELECT title, thesis, intended_risk, exit_plan, notes, review, tags, changed_at FROM trading_journal "
        "WHERE user_id = ? AND (trade_id = ? OR trade_id IN "
        "(SELECT buy_id FROM spot_lot_matches WHERE sell_id = ?)) ORDER BY id DESC LIMIT 5",
        (uid, fill_id, fill_id),
    ).fetchall()
    asset = ASSETS.get(fill["symbol"])
    facts = {
        "fill_id": fill["id"],
        "executed_at_utc": fill["executed_at"],
        "side": fill["side"],
        "symbol": fill["symbol"],
        "instrument_name": asset.name if asset else None,
        "instrument_kind": asset.kind if asset else None,
        "quantity_milliunits": fill["units"],
        "fill_price_cents": fill["price"],
        "gross_value_cents": fill["total"],
        "fee_cents": fill["fee"],
        "net_cash_change_cents": journal["amount"] if journal else None,
        "settlement_pending": bool(settlement and settlement["released_session"] is None),
        "settlement_due_session": (
            MARKET_STAGES[settlement["due_session"]]
            if settlement and settlement["due_session"] < len(MARKET_STAGES)
            else ("session close" if settlement and settlement["released_session"] is None else None)
        ),
        "settlement_released_at": settlement["released_at"] if settlement else None,
        "matched_cost_cents": sum(lot["cost"] for lot in allocations) if allocations else None,
        "net_proceeds_cents": sum(lot["proceeds"] for lot in allocations) if allocations else None,
        "realized_gain_cents": (
            sum(lot["proceeds"] - lot["cost"] for lot in allocations) if allocations else None
        ),
        "fifo_lots": [
            {
                "bought_at_utc": lot["executed_at"],
                "quantity_milliunits": lot["units"],
                "cost_cents": lot["cost"],
                "proceeds_cents": lot["proceeds"],
            }
            for lot in allocations[:20]
        ],
        "submission": dict(submission) if submission else None,
        "journal_plans": [
            {
                "title": plan["title"],
                "thesis": _text(plan["thesis"], 400),
                "intended_risk": _text(plan["intended_risk"], 300),
                "exit_plan": _text(plan["exit_plan"], 300),
                "notes": _text(plan["notes"], 400),
                "review": _text(plan["review"], 400),
                "tags": _text(plan["tags"], 120),
                "changed_at": plan["changed_at"],
            }
            for plan in plans
        ],
    }
    return facts


def account_snapshot():
    """Everything the tutor needs to understand the learner's current practice account."""
    user, db, uid = g.user, get_db(), g.user["id"]
    stage = user["stage"]
    cash = user["cash"]

    positions = db.execute(
        "SELECT symbol, units FROM positions WHERE user_id = ? AND units > 0 ORDER BY symbol LIMIT ?",
        (uid, MAX_LIST_ITEMS),
    ).fetchall()
    costs = spot_costs(db, uid)
    holdings = []
    for row in positions:
        asset = ASSETS.get(row["symbol"])
        if asset is None:
            continue
        price = asset.price(stage)
        value = total_cents(price, row["units"])
        cost = costs.get(row["symbol"], 0)
        holdings.append({
            "symbol": asset.symbol,
            "name": asset.name,
            "kind": asset.kind,
            "sector": asset.sector,
            "units_milliunits": row["units"],
            "price_cents": price,
            "market_value_cents": value,
            "cost_basis_cents": cost,
            "unrealized_pnl_cents": value - cost,
        })
    holdings_total = sum(item["market_value_cents"] for item in holdings)

    derivative_rows = open_positions(db, uid, stage)
    derivatives = [
        {
            "type": kind,
            "name": name,
            "quantity_milliunits": quantity,
            "value_cents": value,
            "unrealized_pnl_cents": pnl,
        }
        for kind, name, quantity, value, _endpoint, pnl in derivative_rows[:MAX_LIST_ITEMS]
    ]
    collateral = short_collateral(db, uid)
    equity = cash + holdings_total + extra_equity(db, uid, stage)

    fills = db.execute(
        "SELECT t.id, t.executed_at, t.side, t.symbol, t.units, t.price, t.total, t.fee, t.immediate_order_type, "
        "(SELECT SUM(m.proceeds - m.cost) FROM spot_lot_matches m WHERE m.sell_id = t.id) AS realized "
        "FROM trades t WHERE t.user_id = ? ORDER BY t.id DESC LIMIT ?",
        (uid, MAX_RECENT_FILLS),
    ).fetchall()
    recent_fills = []
    for row in fills:
        asset = ASSETS.get(row["symbol"])
        recent_fills.append({
            "executed_at_utc": row["executed_at"],
            "side": row["side"],
            "symbol": row["symbol"],
            "name": asset.name if asset else row["symbol"],
            "units_milliunits": row["units"],
            "price_cents": row["price"],
            "gross_value_cents": row["total"],
            "fee_cents": row["fee"],
            "realized_pnl_cents": row["realized"],
            "order_type": row["immediate_order_type"] or "market",
        })

    orders = db.execute(
        "SELECT symbol, side, order_type, units, limit_price, stop_price, status, submitted_at "
        "FROM spot_limits WHERE user_id = ? AND status = 'open' ORDER BY id DESC LIMIT ?",
        (uid, MAX_LIST_ITEMS),
    ).fetchall()
    open_orders = [
        {
            "symbol": row["symbol"],
            "side": row["side"],
            "order_type": row["order_type"],
            "units_milliunits": row["units"],
            "limit_price_cents": row["limit_price"],
            "stop_price_cents": row["stop_price"],
            "submitted_at_utc": row["submitted_at"],
        }
        for row in orders
    ]

    alerts = db.execute(
        "SELECT symbol, direction, price, status, triggered_stage FROM price_alerts "
        "WHERE user_id = ? ORDER BY id DESC LIMIT 10", (uid,),
    ).fetchall()
    journal = db.execute(
        "SELECT title, thesis, intended_risk, exit_plan, notes, review, tags, changed_at "
        "FROM trading_journal WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (uid, MAX_JOURNAL_ENTRIES),
    ).fetchall()
    skills = db.execute(
        "SELECT activity, attempts, mastered FROM skill_progress WHERE user_id = ? ORDER BY activity LIMIT 30",
        (uid,),
    ).fetchall()

    profile = learner_profile()
    return {
        "learner": profile,
        "market": {
            "stage_index": stage,
            "stage_name": MARKET_STAGES[stage],
            "trading_day": user["day"] + 1,
            "session_closed": bool(user["session_closed"]),
            "shorting_enabled": bool(user["shorts_enabled"]),
        },
        "portfolio": {
            "cash_cents": cash,
            "buying_power_cents": available_cash(db, uid, cash),
            "unsettled_cash_cents": pending_cash(db, uid),
            "reserved_cash_cents": reserved_cash(db, uid),
            "collateral_cents": collateral,
            "equity_cents": equity,
            "net_funding_cents": net_funding(db, uid),
            "holdings": holdings,
            "holdings_total_cents": holdings_total,
            "derivatives": derivatives,
            "recent_fills": recent_fills,
            "open_orders": open_orders,
            "alerts": [
                {
                    "symbol": row["symbol"],
                    "direction": row["direction"],
                    "price_cents": row["price"],
                    "status": row["status"],
                }
                for row in alerts
            ],
            "watchlist": watched_symbols(db, uid)[:40],
            "journal_entries": [
                {
                    "title": row["title"],
                    "thesis": _text(row["thesis"], 400),
                    "intended_risk": _text(row["intended_risk"], 300),
                    "exit_plan": _text(row["exit_plan"], 300),
                    "notes": _text(row["notes"], 400),
                    "review": _text(row["review"], 400),
                    "tags": _text(row["tags"], 120),
                    "changed_at": row["changed_at"],
                }
                for row in journal
            ],
        },
        "learning": {
            "skill_attempts": [dict(row) for row in skills],
        },
        "note": NOTE,
    }


def page_context(raw_path=""):
    """Route-aware facts for the current page, in addition to the visible page text."""
    if not raw_path:
        return {}
    parts = urlsplit(raw_path)
    path = unquote(parts.path or "")
    query = parse_qs(parts.query)
    if path.startswith("/markets/"):
        return {"instrument": asset_context(path.split("/", 2)[2])}
    if path.startswith("/fills/") and path.split("/")[-1].isdigit():
        return {"fill": fill_details(int(path.split("/")[-1]))}
    if path.startswith("/learn/"):
        rest = path[len("/learn/"):].strip("/")
        if rest in BY_SLUG:
            return {"lesson": lesson_brief(rest)}
        if rest == "workshop/chart":
            return {"workshop": "technical_analysis", "requested_sessions": query.get("bars", ["55"])[0]}
        if rest.startswith("workshop/"):
            return {"workshop": rest.split("/", 1)[1]}
        if rest.startswith("academy/"):
            return {"campaign_page": rest.split("/", 1)[1]}
        if rest == "tutor":
            return {"tutor_page": True}
    if path == "/overview":
        return {"overview": market_overview()}
    if path == "/":
        return {}
    return {}


def learner_context():
    """Compact helper used by server-rendered AI actions."""
    if not has_request_context() or not g.get("user"):
        return {}
    return {"account": account_snapshot()}
